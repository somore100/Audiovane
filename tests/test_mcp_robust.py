import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import mcp_server


class Robust(unittest.TestCase):
    def test_params_list(self):
        r = mcp_server.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": [1]})
        self.assertIn("tools", r["result"])

    def test_unhashable_tool_name(self):
        r = mcp_server.handle({"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                               "params": {"name": ["x"]}})
        self.assertEqual(r["error"]["code"], -32602)

    def test_arguments_not_dict(self):
        seen = []
        old = mcp_server.TOOLS["status"]
        mcp_server.TOOLS["status"] = (lambda a: seen.append(a) or "ok",) + old[1:]
        try:
            r = mcp_server.handle({"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                                   "params": {"name": "status", "arguments": [1]}})
        finally:
            mcp_server.TOOLS["status"] = old
        self.assertIn("result", r)
        self.assertEqual(seen, [{}])


if __name__ == "__main__":
    unittest.main()
