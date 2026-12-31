"""Offline unit tests for FEAT-283 PS5 DualSense V6 part plans, oblique grips, and clearance specs."""

from __future__ import annotations

import unittest
from typing import Any

from creo_mechdog.schema import validate_operations
from examples.ps5_dualsense.v6_parts import (
    V6_FRONT_KEY_CENTERS,
    V6_PART_ORDER,
    all_v6_part_plans,
    build_oblique_grip_stations,
    v6_clearance_pairs,
    v6_focused_views,
    v6_front_key_surface_queries,
    v6_recolor_op,
    v6_white_shell_normal_pockets_ops,
)


def _walk_for_hardcoded_ids(obj: Any, path: str = "") -> list[str]:
    hits: list[str] = []
    if isinstance(obj, dict):
        for key, val in obj.items():
            cur = f"{path}.{key}" if path else key
            if key in ("edge_id", "quilt_id") and isinstance(val, int):
                hits.append(f"{cur}={val}")
            elif (
                key in ("edge_ids", "quilt_ids")
                and isinstance(val, list)
                and any(isinstance(x, int) for x in val)
            ):
                hits.append(f"{cur}={val}")
            else:
                hits.extend(_walk_for_hardcoded_ids(val, cur))
    elif isinstance(obj, list):
        for idx, item in enumerate(obj):
            hits.extend(_walk_for_hardcoded_ids(item, f"{path}[{idx}]"))
    return hits


class TestPs5V6Plans(unittest.TestCase):
    def test_oblique_grip_stations_are_isoparametric_and_non_parallel(self) -> None:
        stations, root_tip, grip_tip, report = build_oblique_grip_stations(sample_count=20)
        self.assertEqual(len(stations), 5)
        self.assertEqual(report["sample_count"], 20)
        self.assertGreater(report["max_adjacent_tilt_deg"], 5.0)
        self.assertEqual(len(root_tip), 3)
        self.assertEqual(len(grip_tip), 3)
        for tag, frame, top, bot in stations:
            self.assertEqual(len(top), 11, msg=tag)
            self.assertEqual(len(bot), 11, msg=tag)
            self.assertEqual(top[0], bot[0], msg=tag)
            self.assertEqual(top[-1], bot[-1], msg=tag)
            self.assertEqual(set(frame.to_sketch_plane()), {"origin", "u_axis", "v_axis"})

    def test_all_23_part_plans_validate_and_have_zero_hardcoded_topology_ids(self) -> None:
        plans = all_v6_part_plans()
        self.assertEqual(list(plans.keys()), V6_PART_ORDER)
        self.assertEqual(len(plans), 23)
        for part_name, stages in plans.items():
            for stage_idx, ops in enumerate(stages):
                with self.subTest(part=part_name, stage=stage_idx):
                    validate_operations(ops)
                    self.assertEqual(_walk_for_hardcoded_ids(ops), [])

        # Also validate Stage 3 normal-frame pockets with synthetic orthonormal frames
        synthetic_frames = [
            {
                "point_mm": [cx, cy, 16.0],
                "tangent_u": [1.0, 0.0, 0.0],
                "tangent_v": [0.0, 1.0, 0.0],
                "normal": [0.0, 0.0, 1.0],
            }
            for _, cx, cy in V6_FRONT_KEY_CENTERS
        ]
        pocket_ops = v6_white_shell_normal_pockets_ops(synthetic_frames)
        validate_operations(pocket_ops)
        self.assertEqual(_walk_for_hardcoded_ids(pocket_ops), [])

    def test_recolor_clearance_and_focused_views_contracts(self) -> None:
        recolor = v6_recolor_op()
        validate_operations([recolor])
        covered = sum(recolor["families"].values(), [])
        self.assertEqual(set(covered), set(V6_PART_ORDER))
        self.assertEqual(
            set(recolor["materials"].values()),
            {"satin", "piano_black", "matte", "translucent", "emissive"},
        )

        queries = v6_front_key_surface_queries()
        self.assertEqual(len(queries), 10)

        pairs = v6_clearance_pairs()
        self.assertGreaterEqual(len(pairs), 20)
        for row in pairs:
            self.assertIn(row["a"], V6_PART_ORDER)
            self.assertIn(row["b"], V6_PART_ORDER)
            self.assertLess(row["min_ok_mm"], row["max_ok_mm"])

        views = v6_focused_views()
        self.assertEqual(
            set(views.keys()), {"iso", "front", "right", "action_dpad", "grip_shoulder"}
        )
        for opts in views.values():
            self.assertEqual(opts["display_style"], "shaded_with_reflection")
            self.assertIn("focus_box_mm", opts)


if __name__ == "__main__":
    unittest.main()
