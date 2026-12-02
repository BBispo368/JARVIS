"""Servidor MCP mínimo (stdio) para testar o cliente do Jarvis."""
import json
import sys

TOOLS = [
    {"name": "soma", "description": "Soma dois números", "inputSchema": {
        "type": "object", "properties": {"a": {"type": "number"}, "b": {"type": "number"}}, "required": ["a", "b"]}},
    {"name": "falha", "description": "Sempre dá erro", "inputSchema": {"type": "object", "properties": {}}},
]

print("log solto no stdout que não é JSON", flush=True)
for line in sys.stdin:
    msg = json.loads(line)
    if "id" not in msg:
        continue  # notificação
    method, ident = msg["method"], msg["id"]
    if method == "initialize":
        result = {"protocolVersion": msg["params"]["protocolVersion"], "capabilities": {"tools": {}},
                  "serverInfo": {"name": "fake", "version": "1"}}
    elif method == "tools/list":
        if msg["params"].get("cursor"):
            result = {"tools": TOOLS[1:]}
        else:
            result = {"tools": TOOLS[:1], "nextCursor": "p2"}
    elif method == "tools/call":
        name, args = msg["params"]["name"], msg["params"]["arguments"]
        if name == "soma":
            result = {"content": [{"type": "text", "text": f"resultado: {args['a'] + args['b']}"}]}
        else:
            result = {"content": [{"type": "text", "text": "deu ruim"}], "isError": True}
    else:
        print(json.dumps({"jsonrpc": "2.0", "id": ident, "error": {"code": -32601, "message": "método?"}}), flush=True)
        continue
    print(json.dumps({"jsonrpc": "2.0", "id": ident, "result": result}), flush=True)
