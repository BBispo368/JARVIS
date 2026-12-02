"""Onde ficam config, plugins e dados do agente."""
import os
import sys
from pathlib import Path

#: True quando roda como JarvisAgent.exe (PyInstaller).
FROZEN = bool(getattr(sys, "frozen", False))


def app_dir() -> Path:
    """Pasta de dados: %APPDATA%\\Jarvis no .exe; a pasta pc-agent/ no modo script."""
    if FROZEN and os.name == "nt":
        d = Path(os.environ.get("APPDATA", Path.home())) / "Jarvis"
    else:
        d = Path(__file__).resolve().parent.parent
    d.mkdir(parents=True, exist_ok=True)
    return d


CONFIG_PATH = app_dir() / "config.json"
PLUGINS_DIR = app_dir() / "plugins"
DATA_DIR = app_dir()

#: Flag do Windows para subprocessos não abrirem janela de console (0 nos outros sistemas).
NO_WINDOW = 0x08000000 if os.name == "nt" else 0
