"""FEAT-126 regression tests: ExtrudeOp depth_type='to_next' and depth2_type='to_next'."""

import unittest

from pydantic import ValidationError

from creo_mechdog.results.annotations import normalize_extrude_depth
from creo_mechdog.schemas.solid import ExtrudeOp


class Feat126ExtrudeToNextSchemaTests(unittest.TestCase):
    def test_depth_type_to_next_add_and_cut_accepted(self):
        add_op = ExtrudeOp(
            op="extrude", label="boss_next", sketch="sk1", mode="add", depth_type="to_next"
        )
        self.assertEqual(add_op.depth_type, "to_next")
        cut_op = ExtrudeOp(
            op="extrude",
            label="cut_next",
            sketch="sk1",
            mode="cut",
            direction="negative",
            depth_type="to_next",
        )
        self.assertEqual(cut_op.depth_type, "to_next")

    def test_depth2_type_to_next_with_blind_and_draft_accepted(self):
        op = ExtrudeOp(
            op="extrude",
            label="strut",
            sketch="sk1",
            mode="add",
            direction="negative",
            depth=15.0,
            draft_angle=-5.0,
            depth2_type="to_next",
        )
        self.assertEqual(op.depth_type, "blind")
        self.assertEqual(op.depth2_type, "to_next")
        self.assertEqual(op.draft_angle, -5.0)

    def test_invalid_to_next_and_depth2_type_combinations_rejected(self):
        cases = [
            # surface mode
            {"mode": "surface", "depth_type": "to_next"},
            {"mode": "surface", "depth2_type": "to_next"},
            # symmetric direction
            {"direction": "symmetric", "depth_type": "to_next"},
            {"direction": "symmetric", "depth2_type": "to_next"},
            # conflicting depth2 / depth2_type
            {"depth2": 10.0, "depth2_type": "to_next"},
            {"depth2_type": "blind"},
            # through_all with depth2_type
            {"mode": "cut", "depth_type": "through_all", "depth2_type": "to_next"},
        ]
        for extra in cases:
            with self.subTest(extra=extra):
                with self.assertRaises(ValidationError):
                    ExtrudeOp(op="extrude", label="bad_op", sketch="sk1", **extra)

    def test_normalize_extrude_depth_preserves_to_next_and_depth2_type(self):
        entry = normalize_extrude_depth(
            {
                "source": "feature_tree",
                "query_code": 0,
                "requested_depth_type": "to_next",
                "effective_depth_type": "to_next",
                "requested_depth2_type": "to_next",
                "effective_depth2_type": "to_next",
            }
        )
        self.assertEqual(entry["requested_depth_type"], "to_next")
        self.assertEqual(entry["effective_depth_type"], "to_next")
        self.assertEqual(entry["requested_depth2_type"], "to_next")
        self.assertEqual(entry["effective_depth2_type"], "to_next")


if __name__ == "__main__":
    unittest.main()
