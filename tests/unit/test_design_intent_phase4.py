"""Unit tests for FEAT-299 Phase 4A/4B: B-Rep inference & assembly DoF graph."""

from __future__ import annotations

import math
import unittest

from creo_mechdog import brep_intent_infer, design_intent


def _dumb_step_inspection() -> dict:
    surfaces = [
        # Outer disc R=50 (should NOT be reported as a hole)
        {
            "id": 1,
            "type": 36,
            "radius": 50.0,
            "axis": [0, 0, 1],
            "axis_start_mm": [0, 0, 0],
            "axis_end_mm": [0, 0, 12],
            "axis_midpoint_mm": [0, 0, 6],
        },
        # Center stepped/counterbore hole (R=10 + R=15 coaxial)
        {
            "id": 10,
            "type": 36,
            "radius": 10.0,
            "axis": [0, 0, 1],
            "axis_start_mm": [0, 0, 0],
            "axis_end_mm": [0, 0, 12],
            "axis_midpoint_mm": [0, 0, 6],
        },
        {
            "id": 11,
            "type": 36,
            "radius": 15.0,
            "axis": [0, 0, 1],
            "axis_start_mm": [0, 0, 8],
            "axis_end_mm": [0, 0, 12],
            "axis_midpoint_mm": [0, 0, 10],
        },
        # Thin wall parallel planes (thickness = 2.0 mm)
        {
            "id": 50,
            "type": 34,
            "normal": [0, 0, 1],
            "origin": [0, 0, 2.0],
            "bbox": [[-50, -50, 2], [50, 50, 2]],
        },
        {
            "id": 51,
            "type": 34,
            "normal": [0, 0, -1],
            "origin": [0, 0, 0.0],
            "bbox": [[-50, -50, 0], [50, 50, 0]],
        },
    ]
    # 4-hole circular bolt pattern on PCD=60 (radius=30), R=4 through holes
    for k in range(4):
        ang = math.radians(k * 90.0)
        x, y = 30.0 * math.cos(ang), 30.0 * math.sin(ang)
        surfaces.append(
            {
                "id": 20 + k,
                "type": 36,
                "radius": 4.0,
                "axis": [0, 0, 1],
                "axis_start_mm": [x, y, 0],
                "axis_end_mm": [x, y, 12],
                "axis_midpoint_mm": [x, y, 6],
            }
        )
    # 3-hole linear pattern along Y at X=0? Put 3 blind holes at R=2.5 along Y=40
    for j in range(3):
        x = -12.0 + j * 12.0
        surfaces.append(
            {
                "id": 40 + j,
                "type": 36,
                "radius": 2.5,
                "axis": [0, 0, 1],
                "axis_start_mm": [x, 40.0, 6.0],
                "axis_end_mm": [x, 40.0, 12.0],
                "axis_midpoint_mm": [x, 40.0, 9.0],
            }
        )
    return {
        "model_type": "part",
        "has_solid": True,
        "bounding_box_mm": {"min": [-50.0, -50.0, 0.0], "max": [50.0, 50.0, 12.0]},
        "center_of_gravity": [0.0, 0.0, 6.0],
        "features": [{"id": 10, "name": "IMPORT_FEAT", "type": 999, "type_name": "import"}],
        "surfaces": surfaces,
        "parameters": {},
    }


