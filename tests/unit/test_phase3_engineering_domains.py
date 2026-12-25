"""Offline unit tests for Phase 3: FEAT-040, FEAT-013, FEAT-124, FEAT-119, FEAT-123, FEAT-032."""

from __future__ import annotations

import unittest

from pydantic import ValidationError

from creo_mechdog.schema import validate_operations


class Feat040VariableRadiusRoundTests(unittest.TestCase):
    def test_variable_radii_and_transitions_validated(self) -> None:
        ops = validate_operations(
            [
                {
                    "op": "round",
                    "label": "vr1",
                    "references": [{"edge": {"kind": "edge", "id": 10}}],
                    "variable_radii": [
                        {"ratio": 0.0, "radius": 2.0},
                        {"ratio": 0.5, "radius": 5.0},
                        {"ratio": 1.0, "radius": 2.0},
                    ],
                    "transitions": [{"type": "blend", "cap": False}],
                }
            ]
        )
        self.assertEqual(len(ops[0]["variable_radii"]), 3)
        self.assertAlmostEqual(ops[0]["size"], 5.0)
        self.assertEqual(ops[0]["transitions"][0]["type"], "blend")

    def test_variable_radii_rejects_bad_inputs(self) -> None:
        with self.assertRaises(ValidationError):
            validate_operations(
                [
                    {
                        "op": "round",
                        "label": "vr_bad",
                        "surface_type": "full_round",
                        "references": [
                            {"edges": [{"kind": "edge", "id": 1}, {"kind": "edge", "id": 2}]}
                        ],
                        "variable_radii": [
                            {"ratio": 0.0, "radius": 1.0},
                            {"ratio": 1.0, "radius": 2.0},
                        ],
                    }
                ]
            )
        with self.assertRaises(ValidationError):
            validate_operations(
                [
                    {
                        "op": "round",
                        "label": "vr_ratio_oob",
                        "references": [{"edge": {"kind": "edge", "id": 10}}],
                        "variable_radii": [
                            {"ratio": -0.1, "radius": 1.0},
                            {"ratio": 1.0, "radius": 2.0},
                        ],
                    }
                ]
            )


class Feat013DrawingSectionDetailBomTests(unittest.TestCase):
    def test_drawing_section_detail_and_auto_bom_schema(self) -> None:
        ops = validate_operations(
            [
                {
                    "op": "drawing_view",
                    "label": "v_front",
                    "model": "m_asm",
                    "position": [100.0, 150.0],
                    "orientation": "front",
                    "scale": 1.0,
                    "section": {"name": "SEC_A", "plane": "FRONT"},
                },
                {
                    "op": "drawing_projection",
                    "label": "v_det",
                    "parent": "v_front",
                    "position": [220.0, 150.0],
                    "detail": {"center_mm": [0.0, 0.0, 0.0], "radius_mm": 12.0, "scale": 2.0},
                },
                {
                    "op": "drawing_table",
                    "label": "tbl_bom",
                    "position": [20.0, 260.0],
                    "bom_model": "m_asm",
                },
            ]
        )
        self.assertEqual(ops[0]["section"]["name"], "SEC_A")
        self.assertEqual(ops[1]["detail"]["radius_mm"], 12.0)
        self.assertEqual(ops[2]["bom_model"], "m_asm")
        self.assertEqual(len(ops[2]["columns"]), 3)


class Feat124AssemblySnapshotCacheTests(unittest.TestCase):
    def test_assemble_component_reuse_snapshot_default_true(self) -> None:
        mid = "a" * 32
        ops = validate_operations(
            [
                {
                    "op": "assemble_component",
                    "label": "c1",
                    "source_model_id": mid,
                    "placement": "fixed",
                },
                {
                    "op": "assemble_component",
                    "label": "c2",
                    "source_model_id": mid,
                    "placement": "fixed",
                    "reuse_snapshot": False,
                },
            ]
        )
        self.assertNotIn("reuse_snapshot", ops[0])
        self.assertFalse(ops[1]["reuse_snapshot"])


class Feat119SheetmetalCornerReliefTests(unittest.TestCase):
    def test_flange_corner_relief_schema(self) -> None:
        ops = validate_operations(
            [
                {
                    "op": "sheetmetal_flange",
                    "label": "fl1",
                    "edge": {"kind": "edge", "id": 12},
                    "height": 20.0,
                    "angle": 90.0,
                    "corner_relief": {"type": "circular", "width": 3.0, "depth": 3.0},
                }
            ]
        )
        self.assertEqual(ops[0]["corner_relief"]["type"], "circular")
        self.assertAlmostEqual(ops[0]["corner_relief"]["width"], 3.0)


if __name__ == "__main__":
    unittest.main()
