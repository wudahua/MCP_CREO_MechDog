"""Unit tests for FEAT-138: BSpline through_points, Polygon primitive, and rotated Ellipse."""

from __future__ import annotations

import math
import unittest

from pydantic import ValidationError

from creo_mechdog.plan_mirror import _mirror_entity
from creo_mechdog.schema import BSpline, Ellipse, Polygon, SketchOp, validate_operations
from creo_mechdog.sketch_primitives import (
    evaluate_bspline,
    expand_entity_list,
    interpolate_bspline_through_points,
)


class TestBSplineThroughPoints(unittest.TestCase):
    def test_cubic_interpolation_hits_every_point_including_81_point_curve(self) -> None:
        # 81-point blade-like curve (mirrors Wind-Strandbeest P12 N01 scale)
        pts = [
            [
                -75.0 + 150.0 * (i / 80.0),
                40.0 + 480.0 * (i / 80.0) + 18.0 * math.sin(math.pi * i / 40.0),
            ]
            for i in range(81)
        ]
        ctrl, knots = interpolate_bspline_through_points(pts, degree=3)
        self.assertEqual(len(ctrl), 81)
        self.assertEqual(len(knots), 81 + 3 + 1)

        chords = [math.sqrt(math.dist(pts[i], pts[i + 1])) for i in range(len(pts) - 1)]
        total = sum(chords)
        params = [0.0]
        acc = 0.0
        for seg in chords[:-1]:
            acc += seg
            params.append(acc / total)
        params.append(1.0)

        max_err = max(
            math.dist(evaluate_bspline(ctrl, knots, 3, u), q) for u, q in zip(params, pts)
        )
        self.assertLess(max_err, 1e-9)

    def test_schema_normalizes_through_points_and_excludes_from_dump(self) -> None:
        pts = [[0.0, 0.0], [10.0, 12.0], [25.0, 8.0], [40.0, 0.0]]
        ent = BSpline(type="b_spline", name="s1", through_points=pts)
        self.assertEqual(ent.degree, 3)
        self.assertIsNotNone(ent.control_points)
        self.assertIsNotNone(ent.knots)
        dumped = ent.model_dump()
        self.assertNotIn("through_points", dumped)
        self.assertEqual(len(dumped["control_points"]), 4)
        self.assertAlmostEqual(dumped["control_points"][0][0], 0.0, places=9)
        self.assertAlmostEqual(dumped["control_points"][-1][0], 40.0, places=9)

    def test_default_degree_clamps_for_two_or_three_through_points(self) -> None:
        e2 = BSpline(type="b_spline", name="s2", through_points=[[0.0, 0.0], [10.0, 5.0]])
        self.assertEqual(e2.degree, 1)
        e3 = BSpline(
            type="b_spline", name="s3", through_points=[[0.0, 0.0], [5.0, 4.0], [10.0, 0.0]]
        )
        self.assertEqual(e3.degree, 2)

    def test_rejects_conflicting_or_invalid_through_points(self) -> None:
        with self.assertRaises(ValidationError):
            BSpline(
                type="b_spline",
                name="bad1",
                control_points=[[0, 0], [1, 1], [2, 0], [3, 1]],
                through_points=[[0, 0], [1, 1], [2, 0], [3, 1]],
            )
        with self.assertRaises(ValidationError):
            BSpline(
                type="b_spline",
                name="bad2",
                through_points=[[0, 0], [1, 1], [2, 0], [3, 1]],
                knots=[0, 0, 0, 0, 1, 1, 1, 1],
            )
        with self.assertRaises(ValidationError):
            BSpline(type="b_spline", name="bad3", degree=3, through_points=[[0, 0], [1, 1], [2, 0]])
        with self.assertRaises(ValidationError):
            BSpline(type="b_spline", name="bad4")

    def test_through_points_bspline_works_in_coordinate_sketch(self) -> None:
        op = SketchOp(
            op="sketch",
            label="sk_interp",
            plane="XY",
            dimensioning="coordinates",
            entities=[
                {
                    "type": "b_spline",
                    "name": "top_curve",
                    "through_points": [[0, 0], [10, 8], [20, 10], [30, 6], [40, 0]],
                },
                {"type": "line", "name": "base", "start": [40, 0], "end": [0, 0]},
            ],
        )
        self.assertEqual(len(op.entities), 2)


