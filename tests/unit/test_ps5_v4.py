"""Offline validation tests for FEAT-275 PS5 DualSense V4 product-level 23-part appearance plans."""

from __future__ import annotations

import importlib.util
import unittest
from pathlib import Path
from typing import Any

from creo_mechdog import recipe_loader
from creo_mechdog.schema import validate_operations

ROOT = Path(__file__).resolve().parents[2]
V4_PARTS_PATH = ROOT / "examples" / "ps5_dualsense" / "v4_parts.py"


def _load_v4_parts() -> Any:
    spec = importlib.util.spec_from_file_location("ps5_v4_parts", V4_PARTS_PATH)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _find_hardcoded_topology_ids(obj: Any, path: str = "") -> list[str]:
    hits: list[str] = []
    if isinstance(obj, dict):
        kind = obj.get("kind")
        if kind in {"edge", "quilt", "surface", "face"} and isinstance(obj.get("id"), int):
            hits.append(f"{path}:{kind}={obj['id']}")
        for key in ("edge_id", "quilt_id", "surface_id", "face_id"):
            if isinstance(obj.get(key), int):
                hits.append(f"{path}.{key}={obj[key]}")
        for k, v in obj.items():
            hits.extend(_find_hardcoded_topology_ids(v, f"{path}.{k}" if path else str(k)))
    elif isinstance(obj, list):
        for idx, item in enumerate(obj):
            hits.extend(_find_hardcoded_topology_ids(item, f"{path}[{idx}]"))
    return hits


class TestPs5V4ProductAppearance(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.v4 = _load_v4_parts()

    def _all_23_part_plans(self) -> dict[str, list[list[dict[str, Any]]]]:
        v4 = self.v4
        return {
            "white_shell": [
                v4.white_shell_base_ops(),
                v4.white_shell_mirror_solid_dome_ops(),
                v4.white_shell_dual_tone_carve_ops(),
                v4.white_shell_front_features_ops(),
            ],
            "black_core": [
                v4.black_core_base_ops(),
                v4.black_core_finish_ops(),
            ],
            "l1_bumper": [v4.bumper_ops(-1)],
            "r1_bumper": [v4.bumper_ops(1)],
            "l2_trigger": [v4.trigger_ops(-1)],
            "r2_trigger": [v4.trigger_ops(1)],
            "touchpad": [v4.touchpad_ops()],
            "lightbar_l": [v4.lightbar_ops(-1)],
            "lightbar_r": [v4.lightbar_ops(1)],
            "stick_l": [v4.thumbstick_ops(-21.0, -7.5)],
            "stick_r": [v4.thumbstick_ops(21.0, -7.5)],
            "btn_tri": [v4.action_button_ops(44.5, 19.5, 20.6)],
            "btn_cir": [v4.action_button_ops(52.5, 11.5, 20.2)],
            "btn_crs": [v4.action_button_ops(44.5, 3.5, 20.6)],
            "btn_sqr": [v4.action_button_ops(36.5, 11.5, 20.8)],
            "dpad_up": [v4.dpad_key_ops("up")],
            "dpad_down": [v4.dpad_key_ops("down")],
            "dpad_left": [v4.dpad_key_ops("left")],
            "dpad_right": [v4.dpad_key_ops("right")],
            "btn_create": [v4.small_pill_key_ops(-32.0, 26.5, 2.4, 5.2, 16.0, 21.0)],
            "btn_options": [v4.small_pill_key_ops(32.0, 26.5, 2.4, 5.2, 16.0, 21.0)],
            "btn_ps": [v4.small_pill_key_ops(0.0, -8.5, 7.2, 5.2, 12.0, 17.8)],
            "btn_mute": [v4.small_pill_key_ops(0.0, -14.2, 5.4, 1.8, 12.0, 17.0)],
        }

    def test_all_23_parts_validate_and_have_zero_hardcoded_topology_ids(self) -> None:
        plans = self._all_23_part_plans()
        self.assertEqual(len(plans), 23)
        for part_name, stages in plans.items():
            for stage_idx, ops in enumerate(stages):
                with self.subTest(part=part_name, stage=stage_idx):
                    self.assertTrue(ops, f"{part_name} stage {stage_idx} must not be empty")
                    validated = validate_operations(ops)
                    self.assertEqual(len(validated), len(ops))
                    hardcoded = _find_hardcoded_topology_ids(ops)
                    self.assertEqual(
                        hardcoded, [], f"Hardcoded topology IDs in {part_name}: {hardcoded}"
                    )

    def test_white_shell_and_black_core_use_revolved_domes_and_quilt_aliases(self) -> None:
        white_stage2 = self.v4.white_shell_mirror_solid_dome_ops()
        black_stage2 = self.v4.black_core_finish_ops()
        self.assertIn("dome_r", {op["label"] for op in white_stage2 if op.get("op") == "revolve"})
        self.assertIn("dome_l", {op["label"] for op in white_stage2 if op.get("op") == "revolve"})
        self.assertIn("cdome_r", {op["label"] for op in black_stage2 if op.get("op") == "revolve"})
        self.assertIn("cdome_l", {op["label"] for op in black_stage2 if op.get("op") == "revolve"})
        self.assertIn("usbc_cut", {op["label"] for op in black_stage2})
        self.assertIn("spk_holes", {op["label"] for op in black_stage2})

    def test_consumer_electronics_recipe_is_registered(self) -> None:
        listing = recipe_loader.list_recipes()
        topics = {item["topic"] for item in listing["recipes"]}
        self.assertIn("consumer_electronics_product_assembly", topics)
        detail = recipe_loader.get_recipe("consumer_electronics_product_assembly")
        self.assertIn("ProFit", detail["content_markdown"])
        self.assertIn("revolve", detail["content_markdown"])


if __name__ == "__main__":
    unittest.main()
