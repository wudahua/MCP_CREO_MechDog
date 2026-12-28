"""Unit tests for FEAT-262: dir-inferred origin datums, nested paths, tangent wall & angle."""

from __future__ import annotations

import math
import unittest

from creo_mechdog.crosscad.mate_map import (
    compile_assembly_mates,
    enrich_mate_anchors_from_inspections,
    validate_mate_anchor,
)


def _plan(*labels: str) -> list[dict]:
    return [
        {
            "label": lbl,
            "translation_mm": [0.0, 0.0, 0.0],
            "rotation_matrix_col_vec": [[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]],
        }
        for lbl in labels
    ]


class TestDirectionInferredOriginDatum(unittest.TestCase):
    def test_principal_dirs_map_to_canonical_axes(self) -> None:
        cases = [
            ([1.0, 0.0, 0.0], "x", False),
            ([-1.0, 0.0, 0.0], "x", True),
            ([0.0, 1.0, 0.0], "y", False),
            ([0.0, -1.0, 0.0], "y", True),
            ([0.0, 0.0, 1.0], "z", False),
            ([0.0, 0.0, -1.0], "z", True),
        ]
        for vec, expected_axis, expected_flipped in cases:
            ref, meta, gap = validate_mate_anchor(
                {
                    "kind": "datum_plane",
                    "near": [0.0, 0.0, 0.0],
                    "dir": vec,
                    "origin_anchor_verified": True,
                },
                node_id="m_dir",
                mate_type="coincident",
                role="assembly_reference",
            )
            self.assertIsNone(gap, msg=f"vec={vec}")
            self.assertEqual(ref, {"kind": "datum_plane", "axis": expected_axis})
            self.assertIs(meta["dir_flipped"], expected_flipped)

    def test_rejects_unverified_or_non_origin_or_oblique_dir(self) -> None:
        for bad in (
            {"kind": "datum_plane", "near": [0.0, 0.0, 0.0], "dir": [1.0, 0.0, 0.0]},
            {
                "kind": "datum_plane",
                "near": [0.01, 0.0, 0.0],
                "dir": [1.0, 0.0, 0.0],
                "origin_anchor_verified": True,
            },
            {
                "kind": "datum_plane",
                "near": [0.0, 0.0, 0.0],
                "dir": [1.0, 1.0, 0.0],
                "origin_anchor_verified": True,
            },
        ):
            ref, _, gap = validate_mate_anchor(
                bad, node_id="m_bad", mate_type="coincident", role="assembly_reference"
            )
            self.assertIsNone(ref)
            self.assertEqual(gap["reason_code"], "MISSING_ANCHOR")


class TestNestedSubassemblyDatumResolution(unittest.TestCase):
    def test_nested_origin_datum_rewrites_to_top_subassembly(self) -> None:
        sub_ir = {
            "nodes": [
                {
                    "id": "sub_block_1",
                    "type": "component",
                    "source": {"path": "parts/sub_block.ir.json"},
                    "transform": [1, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0, 1],
                    "rotation_order": "row_major",
                },
                {
                    "id": "sub_block_2",
                    "type": "component",
                    "source": {"path": "parts/sub_block.ir.json"},
                    "transform": [1, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0.015, 1],
                    "rotation_order": "row_major",
                },
            ]
        }
        top_ir = {
            "nodes": [
                {
                    "id": "m_nested_ok",
                    "type": "mate",
                    "mate_type": "distance",
                    "alignment": "aligned",
                    "value": 0.01,
                    "sides": [
                        {
                            "component": "base_plate_1",
                            "anchor": {
                                "kind": "datum_plane",
                                "near": [0.0, 0.0, 0.0],
                                "dir": [0.0, 0.0, 1.0],
                                "origin_anchor_verified": True,
                            },
                        },
                        {
                            "component": "sub_module_1/sub_block_1",
                            "anchor": {
                                "kind": "datum_plane",
                                "near": [0.0, 0.0, 0.0],
                                "dir": [0.0, 0.0, 1.0],
                                "origin_anchor_verified": True,
                            },
                        },
                    ],
                },
                {
                    "id": "m_nested_offset_rejected",
                    "type": "mate",
                    "mate_type": "coincident",
                    "alignment": "aligned",
                    "sides": [
                        {
                            "component": "base_plate_1",
                            "anchor": {
                                "kind": "datum_plane",
                                "near": [0.0, 0.0, 0.0],
                                "dir": [0.0, 0.0, 1.0],
                                "origin_anchor_verified": True,
                            },
                        },
                        {
                            "component": "sub_module_1/sub_block_2",
                            "anchor": {
                                "kind": "datum_plane",
                                "near": [0.0, 0.0, 0.0],
                                "dir": [0.0, 0.0, 1.0],
                                "origin_anchor_verified": True,
                            },
                        },
                    ],
                },
            ]
        }
        res = compile_assembly_mates(
            top_ir,
            _plan("base_plate_1", "sub_module_1"),
            subassembly_graphs={"sub_module_1": sub_ir},
        )
        gap_ids = {g["node_id"]: g["reason_code"] for g in res.mate_gaps}
        self.assertNotIn("m_nested_ok", gap_ids)
        self.assertEqual(gap_ids["m_nested_offset_rejected"], "UNKNOWN_MATE_COMPONENT")
        sub_ops = [
            s["operation"] for s in res.staged_operations if s["component"] == "sub_module_1"
        ]
        self.assertEqual(len(sub_ops), 1)
        constr = sub_ops[0]["constraints"][0]
        self.assertEqual(constr["type"], "align_offset")
        self.assertEqual(constr["offset"], 10.0)


