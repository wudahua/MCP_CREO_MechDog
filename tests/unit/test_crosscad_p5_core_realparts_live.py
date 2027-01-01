"""Offline unit checks for the P5 core real-part 21-part re-run runner (DEV-140)."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TOOLS = ROOT / "tools"
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

import crosscad_p5_core_realparts_live as live  # noqa: E402

from creo_mechdog.crosscad import compile_sw_graph  # noqa: E402

_DATASET = Path(live.MECHDOG_PARTS_DIR)


@unittest.skipUnless(_DATASET.is_dir(), "MechDog IR dataset not present on this machine")
class P5CoreRealPartsOfflineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.cases = live.build_part_cases()

    def test_every_dataset_part_is_classified(self) -> None:
        self.assertEqual(len(self.cases), 21)
        keys = [c["key"] for c in self.cases]
        self.assertEqual(len(keys), len(set(keys)))
        for c in self.cases:
            self.assertTrue(c["key"].isascii(), f"{c['key']} must be ASCII (SW packaging)")
            self.assertIn(c["c1_status"], {"PASS", "GAP"})
            if c["c1_status"] == "PASS":
                compile_sw_graph(c["graph"])
                self.assertGreater(c.get("operation_count", 0), 0)
            else:
                self.assertTrue(c["gap_details"], f"{c['key']} GAP must carry details")

    def test_rotation_part_rejects_private_metadata(self) -> None:
        by_key = {c["key"]: c for c in self.cases}
        case = by_key["ortabacakservotutucu0xyz"]
        self.assertEqual(case["c1_status"], "GAP")
        self.assertIn("UNDECLARED_VENDOR_FIELD", str(case["gap_details"]))

    def test_real_loft_part_stays_fail_closed_on_eccentric_sections(self) -> None:
        by_key = {c["key"]: c for c in self.cases}
        ay = by_key["ayakxyz"]
        self.assertEqual(ay["c1_status"], "GAP")
        codes = {(g["node_id"], g["node_type"], g["code"]) for g in ay["gap_details"]}
        self.assertIn(("n9", "loft", "GAP_EXT_PRECONDITION_FAILED"), codes)

    def test_index_only_region_selection_stays_fail_closed(self) -> None:
        by_key = {c["key"]: c for c in self.cases}
        alt = by_key["alt_servo_tutucu"]
        self.assertEqual(alt["c1_status"], "GAP")
        self.assertTrue(
            any("region_indices" in str(g) for g in alt["gap_details"]),
            "index-only region selection must remain a precise GAP",
        )


class P5CoreRealPartsHelperTests(unittest.TestCase):
    def test_select_creo_input_ir_labels_submitted_fallback_as_input_graph(self) -> None:
        graph = {
            "schema_version": "0.8.0-mechdog-draft",
            "units": "meters",
            "nodes": [{"id": "b1", "type": "box", "width": 0.01, "depth": 0.01, "height": 0.01}],
        }
        ir, kind, reason = live._select_creo_input_ir(
            {"export_ir": graph, "ir_source_kind": "submitted_ir_with_sw_measured_baseline"},
            graph,
        )
        self.assertEqual(kind, "input_profile_graph")
        self.assertIsNone(reason)
        self.assertEqual(ir, graph)

    def test_select_creo_input_ir_prefers_reexported_graph_when_it_compiles(self) -> None:
        graph = {
            "schema_version": "0.8.0-mechdog-draft",
            "units": "meters",
            "nodes": [{"id": "b1", "type": "box", "width": 0.01, "depth": 0.01, "height": 0.01}],
        }
        ir, kind, reason = live._select_creo_input_ir(
            {"export_ir": graph, "ir_source_kind": "save_analysis_artifact_ir"}, graph
        )
        self.assertEqual(kind, "sw_save_analysis_reexported_graph")
        self.assertIsNone(reason)
        self.assertEqual(ir, graph)


if __name__ == "__main__":
    unittest.main()
