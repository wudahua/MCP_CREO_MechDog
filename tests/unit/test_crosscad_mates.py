"""Offline unit tests for SW -> Creo M4 mate_map compiler (MIT)."""

from __future__ import annotations

import math
import unittest

from creo_mechdog.crosscad.mate_map import (
    compile_assembly_mates,
    enrich_cylinder_anchors_from_inspections,
    enrich_mate_anchors_from_inspections,
    validate_mate_anchor,
)
from creo_mechdog.schema import validate_operations


def _base_plan() -> list[dict]:
    ident = [[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]]
    return [
        {
            "label": "c_base",
            "part_key": "base",
            "rotation_matrix_col_vec": ident,
            "translation_mm": [0.0, 0.0, 0.0],
        },
        {
            "label": "c_mid",
            "part_key": "mid",
            "rotation_matrix_col_vec": ident,
            "translation_mm": [20.0, 0.0, 20.0],
        },
        {
            "label": "c_cap",
            "part_key": "cap",
            "rotation_matrix_col_vec": ident,
            "translation_mm": [20.0, 0.0, 45.0],
        },
    ]


class TestMateAnchorValidation(unittest.TestCase):
    def test_fake_zero_anchor_rejected_unless_verified(self) -> None:
        ref, _meta, gap = validate_mate_anchor(
            {"kind": "plane", "near": [0.0, 0.0, 0.0], "dir": [0.0, 0.0, 1.0]},
            node_id="m1",
            mate_type="coincident",
            role="assembly_reference",
        )
        self.assertIsNone(ref)
        self.assertIsNotNone(gap)
        self.assertEqual(gap["reason_code"], "FAKE_ZERO_ANCHOR")

        ref_ok, meta_ok, gap_ok = validate_mate_anchor(
            {
                "kind": "plane",
                "near": [0.0, 0.0, 0.0],
                "dir": [0.0, 0.0, 1.0],
                "origin_anchor_verified": True,
            },
            node_id="m1",
            mate_type="coincident",
            role="assembly_reference",
        )
        self.assertIsNone(gap_ok)
        self.assertEqual(ref_ok["points_mm"], [[0.0, 0.0, 0.0]])
        self.assertEqual(meta_ok["point_mm"], [0.0, 0.0, 0.0])

    def test_anchor_unresolved_rejected(self) -> None:
        ref, _meta, gap = validate_mate_anchor(
            {"kind": "plane", "anchor_unresolved": True, "candidates": [{"id": 1}]},
            node_id="m2",
            mate_type="coincident",
            role="component_reference",
        )
        self.assertIsNone(ref)
        self.assertEqual(gap["reason_code"], "ANCHOR_UNRESOLVED")
        self.assertEqual(len(gap["candidate_anchors"]), 1)

    def test_cylinder_coaxial_any_vs_tangent_single(self) -> None:
        c_ins, _m, g = validate_mate_anchor(
            {"kind": "cylinder", "near": [0.02, 0.0, 0.01], "dir": [0, 0, 1], "radius": 0.008},
            node_id="m3",
            mate_type="concentric",
            role="assembly_reference",
            allow_coaxial_any=True,
            require_cylinder=True,
        )
        self.assertIsNone(g)
        self.assertEqual(c_ins["coaxial"], "any")
        self.assertAlmostEqual(c_ins["radius_mm"], 8.0)

        c_tan, _m, g = validate_mate_anchor(
            {"kind": "cylinder", "near": [0.01, 0.0, 0.02], "dir": [0, 0, 1], "radius": 0.01},
            node_id="m4",
            mate_type="tangent",
            role="component_reference",
            allow_coaxial_any=False,
            require_cylinder=True,
        )
        self.assertIsNone(g)
        self.assertNotIn("coaxial", c_tan)
        self.assertEqual(c_tan["points_mm"], [[10.0, 0.0, 20.0]])


