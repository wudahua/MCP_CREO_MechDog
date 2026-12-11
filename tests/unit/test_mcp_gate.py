"""Unit tests for DEV-125 tools/mcp_gate.py offline gate and timing parser."""

from __future__ import annotations

import unittest

from tools import mcp_gate


class McpGateOfflineTests(unittest.TestCase):
    def test_offline_gate_passes_without_creo(self) -> None:
        report = mcp_gate.run_offline_gate()
        self.assertEqual(report["mode"], "offline")
        self.assertTrue(report["passed"])
        names = {item["name"] for item in report["checks"]}
        self.assertIn("ir_reject_missing_units", names)
        self.assertIn("ir_reject_forward_ref", names)
        self.assertIn("ir_compile_box_semantic_fillet", names)
        self.assertIn("timing_parser_synthetic", names)

    def test_parse_native_log_timings_detects_daemon_reuse(self) -> None:
        log = "\n".join(
            [
                "DAEMON_CONNECTION_REUSED=1",
                "STAGE name=verify_model_start elapsed_ms=120 since_start_ms=140 ts=1796992303310",
                "STAGE name=verify_model_preview elapsed_ms=520 since_start_ms=660 ts=1796992303830",
            ]
        )
        parsed = mcp_gate.parse_native_log_timings(
            log,
            native_timings={"daemon_reused": True, "connect_ms": 0, "solve_ms": 95},
        )
        self.assertTrue(parsed["daemon_reused"])
        self.assertEqual(parsed["connect_ms"], 0)
        self.assertEqual(parsed["solve_ms"], 95)
        self.assertEqual(parsed["verify_save_reload_ms"], 520)


if __name__ == "__main__":
    unittest.main()
