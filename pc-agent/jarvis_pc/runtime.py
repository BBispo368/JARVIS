"""Junta as peças do agente: servidor HTTP, descoberta, pareamento, lembretes e notificações."""
from __future__ import annotations

import argparse
import json
import os
import socket
import sys
import threading
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from . import VERSION
from . import agent
from .pairing import PairingManager, pair_payload
from .paths import FROZEN


class AgentRuntime:
    def __init__(self, cfg: Dict[str, Any], config_path: Path):
        self.cfg = cfg
        self.config_path = config_path
        self.pairing = PairingManager()
        self.started_at = time.time()
        self.server = None
        self.discovery = None
        self.port = int(cfg["port"])
        #: Quem mostra notificações (a bandeja troca isto pelo balão dela).
        self.notifier: Callable[[str, str], None] = agent_notify
        #: Rotas extras sem token (ex.: a interface /ui do Jarvis no PC), registradas por outros módulos.
        self.public_routes: List[Callable[[Any, str, str], bool]] = []
        self.tools = agent.build_tools(cfg, runtime=self)
        self.mcp_servers: List[Any] = []
        if cfg.get("mcp_servers"):
            def _start_mcp() -> None:
                from . import mcp  # noqa: PLC0415
                self.mcp_servers = mcp.start_all(cfg, self)
            self.on_start(_start_mcp)

    # ------------------------------------------------------------ ciclo de vida

    def start(self) -> None:
        self.server = agent.create_server(self.cfg, app=self, tools=self.tools)
        self.port = self.server.server_address[1]
        self.discovery = agent.start_discovery(self.cfg, self.port)
        threading.Thread(target=self.server.serve_forever, name="jarvis-http", daemon=True).start()
        for hook in list(getattr(self, "_start_hooks", [])):
            hook()

    def on_start(self, hook: Callable[[], None]) -> None:
        self.__dict__.setdefault("_start_hooks", []).append(hook)

    def stop(self) -> None:
        for s in self.mcp_servers:
            s.stop()
        if self.server:
            self.server.shutdown()
            self.server.server_close()
        if self.discovery:
            self.discovery.close()

    def notify(self, title: str, text: str) -> None:
        try:
            self.notifier(title, text)
        except Exception as e:  # noqa: BLE001 - notificação nunca derruba o agente
            print(f"[jarvis] Notificação falhou: {e}")

    # ------------------------------------------------------------- informação

    @property
    def lan_url(self) -> str:
        return f"http://{agent.lan_ip()}:{self.port}"

    def tool_names(self) -> List[str]:
        return list(self.tools)

    def banner(self) -> List[str]:
        return [
            f"Jarvis Agent {VERSION} no ar em {self.lan_url}  ({agent.SYSTEM})",
            f"{len(self.tools)} ferramentas: {', '.join(self.tools)}",
            f"Código de pareamento: {self.pairing.code}  (no app: Ajustes → Parear com o PC)",
        ]

    # ---------------------------------------------------- rotas públicas (HTTP)

    def handle_public(self, h: Any, method: str, path: str) -> bool:
        """Rotas que não exigem token. Devolve True se respondeu."""
        if method == "GET" and path == "/info":
            h.send_json(200, {"service": "jarvis", "name": socket.gethostname(), "version": VERSION})
            return True
        if method == "POST" and path == "/pair":
            body = h.read_json()
            if body is None:
                return True
            result = self.pairing.verify(str(body.get("code", "")))
            if result == "ok":
                h.send_json(200, pair_payload(self.cfg, self.port, VERSION))
                self.notify("Jarvis", f"Celular pareado: {str(body.get('device', 'celular'))[:40]}")
            elif result == "locked":
                h.send_json(429, {"ok": False, "error": "muitas tentativas; espere 30 segundos"})
            else:
                h.send_json(403, {"ok": False, "error": "código errado ou expirado"})
            return True
        for route in self.public_routes:
            if route(h, method, path):
                return True
        return False


def agent_notify(title: str, text: str) -> None:
    """Notificação sem a bandeja: balão do Windows via PowerShell; notify-send/osascript nos outros."""
    if agent.SYSTEM == "Windows":
        t = json.dumps(title)
        b = json.dumps(text)
        ps = (
            "Add-Type -AssemblyName System.Windows.Forms; Add-Type -AssemblyName System.Drawing; "
            "$n = New-Object System.Windows.Forms.NotifyIcon; $n.Icon = [System.Drawing.SystemIcons]::Information; "
            f"$n.Visible = $true; $n.ShowBalloonTip(8000, {t}, {b}, 'Info'); Start-Sleep -Seconds 9; $n.Dispose()"
        )
        agent._sp_Popen(["powershell", "-NoProfile", "-NonInteractive", "-WindowStyle", "Hidden", "-Command", ps])
    elif agent.SYSTEM == "Darwin":
        agent._sp_Popen(["osascript", "-e", f"display notification {json.dumps(text)} with title {json.dumps(title)}"])
    elif agent.which_first("notify-send"):
        agent._sp_Popen(["notify-send", title, text])
    else:
        print(f"[jarvis] {title}: {text}")


