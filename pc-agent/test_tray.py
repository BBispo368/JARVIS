"""Monta o ícone da bandeja de verdade (pega erros de menu do pystray antes do usuário)."""
import os
import unittest

os.environ.setdefault("PYSTRAY_BACKEND", "dummy" if os.name != "nt" else "win32")

try:
    import pystray  # noqa: F401
    HAS_PYSTRAY = True
except Exception:  # noqa: BLE001
    HAS_PYSTRAY = False

import jarvis_pc.agent as ja


class FakeRuntime:
    def __init__(self):
        self.tools = {"pc_open_url": object()}
        self.pairing = type("P", (), {"code": "123456", "seconds_left": lambda self: 300})()
        self.notifier = None

    def open_desktop_ui(self, listen=True):
        pass


@unittest.skipUnless(HAS_PYSTRAY, "pystray não instalado")
class TrayTest(unittest.TestCase):
    def test_icone_e_menu_montam_e_os_itens_executam(self):
        from jarvis_pc import tray
        rt = FakeRuntime()
        icon, background = tray.build_icon(rt)
        self.assertTrue(callable(background))
        items = list(icon.menu.items)
        texts = [i.text for i in items if i.text]
        self.assertIn("Código de pareamento: 123456", texts)
        # Cada ação aceita (icon, item), que é como o pystray chama.
        from unittest import mock
        icon.update_menu = mock.Mock()
        icon.notify = mock.Mock()
        check = next(i for i in items if i.text == "Verificar atualização")
        with mock.patch("jarvis_pc.updates.check_latest", return_value=None):
            check(icon)
        icon.notify.assert_called_once()
        show = next(i for i in items if i.text.startswith("Código de pareamento"))
        show(icon)
        self.assertIn("123456", icon.notify.call_args[0][0])


if __name__ == "__main__":
    unittest.main()
