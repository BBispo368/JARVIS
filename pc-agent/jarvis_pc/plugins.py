"""Plugins: cada arquivo .py na pasta plugins/ pode criar ferramentas novas para o Jarvis.

Na pasta de configuração (no .exe: %APPDATA%\\Jarvis\\plugins; no modo script: pc-agent/plugins).
Arquivos que começam com "_" são ignorados (o _exemplo.py é só um modelo).

Um plugin define `register(api)` e devolve uma lista de ferramentas:

    def register(api):
        def oi(inp):
            return f"Olá, {inp['nome']}!"
        return [api.tool("pc_ola", "Dizendo olá", "Cumprimenta alguém.",
                         {"nome": {"type": "string"}}, oi)]
"""
from __future__ import annotations

import importlib.util
import re
from typing import Any, Callable, Dict, List

from .agent import Tool, ToolError, obj_schema, run
from .paths import PLUGINS_DIR

EXAMPLE = '''"""Modelo de plugin do Jarvis. Para ativar, copie para outro nome SEM o "_" na frente
(ex.: sites.py), edite e reinicie o Jarvis Agent."""

SITES = {
    "email": "https://mail.google.com",
    "agenda": "https://calendar.google.com",
    "banco": "https://www.exemplo.com.br",
}


def register(api):
    import webbrowser

    def abrir(inp):
        url = SITES.get(inp["site"])
        if not url:
            raise api.ToolError("site desconhecido")
        webbrowser.open(url)
        return f"Abri {inp['site']}."

    return [api.tool(
        "pc_site_favorito", "Abrindo site favorito",
        "Abre um dos sites favoritos do Breno: " + ", ".join(SITES) + ".",
        {"site": {"type": "string", "enum": sorted(SITES)}},
        abrir,
    )]
'''

_NAME = re.compile(r"^[a-zA-Z0-9_-]{1,64}$")


class PluginAPI:
    """O que um plugin recebe em register(api)."""

    ToolError = ToolError

    def __init__(self, cfg: Dict[str, Any], runtime: Any):
        self.config = cfg
        self.runtime = runtime
        self.run = run

    def notify(self, title: str, text: str) -> None:
        if self.runtime is not None:
            self.runtime.notify(title, text)

    @staticmethod
    def tool(name: str, label: str, description: str, properties: Dict[str, Dict[str, Any]],
             handler: Callable[[Dict[str, Any]], Any]) -> Tool:
        return Tool(name, label, description, obj_schema(properties), handler)


def load(cfg: Dict[str, Any], runtime: Any, taken: List[str]) -> List[Tool]:
    folder = PLUGINS_DIR
    try:
        folder.mkdir(parents=True, exist_ok=True)
        example = folder / "_exemplo.py"
        if not example.exists():
            example.write_text(EXAMPLE, encoding="utf-8")
    except OSError:
        return []

    api = PluginAPI(cfg, runtime)
    tools: List[Tool] = []
    names = set(taken)
    for path in sorted(folder.glob("*.py")):
        if path.name.startswith("_"):
            continue
        try:
            spec = importlib.util.spec_from_file_location(f"jarvis_plugin_{path.stem}", path)
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)  # type: ignore[union-attr]
            new = list(module.register(api) or [])
        except Exception as e:  # noqa: BLE001 - plugin com defeito não derruba o agente
            print(f"[jarvis] Plugin {path.name} ignorado: {type(e).__name__}: {e}")
            continue
        accepted = 0
        for t in new:
            if not isinstance(t, Tool) or not _NAME.match(t.name) or t.name in names:
                print(f"[jarvis] Plugin {path.name}: ferramenta inválida ou repetida ignorada ({getattr(t, 'name', t)})")
                continue
            names.add(t.name)
            tools.append(t)
            accepted += 1
        print(f"[jarvis] Plugin {path.name}: {accepted} ferramenta(s)")
    return tools
