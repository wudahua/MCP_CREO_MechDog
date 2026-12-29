"""Offline unit tests for Pilot #3 adjustable assembly L4 edit-trial runner (FEAT-267)."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from creo_mechdog.crosscad import validate_edit_trial_receipt  # noqa: E402
from creo_mechdog.crosscad.assembly_map import compile_assembly_fixed  # noqa: E402
from creo_mechdog.crosscad.compiler import compile_sw_graph  # noqa: E402
from creo_mechdog.crosscad.mate_map import compile_assembly_mates  # noqa: E402
from tools.live_tests.test_pilot03_adjustable_asm_live import (  # noqa: E402
    MockPilot03Backend,
    load_pilot03_fixtures,
    run_pilot03_suite,
)

CROSSCAD_IR_DIR = Path(r"D:\my\CrossCAD-IR")


@unittest.skipUnless(
    (CROSSCAD_IR_DIR / "trials/pilot_03_adjustable_asm/spec.json").is_file(),
    "Local CrossCAD-IR checkout with pilot_03_adjustable_asm not available",
)
class TestPilot03Offline(unittest.TestCase):
    def test_pilot03_parts_assembly_and_mates_compile_zero_gap(self) -> None:
        fx = load_pilot03_fixtures(CROSSCAD_IR_DIR)
        c_base = compile_sw_graph(fx.fixed_base_graph)
        c_sldr = compile_sw_graph(fx.slider_block_graph)
        self.assertEqual(len(c_base.operations), 2)
        self.assertEqual(len(c_sldr.operations), 2)

        reg = {
            "fixed_base": {"model_id": "a" * 32, "revision": 1},
            "slider_block": {"model_id": "b" * 32, "revision": 1},
        }
        fixed = compile_assembly_fixed(fx.asm_graph, reg)
        plan = [dict(c, label=c["node_id"]) for c in fixed.component_plan]
        mates = compile_assembly_mates(fx.asm_graph, plan)
        self.assertEqual(mates.mate_gaps, [])
        self.assertEqual(len(fixed.operations), 2)

    def test_pilot03_mock_suite_produces_valid_chained_receipts(self) -> None:
        fx = load_pilot03_fixtures(CROSSCAD_IR_DIR)
        with tempfile.TemporaryDirectory() as td:
            out_dir = Path(td)
            summary = run_pilot03_suite(MockPilot03Backend(), fx, out_dir)
            self.assertEqual(summary["files_written"], 3)
            self.assertEqual(
                summary["verdicts"],
                {
                    "step1": "task_satisfied",
                    "step2": "task_satisfied",
                    "step3": "task_satisfied",
                },
            )
            docs = {}
            for p in sorted(out_dir.glob("*.trial.json")):
                doc = json.loads(p.read_text(encoding="utf-8"))
                self.assertEqual(validate_edit_trial_receipt(doc), [], msg=p.name)
                docs[doc["trial_id"]] = doc
            self.assertEqual(len(docs), 3)
            s1 = docs["creo-pilot03-step1"]
            s2 = docs["creo-pilot03-step2"]
            s3 = docs["creo-pilot03-step3"]
            self.assertTrue(s2["session_cleared"])
            self.assertEqual(s2["previous_trial_id"], s1["trial_id"])
            self.assertEqual(
                s2["source_baseline"]["initial_target_file_sha256"],
                s1["native_write"]["post_edit_target_file_sha256"],
            )
            self.assertAlmostEqual(s1["metrics"]["slider_origin_m"][0], 0.025, delta=1e-6)
            self.assertAlmostEqual(s2["metrics"]["slider_origin_m"][0], 0.005, delta=1e-6)
            self.assertEqual(s3["metrics"]["free_dofs"], ["translation_x"])
            self.assertEqual(len(s3["metrics"]["locked_dofs"]), 5)
            self.assertAlmostEqual(
                s3["metrics"]["reset_state"]["slider_origin_m"][0], 0.005, delta=1e-6
            )


if __name__ == "__main__":
    unittest.main()
