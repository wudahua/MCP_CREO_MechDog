"""FEAT-282: enforce surface intent before Creo and at reverse export."""

import unittest

from creo_mechdog.crosscad import (
    CrossCADCompilationError,
    compile_sw_graph,
    normalize_creo_ir_source,
)
from tests.unit.test_crosscad_m5_exporter import _rect_section
from tests.unit.test_crosscad_surface_exchange import graph


class SurfaceSafetyTests(unittest.TestCase):
    def reject(self, ir):
        with self.assertRaises(CrossCADCompilationError) as caught:
            compile_sw_graph(ir)
        self.assertFalse(caught.exception.payload["native_called"])
        self.assertIn("GAP_EXT_PRECONDITION_FAILED", [g["code"] for g in caught.exception.gaps])

    def test_missing_thicken_side(self):
        ir = graph("surface_fill")
        ir["nodes"].append(dict(id="wall", type="thicken", surface="patch", thickness=0.001))
        self.reject(ir)

    def test_continuity_and_contact(self):
        for fields in (
            dict(continuity="G1"),
            dict(boundary_continuity=["G2"]),
            dict(support_surface="remote"),
        ):
            ir = graph("surface_fill")
            ir["nodes"][-1].update(fields)
            self.reject(ir)

    def test_pick_on_cut(self):
        ir = graph("trim_surface")
        ir["nodes"][-1]["pick_points"] = [[0.01, 0.01, 0]]
        self.reject(ir)

    def test_knit_limit_and_offset_route(self):
        ir = graph("surface_offset")
        self.assertEqual(
            [o["op"] for o in compile_sw_graph(ir).operations],
            ["sketch", "surface_fill", "sketch", "surface_fill"],
        )
        other = graph("surface_fill")["nodes"][0]
        other.update(id="other")
        other["profile"][0]["cx"] = 0.06
        ir["nodes"][-1:] = [
            other,
            dict(type="surface_planar", id="right", sketch="other"),
            dict(type="knit_surface", id="join", surfaces=["sheet", "right"], knit_tolerance=1e-5),
        ]
        other["profile"][0]["cx"] = 0.060001
        self.assertEqual(compile_sw_graph(ir).operations[-1]["knit_tolerance_mm"], 0.01)
        other["profile"][0]["cx"] = 0.06002
        self.reject(ir)

    def export(self, key, **data):
        return normalize_creo_ir_source(
            {
                "features": [
                    dict(
                        feat_id=1,
                        feat_type_name="PRO_FEAT_DATUM_SURF",
                        elemtree_feature_form=1024,
                        section=_rect_section([0, 0, 0], 40, 20),
                    ),
                    {"feat_id": 2, key: dict(surface_feat_id=1, **data)},
                ]
            },
            schema_version="crosscad-ir/1.4",
        )

    def test_export_directions(self):
        for side, expected in (("positive", "side1"), ("negative", "side2"), ("symmetric", "both")):
            out = self.export("thicken", side=side, thickness_mm=2)
            self.assertTrue(out.ok, out.gaps)
            self.assertEqual(out.graph["nodes"][-1]["side"], expected)
            self.assertEqual(
                out.graph["nodes"][-1]["thickness"], 0.001 if expected == "both" else 0.002
            )
        for side in ("positive", "negative"):
            out = self.export("surface_cut", side=side)
            self.assertTrue(out.ok, out.gaps)
            self.assertEqual(out.graph["nodes"][-1]["side"], side)
        for sign in (False, True):
            out = self.export("surface_offset", open_sheet=True, distance_mm=5, reversed=sign)
            self.assertTrue(out.ok, out.gaps)
            node = out.graph["nodes"][-1]
            self.assertIs(node["reversed"], sign)
            self.assertNotIn("reverse", node)
        for bad in (
            dict(reverse=True),
            dict(reversed=1),
            dict(reversed=True, feature_form="PRO_THIN"),
        ):
            self.assertFalse(
                self.export("surface_offset", open_sheet=True, distance_mm=5, **bad).ok
            )
