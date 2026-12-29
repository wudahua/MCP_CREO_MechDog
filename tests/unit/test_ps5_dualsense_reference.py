"""FEAT-270: executable checks for the PS5 DualSense reference geometry."""

from __future__ import annotations

import json
import math
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
REFERENCE = ROOT / "examples" / "ps5_dualsense" / "reference_geometry.json"


class DualSenseReferenceGeometryTests(unittest.TestCase):
    def _load(self) -> dict:
        self.assertTrue(REFERENCE.is_file(), "reference_geometry.json is missing")
        return json.loads(REFERENCE.read_text(encoding="utf-8"))

    def test_grip_sections_have_orthonormal_frames_and_semi_axes(self):
        data = self._load()
        sections = data["grip"]["sections"]
        self.assertEqual([section["id"] for section in sections], ["P0", "P1", "P2"])
        self.assertEqual(
            [(section["semi_major_mm"], section["semi_minor_mm"]) for section in sections],
            [(19.0, 15.0), (17.0, 14.0), (12.0, 10.0)],
        )
        for section in sections:
            with self.subTest(section=section["id"]):
                normal = section["normal"]
                major = section["major_axis_dir"]
                minor = section["minor_axis_dir"]
                for vector in (normal, major, minor):
                    self.assertAlmostEqual(
                        math.sqrt(sum(value * value for value in vector)), 1.0, places=10
                    )
                self.assertAlmostEqual(sum(a * b for a, b in zip(normal, major)), 0.0, places=10)
                self.assertAlmostEqual(sum(a * b for a, b in zip(normal, minor)), 0.0, places=10)
                self.assertAlmostEqual(sum(a * b for a, b in zip(major, minor)), 0.0, places=10)

    def test_core_driver_safe_ranges_are_explicit(self):
        data = self._load()
        drivers = {driver["id"]: driver for driver in data["parameter_edit_acceptance"]["drivers"]}
        expected = {
            "overall_width_mm": (160.0, 155.0, 165.0),
            "grip_tip_drop_mm": (38.0, 34.0, 42.0),
            "joystick_center_distance_mm": (42.0, 40.0, 44.0),
        }
        for name, values in expected.items():
            with self.subTest(driver=name):
                self.assertEqual(
                    (
                        drivers[name]["nominal"],
                        drivers[name]["safe_range"][0],
                        drivers[name]["safe_range"][1],
                    ),
                    values,
                )

    def test_right_half_and_joystick_mirror_are_unambiguous(self):
        data = self._load()
        self.assertEqual(data["conventions"]["half_model"], "right")
        self.assertEqual(data["conventions"]["symmetry_plane"], {"axis": "X", "value_mm": 0.0})
        joystick = data["features"]["joystick"]
        right = joystick["right_center_mm"]
        left = joystick["mirrored_center_mm"]
        self.assertEqual(right, [21.0, -4.0, 14.0])
        self.assertEqual(left, [-21.0, -4.0, 14.0])
        self.assertEqual(right[0] - left[0], 42.0)


if __name__ == "__main__":
    unittest.main()
