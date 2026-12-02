#!/usr/bin/env python3
"""Ponto de entrada do agente do Jarvis no PC (o código fica no pacote jarvis_pc/).

Uso:
    python jarvis_agent.py                      # cria o config.json na 1ª vez e sobe o servidor
    python jarvis_agent.py --install-autostart  # inicia sozinho quando você entra no PC
    python jarvis_agent.py --help
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from jarvis_pc.agent import main  # noqa: E402

if __name__ == "__main__":
    main()