class TestTangentWallEnrichmentAndAngle(unittest.TestCase):
    def test_tangent_axis_anchor_gets_deterministic_wall_point(self) -> None:
        graph = {
            "nodes": [
                {
                    "id": "tan_pin",
                    "type": "mate",
                    "mate_type": "tangent",
                    "sides": [
                        {
                            "component": "base_block_1",
                            "anchor": {
                                "kind": "plane",
                                "near": [0.03, 0.0, 0.005],
                                "dir": [1.0, 0.0, 0.0],
                            },
                        },
                        {
                            "component": "roller_pin_1",
                            "anchor": {"kind": "cylinder", "near": [0.0, 0.0, 0.01]},
                        },
                    ],
                }
            ]
        }
        insp = {
            "roller_pin_1": {
                "mm_scale": 1.0,
                "surfaces": [
                    {
                        "id": 57,
                        "type": 36,
                        "origin": [0.0, 0.0, 0.0],
                        "axis": [0.0, 0.0, 1.0],
                        "radius": 10.0,
                        "axis_midpoint_mm": [0.0, 0.0, 10.0],
                        "bbox": [[0.0, -10.0, 0.0], [10.0, 10.0, 20.0]],
                    },
                    {
                        "id": 59,
                        "type": 36,
                        "origin": [0.0, 0.0, 0.0],
                        "axis": [0.0, 0.0, 1.0],
                        "radius": 10.0,
                        "axis_midpoint_mm": [0.0, 0.0, 10.0],
                        "bbox": [[-10.0, -10.0, 0.0], [0.0, 10.0, 20.0]],
                    },
                ],
            }
        }
        enriched = enrich_mate_anchors_from_inspections(graph, insp)
        pin_anchor = enriched["nodes"][0]["sides"][1]["anchor"]
        self.assertAlmostEqual(pin_anchor["radius"], 0.01, places=9)
        self.assertEqual(pin_anchor["surface_point"], [0.01, 0.0, 0.01])

        res = compile_assembly_mates(enriched, _plan("base_block_1", "roller_pin_1"))
        self.assertEqual(res.mate_gaps, [])
        tan_c = res.staged_operations[0]["operation"]["constraints"][0]
        self.assertEqual(tan_c["type"], "tangent")
        self.assertEqual(tan_c["component_reference"]["points_mm"], [[10.0, 0.0, 10.0]])
        self.assertNotIn("coaxial", tan_c["component_reference"])

    def test_angle_mate_emits_degrees_and_validates(self) -> None:
        graph = {
            "nodes": [
                {
                    "id": "ang_30",
                    "type": "mate",
                    "mate_type": "angle",
                    "alignment": "aligned",
                    "value": math.radians(30.0),
                    "sides": [
                        {
                            "component": "base_1",
                            "anchor": {
                                "kind": "plane",
                                "near": [0.0, 0.02, 0.005],
                                "dir": [0.0, 1.0, 0.0],
                            },
                        },
                        {
                            "component": "arm_1",
                            "anchor": {
                                "kind": "plane",
                                "near": [0.01, 0.008, 0.005],
                                "dir": [0.0, 1.0, 0.0],
                            },
                        },
                    ],
                }
            ]
        }
        res = compile_assembly_mates(graph, _plan("base_1", "arm_1"))
        self.assertEqual(res.mate_gaps, [])
        ang_c = res.staged_operations[0]["operation"]["constraints"][0]
        self.assertEqual(ang_c["type"], "angle")
        self.assertAlmostEqual(ang_c["offset"], 30.0, places=6)


if __name__ == "__main__":
    unittest.main()
