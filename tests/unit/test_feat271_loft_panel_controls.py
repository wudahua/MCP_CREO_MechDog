"""FEAT-271 private resident panel probes. No recorded UI action is replayed."""

import unittest
from copy import deepcopy
from pathlib import Path

from creo_mechdog.schema import validate_operations
from tools.live_tests.test_feat271_loft_panel_controls import (
    check_boundary,
    check_cancel,
    compare,
    panel,
    sessions,
    witness,
)


def sample(paired):
    features = [
        dict(id=i, parent_ids=[owner], dimensions=[dict(value=t)], geometry_items=[dict(type=66)])
        for i, owner, t in ((67, 40, 0.79), (69, 48, 0.50))
    ]
    features.append(dict(id=55, parent_ids=[40, 48] + ([67, 69] if paired else [])))
    for f in features:
        f.update(status=0, incomplete=False, type=1)
    return dict(
        healthy=True, features=features, quilts=[dict(area_mm2=2109.55 if paired else 2117.92)]
    )


class PanelProbe(unittest.TestCase):
    def test_recorded_actions_are_instance_specific(self):
        blocks = list(
            sessions(Path(__file__).parent / "fixtures" / "feat271_panel_controls.trail.txt")
        )
        self.assertEqual([b["done"] for b in blocks], [True, False, True, False])
        for b, instance in zip(blocks, ("1", "2", "3", "3"), strict=True):
            self.assertTrue(b["controls"])
            self.assertIn("end", b)
            picks = [line for n, line in b["ui"] if n in b["review"] and "CtrlPtsRefsTbl" in line]
            self.assertTrue(picks)
            self.assertTrue(all(f"bbl_ctrl.{instance}.0" in line for line in picks))
        self.assertEqual(sum("PHTLeft.AssyTree" in line for _, line in blocks[2]["ui"]), 2)

    def test_endpoint_is_not_an_extra_pair(self):
        self.assertEqual(check_boundary(), "LOFT_CP_FORMAT")
        op = panel()
        self.assertEqual(len(validate_operations(witness() + [op])), 5)
        op["sections"].insert(1, dict(kind="datum_point_feature", label="cp_mark0"))
        with self.assertRaisesRegex(ValueError, "point"):
            validate_operations([op])

    def test_geometry_and_references_both_required(self):
        free, paired = sample(False), sample(True)
        self.assertLess(compare(free, paired)["delta_mm2"], 0)
        for key in ("features", "quilts"):
            with self.assertRaises(ValueError):
                compare(free, {**paired, key: free[key]})
        paired["features"][1]["parent_ids"] = [40]
        with self.assertRaises(ValueError):
            compare(free, paired)

    def test_cancel_requires_original_graph_and_area(self):
        before = sample(True)
        check_cancel(before, deepcopy(before))
        for key in ("features", "quilts"):
            with self.assertRaises(ValueError):
                check_cancel(before, {**before, key: sample(False)[key]})
        after = deepcopy(before)
        after["features"].append(dict(after["features"][0], id=99))
        with self.assertRaises(ValueError):
            check_cancel(before, after)