class TestPolygonPrimitive(unittest.TestCase):
    def test_inscribed_and_circumscribed_hexagon_expansion(self) -> None:
        # Circumscribed (inscribed=False): radius=8 -> across-flats=16 (M10 hex nut)
        ops = validate_operations(
            [
                {
                    "op": "sketch",
                    "label": "sk_hex",
                    "plane": "XY",
                    "dimensioning": "coordinates",
                    "entities": [
                        {
                            "type": "polygon",
                            "name": "hex1",
                            "center": [0.0, 0.0],
                            "radius": 8.0,
                            "sides": 6,
                            "inscribed": False,
                            "rotation_deg": 0.0,
                        }
                    ],
                }
            ]
        )
        ents = ops[0]["entities"]
        self.assertEqual(len(ents), 6)
        self.assertTrue(all(e["type"] == "line" for e in ents))
        for i, edge in enumerate(ents):
            self.assertEqual(edge["name"], f"hex1_{i}")
            mid = [
                0.5 * (edge["start"][0] + edge["end"][0]),
                0.5 * (edge["start"][1] + edge["end"][1]),
            ]
            # Distance from center to every edge midpoint equals apothem = 8.0 mm
            self.assertAlmostEqual(math.hypot(mid[0], mid[1]), 8.0, places=9)
            # Closed chain
            next_edge = ents[(i + 1) % 6]
            self.assertLess(math.dist(edge["end"], next_edge["start"]), 1e-12)

    def test_inscribed_square_side_length(self) -> None:
        p = Polygon(type="polygon", name="sq", center=[5.0, -3.0], radius=10.0, sides=4)
        expanded = expand_entity_list([p.model_dump()])
        self.assertEqual(len(expanded), 4)
        for edge in expanded:
            self.assertAlmostEqual(
                math.dist(edge["start"], edge["end"]), 10.0 * math.sqrt(2.0), places=9
            )

    def test_polygon_validation_rejects_bad_sides(self) -> None:
        with self.assertRaises(ValidationError):
            Polygon(type="polygon", name="p2", center=[0, 0], radius=5, sides=2)
        with self.assertRaises(ValidationError):
            Polygon(type="polygon", name="p65", center=[0, 0], radius=5, sides=65)

    def test_polygon_mirror(self) -> None:
        mirrored = _mirror_entity(
            {
                "type": "polygon",
                "name": "hex",
                "center": [10.0, 5.0],
                "radius": 8.0,
                "sides": 6,
                "rotation_deg": 30.0,
            },
            flip_u=True,
            flip_v=False,
        )
        self.assertEqual(mirrored["center"], [-10.0, 5.0])
        self.assertAlmostEqual(mirrored["rotation_deg"], 150.0, places=9)


class TestRotatedEllipse(unittest.TestCase):
    def test_zero_rotation_stays_native_ellipse_without_extra_field(self) -> None:
        ops = validate_operations(
            [
                {
                    "op": "sketch",
                    "label": "sk_ell0",
                    "plane": "XY",
                    "entities": [
                        {
                            "type": "ellipse",
                            "name": "e0",
                            "center": [1.0, 2.0],
                            "x_radius": 20.0,
                            "y_radius": 10.0,
                        }
                    ],
                }
            ]
        )
        ents = ops[0]["entities"]
        self.assertEqual(len(ents), 1)
        self.assertEqual(ents[0]["type"], "ellipse")
        self.assertNotIn("rotation_deg", ents[0])

    def test_rotated_ellipse_expands_to_four_cubic_nurbs_arcs(self) -> None:
        cx, cy, a, b, rot = 5.0, -3.0, 20.0, 10.0, 30.0
        ops = validate_operations(
            [
                {
                    "op": "sketch",
                    "label": "sk_ell30",
                    "plane": "XY",
                    "dimensioning": "coordinates",
                    "entities": [
                        {
                            "type": "ellipse",
                            "name": "e30",
                            "center": [cx, cy],
                            "x_radius": a,
                            "y_radius": b,
                            "rotation_deg": rot,
                        }
                    ],
                }
            ]
        )
        ents = ops[0]["entities"]
        self.assertEqual(len(ents), 4)
        cos_t = math.cos(math.radians(-rot))
        sin_t = math.sin(math.radians(-rot))
        for idx, arc in enumerate(ents):
            self.assertEqual(arc["type"], "b_spline")
            self.assertEqual(arc["name"], f"e30_{idx}")
            self.assertEqual(arc["degree"], 3)
            self.assertNotIn("weights", arc)
            # Check closure between consecutive quarter-arcs
            nxt = ents[(idx + 1) % 4]
            self.assertLess(math.dist(arc["control_points"][-1], nxt["control_points"][0]), 1e-12)
            # Every sampled point lies on the rotated ellipse within 1e-4
            for step in range(21):
                x, y = evaluate_bspline(arc["control_points"], arc["knots"], 3, step / 20.0)
                dx, dy = x - cx, y - cy
                lx = dx * cos_t - dy * sin_t
                ly = dx * sin_t + dy * cos_t
                self.assertAlmostEqual((lx / a) ** 2 + (ly / b) ** 2, 1.0, places=4)

    def test_ellipse_rejects_non_finite_rotation(self) -> None:
        with self.assertRaises(ValidationError):
            Ellipse(
                type="ellipse",
                name="ebad",
                center=[0, 0],
                x_radius=10,
                y_radius=5,
                rotation_deg=float("nan"),
            )


if __name__ == "__main__":
    unittest.main()
