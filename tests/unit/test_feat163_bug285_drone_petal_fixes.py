"""Regression tests for FEAT-163 and BUG-285 (2026-12-14 drone & 5-petal feedback fixes)."""

from __future__ import annotations

import math
import pathlib
import unittest

from pydantic import ValidationError

import creo_mechdog.server  # noqa: F401
from creo_mechdog import (
    compact_sections,
    config,
    geometry_selectors,
    model_queries,
    profile_diagnostics,
    references,
    weldability,
)
from creo_mechdog.results import limits as result_limits
from creo_mechdog.schemas.assertions import Assertions
from creo_mechdog.server_parts import tools_model


def _slot_entities(
    prefix: str, start_deg: float, end_deg: float, r_in: float, r_out: float
) -> list[dict]:
    """Build one closed annular-sector slot with inner/outer concentric arcs."""
    a0, a1 = math.radians(start_deg), math.radians(end_deg)
    p_in0 = [r_in * math.cos(a0), r_in * math.sin(a0)]
    p_out0 = [r_out * math.cos(a0), r_out * math.sin(a0)]
    p_out1 = [r_out * math.cos(a1), r_out * math.sin(a1)]
    p_in1 = [r_in * math.cos(a1), r_in * math.sin(a1)]
    return [
        {"type": "line", "name": f"{prefix}_l0", "start": p_in0, "end": p_out0},
        {
            "type": "arc",
            "name": f"{prefix}_ao",
            "center": [0.0, 0.0],
            "radius": r_out,
            "start_angle": start_deg,
            "end_angle": end_deg,
            "dir": 1,
        },
        {"type": "line", "name": f"{prefix}_l1", "start": p_out1, "end": p_in1},
        {
            "type": "arc",
            "name": f"{prefix}_ai",
            "center": [0.0, 0.0],
            "radius": r_in,
            "start_angle": end_deg,
            "end_angle": start_deg,
            "dir": -1,
        },
    ]


class Feat163Bug285Tests(unittest.TestCase):
    def test_b4_disjoint_cocircular_arcs_not_flagged_as_intersecting(self):
        # 4 annular cooling slots on the same outer circle r=15.24 (0-60, 90-150, 180-240, 270-330 deg)
        entities = []
        for idx, start_deg in enumerate((0.0, 90.0, 180.0, 270.0)):
            entities.extend(_slot_entities(f"s{idx}", start_deg, start_deg + 60.0, 10.0, 15.24))
        report = profile_diagnostics.analyze_profile(entities)
        self.assertEqual(report["closed_contour_count"], 4)
        self.assertEqual(report["categories"]["intersecting"]["count"], 0)
        self.assertEqual(report["categories"]["self_intersecting"]["count"], 0)

        # Truly overlapping cocircular arcs (0-90 deg and 60-150 deg) MUST still be flagged
        overlap_entities = _slot_entities("a", 0.0, 90.0, 10.0, 15.24) + _slot_entities(
            "b", 60.0, 150.0, 10.0, 15.24
        )
        overlap_report = profile_diagnostics.analyze_profile(overlap_entities)
        self.assertGreater(overlap_report["categories"]["intersecting"]["count"], 0)

    def test_p0_compact_whitelist_includes_callback_and_seed_loft_tools(self):
        for tool_name in ("creo_callback_status", "creo_new_loft_part", "creo_list_seeds"):
            self.assertIn(tool_name, config.COMPACT_TOOL_SET)
        self.assertEqual(len(config.COMPACT_TOOL_WHITELIST), 24)

    def test_b2_inspect_label_filter_is_case_insensitive(self):
        model = {
            "model_id": "m_case",
            "name": "p03_hub",
            "revision": 1,
            "inspection": {
                "features": [
                    {"id": 10, "name": "EX_NOTCH", "type": "PROTRUSION"},
                    {"id": 11, "name": "SK_BASE", "type": "SKETCH"},
                ]
            },
        }
        page = model_queries.inspect_page(
            model, detail="full", section="features", label="ex_notch"
        )
        self.assertEqual(page["label_filter"]["matched_total"], 1)
        self.assertEqual(page["data"]["features"][0]["name"], "EX_NOTCH")

    def test_a1_a2_weldability_kernel_snap_risk_and_native_dust_threshold(self):
        risky_report = {
            "analysis": "complete",
            "open_contour_count": 0,
            "closed_contour_count": 1,
            "contours": [{"max_join_gap_mm": 4.97e-5}],
            "categories": {"near_tolerance": {"items": [], "truncated": False}},
        }
        w_risk = weldability.weldability_from_report(risky_report)
        self.assertFalse(w_risk["weldable"])
        self.assertTrue(w_risk["kernel_snap_risk"])

        safe_report = {**risky_report, "contours": [{"max_join_gap_mm": 1e-9}]}
        w_safe = weldability.weldability_from_report(safe_report)
        self.assertTrue(w_safe["weldable"])
        self.assertFalse(w_safe["kernel_snap_risk"])

        sec_diag = pathlib.Path("native/section_diagnostics.h").read_text(encoding="utf-8")
        self.assertIn("spread_val >= 1e-5", sec_diag)
        self.assertIn("three_points", sec_diag)

    def test_b1_cut_interval_preserved_in_compact(self):
        self.assertIn("cut_interval_mm", compact_sections.OPERATION_KEYS)
        self.assertIn("cut_interval_mm", result_limits.OUTCOME_OPERATION_KEYS)

    def test_b3_circle_policy_all_arcs_and_references_docs(self):
        sel = {
            "kind": "geometry_selector",
            "target": "edge",
            "center_mm": [0.0, 0.0, 0.0],
            "radius_mm": 12.7,
            "axis": [0.0, 0.0, 1.0],
            "tolerance_mm": 0.1,
            "full_circle": True,
            "circle_policy": "all_arcs",
        }
        # Should validate without raising
        geometry_selectors.validate_geometry_selector(sel, path="references[0].edge")
        ref_caps = references.reference_capabilities()
        by_tool_str = str(ref_caps["by_tool"])
        self.assertIn("all_arcs", by_tool_str)
        self.assertIn("ambiguity='nearest'", by_tool_str)

    def test_b5_b7_volume_tolerance_alias_and_wait_docs(self):
        a = Assertions(volume_mm3=788.4, volume_tolerance_mm3=0.5)
        self.assertAlmostEqual(a.volume_tolerance, 0.5)
        with self.assertRaises(ValidationError):
            Assertions(volume_mm3=788.4, volume_tolerance=0.5, volume_tolerance_mm3=0.5)
        doc = tools_model.creo_execute_plan.__doc__ or ""
        self.assertIn("25 s", doc)
        self.assertIn("ABSOLUTE", doc)

    def test_b8_native_inspect_edge_emits_endpoints_mm(self):
        src = pathlib.Path("native/generic_inspection.cpp").read_text(encoding="utf-8")
        self.assertIn('item["endpoints_mm"]', src)


if __name__ == "__main__":
    unittest.main()
