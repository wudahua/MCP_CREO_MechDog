"""Unit tests for FEAT-283 oblique section resampling and anti-twist alignment."""

from __future__ import annotations

import json
import math
import unittest
from pathlib import Path

from creo_mechdog.section_rebuild import (
    align_oblique_sections_3d,
    make_oblique_frame,
    normalize_section_winding,
    periodic_bspline_from_rebuilt_section,
    resample_closed_section_arc_length,
    signed_area_2d,
    split_section_for_panel_loft,
    validate_oblique_frame_sequence,
)


def _ellipse(
    a: float, b: float, n: int, *, phase: float = 0.0, ccw: bool = True
) -> list[list[float]]:
    sign = 1.0 if ccw else -1.0
    return [
        [
            a * math.cos(phase + sign * 2.0 * math.pi * i / n),
            b * math.sin(phase + sign * 2.0 * math.pi * i / n),
        ]
        for i in range(n)
    ]


class TestSectionRebuild(unittest.TestCase):
    def test_resample_uniform_arc_length_and_ccw_winding(self) -> None:
        cw_ellipse = _ellipse(19.0, 15.0, 13, phase=1.1, ccw=False)
        self.assertLess(signed_area_2d(cw_ellipse), 0.0)

        rebuilt = resample_closed_section_arc_length(cw_ellipse, count=20)
        self.assertEqual(len(rebuilt), 20)
        self.assertGreater(signed_area_2d(rebuilt), 0.0)
        # Index 0 aligned with +u
        self.assertGreater(rebuilt[0][0], 17.5)
        self.assertAlmostEqual(rebuilt[0][1], 0.0, delta=3.0)

        # Edge lengths should be nearly uniform (arc-length parameterization)
        segs = [
            math.hypot(
                rebuilt[(i + 1) % 20][0] - rebuilt[i][0], rebuilt[(i + 1) % 20][1] - rebuilt[i][1]
            )
            for i in range(20)
        ]
        self.assertLess(max(segs) - min(segs), 0.35)

    def test_fail_closed_on_degenerate_and_self_intersecting(self) -> None:
        with self.assertRaisesRegex(ValueError, "OBLIQUE_SECTION_ZERO_AREA"):
            normalize_section_winding([[0, 0], [5, 0], [10, 0], [15, 0]])

        bowtie = [[0, 0], [10, 10], [10, 0], [0, 10]]
        with self.assertRaisesRegex(ValueError, "OBLIQUE_SECTION_SELF_INTERSECTING"):
            normalize_section_winding(bowtie)

    def test_oblique_frame_validation_and_flip_rejection(self) -> None:
        f0 = make_oblique_frame([0, 0, 0], [0, -1, 0])
        f1 = make_oblique_frame([0, -20, -10], [0, -0.8, -0.6])
        report = validate_oblique_frame_sequence([f0, f1])
        self.assertEqual(report["frame_count"], 2)
        self.assertGreater(report["min_origin_spacing_mm"], 20.0)
        self.assertGreater(report["max_adjacent_tilt_deg"], 30.0)

        f_flip = make_oblique_frame([0, -30, -15], [0, 1, 0])
        with self.assertRaisesRegex(ValueError, "OBLIQUE_FRAME_NORMAL_FLIP"):
            validate_oblique_frame_sequence([f0, f_flip])

        f_dup = make_oblique_frame([0, 0, 0.01], [0, -1, 0])
        with self.assertRaisesRegex(ValueError, "OBLIQUE_FRAME_COINCIDENT"):
            validate_oblique_frame_sequence([f0, f_dup])

    def test_align_ps5_reference_grip_sections_removes_phase_twist(self) -> None:
        ref = json.loads(
            Path("examples/ps5_dualsense/reference_geometry.json").read_text(encoding="utf-8")
        )
        frames = [
            make_oblique_frame(s["origin_mm"], s["normal"], u_hint=s["major_axis_dir"])
            for s in ref["grip"]["sections"]
        ]
        # Deliberately scramble phases and winding directions across P0, P1, P2
        raw_sections = [
            _ellipse(19.0, 15.0, 17, phase=0.0, ccw=True),
            _ellipse(17.0, 14.0, 23, phase=2.4, ccw=False),
            _ellipse(12.0, 10.0, 15, phase=-1.9, ccw=False),
        ]
        aligned, meta = align_oblique_sections_3d(frames, raw_sections, count=20)
        self.assertEqual(len(aligned), 3)
        self.assertEqual(meta["sample_count"], 20)
        # All aligned sections should start near +u (x > 0, |y| small)
        for sec in aligned:
            self.assertEqual(len(sec), 20)
            self.assertGreater(sec[0][0], 10.0)
            self.assertLess(abs(sec[0][1]), 3.5)

        top, bot = split_section_for_panel_loft(aligned[0])
        self.assertEqual(len(top), 11)
        self.assertEqual(len(bot), 11)
        self.assertEqual(top[0], bot[0])
        self.assertEqual(top[-1], bot[-1])

        ent = periodic_bspline_from_rebuilt_section("c0", aligned[0], compensate_cubic_shrink=True)
        self.assertEqual(ent["type"], "b_spline")
        self.assertTrue(ent["periodic"])
        self.assertEqual(len(ent["control_points"]), 20)
        self.assertEqual(len(ent["knots"]), 21)


if __name__ == "__main__":
    unittest.main()