class TestCompileAssemblyMates(unittest.TestCase):
    def test_core_staged_cumulative_and_t09(self) -> None:
        graph = {
            "nodes": [
                {
                    "id": "m_conc",
                    "type": "mate",
                    "mate_type": "concentric",
                    "sides": [
                        {
                            "component": "c_mid",
                            "anchor": {
                                "kind": "cylinder",
                                "near": [0.0, 0.0, 0.0075],
                                "dir": [0, 0, 1],
                                "radius": 0.008,
                            },
                        },
                        {
                            "component": "c_base",
                            "anchor": {
                                "kind": "cylinder",
                                "near": [0.02, 0.0, 0.01],
                                "dir": [0, 0, 1],
                                "radius": 0.008,
                            },
                        },
                    ],
                },
                {
                    "id": "m_coinc",
                    "type": "mate",
                    "mate_type": "coincident",
                    "alignment": "anti_aligned",
                    "sides": [
                        {
                            "component": "c_base",
                            "anchor": {
                                "kind": "plane",
                                "near": [0.0, 0.0, 0.02],
                                "dir": [0, 0, 1],
                            },
                        },
                        {
                            "component": "c_mid",
                            "anchor": {
                                "kind": "plane",
                                "near": [0.0, 0.0, 0.0],
                                "dir": [0, 0, -1],
                                "origin_anchor_verified": True,
                            },
                        },
                    ],
                },
                {
                    "id": "m_dist",
                    "type": "mate",
                    "mate_type": "distance",
                    "alignment": "anti_aligned",
                    "flip": True,
                    "value": 0.01,
                    "sides": [
                        {
                            "component": "c_base",
                            "anchor": {
                                "kind": "plane",
                                "near": [0.0, 0.0, 0.02],
                                "dir": [0, 0, 1],
                            },
                        },
                        {
                            "component": "c_mid",
                            "anchor": {
                                "kind": "plane",
                                "near": [0.0, 0.0, 0.015],
                                "dir": [0, 0, -1],
                            },
                        },
                    ],
                },
                {
                    "id": "m_par",
                    "type": "mate",
                    "mate_type": "parallel",
                    "alignment": "aligned",
                    "sides": [
                        {
                            "component": "c_base",
                            "anchor": {
                                "kind": "plane",
                                "near": [0.04, 0.0, 0.01],
                                "dir": [1, 0, 0],
                            },
                        },
                        {
                            "component": "c_mid",
                            "anchor": {
                                "kind": "plane",
                                "near": [0.02, 0.0, 0.0075],
                                "dir": [1, 0, 0],
                            },
                        },
                    ],
                },
                {
                    "id": "m_perp",
                    "type": "mate",
                    "mate_type": "perpendicular",
                    "sides": [
                        {
                            "component": "c_base",
                            "anchor": {
                                "kind": "plane",
                                "near": [0.04, 0.0, 0.01],
                                "dir": [1, 0, 0],
                            },
                        },
                        {
                            "component": "c_mid",
                            "anchor": {
                                "kind": "plane",
                                "near": [0.0, 0.015, 0.0075],
                                "dir": [0, 1, 0],
                            },
                        },
                    ],
                },
            ]
        }
        res = compile_assembly_mates(graph, _base_plan())
        self.assertEqual(res.mate_gaps, [])
        self.assertEqual([b["stage"] for b in res.staged_operations], [1, 2, 3])
        # Cumulative counts: stage 1 -> 1 (insert), stage 2 -> 2 (insert+mate), stage 3 -> 5
        counts = [len(b["operation"]["constraints"]) for b in res.staged_operations]
        self.assertEqual(counts, [1, 2, 5])
        # Grounded c_base must always be assembly_component (T09), never moving component.
        for b in res.staged_operations:
            self.assertEqual(b["component"], "c_mid")
            validate_operations([b["operation"]])
            for c in b["operation"]["constraints"]:
                self.assertEqual(c["assembly_component"], "c_base")
        stage3 = res.staged_operations[2]["operation"]["constraints"]
        self.assertEqual(stage3[2]["type"], "mate_offset")
        self.assertAlmostEqual(stage3[2]["offset"], -10.0)
        # Parallel: world gap = (20+20 - 40) = 0.0 mm
        self.assertEqual(stage3[3]["type"], "align_offset")
        self.assertAlmostEqual(stage3[3]["offset"], 0.0)
        self.assertEqual(stage3[4]["type"], "perpendicular")

    def test_ext_lock_width_gear_angle_tangent(self) -> None:
        graph = {
            "nodes": [
                {
                    "id": "m_lock",
                    "type": "mate",
                    "mate_type": "lock",
                    "sides": [{"component": "c_base"}, {"component": "c_cap"}],
                },
                {
                    "id": "m_width_sym",
                    "type": "mate",
                    "mate_type": "width",
                    "width_faces": [
                        {
                            "component": "c_base",
                            "anchor": {
                                "kind": "plane",
                                "near": [0.01, 0.0, 0.01],
                                "dir": [1, 0, 0],
                            },
                        },
                        {
                            "component": "c_base",
                            "anchor": {
                                "kind": "plane",
                                "near": [0.05, 0.0, 0.01],
                                "dir": [-1, 0, 0],
                            },
                        },
                    ],
                    "tab_faces": [
                        {
                            "component": "c_mid",
                            "anchor": {
                                "kind": "plane",
                                "near": [0.0, 0.0, 0.01],
                                "dir": [-1, 0, 0],
                            },
                        },
                        {
                            "component": "c_mid",
                            "anchor": {
                                "kind": "plane",
                                "near": [0.02, 0.0, 0.01],
                                "dir": [1, 0, 0],
                            },
                        },
                    ],
                },
                {
                    "id": "m_width_fb",
                    "type": "mate",
                    "mate_type": "width",
                    "sides": [{"component": "c_base"}, {"component": "c_mid"}],
                },
                {
                    "id": "m_gear",
                    "type": "mate",
                    "mate_type": "gear",
                    "sides": [{"component": "c_mid"}, {"component": "c_cap"}],
                },
                {
                    "id": "m_angle",
                    "type": "mate",
                    "mate_type": "angle",
                    "value": math.radians(45.0),
                    "sides": [
                        {
                            "component": "c_base",
                            "anchor": {
                                "kind": "plane",
                                "near": [0.04, 0.0, 0.01],
                                "dir": [1, 0, 0],
                            },
                        },
                        {
                            "component": "c_mid",
                            "anchor": {
                                "kind": "plane",
                                "near": [0.02, 0.0, 0.01],
                                "dir": [1, 0, 0],
                            },
                        },
                    ],
                },
                {
                    "id": "m_tan_ok",
                    "type": "mate",
                    "mate_type": "tangent",
                    "sides": [
                        {
                            "component": "c_base",
                            "anchor": {
                                "kind": "plane",
                                "near": [0.04, 0.0, 0.01],
                                "dir": [1, 0, 0],
                            },
                        },
                        {
                            "component": "c_mid",
                            "anchor": {
                                "kind": "cylinder",
                                "near": [0.01, 0.0, 0.02],
                                "dir": [0, 0, 1],
                                "radius": 0.01,
                            },
                        },
                    ],
                },
                {
                    "id": "m_tan_bad",
                    "type": "mate",
                    "mate_type": "tangent",
                    "sides": [
                        {
                            "component": "c_base",
                            "anchor": {
                                "kind": "plane",
                                "near": [0.04, 0.0, 0.01],
                                "dir": [1, 0, 0],
                            },
                        },
                        {
                            "component": "c_mid",
                            "anchor": {
                                "kind": "plane",
                                "near": [0.02, 0.0, 0.01],
                                "dir": [1, 0, 0],
                            },
                        },
                    ],
                },
            ]
        }
        res = compile_assembly_mates(graph, _base_plan())
        tags = {a["node_id"]: a["tag"] for a in res.annotations}
        self.assertEqual(tags["m_lock"], "semantic_lock_as_fixed")
        self.assertEqual(tags["m_width_sym"], "approximated_mate")
        self.assertEqual(tags["m_width_fb"], "approximated_mate")
        self.assertEqual(tags["m_gear"], "gap_v1_kept_fixed")

        gap_codes = {g["node_id"]: g["reason_code"] for g in res.mate_gaps}
        self.assertEqual(gap_codes["m_width_fb"], "WIDTH_MATE_APPROXIMATED_AS_FIXED")
        self.assertEqual(gap_codes["m_gear"], "GEAR_MATE_GAP_V1")
        self.assertNotIn("m_angle", gap_codes)
        self.assertEqual(gap_codes["m_tan_bad"], "TANGENT_WHITELIST_UNMET")

        # Verify lock sets preserve_fixed_pose=True, tangent omits coaxial='any',
        # and angle emits PRO_ASM_ALIGN_NODEP_ANGLE degrees without readback block.
        cap_batch = [b for b in res.staged_operations if b["component"] == "c_cap"][0]
        self.assertTrue(cap_batch["operation"].get("preserve_fixed_pose"))
        mid_batch = [b for b in res.staged_operations if b["component"] == "c_mid"][0]
        tan_c = [c for c in mid_batch["operation"]["constraints"] if c["type"] == "tangent"][0]
        self.assertNotIn("coaxial", tan_c["component_reference"])
        ang_c = [c for c in mid_batch["operation"]["constraints"] if c["type"] == "angle"][0]
        self.assertAlmostEqual(ang_c["offset"], 45.0, places=6)

    def test_datum_red_side_and_self_mate_rejected(self) -> None:
        graph = {
            "nodes": [
                {
                    "id": "m_datum",
                    "type": "mate",
                    "mate_type": "distance",
                    "alignment": "aligned",
                    "assembly_side": "red",
                    "value": 0.01,
                    "sides": [
                        {
                            "component": "c_base",
                            "anchor": {"kind": "datum_plane", "datum": "front"},
                        },
                        {
                            "component": "c_mid",
                            "anchor": {
                                "kind": "plane",
                                "near": [0.0, 0.0, 0.015],
                                "dir": [0, 0, 1],
                            },
                        },
                    ],
                },
                {
                    "id": "m_self",
                    "type": "mate",
                    "mate_type": "coincident",
                    "sides": [
                        {
                            "component": "c_mid",
                            "anchor": {"kind": "plane", "near": [0.01, 0, 0], "dir": [1, 0, 0]},
                        },
                        {
                            "component": "c_mid",
                            "anchor": {"kind": "plane", "near": [0.02, 0, 0], "dir": [1, 0, 0]},
                        },
                    ],
                },
            ]
        }
        res = compile_assembly_mates(graph, _base_plan())
        self.assertEqual(res.mate_gaps[0]["reason_code"], "SELF_MATE_UNSUPPORTED")
        c = res.staged_operations[0]["operation"]["constraints"][0]
        self.assertEqual(c["type"], "align_offset")
        self.assertEqual(c["assembly_side"], "red")
        self.assertAlmostEqual(c["offset"], 10.0)

    def test_enrich_cylinder_anchors_from_inspections(self) -> None:
        graph = {
            "schema_version": "crosscad-ir/1.2",
            "document_type": "assembly",
            "units": "meters",
            "nodes": [
                {
                    "id": "mate_conc",
                    "type": "mate",
                    "mate_type": "concentric",
                    "sides": [
                        {
                            "component": "block_1",
                            "kind": "axis",
                            "anchor": {"near": [0.0, 0.0, 0.01], "kind": "cylinder"},
                        },
                        {
                            "component": "pin_1",
                            "kind": "axis",
                            "anchor": {"near": [0.0, 0.0, 0.02], "kind": "cylinder"},
                        },
                    ],
                }
            ],
        }
        inspections = {
            "block_1": {
                "surfaces": [
                    {
                        "id": 99,
                        "type": 34,
                        "normal": [0.0, 0.0, 1.0],
                        "origin": [0.0, 0.0, 0.0],
                    },
                    {
                        "id": 42,
                        "type": 36,
                        "radius": 6.0,
                        "axis": [0.0, 0.0, 1.0],
                        "axis_midpoint_mm": [0.0, 0.0, 10.0],
                        "bbox": [[-6.0, -6.0, 0.0], [6.0, 6.0, 20.0]],
                    },
                    {
                        "id": 40,
                        "type": 36,
                        "radius": 6.0,
                        "axis": [0.0, 0.0, 1.0],
                        "axis_midpoint_mm": [0.0, 0.0, 10.0],
                        "bbox": [[-6.0, -6.0, 0.0], [6.0, 6.0, 20.0]],
                    },
                ]
            },
            "pin_1": {
                "surfaces": [
                    {
                        "id": 12,
                        "type": "cylinder",
                        "radius": 6.0,
                        "axis": [0.0, 0.0, -1.0],
                        "origin": [0.0, 0.0, 0.0],
                        "bbox": [[-6.0, -6.0, 0.0], [6.0, 6.0, 40.0]],
                    }
                ]
            },
        }
        enriched = enrich_cylinder_anchors_from_inspections(graph, inspections)
        # Original graph untouched
        self.assertNotIn("radius", graph["nodes"][0]["sides"][0]["anchor"])
        b_anchor = enriched["nodes"][0]["sides"][0]["anchor"]
        p_anchor = enriched["nodes"][0]["sides"][1]["anchor"]
        self.assertAlmostEqual(b_anchor["radius"], 0.006)
        self.assertEqual(b_anchor["dir"], [0.0, 0.0, 1.0])
        self.assertAlmostEqual(p_anchor["radius"], 0.006)
        self.assertEqual(p_anchor["dir"], [0.0, 0.0, -1.0])
        res = compile_assembly_mates(
            enriched,
            [
                {"label": "block_1", "node_id": "block_1", "translation": [0.0, 0.0, 0.0]},
                {"label": "pin_1", "node_id": "pin_1", "translation": [0.0, 0.0, 20.0]},
            ],
        )
        self.assertEqual(res.mate_gaps, [])
        self.assertEqual(res.staged_operations[0]["operation"]["constraints"][0]["type"], "insert")

    def test_enrich_mate_anchors_populates_plane_normal_for_parallel(self) -> None:
        graph = {
            "schema_version": "crosscad-ir/1.2",
            "document_type": "assembly",
            "units": "meters",
            "nodes": [
                {
                    "id": "mate_par",
                    "type": "mate",
                    "mate_type": "parallel",
                    "alignment": "aligned",
                    "sides": [
                        {
                            "component": "base_1",
                            "kind": "face",
                            "anchor": {"near": [0.05, 0.0, 0.0075], "kind": "plane"},
                        },
                        {
                            "component": "spacer_1",
                            "kind": "face",
                            "anchor": {"near": [0.02, 0.0, 0.01], "kind": "plane"},
                        },
                    ],
                }
            ],
        }
        inspections = {
            "base_1": {
                "surfaces": [
                    {
                        "id": 10,
                        "type": 34,
                        "normal": [1.0, 0.0, 0.0],
                        "origin": [50.0, 0.0, 7.5],
                        "bbox": [[50.0, -30.0, 0.0], [50.0, 30.0, 15.0]],
                    }
                ]
            },
            "spacer_1": {
                "surfaces": [
                    {
                        "id": 20,
                        "type": "plane",
                        "normal": [1.0, 0.0, 0.0],
                        "origin": [20.0, 0.0, 10.0],
                        "bbox": [[20.0, -20.0, 0.0], [20.0, 20.0, 20.0]],
                    }
                ]
            },
        }
        enriched = enrich_mate_anchors_from_inspections(graph, inspections)
        self.assertNotIn("normal", graph["nodes"][0]["sides"][0]["anchor"])
        self.assertEqual(enriched["nodes"][0]["sides"][0]["anchor"]["normal"], [1.0, 0.0, 0.0])
        self.assertEqual(enriched["nodes"][0]["sides"][1]["anchor"]["normal"], [1.0, 0.0, 0.0])
        ident = [[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]]
        res = compile_assembly_mates(
            enriched,
            [
                {
                    "label": "base_1",
                    "node_id": "base_1",
                    "rotation_matrix_col_vec": ident,
                    "translation_mm": [0.0, 0.0, 0.0],
                },
                {
                    "label": "spacer_1",
                    "node_id": "spacer_1",
                    "rotation_matrix_col_vec": ident,
                    "translation_mm": [0.0, 0.0, 25.0],
                },
            ],
        )
        self.assertEqual(res.mate_gaps, [])
        constr = res.staged_operations[0]["operation"]["constraints"][0]
        self.assertEqual(constr["type"], "align_offset")
        self.assertAlmostEqual(constr["offset"], -30.0)


if __name__ == "__main__":
    unittest.main()
