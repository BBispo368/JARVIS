"""Cliente MCP (Model Context Protocol): liga servidores MCP prontos e expõe as ferramentas deles no Jarvis.

No config.json:

    "mcp_servers": {
        "arquivos": {"command": "npx", "args": ["-y", "@modelcontextprotocol/server-filesystem", "C:\\\\Users\\\\breno\\\\Documents"]},
        "meu_servidor": {"command": "python", "args": ["C:\\\\mcp\\\\servidor.py"], "env": {"API_KEY": "..."}, "enabled": true}
    }

Cada ferramenta vira "mcp_<servidor>_<ferramenta>". Os servidores sobem em segundo plano (o npx pode
demorar na primeira vez); quando ficam prontos, as ferramentas aparecem para o celular sozinhas.
Só servidores "stdio" (um programa local) são suportados.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import threading
from typing import Any, Dict, List, Optional

from . import VERSION
from .agent import Tool, ToolError, truncate
from .paths import NO_WINDOW

PROTOCOL_VERSION = "2025-06-18"
INIT_TIMEOUT = 180   # npx baixa o pacote na primeira vez
CALL_TIMEOUT = 90


class McpServer:
    def __init__(self, name: str, spec: Dict[str, Any]):
        self.name = name
        self.spec = spec
        self.proc: Optional[subprocess.Popen] = None
        self.lock = threading.Lock()          # uma escrita por vez no stdin
        self.pending: Dict[int, Dict[str, Any]] = {}
        self.next_id = 1
        self.tools: List[Dict[str, Any]] = []

    # ---------------------------------------------------------------- processo

    def start(self) -> None:
        command = str(self.spec.get("command", ""))
        exe = shutil.which(command) or command
        args = [exe] + [str(a) for a in self.spec.get("args", [])]
        env = {**os.environ, **{k: str(v) for k, v in (self.spec.get("env") or {}).items()}}
        self.proc = subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                     env=env, cwd=self.spec.get("cwd") or None, creationflags=NO_WINDOW)
        threading.Thread(target=self._read_stdout, daemon=True, name=f"mcp-{self.name}-out").start()
        threading.Thread(target=self._drain_stderr, daemon=True, name=f"mcp-{self.name}-err").start()
        self.request("initialize", {
            "protocolVersion": PROTOCOL_VERSION,
            "capabilities": {},
            "clientInfo": {"name": "jarvis-agent", "version": VERSION},
        }, timeout=INIT_TIMEOUT)
        self.notify("notifications/initialized")
        self.tools = self._list_tools()

    def alive(self) -> bool:
        return self.proc is not None and self.proc.poll() is None

    def stop(self) -> None:
        if self.proc and self.alive():
            self.proc.terminate()

    def _read_stdout(self) -> None:
        assert self.proc and self.proc.stdout
        for raw in self.proc.stdout:
            try:
                msg = json.loads(raw.decode("utf-8", errors="replace"))
            except ValueError:
                continue  # linha que não é JSON-RPC (log do servidor no stdout)
            if not isinstance(msg, dict) or "id" not in msg or ("result" not in msg and "error" not in msg):
                continue  # notificação ou pedido do servidor: ignorados
            waiter = self.pending.get(msg["id"])
            if waiter:
                waiter["msg"] = msg
                waiter["event"].set()
        for waiter in list(self.pending.values()):  # processo morreu: acorda quem esperava
            waiter["event"].set()

    def _drain_stderr(self) -> None:
        assert self.proc and self.proc.stderr
        for raw in self.proc.stderr:
            line = raw.decode("utf-8", errors="replace").rstrip()
            if line:
                print(f"[mcp:{self.name}] {line[:300]}")

    # ------------------------------------------------------------------ JSON-RPC

    def _send(self, payload: Dict[str, Any]) -> None:
        if not self.alive():
            raise ToolError(f"o servidor MCP '{self.name}' não está rodando")
        data = (json.dumps(payload, ensure_ascii=False) + "\n").encode("utf-8")
        with self.lock:
            self.proc.stdin.write(data)  # type: ignore[union-attr]
            self.proc.stdin.flush()  # type: ignore[union-attr]

    def notify(self, method: str, params: Optional[Dict[str, Any]] = None) -> None:
        self._send({"jsonrpc": "2.0", "method": method, **({"params": params} if params else {})})

    def request(self, method: str, params: Optional[Dict[str, Any]] = None, timeout: float = CALL_TIMEOUT) -> Any:
        with self.lock:
            ident = self.next_id
            self.next_id += 1
        waiter = {"event": threading.Event(), "msg": None}
        self.pending[ident] = waiter
        try:
            self._send({"jsonrpc": "2.0", "id": ident, "method": method, "params": params or {}})
            if not waiter["event"].wait(timeout):
                raise ToolError(f"o servidor MCP '{self.name}' não respondeu a tempo")
            msg = waiter["msg"]
            if msg is None:
                raise ToolError(f"o servidor MCP '{self.name}' fechou")
            if "error" in msg:
                err = msg["error"] or {}
                raise ToolError(f"erro do servidor MCP '{self.name}': {err.get('message', err)}")
            return msg.get("result")
        finally:
            self.pending.pop(ident, None)

    def _list_tools(self) -> List[Dict[str, Any]]:
        tools: List[Dict[str, Any]] = []
        cursor = None
        for _ in range(20):
            result = self.request("tools/list", {"cursor": cursor} if cursor else {}) or {}
            tools += result.get("tools", [])
            cursor = result.get("nextCursor")
            if not cursor:
                break
        return tools

    def call(self, tool: str, arguments: Dict[str, Any]) -> str:
        if not self.alive():
            self.start()  # caiu: tenta subir de novo uma vez
        result = self.request("tools/call", {"name": tool, "arguments": arguments}) or {}
        parts = []
        for item in result.get("content", []):
            if item.get("type") == "text":
                parts.append(item.get("text", ""))
            elif item.get("type") == "resource":
                parts.append(str((item.get("resource") or {}).get("text", "")))
            else:
                parts.append(f"[{item.get('type', 'conteúdo')} omitido]")
        if result.get("structuredContent") and not parts:
            parts.append(json.dumps(result["structuredContent"], ensure_ascii=False))
        text = truncate("\n".join(p for p in parts if p).strip() or "(sem conteúdo)", 6000)
        if result.get("isError"):
            raise ToolError(text)
        return text


def tool_name(server: str, tool: str) -> str:
    clean = re.sub(r"[^a-zA-Z0-9_-]", "_", f"mcp_{server}_{tool}")
    return clean[:64]


def make_tools(server: McpServer) -> List[Tool]:
    out = []
    for t in server.tools:
        schema = t.get("inputSchema") or {"type": "object", "properties": {}}
        if schema.get("type") != "object":
            schema = {"type": "object", "properties": {}}
        original = t.get("name", "")
        out.append(Tool(
            tool_name(server.name, original),
            f"Usando {server.name}",
            f"[MCP {server.name}] " + (t.get("description") or original)[:1000],
            schema,
            lambda inp, o=original: server.call(o, inp),
        ))
    return out


def start_all(cfg: Dict[str, Any], runtime: Any) -> List[McpServer]:
    """Sobe os servidores em segundo plano e adiciona as ferramentas em runtime.tools quando ficam prontos."""
    servers = []
    for name, spec in (cfg.get("mcp_servers") or {}).items():
        if not isinstance(spec, dict) or spec.get("enabled", True) is False or not spec.get("command"):
            continue
        server = McpServer(re.sub(r"[^a-zA-Z0-9_-]", "_", name), spec)
        servers.append(server)

        def boot(s: McpServer = server) -> None:
            try:
                s.start()
                for tool in make_tools(s):
                    runtime.tools[tool.name] = tool
                print(f"[jarvis] MCP '{s.name}': {len(s.tools)} ferramenta(s)")
            except Exception as e:  # noqa: BLE001 - servidor MCP com defeito não derruba o agente
                print(f"[jarvis] MCP '{s.name}' não subiu: {e}")
                s.stop()

        threading.Thread(target=boot, daemon=True, name=f"mcp-{name}-boot").start()
    return servers