def _setup_log_file() -> None:
    """No .exe sem console não existe stdout/stderr: tudo vai para %APPDATA%\\Jarvis\\agent.log."""
    if sys.stdout is not None and sys.stderr is not None:
        return
    from .paths import DATA_DIR  # noqa: PLC0415
    log = DATA_DIR / "agent.log"
    try:
        if log.exists() and log.stat().st_size > 1_000_000:
            log.replace(DATA_DIR / "agent.old.log")
        f = open(log, "a", encoding="utf-8", buffering=1)  # noqa: SIM115
    except OSError:
        import io  # noqa: PLC0415
        f = io.StringIO()
    sys.stdout = sys.stdout or f
    sys.stderr = sys.stderr or f


def main(argv: Optional[List[str]] = None) -> None:
    _setup_log_file()
    parser = argparse.ArgumentParser(description="Agente do Jarvis no PC")
    parser.add_argument("--config", type=Path, default=agent.DEFAULT_CONFIG_PATH)
    parser.add_argument("--console", action="store_true", help="roda no terminal, sem ícone na bandeja")
    parser.add_argument("--install-autostart", action="store_true", help="iniciar com o sistema")
    parser.add_argument("--uninstall-autostart", action="store_true", help="parar de iniciar com o sistema")
    parser.add_argument("--uninstall", action="store_true", help="(Windows, .exe) remove o Jarvis Agent do PC")
    args = parser.parse_args(argv)

    if FROZEN and agent.SYSTEM == "Windows":
        from . import winsetup  # noqa: PLC0415
        if args.uninstall:
            winsetup.uninstall()
            return
        # O .exe baixado instala/atualiza a si mesmo e reabre a cópia instalada.
        # JARVIS_NO_SETUP=1 pula isso (usado no teste automático do .exe no GitHub).
        if not os.environ.get("JARVIS_NO_SETUP") and winsetup.handle_first_run():
            return
    if args.install_autostart:
        agent.install_autostart(args.config)
        return
    if args.uninstall_autostart:
        agent.uninstall_autostart()
        return

    if agent.SYSTEM == "Windows":
        try:  # coordenadas e prints certos em telas com escala (125%, 150%…)
            import ctypes  # noqa: PLC0415
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except Exception:  # noqa: BLE001
            pass

    cfg = agent.load_config(args.config)
    runtime = AgentRuntime(cfg, args.config.resolve())
    try:
        runtime.start()
    except OSError as e:
        msg = f"Não consegui abrir a porta {cfg['port']}: {e}. Outro Jarvis Agent já está rodando?"
        _fatal(msg)
        return

    _load_optional_modules(runtime)

    tray = None
    if not args.console:
        try:
            from . import tray as tray_mod  # noqa: PLC0415  (precisa de pystray + Pillow)
            tray = tray_mod
        except ImportError:
            tray = None
    if tray is not None:
        tray.run(runtime)  # bloqueia até "Sair"
        runtime.stop()
        return
    _console_loop(runtime)


def _load_optional_modules(runtime: AgentRuntime) -> None:
    """Recursos que se registram no runtime (Jarvis no PC etc.). Falhar aqui nunca impede o agente de subir."""
    for name in ("desktop",):
        try:
            module = __import__(f"jarvis_pc.{name}", fromlist=["register"])
            module.register(runtime)
        except ImportError:
            continue
        except Exception as e:  # noqa: BLE001
            print(f"[jarvis] Módulo {name} desligado: {e}")


def _console_loop(runtime: AgentRuntime) -> None:
    for line in runtime.banner():
        print(f"[jarvis] {line}")
    # O token só aparece num terminal interativo (nunca em log do início automático).
    if sys.stdout is not None and hasattr(sys.stdout, "isatty") and sys.stdout.isatty():
        print(f"[jarvis] Token (se preferir colar à mão): {runtime.cfg['token']}")
    print("[jarvis] Ctrl+C para sair.")
    last = runtime.pairing.code
    try:
        while True:
            time.sleep(15)
            code = runtime.pairing.code
            if code != last:
                print(f"[jarvis] Novo código de pareamento: {code}")
                last = code
    except KeyboardInterrupt:
        print("\n[jarvis] Até logo, senhor.")
    finally:
        runtime.stop()


def _fatal(msg: str) -> None:
    print(f"[jarvis] {msg}")
    if FROZEN and agent.SYSTEM == "Windows":
        import ctypes  # noqa: PLC0415
        ctypes.windll.user32.MessageBoxW(None, msg, "Jarvis Agent", 0x10)
