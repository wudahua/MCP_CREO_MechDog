"""Offline unit checks for P5-B1 live runner fixtures and verdict helpers (DEV-140)."""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TOOLS = ROOT / "tools"
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

import crosscad_p5_b1_live as live  # noqa: E402

from creo_mechdog.crosscad import CrossCADCompilationError, compile_sw_graph  # noqa: E402
from creo_mechdog.crosscad.baseline import DEFAULT_CORE_TOLERANCES  # noqa: E402


class P5B1LiveFixtureTests(unittest.TestCase):
    def test_all_positive_target_cases_compile_offline(self) -> None:
        cases = live.build_target_cases()
        keys = [c["key"] for c in cases]
        self.assertEqual(len(keys), len(set(keys)), "case keys must be unique")
        categories = {c["category"] for c in cases}
        self.assertEqual(categories, {"loft", "sweep", "core_regression"})
        for c in cases:
            with self.subTest(key=c["key"]):
                comp = compile_sw_graph(c["graph"])
                self.assertTrue(comp.operations)
                if c["target_node_type"]:
                    self.assertTrue(
                        any(op["op"] == c["target_node_type"] for op in comp.operations),
                        f"{c['key']} must emit target op {c['target_node_type']}",
                    )
        json.dumps([c["graph"] for c in cases], ensure_ascii=False)

    def test_real_ayakxyz_eccentric_loft_fails_closed_without_modifying_source(self) -> None:
        import hashlib

        negs = {n["key"]: n for n in live.build_negative_gap_cases()}
        nc = negs["neg_ayakxyz_real_eccentric_loft"]
        src = Path(nc["source_path"])
        self.assertTrue(src.is_file())
        sha_before = hashlib.sha256(src.read_bytes()).hexdigest()
        with self.assertRaises(CrossCADCompilationError) as ctx:
            compile_sw_graph(nc["graph"])
        self.assertFalse(ctx.exception.payload["native_called"])
        loft_gaps = [
            g
            for g in ctx.exception.gaps
            if g["node_type"] == "loft"
            and g["node_id"] == "n9"
            and g["code"] == nc["expected_code"]
        ]
        self.assertTrue(
            loft_gaps, "AyakXYZ real eccentric loft n9 must be fail-closed rejected at C1"
        )
        self.assertEqual(hashlib.sha256(src.read_bytes()).hexdigest(), sha_before)

    def test_negative_cases_fail_offline_with_native_called_false(self) -> None:
        negs = live.build_negative_gap_cases()
        self.assertEqual(len(negs), 5)
        for nc in negs:
            with self.subTest(key=nc["key"]):
                with self.assertRaises(CrossCADCompilationError) as ctx:
                    compile_sw_graph(nc["graph"])
                self.assertEqual(ctx.exception.code, "CROSSCAD_GAP_REJECTED")
                self.assertFalse(ctx.exception.payload["native_called"])
                self.assertIn(nc["expected_code"], {g["code"] for g in ctx.exception.gaps})

    def test_frozen_tolerances_match_p3_strict_defaults(self) -> None:
        t = DEFAULT_CORE_TOLERANCES.to_dict()
        self.assertEqual(t["name"], "core_strict")
        self.assertEqual(t["volume_rel"], 0.0001)
        self.assertEqual(t["bbox_abs_m"], 1e-5)

    def test_select_creo_input_ir_falls_back_cleanly(self) -> None:
        good = live.build_target_cases()[0]["graph"]
        ir, kind, reason = live._select_creo_input_ir(
            {"export_ir": good, "ir_source_kind": "save_analysis_artifact_ir"},
            {"nodes": [{"id": "x"}]},
        )
        self.assertEqual(kind, "sw_save_analysis_reexported_graph")
        self.assertIsNone(reason)
        self.assertEqual(ir, good)

        # Submitted-IR fallback from SW (e.g. TryReadLoft missing parent_curves) is labeled as input graph.
        ir_in, kind_in, reason_in = live._select_creo_input_ir(
            {"export_ir": good, "ir_source_kind": "submitted_ir_with_sw_measured_baseline"},
            {"nodes": [{"id": "x"}]},
        )
        self.assertEqual(kind_in, "input_profile_graph")
        self.assertIsNone(reason_in)
        self.assertEqual(ir_in, good)

        # Re-exported loft with guides fails offline C1 -> falls back to input graph honestly.
        bad_export = json.loads(json.dumps(good))
        bad_export["nodes"][-1]["guide_curves"] = ["s1"]
        input_graph = live.build_target_cases()[1]["graph"]
        ir2, kind2, reason2 = live._select_creo_input_ir(
            {"export_ir": bad_export, "ir_source_kind": "save_analysis_artifact_ir"}, input_graph
        )
        self.assertEqual(kind2, "input_profile_graph_fallback")
        self.assertIsNotNone(reason2)
        self.assertEqual(ir2, input_graph)


if __name__ == "__main__":
    unittest.main()
