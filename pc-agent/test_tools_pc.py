"""Ferramentas da fase 2 (lógica; o que depende do Windows real fica em test_windows_smoke)."""
import json
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

import jarvis_pc.agent as ja
from jarvis_pc import plugins, tools_pc as tp


class FakeRuntime:
    def __init__(self):
        self.notes = []
        self.tools = {}
        self.hooks = []

    def notify(self, title, text):
        self.notes.append((title, text))

    def on_start(self, hook):
        self.hooks.append(hook)


class DecodeTest(unittest.TestCase):
    def test_utf8_e_codificacao_do_windows(self):
        self.assertEqual(ja.decode_output("olá".encode("utf-8")), "olá")
        self.assertEqual(ja.decode_output("olá".encode("cp1252")), "olá")
        self.assertEqual(ja.decode_output(b""), "")


class PowerTest(unittest.TestCase):
    def setUp(self):
        self.rt = FakeRuntime()
        self.power = tp.make_power(self.rt)

    def test_desligar_exige_confirmacao(self):
        with self.assertRaises(ja.ToolError) as ctx:
            self.power({"action": "shutdown", "delay_minutes": 0, "confirmed": False})
        self.assertIn("confirmed=true", str(ctx.exception))

    def test_desligar_no_windows_espera_ao_menos_30s(self):
        with mock.patch.object(tp, "WIN", True), mock.patch.object(tp, "MAC", False), \
             mock.patch.object(tp, "run") as run:
            out = self.power({"action": "shutdown", "delay_minutes": 0, "confirmed": True})
            args = run.call_args[0][0]
        self.assertEqual(args[:4], ["shutdown", "/s", "/t", "30"])
        self.assertIn("30 segundos", out)
        self.assertTrue(self.rt.notes)

    def test_reiniciar_agendado(self):
        with mock.patch.object(tp, "WIN", True), mock.patch.object(tp, "MAC", False), \
             mock.patch.object(tp, "run") as run:
            self.power({"action": "restart", "delay_minutes": 10, "confirmed": True})
        self.assertEqual(run.call_args[0][0][:4], ["shutdown", "/r", "/t", "600"])

    def test_cancelar(self):
        with mock.patch.object(tp, "WIN", True), mock.patch.object(tp, "_sp_run") as sp:
            out = self.power({"action": "cancel", "delay_minutes": 0, "confirmed": False})
        self.assertEqual(sp.call_args[0][0], ["shutdown", "/a"])
        self.assertIn("Cancelado", out)

    def test_suspender_agendado_e_cancelado(self):
        with mock.patch.object(tp, "_power_now") as now:
            out = self.power({"action": "sleep", "delay_minutes": 5, "confirmed": False})
            self.assertIn("5 min", out)
            with mock.patch.object(tp, "WIN", False), mock.patch.object(tp, "MAC", True):
                self.power({"action": "cancel", "delay_minutes": 0, "confirmed": False})
            now.assert_not_called()
        self.assertEqual(tp._timers, [])


class VolumeHotkeyTest(unittest.TestCase):
    def test_volume_windows(self):
        with mock.patch.object(tp, "WIN", True), mock.patch.object(tp, "_win_keys") as keys:
            self.assertEqual(tp.tool_volume({"level": 30}), "Volume em 30%.")
        keys.assert_any_call(0xAE, repeat=50)
        keys.assert_any_call(0xAF, repeat=15)

    def test_atalho(self):
        with mock.patch.object(tp, "WIN", True), mock.patch.object(tp, "_win_keys") as keys:
            tp.tool_hotkey({"shortcut": "copiar", "times": 1})
        keys.assert_called_once_with(0x11, ord("C"))
        with self.assertRaises(ja.ToolError):
            tp.tool_hotkey({"shortcut": "formatar_disco", "times": 1})

    def test_utf16(self):
        self.assertEqual(tp._utf16_units("ã"), [0xE3])
        self.assertEqual(len(tp._utf16_units("😀")), 2)


class FilesTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        (root / "Relatórios").mkdir()
        (root / "Relatórios" / "Relatório Março.docx").write_text("x")
        (root / "Relatórios" / "relatorio abril.pdf").write_text("x")
        (root / "node_modules").mkdir()
        (root / "node_modules" / "relatorio.js").write_text("x")
        (root / "foto.jpg").write_text("x")
        self.root = root

    def tearDown(self):
        self.tmp.cleanup()

    def test_busca_sem_acento_e_ignora_pastas_pesadas(self):
        hits = tp.find_files("relatorio", [self.root])
        names = sorted(p.name for p in hits)
        self.assertEqual(names, ["Relatório Março.docx", "relatorio abril.pdf"])
        self.assertEqual([p.name for p in tp.find_files("marco", [self.root])], ["Relatório Março.docx"])

    def test_abrir_arquivo_valida_local_e_tipo(self):
        with mock.patch.object(Path, "home", return_value=self.root), mock.patch.object(tp, "_open_path") as op:
            self.assertIn("foto.jpg", tp.tool_open_file({"path": str(self.root / "foto.jpg")}))
            op.assert_called_once()
            (self.root / "virus.exe").write_text("x")
            with self.assertRaises(ja.ToolError):
                tp.tool_open_file({"path": str(self.root / "virus.exe")})
        with self.assertRaises(ja.ToolError):
            tp.tool_open_file({"path": "/etc/passwd"})


