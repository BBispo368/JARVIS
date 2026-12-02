"""Verifica se há uma versão nova do Jarvis na página de Releases do GitHub."""
from __future__ import annotations

import json
import urllib.request
from typing import Dict, Optional, Tuple

from . import VERSION

REPO = "BBispo368/JARVIS"
RELEASES_PAGE = f"https://github.com/{REPO}/releases/latest"
API_LATEST = f"https://api.github.com/repos/{REPO}/releases/latest"


def parse_version(text: str) -> Tuple[int, ...]:
    """'v1.2.3' -> (1, 2, 3); partes não numéricas viram 0."""
    parts = []
    for p in text.strip().lstrip("vV").split(".")[:3]:
        digits = "".join(c for c in p if c.isdigit())
        parts.append(int(digits) if digits else 0)
    return tuple(parts + [0] * (3 - len(parts)))


def check_latest(timeout: float = 8) -> Optional[Dict[str, str]]:
    """{'version': '1.1.0', 'exe_url': ..., 'apk_url': ..., 'page': ...} se houver versão MAIS NOVA; senão None."""
    req = urllib.request.Request(API_LATEST, headers={"Accept": "application/vnd.github+json",
                                                      "User-Agent": "jarvis-agent"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        data = json.loads(r.read())
    latest = str(data.get("tag_name", ""))
    if parse_version(latest) <= parse_version(VERSION):
        return None
    assets = {a.get("name", ""): a.get("browser_download_url", "") for a in data.get("assets", [])}
    return {
        "version": latest.lstrip("vV"),
        "exe_url": next((u for n, u in assets.items() if n.lower().endswith(".exe")), ""),
        "apk_url": next((u for n, u in assets.items() if n.lower().endswith(".apk")), ""),
        "page": str(data.get("html_url") or RELEASES_PAGE),
    }
