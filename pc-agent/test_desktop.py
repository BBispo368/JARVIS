"""Jarvis no PC: loop do Gemini (simulado) e proteções da interface /ui."""
import http.client
import json
import unittest

import jarvis_pc.agent as ja
from jarvis_pc import desktop
from jarvis_pc.runtime import AgentRuntime


class FakeRuntime:
    def __init__(self, tools):
        self.cfg = {"gemini_api_key": "k", "gemini_model": "gemini-3.8-flash"}
        self.tools = tools


class DesktopChatTest(unittest.TestCase):
    def test_roda_ferramenta_e_devolve_assinatura(self):
        opened = []
        tools = {"pc_open_app": ja.Tool("pc_open_app", "", "abre", ja.obj_schema({"name": {"type": "string"}}),
                                        lambda i: opened.append(i["name"]) or "Abrindo Spotify."),
                 "pc_screenshot": ja.Tool("pc_screenshot", "", "interno", ja.obj_schema({}), lambda i: {})}
        calls = []

        def fake_post(url, body, key):
            calls.append((url, json.loads(json.dumps(body))))
            if len(calls) == 1:
                return {"candidates": [{"content": {"role": "model", "parts": [
                    {"functionCall": {"name": "pc_open_app", "args": {"name": "spotify"}, "id": "c1"}, "thoughtSignature": "SIG"}]}}]}
            return {"candidates": [{"content": {"role": "model", "parts": [{"text": "Spotify aberto, senhor."}]}}]}

        chat = desktop.DesktopChat(FakeRuntime(tools), http_post=fake_post)
        out = chat.ask("abre o spotify")
        self.assertEqual(out, {"reply": "Spotify aberto, senhor.", "tools": ["pc_open_app"]})
        self.assertEqual(opened, ["spotify"])
        first = calls[0][1]
        names = [d["name"] for d in first["tools"][0]["functionDeclarations"]]
        self.assertEqual(names, ["pc_open_app"])  # pc_screenshot fica escondida
        self.assertNotIn("additionalProperties", first["tools"][0]["functionDeclarations"][0]["parameters"])
        second = calls[1][1]["contents"]
        self.assertEqual(second[1]["parts"][0]["thoughtSignature"], "SIG")
        fr = second[2]["parts"][0]["functionResponse"]
        self.assertEqual((fr["name"], fr["id"], fr["response"]), ("pc_open_app", "c1", {"result": "Abrindo Spotify."}))
        # A conversa continua com o histórico.
        chat._post = lambda url, body, key: calls.append((url, body)) or {
            "candidates": [{"content": {"parts": [{"text": "De nada."}]}}]}
        chat.ask("obrigado")
        self.assertEqual(len(calls[-1][1]["contents"]), 5)

    def test_troca_de_modelo_e_sem_chave(self):
        tried = []

        def busy(url, body, key):
            tried.append(url.split("/models/")[1].split(":")[0])
            if len(tried) < 3:
                raise desktop.GeminiError("ocupado", retry_other_model=True)
            return {"candidates": [{"content": {"parts": [{"text": "Oi."}]}}]}

        chat = desktop.DesktopChat(FakeRuntime({}), http_post=busy)
        self.assertEqual(chat.ask("oi")["reply"], "Oi.")
        self.assertEqual(tried, ["gemini-3.8-flash", "gemini-3.6-flash", "gemini-3.5-flash-lite"])
        rt = FakeRuntime({})
        rt.cfg["gemini_api_key"] = ""
        with self.assertRaises(desktop.GeminiError):
            desktop.DesktopChat(rt).ask("oi")


class DesktopUISecurityTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cfg = ja.default_config()
        cfg.update(host="127.0.0.1", port=0, discovery_port=0, auto_apps=False)
        cls.rt = AgentRuntime(cfg, ja.DEFAULT_CONFIG_PATH)
        cls.rt.notifier = lambda *_: None
        cls.rt.start()
        desktop.register(cls.rt)

    @classmethod
    def tearDownClass(cls):
        cls.rt.stop()

    def req(self, method, path, headers=None, body=None):
        c = http.client.HTTPConnection("127.0.0.1", self.rt.port, timeout=10)
        c.request(method, path, body=body, headers=headers or {})
        r = c.getresponse()
        return r.status, r.read().decode()

    def test_pagina_tem_token_e_rotas_exigem_token(self):
        code, html = self.req("GET", "/ui", {"Host": f"127.0.0.1:{self.rt.port}"})
        self.assertEqual(code, 200)
        token = self.rt.desktop.token
        self.assertIn(token, html)
        code, _ = self.req("POST", "/ui/chat", {"Host": "127.0.0.1", "Content-Type": "application/json"}, '{"text":"oi"}')
        self.assertEqual(code, 403)
        code, body = self.req("GET", "/ui/status", {"Host": "localhost", "X-Jarvis-UI": token})
        self.assertEqual(code, 200)
        self.assertIn("has_key", body)

    def test_host_externo_e_bloqueado(self):
        code, _ = self.req("GET", "/ui", {"Host": "site-malicioso.com"})
        self.assertEqual(code, 403)


if __name__ == "__main__":
    unittest.main()
