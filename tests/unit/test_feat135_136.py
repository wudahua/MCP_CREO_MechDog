"""Unit tests for FEAT-135 (loft vertex/winding alignment) and FEAT-136 (edge_filter.feature)."""

from __future__ import annotations

import unittest

from pydantic import ValidationError

from creo_mechdog.geometry_selectors import validate_edge_filter
from creo_mechdog.schema import LoftOp, validate_operations


class TestFeat135LoftAlignment(unittest.TestCase):
    def test_reverse_and_shift_closed_polyline_section(self) -> None:
        ops = validate_operations(
            [
                {
                    "op": "sketch",
                    "label": "s1",
                    "plane": "XY",
                    "entities": [
                        {
                            "type": "polyline",
                            "name": "p1",
                            "points": [[0, 0], [10, 0], [10, 10], [0, 10]],
                            "closed": True,
                        }
                    ],
                },
                {
                    "op": "sketch",
                    "label": "s2",
                    "plane": "XY",
                    "offset": 20.0,
                    "entities": [
                        {
                            "type": "polyline",
                            "name": "p2",
                            "points": [[0, 0], [0, 10], [10, 10], [10, 0]],
                            "closed": True,
                        }
                    ],
                },
                {
                    "op": "loft",
                    "label": "l1",
                    "sections": ["s1", "s2"],
                    "reverse_sections": [2],
                    "start_vertex_indices": [0, 1],
                },
            ]
        )
        # Reversing [[0,0],[0,10],[10,10],[10,0]] -> [[0,0],[10,0],[10,10],[0,10]], shift 1 -> starts at [10,0]
        self.assertEqual(
            ops[1]["entities"][0]["points"],
            [[10.0, 0.0], [10.0, 10.0], [0.0, 10.0], [0.0, 0.0]],
        )

    def test_rejects_mismatched_start_vertex_indices_or_oob_reverse(self) -> None:
        with self.assertRaises(ValidationError):
            LoftOp(op="loft", label="lbad", sections=["s1", "s2"], start_vertex_indices=[0])
        with self.assertRaises(ValidationError):
            LoftOp(op="loft", label="lbad2", sections=["s1", "s2"], reverse_sections=[3])


class TestFeat136EdgeFilterFeature(unittest.TestCase):
    def test_edge_filter_accepts_feature_label_and_id(self) -> None:
        f1 = validate_edge_filter({"kind": "edge_filter", "feature": "boss1"})
        self.assertEqual(f1["feature"], "boss1")
        f2 = validate_edge_filter({"kind": "edge_filter", "feature": 42, "expected_count": 4})
        self.assertEqual(f2["feature"], 42)
        with self.assertRaises(ValueError):
            validate_edge_filter({"kind": "edge_filter", "feature": ""})
        with self.assertRaises(ValueError):
            validate_edge_filter({"kind": "edge_filter", "feature": -1})


if __name__ == "__main__":
    unittest.main()
