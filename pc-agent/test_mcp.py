"""Cliente MCP contra um servidor MCP falso de verdade (processo stdio)."""
import sys
import time
import unittest
from pathlib import Path

import jarvis_pc.agent as ja
from jarvis_pc import mcp

FAKE = str(Path(__file__).resolve().parent / "tests_support" / "fake_mcp_server.py")


class McpTest(unittest.TestCase):
    def test_lista_com_paginacao_chama_e_trata_erro(self):
        server = mcp.McpServer("teste", {"command": sys.executable, "args": [FAKE]})
        server.start()
        try:
            self.assertEqual([t["name"] for t in server.tools], ["soma", "falha"])
            tools = {t.name: t for t in mcp.make_tools(server)}
            self.assertEqual(sorted(tools), ["mcp_teste_falha", "mcp_teste_soma"])
            self.assertIn("[MCP teste]", tools["mcp_teste_soma"].description)
            self.assertEqual(tools["mcp_teste_soma"].handler({"a": 2, "b": 3}), "resultado: 5")
            with self.assertRaises(ja.ToolError):
                tools["mcp_teste_falha"].handler({})
        finally:
            server.stop()

    def test_start_all_adiciona_no_runtime_em_segundo_plano(self):
        class RT:
            tools = {}
        rt = RT()
        servers = mcp.start_all({"mcp_servers": {
            "calc": {"command": sys.executable, "args": [FAKE]},
            "desligado": {"command": sys.executable, "args": [FAKE], "enabled": False},
            "quebrado": {"command": "programa-que-nao-existe-123"},
        }}, rt)
        try:
            for _ in range(100):
                if "mcp_calc_soma" in rt.tools:
                    break
                time.sleep(0.1)
            self.assertIn("mcp_calc_soma", rt.tools)
            self.assertEqual(len(servers), 2)  # o desligado nem sobe
        finally:
            for s in servers:
                s.stop()

    def test_nome_sanitizado(self):
        self.assertEqual(mcp.tool_name("meu servidor", "get-files.v2"), "mcp_meu_servidor_get-files_v2")
        self.assertEqual(len(mcp.tool_name("x" * 50, "y" * 50)), 64)


if __name__ == "__main__":
    unittest.main()
