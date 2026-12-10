"""Unit tests for Wave 2 & Wave 3 ops: composite_curve, body_pattern, assembly_pattern,
replace_component, set_material, check_interference, 180-deg flange, and extra mates."""

from __future__ import annotations

import math
import unittest

from creo_mechdog.schema import (
    AssemblyConstraint,
    CheckInterferenceOp,
    SetMaterialOp,
    SheetmetalFlangeOp,
    validate_operations,
)


class TestWave2And3Schemas(unittest.TestCase):
    def test_composite_curve_expands_3d_line_and_arc(self) -> None:
        ops = validate_operations(
            [
                {
                    "op": "composite_curve",
                    "label": "hook_path",
                    "segments": [
                        {"type": "line", "start": [0, 0, 0], "end": [20, 0, 0]},
                        {
                            "type": "arc",
                            "start": [20, 0, 0],
                            "mid": [20 + 10 * math.sqrt(0.5), 10 - 10 * math.sqrt(0.5), 0],
                            "end": [30, 10, 0],
                        },
                        {"type": "line", "start": [30, 10, 0], "end": [30, 30, 0]},
                    ],
                }
            ]
        )
        self.assertEqual(len(ops), 1)
        self.assertEqual(ops[0]["op"], "curve_from_points")
        self.assertGreaterEqual(len(ops[0]["points"]), 18)
        self.assertEqual(ops[0]["points"][0], [0.0, 0.0, 0.0])
        self.assertEqual(ops[0]["points"][-1], [30.0, 30.0, 0.0])

    def test_body_pattern_expands_to_geometry_transforms(self) -> None:
        ops = validate_operations(
            [
                {
                    "op": "body_pattern",
                    "label": "blades",
                    "body_id": 51,
                    "mode": "circular",
                    "count": 4,
                    "axis": "Z",
                    "increment_deg": 90.0,
                }
            ]
        )
        self.assertEqual(len(ops), 3)
        self.assertTrue(
            all(
                o["op"] == "geometry_transform"
                and o["keep_original"]
                and o["coordinate_system"] == {"kind": "default_csys"}
                for o in ops
            )
        )
        self.assertEqual([o["rotation"][2] for o in ops], [90.0, 180.0, -90.0])

        # body_id may be omitted to target the single active body
        ops_auto = validate_operations(
            [
                {
                    "op": "body_pattern",
                    "label": "auto_bp",
                    "mode": "linear",
                    "count": 2,
                    "direction": [1, 0, 0],
                    "spacing": 25.0,
                }
            ]
        )
        self.assertEqual(ops_auto[0]["references"], [{"kind": "body"}])
        self.assertEqual(ops_auto[0]["coordinate_system"], {"kind": "default_csys"})

    def test_assembly_pattern_and_replace_component_expand(self) -> None:
        mid = "a" * 32
        ops = validate_operations(
            [
                {
                    "op": "assembly_pattern",
                    "label": "row",
                    "source_model_id": mid,
                    "mode": "linear",
                    "count": 3,
                    "direction": [1, 0, 0],
                    "spacing": 50.0,
                },
                {
                    "op": "replace_component",
                    "component": "row_2",
                    "source_model_id": mid,
                    "translation": [100, 0, 0],
                },
            ]
        )
        self.assertEqual(len(ops), 5)
        self.assertEqual([o["op"] for o in ops[:3]], ["assemble_component"] * 3)
        self.assertEqual([o["translation"][0] for o in ops[:3]], [0.0, 50.0, 100.0])
        self.assertEqual(ops[3]["op"], "remove_component")
        self.assertEqual(ops[4]["op"], "assemble_component")
        self.assertEqual(ops[4]["label"], "row_2_rep")

    def test_sheetmetal_180_deg_flange_and_extra_mates_and_material_and_interference(self) -> None:
        fl = SheetmetalFlangeOp(
            op="sheetmetal_flange",
            label="hem180",
            edge={"kind": "edge", "id": 12},
            height=15.0,
            angle=180.0,
            radius=12.5,
        )
        self.assertEqual(fl.angle, 180.0)
        c_ang = AssemblyConstraint(
            type="angle",
            assembly_reference={"kind": "datum_plane", "plane": "XY"},
            component_reference={"kind": "datum_plane", "plane": "XY"},
            offset=45.0,
        )
        self.assertEqual(c_ang.offset, 45.0)
        for t in ("tangent", "perpendicular"):
            c = AssemblyConstraint(
                type=t,
                assembly_reference={"kind": "datum_plane", "plane": "XY"},
                component_reference={"kind": "datum_plane", "plane": "XY"},
            )
            self.assertEqual(c.type, t)
        mat = SetMaterialOp(op="set_material", name="STEEL_785", density_g_cm3=7.85)
        self.assertEqual(mat.density_g_cm3, 7.85)
        ci = CheckInterferenceOp(op="check_interference")
        self.assertFalse(ci.include_subassemblies)


if __name__ == "__main__":
    unittest.main()
