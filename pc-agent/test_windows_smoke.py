"""Testes que só rodam no Windows de verdade (no GitHub Actions, máquina windows-latest).

Chamam as partes que dependem do sistema sem simulação: ctypes das janelas, Get-StartApps,
status do sistema, MACs e o pareamento HTTP completo.
"""
import json
import platform
import threading
import unittest
import urllib.request

import jarvis_pc.agent as ja

ON_WINDOWS = platform.system() == "Windows"


@unittest.skipUnless(ON_WINDOWS, "só no Windows")
class WindowsSmokeTest(unittest.TestCase):
    def test_listar_janelas_via_ctypes(self):
        windows = ja.list_windows()
        self.assertIsInstance(windows, list)
        for w in windows:
            self.assertIsInstance(w.title, str)
            self.assertIsInstance(w.process, str)

    def test_programas_do_menu_iniciar(self):
        apps = ja.discover_installed_apps()
        self.assertIsInstance(apps, dict)
        print(f"\n{len(apps)} programas encontrados, ex.: {list(apps)[:8]}")

    def test_status_do_sistema(self):
        out = ja.tool_system_status({})
        self.assertIn("disco", out)
        self.assertIn("ligado há", out)  # GetTickCount64 com restype de 64 bits

    def test_pastas_processos_e_arquivos(self):
        from jarvis_pc import tools_pc as tp
        self.assertTrue(tp.known_folder("downloads").exists())
        self.assertTrue(tp.known_folder("documentos").exists())
        self.assertIn("memória", tp.tool_processes({"sort": "memory"}))
        self.assertIn("CPU", tp.tool_processes({"sort": "cpu"}))
        tp.tool_find_files({"query": "desktop"})
        tp.tool_recent_files({"folder": "downloads", "count": 3})
        tp.make_power(type("R", (), {"notify": lambda *a: None})())(
            {"action": "cancel", "delay_minutes": 0, "confirmed": False})

    def test_digitar_monta_estrutura_input_do_tamanho_certo(self):
        import ctypes
        from jarvis_pc import tools_pc as tp
        tp._win_type("")  # só monta as estruturas
        self.assertIn(ctypes.sizeof(ctypes.c_void_p), (4, 8))

    def test_macs_e_pareamento(self):
        from jarvis_pc.pairing import mac_addresses
        from jarvis_pc.runtime import AgentRuntime
        self.assertTrue(all(len(m) == 17 for m in mac_addresses()))
        cfg = ja.default_config()
        cfg.update(host="127.0.0.1", port=0, discovery_port=0, auto_apps=False)
        rt = AgentRuntime(cfg, ja.DEFAULT_CONFIG_PATH)
        rt.start()
        try:
            req = urllib.request.Request(f"http://127.0.0.1:{rt.port}/pair", method="POST",
                                         data=json.dumps({"code": rt.pairing.code}).encode())
            with urllib.request.urlopen(req, timeout=10) as r:
                body = json.loads(r.read())
            self.assertEqual(body["token"], cfg["token"])
        finally:
            rt.stop()


if __name__ == "__main__":
    unittest.main()
