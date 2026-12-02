"""Ícone do Jarvis perto do relógio (pystray + Pillow, incluídos no JarvisAgent.exe)."""
from __future__ import annotations

import os
import subprocess
import threading
import time
import webbrowser
from typing import Any

import pystray
from PIL import Image, ImageDraw

from . import VERSION, updates
from .paths import FROZEN, app_dir


def orb_image(size: int = 64) -> "Image.Image":
    """Orb ciano desenhado em código (sem arquivo de ícone)."""
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    for i in range(size // 2, 0, -1):
        t = i / (size / 2)
        color = (int(0 + 200 * (1 - t)), int(229 * (0.55 + 0.45 * (1 - t))), int(255 * (0.7 + 0.3 * (1 - t))), 255)
        c = size / 2
        d.ellipse([c - i, c - i, c + i, c + i], fill=color)
    return img


def build_icon(runtime: Any):
    """Monta o ícone e o menu (sem rodar). Devolve (icon, função de segundo plano)."""
    state = {"update": None}

    def notify(title: str, text: str) -> None:
        try:
            icon.notify(text, title)
        except Exception:  # noqa: BLE001
            pass

    def show_code(_icon=None, _item=None) -> None:
        notify("Código de pareamento", f"{runtime.pairing.code}  (vale por ~{runtime.pairing.seconds_left() // 60} min)\n"
                                       "No celular: Ajustes → Parear com o PC")

    def open_config(_icon=None, _item=None) -> None:
        os.startfile(str(app_dir())) if os.name == "nt" else subprocess.Popen(["xdg-open", str(app_dir())])

    def open_desktop(_icon=None, _item=None) -> None:
        opener = getattr(runtime, "open_desktop_ui", None)
        if opener:
            opener()

    # Atenção: ações do menu do pystray só podem ter até 2 parâmetros (icon, item).
    def check_update(silent: bool = False) -> None:
        try:
            info = updates.check_latest()
        except Exception as e:  # noqa: BLE001
            if not silent:
                notify("Atualização", f"Não consegui verificar agora: {e}")
            return
        state["update"] = info
        icon.update_menu()
        if info:
            notify("Atualização disponível", f"Versão {info['version']}. Clique no ícone → Baixar atualização.")
        elif not silent:
            notify("Atualização", f"Você já está na versão mais nova ({VERSION}).")

    def download_update(_icon=None, _item=None) -> None:
        info = state["update"] or {}
        webbrowser.open(info.get("exe_url") or info.get("page") or updates.RELEASES_PAGE)

    def autostart_checked(_item) -> bool:
        if not (FROZEN and os.name == "nt"):
            return False
        from . import winsetup  # noqa: PLC0415
        return winsetup.autostart_enabled()

    def toggle_autostart(_icon=None, _item=None) -> None:
        from . import winsetup  # noqa: PLC0415
        winsetup.set_autostart(not winsetup.autostart_enabled())

    def uninstall(_icon=None, _item=None) -> None:
        from . import winsetup  # noqa: PLC0415
        winsetup.uninstall()
        icon.stop()

    def quit_app(_icon=None, _item=None) -> None:
        icon.stop()

    windows_exe = FROZEN and os.name == "nt"
    menu = pystray.Menu(
        pystray.MenuItem(lambda _i: f"Jarvis Agent {VERSION} — {len(runtime.tools)} ferramentas", None, enabled=False),
        pystray.MenuItem(lambda _i: f"Código de pareamento: {runtime.pairing.code}", show_code, default=True),
        pystray.MenuItem("Falar com o Jarvis neste PC", open_desktop,
                         visible=lambda _i: hasattr(runtime, "open_desktop_ui")),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem(lambda _i: f"Baixar atualização ({state['update']['version']})" if state["update"] else "",
                         download_update, visible=lambda _i: bool(state["update"])),
        pystray.MenuItem("Verificar atualização", lambda _icon, _item: check_update()),
        pystray.MenuItem("Abrir pasta de configuração", open_config),
        pystray.MenuItem("Iniciar com o Windows", toggle_autostart, checked=autostart_checked, visible=windows_exe),
        pystray.MenuItem("Desinstalar", uninstall, visible=windows_exe),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Sair", quit_app),
    )
    icon = pystray.Icon("jarvis", orb_image(), f"Jarvis Agent {VERSION}", menu)
    runtime.notifier = notify

    def background() -> None:
        time.sleep(3)
        notify("Jarvis Agent no ar", f"Código de pareamento: {runtime.pairing.code}")
        check_update(silent=True)
        while True:
            time.sleep(30)  # o código troca a cada 10 min: mantém o texto do menu atualizado
            try:
                icon.update_menu()
            except Exception:  # noqa: BLE001
                return

    return icon, background


def run(runtime: Any) -> None:
    icon, background = build_icon(runtime)

    def setup(i) -> None:
        i.visible = True
        threading.Thread(target=background, daemon=True).start()

    icon.run(setup=setup)
