"""Unit tests for semantic_ref validation (bbox_mm, normal, adjacent_normals, length_mm)."""

from __future__ import annotations

import unittest

from creo_mechdog.geometry_selectors import (
    is_semantic_ref,
    validate_reference_list,
    validate_semantic_ref,
)


class SemanticRefTests(unittest.TestCase):
    def test_valid_surface_semantic_ref(self) -> None:
        ref = {
            "kind": "semantic_ref",
            "target": "surface",
            "bbox_mm": {"min": [-50.0, -30.0, 19.5], "max": [50.0, 30.0, 20.5]},
            "bbox_mode": "contains",
            "normal": [0.0, 0.0, 2.0],
            "normal_mode": "directed",
            "normal_tolerance_deg": 0.5,
            "adjacent_normals": [[1, 0, 0], [-1, 0, 0], [0, 1, 0], [0, -1, 0]],
            "area_range_mm2": [5000.0, 7000.0],
            "tolerance_mm": 0.1,
        }
        self.assertTrue(is_semantic_ref(ref))
        norm = validate_semantic_ref(ref)
        self.assertEqual(norm["normal"], [0.0, 0.0, 1.0])
        self.assertEqual(norm["target"], "surface")
        self.assertEqual(len(norm["adjacent_normals"]), 4)

    def test_valid_curve_length_semantic_ref(self) -> None:
        ref = {
            "kind": "semantic_ref",
            "target": "curve",
            "length_mm": 125.5,
            "length_tolerance_mm": 0.2,
            "bbox_mm": {"min": [0, 0, 0], "max": [100, 100, 50]},
        }
        norm = validate_semantic_ref(ref)
        self.assertEqual(norm["length_mm"], 125.5)
        self.assertEqual(norm["length_tolerance_mm"], 0.2)

    def test_empty_constraints_rejected(self) -> None:
        with self.assertRaises(ValueError):
            validate_semantic_ref({"kind": "semantic_ref", "target": "surface"})

    def test_inverted_bbox_rejected(self) -> None:
        with self.assertRaises(ValueError):
            validate_semantic_ref(
                {
                    "kind": "semantic_ref",
                    "target": "edge",
                    "bbox_mm": {"min": [10, 0, 0], "max": [5, 10, 10]},
                }
            )

    def test_area_range_rejected_on_edge(self) -> None:
        with self.assertRaises(ValueError):
            validate_semantic_ref(
                {
                    "kind": "semantic_ref",
                    "target": "edge",
                    "area_range_mm2": [10.0, 20.0],
                }
            )

    def test_round_reference_accepts_semantic_ref_edge(self) -> None:
        refs = [
            {
                "edge": {
                    "kind": "semantic_ref",
                    "target": "edge",
                    "length_mm": 40.0,
                    "adjacent_normals": [[0, 0, 1], [1, 0, 0]],
                }
            }
        ]
        validate_reference_list(refs, "round.references")

    def test_round_reference_rejects_surface_semantic_ref_in_edge_slot(self) -> None:
        refs = [
            {
                "edge": {
                    "kind": "semantic_ref",
                    "target": "surface",
                    "normal": [0, 0, 1],
                }
            }
        ]
        with self.assertRaises(ValueError):
            validate_reference_list(refs, "round.references")


if __name__ == "__main__":
    unittest.main()