class ProcessTest(unittest.TestCase):
    def test_protegidos_e_confirmacao(self):
        with self.assertRaises(ja.ToolError) as ctx:
            tp.tool_kill_process({"name": "explorer.exe", "confirmed": True})
        self.assertIn("segurança", str(ctx.exception))
        with self.assertRaises(ja.ToolError) as ctx:
            tp.tool_kill_process({"name": "chrome", "confirmed": False})
        self.assertIn("confirmed=true", str(ctx.exception))


class RemindersTest(unittest.TestCase):
    def test_parse_when(self):
        now = datetime(2026, 12, 2, 14, 0)
        self.assertEqual(tp.parse_when({"minutes": 30}, now), datetime(2026, 12, 2, 14, 30))
        self.assertEqual(tp.parse_when({"minutes": 0, "at": "15:00"}, now), datetime(2026, 12, 2, 15, 0))
        self.assertEqual(tp.parse_when({"minutes": 0, "at": "9h"}, now), datetime(2026, 12, 3, 9, 0))
        with self.assertRaises(ja.ToolError):
            tp.parse_when({"minutes": 0, "at": "amanhã"}, now)

    def test_guardar_disparar_cancelar(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "r.json"
            r = tp.Reminders(FakeRuntime(), path)
            r.add("ligar pro cliente", datetime(2026, 1, 1, 10, 0))
            r.add("beber água", datetime(2030, 1, 1, 10, 0))
            self.assertEqual(len(json.loads(path.read_text())), 2)
            fired = r.due(datetime(2026, 6, 1))
            self.assertEqual([i["text"] for i in fired], ["ligar pro cliente"])
            self.assertEqual(r.cancel("agua"), 1)
            self.assertEqual(tp.Reminders(FakeRuntime(), path).items, [])


class RoutineAndMusicTest(unittest.TestCase):
    def test_rotina_executa_os_passos(self):
        rt = FakeRuntime()
        called = []
        rt.tools = {"pc_open_url": ja.Tool("pc_open_url", "", "", {}, lambda i: called.append(i) or "ok")}
        cfg = {"routines": {"trabalho": {"description": "abre o email",
                                         "steps": [{"tool": "pc_open_url", "input": {"url": "https://mail"}, "wait": 0},
                                                   {"tool": "nao_existe", "wait": 0}]}}}
        tool = tp.make_routine_tool(cfg, rt)
        out = tool.handler({"name": "trabalho"})
        self.assertEqual(called, [{"url": "https://mail"}])
        self.assertIn("inexistente", out)
        self.assertIsNone(tp.make_routine_tool({}, rt))

    def test_youtube_primeiro_video(self):
        html = b'...{"videoId":"dQw4w9WgXcQ","thumbnail"...'

        class Resp:
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def read(self): return html

        with mock.patch("urllib.request.urlopen", return_value=Resp()):
            self.assertEqual(tp.youtube_first_video("teste"), "dQw4w9WgXcQ")


class PluginsTest(unittest.TestCase):
    def test_carrega_plugin_e_ignora_defeituoso(self):
        with tempfile.TemporaryDirectory() as d:
            folder = Path(d)
            (folder / "sites.py").write_text(
                "def register(api):\n"
                "    return [api.tool('pc_teste', 'Testando', 'teste', {'x': {'type': 'string'}}, lambda i: 'ok ' + i['x'])]\n",
                encoding="utf-8")
            (folder / "quebrado.py").write_text("def register(api):\n    raise RuntimeError('ops')\n")
            (folder / "repetido.py").write_text(
                "def register(api):\n    return [api.tool('pc_open_url', '', '', {}, lambda i: '')]\n")
            with mock.patch.object(plugins, "PLUGINS_DIR", folder):
                tools = plugins.load({}, FakeRuntime(), ["pc_open_url"])
            self.assertEqual([t.name for t in tools], ["pc_teste"])
            self.assertEqual(tools[0].handler({"x": "1"}), "ok 1")
            self.assertTrue((folder / "_exemplo.py").exists())

    def test_plugin_de_exemplo_funciona(self):
        ns = {}
        exec(plugins.EXAMPLE, ns)  # noqa: S102
        tools = ns["register"](plugins.PluginAPI({}, FakeRuntime()))
        self.assertEqual(tools[0].name, "pc_site_favorito")
        with mock.patch("webbrowser.open") as op:
            self.assertEqual(tools[0].handler({"site": "email"}), "Abri email.")
        op.assert_called_once_with("https://mail.google.com")


if __name__ == "__main__":
    unittest.main()
