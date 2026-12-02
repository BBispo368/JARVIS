"""Pareamento por código e rotas públicas do runtime."""
import json
import unittest
import urllib.error
import urllib.request

import jarvis_pc.agent as ja
from jarvis_pc import pairing
from jarvis_pc.pairing import PairingManager
from jarvis_pc.runtime import AgentRuntime


class FakeClock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


class PairingManagerTest(unittest.TestCase):
    def test_codigo_vale_uma_vez(self):
        pm = PairingManager()
        code = pm.code
        self.assertEqual(len(code), 6)
        self.assertEqual(pm.verify(code), "ok")
        self.assertNotEqual(pm.code, code)
        self.assertEqual(pm.verify(code), "wrong")

    def test_expira_em_10_minutos(self):
        clock = FakeClock()
        pm = PairingManager(clock=clock)
        code = pm.code
        clock.t += pairing.CODE_TTL + 1
        self.assertEqual(pm.verify(code), "wrong")

    def test_cinco_erros_bloqueiam_e_trocam_o_codigo(self):
        clock = FakeClock()
        pm = PairingManager(clock=clock)
        original = pm.code
        wrong = "000000" if original != "000000" else "111111"
        for _ in range(pairing.MAX_FAILS):
            self.assertEqual(pm.verify(wrong), "wrong")
        self.assertEqual(pm.verify(original), "locked")
        clock.t += pairing.LOCK_SECONDS + 1
        self.assertEqual(pm.verify(original), "wrong")  # o código antigo morreu
        self.assertEqual(pm.verify(pm.code), "ok")


class RuntimeRoutesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cfg = ja.default_config()
        cfg.update(host="127.0.0.1", port=0, discovery_port=0, auto_apps=False, token="tok-teste")
        cls.rt = AgentRuntime(cfg, ja.DEFAULT_CONFIG_PATH)
        cls.rt.notifier = lambda *_: None
        cls.rt.start()
        cls.base = f"http://127.0.0.1:{cls.rt.port}"

    @classmethod
    def tearDownClass(cls):
        cls.rt.stop()

    def post(self, path, body):
        req = urllib.request.Request(self.base + path, data=json.dumps(body).encode(), method="POST")
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    def test_info_sem_token_nao_vaza_segredo(self):
        with urllib.request.urlopen(self.base + "/info", timeout=10) as r:
            body = json.loads(r.read())
        self.assertEqual(body["service"], "jarvis")
        self.assertNotIn("tok-teste", json.dumps(body))

    def test_parear(self):
        code, body = self.post("/pair", {"code": "abc"})
        self.assertEqual(code, 403)
        code, body = self.post("/pair", {"code": self.rt.pairing.code, "device": "teste"})
        self.assertEqual(code, 200)
        self.assertEqual(body["token"], "tok-teste")
        self.assertIn("macs", body)

    def test_ferramentas_continuam_exigindo_token(self):
        code, _ = self.post("/tools/pc_system_status", {"input": {}})
        self.assertEqual(code, 401)


if __name__ == "__main__":
    unittest.main()
