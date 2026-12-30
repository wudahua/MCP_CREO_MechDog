"""FEAT-271 guard, trail provenance and control dependency checks."""

import re
import unittest
from pathlib import Path

from creo_mechdog.schema import validate_operations
from tools.live_tests.test_feat271_loft_panel_auto import arcs, attach, pairs, verified_area
from tools.live_tests.test_feat271_loft_panel_controls import check_boundary, panel


class PanelAuto(unittest.TestCase):
    def test_recorded_lines_only(self):
        root = Path(__file__).resolve().parents[2]
        trail = (root / "tests/unit/fixtures/feat271_panel_controls.trail.txt").read_text(
            encoding="utf8"
        )
        source = (root / "native/panel_control_macro.h").read_text(encoding="utf8")
        recorded = set(re.sub(r"bbl_ctrl\.\d+\.0", "@", trail).splitlines())
        actions = [line.split(')"')[0] for line in source.splitlines() if line.startswith("~ ")]
        self.assertGreaterEqual(len(actions), 16)
        for action in actions:
            self.assertTrue(action.endswith(";"))
            self.assertIn(action[:-1], recorded)
            self.assertNotIn("AssyTree", action)
            self.assertNotRegex(action, r"bbl_ctrl\.\d+\.0")

    def test_scoped_request(self):
        validate_operations(arcs())
        self.assertEqual(check_boundary(), "LOFT_CP_FORMAT")
        op = panel()
        guard = dict(nonce="one", job_id="j")
        op["panel"] = guard.copy()
        req = dict(
            new=False,
            model=dict(model_id="part"),
            panel_guard=guard,
            operations=[op],
            verify_mode="save",
        )
        groups = pairs((0, 0), (1, 1))
        with self.assertRaises(RuntimeError):
            attach(req, "other", groups)
        guard["nonce"] = "two"
        with self.assertRaises(RuntimeError):
            attach(req, "part", groups)
        guard["nonce"] = "one"
        attach(req, "part", groups)
        self.assertEqual(op["panel"]["control_points"], groups)
        self.assertNotIn("control_points", op)

    def test_reloaded_dependencies(self):
        groups = pairs((0.79, 0.5))
        points = [dict(p, set=1, feature_id=i) for i, p in enumerate(groups[0], 1)]
        op = dict(feature_id=3, control_points=points, exit_observation=dict(closed=True))
        features = [
            dict(id=1, parent_ids=[10]),
            dict(id=2, parent_ids=[20]),
            dict(id=3, parent_ids=[1, 2, 10, 20]),
        ]
        result = dict(
            saved_file_reloaded_and_verified=True,
            creo_release_numeric=42,
            operations=[op],
            inspection=dict(healthy=True, quilts=[dict(area_mm2=42)], features=features),
        )
        self.assertEqual(verified_area(result, groups), 42)
        with self.assertRaises(RuntimeError):
            verified_area(result, pairs((0.5, 0.79)))
        features[-1]["parent_ids"].remove(1)
        with self.assertRaises(RuntimeError):
            verified_area(result, groups)
