"""Unit tests for FEAT-298 PS5 DualSense V8 thin-wall enclosure & directional D-pad."""

from __future__ import annotations

import math
import unittest
from pathlib import Path
from typing import Any

from creo_mechdog.schema import validate_operations
from examples.ps5_dualsense.v8_parts import (
    V8_BOSS_POSITIONS_XY,
    V8_C2_BICOLOR_PARTS,
    V8_EXPLODED_Z_OFFSETS,
    V8_FRONT_KEY_CENTERS,
    V8_PART_ORDER,
    V8_PARTING_HALF_GAP_MM,
    all_v8_part_plans,
    v8_assembly_stages,
    v8_clearance_pairs,
    v8_exploded_assembly_stages,
    v8_exploded_views,
    v8_focused_views,
    v8_front_key_surface_queries,
    v8_recolor_op,
    v8_upper_shell_normal_pockets_ops,
)


def _walk_hardcoded_ids(obj: Any, path: str = "") -> list[str]:
    hits: list[str] = []
    if isinstance(obj, dict):
        kind = obj.get("kind")
        if kind in ("edge", "quilt") and isinstance(obj.get("id"), int):
            hits.append(f"{path}:{kind}={obj['id']}")
        for k, v in obj.items():
            hits.extend(_walk_hardcoded_ids(v, f"{path}.{k}"))
    elif isinstance(obj, list):
        for i, item in enumerate(obj):
            hits.extend(_walk_hardcoded_ids(item, f"{path}[{i}]"))
    return hits


class Feat298V8Test(unittest.TestCase):
    def test_all_26_part_plans_validate_and_have_zero_hardcoded_ids(self) -> None:
        plans = all_v8_part_plans()
        self.assertEqual(len(plans), 26)
        self.assertEqual(set(plans.keys()), set(V8_PART_ORDER))
        for name, stages in plans.items():
            self.assertGreaterEqual(len(stages), 1, name)
            for idx, st in enumerate(stages):
                validate_operations(st)
                bad = _walk_hardcoded_ids(st, f"{name}[{idx}]")
                self.assertEqual(bad, [], f"Hardcoded IDs found in {name}[{idx}]: {bad}")

    def test_dpad_pockets_match_pentagon_clearance_and_web(self) -> None:
        fake_frames = [
            {
                "hit": True,
                "point_mm": [cx, cy, 18.0],
                "tangent_u": [1.0, 0.0, 0.0],
                "tangent_v": [0.0, 1.0, 0.0],
                "normal": [0.0, 0.0, 1.0],
            }
            for _, cx, cy in V8_FRONT_KEY_CENTERS
        ]
        ops = v8_upper_shell_normal_pockets_ops(fake_frames)
        validate_operations(ops)
        self.assertEqual(len(v8_front_key_surface_queries()), 10)
        # 4 D-pad pockets are 8-vertex tapered pentagon loops (indices 4..7 -> sketches at 8,10,12,14)
        for idx in (4, 5, 6, 7):
            sk = ops[idx * 2]
            self.assertEqual(len(sk["entities"]), 8, sk["label"])
        # Check cross center radius = 5.6 mm around (-39.0, 8.0)
        d_map = {n: (cx, cy) for n, cx, cy in V8_FRONT_KEY_CENTERS if n.startswith("dpad_")}
        for n, (cx, cy) in d_map.items():
            self.assertAlmostEqual(math.hypot(cx + 39.0, cy - 8.0), 5.6, places=4, msg=n)

    def test_c2_bicolor_parts_excluded_from_recolor_assembly(self) -> None:
        self.assertEqual(len(V8_C2_BICOLOR_PARTS), 9)
        rec = v8_recolor_op()
        painted = {lbl for members in rec["families"].values() for lbl in members}
        self.assertEqual(painted & V8_C2_BICOLOR_PARTS, set())
        self.assertEqual(painted | V8_C2_BICOLOR_PARTS, set(V8_PART_ORDER))
        self.assertIn("touchpad", rec["families"]["v8_white"])
        self.assertIn("main_pcb", rec["families"]["v8b_pcb"])

    def test_assembly_and_exploded_stages_preserve_c2_order_and_monotonic_z(self) -> None:
        parts = {n: f"m_{i}" for i, n in enumerate(V8_PART_ORDER)}
        fake_frames = [
            {
                "hit": True,
                "point_mm": [cx, cy, 18.0],
                "tangent_u": [1.0, 0.0, 0.0],
                "tangent_v": [0.0, 1.0, 0.0],
                "normal": [0.0, 0.0, 1.0],
            }
            for _, cx, cy in V8_FRONT_KEY_CENTERS
        ]
        asm = v8_assembly_stages(parts, fake_frames)
        self.assertEqual(len(asm), 3)
        self.assertEqual(len(asm[0]), 17)
        self.assertEqual(len(asm[2]), 9)
        self.assertEqual({op["label"] for op in asm[2]}, V8_C2_BICOLOR_PARTS)

        exp = v8_exploded_assembly_stages(parts, fake_frames)
        self.assertEqual(len(exp[0]), 17)
        self.assertEqual(len(exp[2]), 9)
        self.assertGreater(V8_EXPLODED_Z_OFFSETS["dpad_up"], V8_EXPLODED_Z_OFFSETS["upper_shell"])
        self.assertGreater(
            V8_EXPLODED_Z_OFFSETS["upper_shell"], V8_EXPLODED_Z_OFFSETS["black_chin"]
        )
        self.assertGreater(V8_EXPLODED_Z_OFFSETS["black_chin"], V8_EXPLODED_Z_OFFSETS["main_pcb"])
        self.assertGreater(V8_EXPLODED_Z_OFFSETS["main_pcb"], V8_EXPLODED_Z_OFFSETS["battery_pack"])
        self.assertGreater(
            V8_EXPLODED_Z_OFFSETS["battery_pack"], V8_EXPLODED_Z_OFFSETS["lower_shell"]
        )

    def test_clearance_matrix_views_and_boss_symmetry(self) -> None:
        pairs = v8_clearance_pairs()
        self.assertEqual(len(pairs), 30)
        self.assertAlmostEqual(V8_PARTING_HALF_GAP_MM * 2.0, 0.30, places=6)
        self.assertEqual(len(V8_BOSS_POSITIONS_XY), 4)
        self.assertEqual(len(v8_focused_views()), 6)
        self.assertEqual(len(v8_exploded_views()), 2)
        # Ensure previous versions remain untouched on disk
        for fn in ("v6_parts.py", "v61_parts.py", "v62_parts.py", "v7_parts.py"):
            self.assertTrue((Path("examples/ps5_dualsense") / fn).is_file(), fn)


if __name__ == "__main__":
    unittest.main()
