"""FEAT-270 unit tests: sheetmetal flange thickness linkage & open surface offset linkage."""

from __future__ import annotations

import unittest

from pydantic import ValidationError

from creo_mechdog.crosscad.compiler import compile_sw_graph
from creo_mechdog.schemas.sheetmetal_ops import SheetmetalFlangeOp
from creo_mechdog.schemas.surface import FillOp


class Feat270AssocSchemaTests(unittest.TestCase):
    def _base_flange(self, **overrides):
        payload = {
            "op": "sheetmetal_flange",
            "label": "flange_1",
            "edge": {
                "kind": "edge_geometry",
                "endpoints_mm": [[40.0, -25.0, 2.0], [40.0, 25.0, 2.0]],
                "tolerance_mm": 1e-6,
            },
            "height": 25.0,
            "angle": 90.0,
            "radius": 2.0,
        }
        payload.update(overrides)
        return payload

    def test_flange_follows_thickness_accepts_offset_modes(self):
        for mode in ("offset_bend_apex", "offset_bend_start"):
            op = SheetmetalFlangeOp(
                **self._base_flange(
                    bend_position=mode,
                    bend_position_offset_mm=2.0,
                    bend_position_offset_follows_thickness=True,
                )
            )
            self.assertTrue(op.bend_position_offset_follows_thickness)

    def test_flange_follows_thickness_rejects_non_offset_modes(self):
        for mode in ("profile_on_edge", "bend_outside"):
            with self.assertRaises(ValidationError):
                SheetmetalFlangeOp(
                    **self._base_flange(
                        bend_position=mode,
                        bend_position_offset_follows_thickness=True,
                    )
                )

    def test_surface_fill_follow_sketch_optional(self):
        plain = FillOp(op="surface_fill", label="sf_1", sketch="sk_sf")
        self.assertIsNone(plain.follow_sketch)
        linked = FillOp(
            op="surface_fill",
            label="sf_off",
            sketch="sf_off_section",
            follow_sketch="sk_sf",
        )
        self.assertEqual(linked.follow_sketch, "sk_sf")
        linked_id = FillOp(
            op="surface_fill",
            label="sf_off",
            sketch="sf_off_section",
            follow_sketch=40,
        )
        self.assertEqual(linked_id.follow_sketch, 40)

    def test_mvp08_and_mvp09_ir_compilation_emit_associative_flags(self):
        mvp08 = {
            "schema_version": "crosscad-ir/1.3",
            "profile_version": "1.3.0",
            "units": "meters",
            "extrude_direction_basis": "sketch_frame",
            "nodes": [
                {
                    "id": "sk_base",
                    "type": "sketch",
                    "ref": {"datum": "front", "offset": 0.0},
                    "frame": {"origin": [0, 0, 0], "xdir": [1, 0, 0], "ydir": [0, 1, 0]},
                    "profile": [
                        {"kind": "rectangle", "cx": 0.0, "cy": 0.0, "width": 0.08, "height": 0.05}
                    ],
                },
                {
                    "id": "wall_1",
                    "type": "sheet_metal",
                    "sketch": "sk_base",
                    "thickness": 0.002,
                    "bend_radius": 0.002,
                    "k_factor": 0.5,
                },
                {
                    "id": "flange_1",
                    "type": "edge_flange",
                    "edges": [
                        {
                            "kind": "line",
                            "near": [0.04, 0.0, 0.002],
                            "dir": [0.0, 1.0, 0.0],
                            "length": 0.05,
                        }
                    ],
                    "length": 0.025,
                    "bend_radius": 0.002,
                    "angle": 1.5707963268,
                    "bend_position": "material_outside",
                    "length_type": "outer_virtual_sharp",
                },
            ],
        }
        c08 = compile_sw_graph(mvp08)
        flange = c08.operations[-1]
        self.assertEqual(flange["op"], "sheetmetal_flange")
        self.assertEqual(flange["bend_position"], "offset_bend_apex")
        self.assertAlmostEqual(flange["bend_position_offset_mm"], 2.0)
        self.assertTrue(flange["bend_position_offset_follows_thickness"])

        mvp09 = {
            "schema_version": "crosscad-ir/1.3",
            "profile_version": "1.3.0",
            "units": "meters",
            "extrude_direction_basis": "sketch_frame",
            "nodes": [
                {
                    "id": "sk_sf",
                    "type": "sketch",
                    "ref": {"datum": "front", "offset": 0.0},
                    "frame": {"origin": [0, 0, 0], "xdir": [1, 0, 0], "ydir": [0, 1, 0]},
                    "profile": [
                        {"kind": "rectangle", "cx": 0.0, "cy": 0.0, "width": 0.04, "height": 0.04}
                    ],
                },
                {"id": "sf_1", "type": "surface_planar", "sketch": "sk_sf"},
                {
                    "id": "sf_off",
                    "type": "surface_offset",
                    "surface": "sf_1",
                    "distance": 0.005,
                    "closed": False,
                },
            ],
        }
        c09 = compile_sw_graph(mvp09)
        fill = c09.operations[-1]
        self.assertEqual(fill["op"], "surface_fill")
        self.assertEqual(fill["follow_sketch"], "sk_sf")
        self.assertEqual(
            [w["code"] for w in c09.warnings],
            ["RELATION_LINKED_PLANAR_OFFSET"],
        )


if __name__ == "__main__":
    unittest.main()