class DesignIntentPhase4Tests(unittest.TestCase):
    def test_brep_infers_holes_coaxial_patterns_symmetry_and_thin_walls(self) -> None:
        insp = _dumb_step_inspection()
        res = brep_intent_infer.infer_brep_intent(insp)
        self.assertTrue(res["is_featureless_import"])
        self.assertEqual(res["source"], "inferred")

        hole_kinds = [h["hole_kind"] for h in res["inferred_holes"]]
        self.assertIn("counterbore", hole_kinds)
        self.assertIn("through_hole", hole_kinds)
        self.assertIn("blind_hole", hole_kinds)

        self.assertGreaterEqual(len(res["coaxial_families"]), 1)
        pat_kinds = {p["pattern_kind"] for p in res["inferred_patterns"]}
        self.assertIn("circular_pattern", pat_kinds)
        self.assertIn("linear_pattern", pat_kinds)

        sym_planes = {s["plane"] for s in res["symmetry_planes"]}
        self.assertIn("YZ", sym_planes)
        self.assertTrue(any(abs(w["thickness_mm"] - 2.0) < 1e-3 for w in res["thin_wall_pairs"]))

        for bucket in (
            res["inferred_holes"],
            res["coaxial_families"],
            res["inferred_patterns"],
            res["symmetry_planes"],
            res["thin_wall_pairs"],
        ):
            for item in bucket:
                self.assertEqual(item["source"], "inferred")
                self.assertGreater(item["confidence"], 0.0)
                self.assertLessEqual(item["confidence"], 1.0)

    def test_assembly_positioning_graph_dof_and_clearance_isolation(self) -> None:
        asm = {
            "model_id": "4b" * 16,
            "model_name": "asm_p4b",
            "model_type": "assembly",
            "status": "ready",
            "revision": 3,
            "verify_mode": "final_reload",
            "part_sha256": "e" * 64,
            "last_dof_probe": {
                "revision": 3,
                "components": [
                    {
                        "label": "rotor",
                        "classification": "revolute",
                        "dof_count": 1,
                        "free_axes": ["Z"],
                    }
                ],
            },
            "last_clearance_report": {
                "revision": 3,
                "pairs": [{"comp_a": "base", "comp_b": "rotor", "distance_mm": 0.15}],
            },
            "inspection": {
                "model_type": "assembly",
                "has_solid": True,
                "features": [],
                "surfaces": [],
                "components": [
                    {
                        "feature_id": 40,
                        "label": "base",
                        "model_name": "C_BASE",
                        "model_type": "part",
                        "underconstrained": False,
                        "constraints": [{"type": 13, "type_name": "fix", "inactive": False}],
                    },
                    {
                        "feature_id": 43,
                        "label": "rotor",
                        "model_name": "C_ROTOR",
                        "model_type": "part",
                        "underconstrained": True,
                        "constraints": [
                            {
                                "type": 1,
                                "type_name": "mate",
                                "inactive": False,
                                "assembly_component": "base",
                            },
                            {
                                "type": 5,
                                "type_name": "insert",
                                "inactive": False,
                                "assembly_component": "base",
                            },
                        ],
                    },
                    {
                        "feature_id": 46,
                        "label": "floating_pin",
                        "model_name": "C_PIN",
                        "model_type": "part",
                        "underconstrained": True,
                        "constraints": [],
                    },
                ],
                "component_bounds": [
                    {
                        "feature_id": 40,
                        "bounding_box_mm": {"min": [-50, -50, 0], "max": [50, 50, 10]},
                    },
                    {
                        "feature_id": 43,
                        "bounding_box_mm": {"min": [-15, -15, 10], "max": [15, 15, 30]},
                    },
                ],
            },
        }
        di = design_intent.build_design_intent(asm, detail="full")
        ai = di["assembly_intent"]
        self.assertEqual(ai["positioning_graph"]["base_fixed_feature_ids"], [40])
        self.assertGreaterEqual(len(ai["positioning_graph"]["edges"]), 1)

        dof_by = {r["label"]: r for r in ai["residual_dof"]}
        self.assertEqual(dof_by["base"]["classification"], "fixed")
        self.assertEqual(dof_by["base"]["source"], "inferred")
        self.assertEqual(dof_by["rotor"]["classification"], "revolute")
        self.assertEqual(dof_by["rotor"]["source"], "native_verified")
        self.assertEqual(dof_by["floating_pin"]["classification"], "under_constrained")
        self.assertEqual(dof_by["floating_pin"]["dof_count"], 6)

        self.assertEqual(len(ai["clearance_alerts"]), 1)
        self.assertEqual(ai["clearance_alerts"][0]["source"], "native_verified")
        self.assertEqual(ai["clearance_alerts"][0]["severity"], "tight_clearance")


if __name__ == "__main__":
    unittest.main()
