"""Subprocess stdio JSON-RPC 2.0 tests for the AssetOpsBench-compatible MCP server."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]
MCP_SCRIPT = BACKEND_ROOT / "mcp_server.py"


class McpServerTests(unittest.TestCase):
    def _run_rpc(self, requests: list[dict], readonly: bool = False) -> list[dict]:
        env = os.environ.copy()
        tmp_db = Path(tempfile.gettempdir()) / "predix_mcp_test.db"
        env["PREDIX_DB_PATH"] = str(tmp_db)
        env["AOB_READONLY"] = "1" if readonly else "0"

        stdin_data = "\n".join(json.dumps(r) for r in requests) + "\n"
        proc = subprocess.run(
            [sys.executable, str(MCP_SCRIPT)],
            input=stdin_data,
            text=True,
            capture_output=True,
            env=env,
            timeout=30,
            check=True,
        )
        return [json.loads(line) for line in proc.stdout.splitlines() if line.strip()]

    def test_mcp_initialize_list_and_tool_calls(self) -> None:
        responses = self._run_rpc(
            [
                {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
                {"jsonrpc": "2.0", "method": "notifications/initialized"},
                {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
                {
                    "jsonrpc": "2.0",
                    "id": 3,
                    "method": "tools/call",
                    "params": {"name": "get_asset", "arguments": {"asset_id": "ASSET-TURBINE-04"}},
                },
                {
                    "jsonrpc": "2.0",
                    "id": 4,
                    "method": "tools/call",
                    "params": {
                        "name": "create_work_order",
                        "arguments": {
                            "asset_id": "ASSET-TURBINE-04",
                            "description": "Inspect thermal shield via MCP",
                            "worktype": "CM",
                            "priority": 2,
                        },
                    },
                },
            ],
            readonly=False,
        )
        self.assertEqual(responses[0]["result"]["serverInfo"]["name"], "predictive-maintenance-ai-mcp")
        tool_names = {t["name"] for t in responses[1]["result"]["tools"]}
        self.assertIn("predict_rul", tool_names)
        self.assertIn("create_work_order", tool_names)

        asset = json.loads(responses[2]["result"]["content"][0]["text"])
        self.assertEqual(asset["asset_id"], "ASSET-TURBINE-04")

        wo_out = json.loads(responses[3]["result"]["content"][0]["text"])
        self.assertEqual(wo_out["workorder"]["status"], "WAPPR")

    def test_mcp_readonly_hides_and_blocks_write_tools(self) -> None:
        responses = self._run_rpc(
            [
                {"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
                {
                    "jsonrpc": "2.0",
                    "id": 2,
                    "method": "tools/call",
                    "params": {
                        "name": "create_work_order",
                        "arguments": {"asset_id": "ASSET-CNC-101", "description": "Should fail"},
                    },
                },
            ],
            readonly=True,
        )
        tool_names = {t["name"] for t in responses[0]["result"]["tools"]}
        self.assertNotIn("create_work_order", tool_names)
        self.assertTrue(responses[1]["result"]["isError"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
