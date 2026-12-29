"""Offline unit tests for Pilot #1 mounting plate compiler fixes & runner (FEAT-267)."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from creo_mechdog.crosscad import (  # noqa: E402
    audit_feature_substitutions,
    compile_sw_graph,
    validate_edit_trial_receipt,
)
from tools.live_tests.test_pilot01_mounting_plate_live import (  # noqa: E402
    MockPilot01Backend,
    load_pilot01_fixtures,
    run_pilot01_suite,
)

CROSSCAD_IR_DIR = Path(r"D:\my\CrossCAD-IR")


@unittest.skipUnless(
    (CROSSCAD_IR_DIR / "trials/pilot_01_mounting_plate/spec.json").is_file(),
    "Local CrossCAD-IR checkout with pilot_01_mounting_plate not available",
)
class TestPilot01Offline(unittest.TestCase):
    def test_pilot01_all_five_fixtures_compile_with_2d_pattern_and_face_ref(self) -> None:
        fx = load_pilot01_fixtures(CROSSCAD_IR_DIR)
        for key, graph in fx.graphs.items():
            compiled = compile_sw_graph(graph)
            self.assertGreater(len(compiled.operations), 0, msg=key)

        # Base: 2D linear_pattern folding + single-seed chain chamfer + honest substitution audit
        g_base = fx.graphs["mounting_plate_base"]
        c_base = compile_sw_graph(g_base)
        pat_base = next(op for op in c_base.operations if op["label"] == "pat_row1")
        self.assertEqual(pat_base["count2"], 2)
        self.assertAlmostEqual(pat_base["spacing2"], 50.0, delta=1e-6)
        self.assertNotIn("mirror", [op["op"] for op in c_base.operations])
        chm = next(op for op in c_base.operations if op["label"] == "chamfer_bottom")
        self.assertEqual(chm["propagate"], "chain")
        self.assertEqual(len(chm["references"]), 1)
        subs_base = audit_feature_substitutions(g_base, c_base)
        self.assertEqual(len(subs_base), 1)
        self.assertEqual(subs_base[0]["source_node_id"], "mir_row2")

        # Counterbore: sk_cbore_seed attaches live to top_face + BOTH patterns folded to 2D
        g_cb = fx.graphs["mounting_plate_counterbore"]
        c_cb = compile_sw_graph(g_cb)
        sk_cb = next(op for op in c_cb.operations if op["label"] == "sk_cbore_seed")
        self.assertEqual(sk_cb["plane"]["reference"]["kind"], "geometry_selector")
        self.assertEqual(sk_cb["plane"]["reference"]["target"], "surface")
        self.assertEqual(sk_cb["plane"]["reference"]["points_mm"], [[0.0, 0.0, 10.0]])
        pat_cb = next(op for op in c_cb.operations if op["label"] == "pat_cbore_row1")
        self.assertEqual(pat_cb["count2"], 2)
        subs_cb = audit_feature_substitutions(g_cb, c_cb)
        self.assertEqual({s["source_node_id"] for s in subs_cb}, {"mir_row2", "mir_cbore_row2"})

    def test_pilot01_mock_suite_produces_ten_valid_chained_receipts(self) -> None:
        fx = load_pilot01_fixtures(CROSSCAD_IR_DIR)
        with tempfile.TemporaryDirectory() as td:
            out_dir = Path(td)
            summary = run_pilot01_suite(MockPilot01Backend(), fx, out_dir)
            self.assertEqual(summary["files_written"], 10)
            self.assertTrue(summary["guard_02_silent_loss"])
            self.assertAlmostEqual(summary["guard_02_bottom_z_m"], 0.007, delta=1e-6)

            docs = {}
            for p in sorted(out_dir.glob("*.trial.json")):
                doc = json.loads(p.read_text(encoding="utf-8"))
                self.assertEqual(validate_edit_trial_receipt(doc), [], msg=p.name)
                docs[doc["trial_id"]] = doc
            self.assertEqual(len(docs), 10)

            for var, pfx in (("base", "base"), ("counterbore", "cbore")):
                for step in range(1, 5):
                    d = docs[f"creo-pilot01-{pfx}-step{step}"]
                    exp = fx.spec["edit_sequence"][step][var]
                    self.assertEqual(d["verdict"], "task_satisfied")
                    self.assertFalse(d["silent_loss_detected"])
                    self.assertAlmostEqual(d["metrics"]["volume_m3"], exp["volume_m3"], delta=1e-8)
                    self.assertAlmostEqual(
                        d["metrics"]["surface_area_m2"], exp["surface_area_m2"], delta=1e-6
                    )
                    self.assertAlmostEqual(d["metrics"]["cg_x_m"], exp["cg_x_m"], delta=1e-5)
                    if var == "counterbore":
                        self.assertAlmostEqual(
                            d["metrics"]["counterbore_bottom_z_m"],
                            exp["counterbore_bottom_z_m"],
                            delta=1e-5,
                        )
                    if step >= 2:
                        prev = docs[f"creo-pilot01-{pfx}-step{step - 1}"]
                        self.assertTrue(d["session_cleared"])
                        self.assertEqual(d["previous_trial_id"], prev["trial_id"])
                        self.assertEqual(
                            d["source_baseline"]["initial_target_file_sha256"],
                            prev["native_write"]["post_edit_target_file_sha256"],
                        )

            g1 = docs["creo-pilot01-guard-01-ambiguous-mirror-plane"]
            g2 = docs["creo-pilot01-guard-02-counterbore-decoupled"]
            self.assertEqual(g1["verdict"], "guard_refused_as_expected")
            self.assertFalse(g1["native_write"]["write_called"])
            self.assertEqual(g2["verdict"], "guard_refused_as_expected")
            self.assertTrue(g2["silent_loss_detected"])


if __name__ == "__main__":
    unittest.main()
