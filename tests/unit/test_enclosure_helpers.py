"""Unit tests for FEAT-298 reusable enclosure & directional D-pad helpers."""

from __future__ import annotations

import math
import unittest

from creo_mechdog.enclosure_helpers import (
    directional_arrow_finish_op,
    directional_arrow_key_ops,
    directional_arrow_outline_2d,
    directional_arrow_pocket_entities,
    exploded_assembly_ops,
    screw_boss_ops,
)
from creo_mechdog.schema import validate_operations


def _signed_area(pts: list[list[float]]) -> float:
    n = len(pts)
    return 0.5 * sum(
        pts[i][0] * pts[(i + 1) % n][1] - pts[(i + 1) % n][0] * pts[i][1] for i in range(n)
    )


def _min_dist_between_polygons(a: list[list[float]], b: list[list[float]]) -> float:
    best = float("inf")
    for p in a:
        for q in b:
            best = min(best, math.hypot(p[0] - q[0], p[1] - q[1]))
    return best


class EnclosureHelpersTest(unittest.TestCase):
    def test_screw_boss_ops_up_and_down_with_gussets_and_pilot(self) -> None:
        up = screw_boss_ops(
            "lb",
            [[-40.0, 20.0], [40.0, 20.0]],
            base_z=-12.0,
            top_z=-0.1,
            outer_radius_mm=2.8,
            pilot_radius_mm=1.2,
            pilot_depth_mm=8.0,
            gusset_count=2,
            gusset_length_mm=1.8,
            gusset_thickness_mm=1.0,
        )
        validate_operations(up)
        self.assertEqual(up[1]["direction"], "positive")
        self.assertEqual(up[-1]["direction"], "negative")

        down = screw_boss_ops(
            "ub",
            [[-40.0, 20.0]],
            base_z=14.0,
            top_z=2.1,
            outer_radius_mm=2.6,
            pilot_radius_mm=1.1,
        )
        validate_operations(down)
        self.assertEqual(down[1]["direction"], "negative")
        self.assertEqual(down[-1]["direction"], "positive")

    def test_screw_boss_validation_rejects_bad_geometry(self) -> None:
        with self.assertRaises(ValueError):
            screw_boss_ops("b", [], base_z=0.0, top_z=5.0, outer_radius_mm=2.0)
        with self.assertRaises(ValueError):
            screw_boss_ops(
                "b", [[0.0, 0.0]], base_z=0.0, top_z=5.0, outer_radius_mm=2.0, pilot_radius_mm=2.5
            )
        with self.assertRaises(ValueError):
            screw_boss_ops(
                "b",
                [[0.0, 0.0]],
                base_z=0.0,
                top_z=5.0,
                outer_radius_mm=2.0,
                pilot_radius_mm=1.0,
                pilot_depth_mm=9.0,
            )

    def test_directional_arrow_ccw_and_adjacent_pocket_web(self) -> None:
        areas = []
        for d in ("up", "down", "left", "right"):
            pts = directional_arrow_outline_2d(d)
            area = _signed_area(pts)
            self.assertGreater(area, 20.0)
            areas.append(area)
        for a in areas[1:]:
            self.assertAlmostEqual(areas[0], a, places=2)

        # Verify world-space web thickness between adjacent +0.30 mm expanded pockets >= 1.55 mm
        up_p = directional_arrow_pocket_entities("pu", "up", clearance_mm=0.30)
        rt_p = directional_arrow_pocket_entities("pr", "right", clearance_mm=0.30)
        up_world = [[e["start"][0], e["start"][1] + 5.6] for e in up_p]
        rt_world = [[e["start"][0] + 5.6, e["start"][1]] for e in rt_p]
        self.assertGreaterEqual(_min_dist_between_polygons(up_world, rt_world), 1.55)

    def test_directional_arrow_key_ops_and_c2_finish_validate(self) -> None:
        for d in ("up", "down", "left", "right"):
            ops = directional_arrow_key_ops(d)
            validate_operations(ops)
            self.assertTrue(any(op.get("label") == "dp_sym_cut" for op in ops))
        fin = directional_arrow_finish_op()
        validate_operations([fin])
        self.assertEqual(
            fin["assignments"][1]["target"]["surface_selector"]["feature"], "dp_sym_cut"
        )

    def test_exploded_assembly_ops_shifts_z_only_without_mutating_input(self) -> None:
        base = [
            {
                "op": "assemble_component",
                "label": "upper",
                "source_model_id": "a",
                "placement": "fixed",
            },
            {
                "op": "assemble_component",
                "label": "key",
                "source_model_id": "b",
                "placement": "fixed",
                "translation": [1.0, 2.0, 3.0],
                "rotation_matrix": [[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]],
            },
            {"op": "recolor_assembly", "palette": {}, "families": {}, "materials": {}},
        ]
        exp = exploded_assembly_ops(base, {"upper": 30.0, "key": 52.0})
        self.assertNotIn("translation", base[0])
        self.assertEqual(base[1]["translation"], [1.0, 2.0, 3.0])
        self.assertEqual(exp[0]["translation"], [0.0, 0.0, 30.0])
        self.assertEqual(exp[1]["translation"], [1.0, 2.0, 55.0])
        self.assertEqual(exp[1]["rotation_matrix"], base[1]["rotation_matrix"])


if __name__ == "__main__":
    unittest.main()
