"""Pareamento por código: o celular troca um código de 6 dígitos pelo token do agente."""
from __future__ import annotations

import re
import secrets
import socket
import subprocess
import threading
import time
import uuid
from typing import Any, Dict, List, Optional

from .paths import NO_WINDOW

CODE_TTL = 10 * 60          # o código troca sozinho a cada 10 minutos
MAX_FAILS = 5               # erros seguidos antes de trocar o código e bloquear
LOCK_SECONDS = 30


class PairingManager:
    def __init__(self, clock=time.time):
        self._clock = clock
        self._lock = threading.Lock()
        self._fails = 0
        self._locked_until = 0.0
        self._new_code()

    def _new_code(self) -> None:
        self._code = f"{secrets.randbelow(1_000_000):06d}"
        self._created = self._clock()

    @property
    def code(self) -> str:
        with self._lock:
            if self._clock() - self._created > CODE_TTL:
                self._new_code()
            return self._code

    def seconds_left(self) -> int:
        with self._lock:
            return max(0, int(CODE_TTL - (self._clock() - self._created)))

    def verify(self, attempt: str) -> str:
        """Devolve "ok", "wrong" ou "locked". Um acerto gera um código novo (cada código vale uma vez)."""
        with self._lock:
            now = self._clock()
            if now < self._locked_until:
                return "locked"
            if now - self._created > CODE_TTL:
                self._new_code()
            if secrets.compare_digest(str(attempt).strip(), self._code):
                self._fails = 0
                self._new_code()
                return "ok"
            self._fails += 1
            if self._fails >= MAX_FAILS:
                self._fails = 0
                self._new_code()
                self._locked_until = now + LOCK_SECONDS
            return "wrong"


def mac_addresses() -> List[str]:
    """MACs das placas de rede (para o Wake-on-LAN do celular)."""
    macs: List[str] = []
    try:
        if socket.gethostname() and hasattr(subprocess, "run"):
            import platform  # noqa: PLC0415
            if platform.system() == "Windows":
                out = subprocess.run(["getmac", "/fo", "csv", "/nh"], capture_output=True, text=True,
                                     timeout=10, creationflags=NO_WINDOW).stdout
                macs += [m.replace("-", ":").lower() for m in re.findall(r"([0-9A-Fa-f]{2}(?:-[0-9A-Fa-f]{2}){5})", out)]
    except Exception:  # noqa: BLE001
        pass
    node = uuid.getnode()
    if not (node >> 40) & 1:  # bit "multicast" ligado = MAC inventado pelo Python
        macs.append(":".join(f"{(node >> s) & 0xff:02x}" for s in range(40, -1, -8)))
    return list(dict.fromkeys(m for m in macs if m != "00:00:00:00:00:00"))


def tailscale_ip() -> Optional[str]:
    """IP do Tailscale deste PC (faixa 100.64.0.0/10), se houver."""
    candidates: List[str] = []
    for cmd in (["tailscale", "ip", "-4"], ["ipconfig"], ["ip", "-4", "-o", "addr"]):
        try:
            out = subprocess.run(cmd, capture_output=True, text=True, timeout=10, creationflags=NO_WINDOW).stdout
        except Exception:  # noqa: BLE001
            continue
        candidates += re.findall(r"\b(100\.\d{1,3}\.\d{1,3}\.\d{1,3})\b", out)
        if candidates:
            break
    for ip in candidates:
        second = int(ip.split(".")[1])
        if 64 <= second <= 127:
            return ip
    return None


def pair_payload(cfg: Dict[str, Any], port: int, version: str) -> Dict[str, Any]:
    ts = tailscale_ip()
    return {
        "ok": True,
        "token": cfg["token"],
        "name": socket.gethostname(),
        "port": port,
        "version": version,
        "macs": mac_addresses(),
        "remote_url": f"http://{ts}:{port}" if ts else "",
    }
