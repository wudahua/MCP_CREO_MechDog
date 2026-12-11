"""Unit tests for FEAT-146, FEAT-147, FEAT-148, and FEAT-149 (2026-12-11 wheel v1.8 audit)."""

from __future__ import annotations

import asyncio
import json
import unittest
from unittest.mock import patch

from creo_mechdog import feature_state, model_queries, server, submission_receipts
from creo_mechdog.profile_diagnostics import analyze_profile
from creo_mechdog.schema import Line, validate_operations
from creo_mechdog.server_parts import tools_attributes, tools_feature, tools_sketch_solid


def _s01_rim_entities() -> list[dict]:
    """Exact 17-segment open S01 wheel rim profile from the v1.8 wheel specification."""
    return [
        {"type": "line", "name": "s01_l01", "start": [125.0, -125.9], "end": [118.85, -125.9]},
        {
            "type": "arc",
            "name": "s01_a01",
            "center": [118.85, -117.9],
            "start": [118.85, -125.9],
            "end": [110.85, -117.9],
            "dir": -1,
        },
        {
            "type": "line",
            "name": "s01_l02",
            "start": [110.85, -117.9],
            "end": [110.85, -106.307318],
        },
        {
            "type": "arc",
            "name": "s01_a02",
            "center": [106.85, -106.307318],
            "start": [110.85, -106.307318],
            "end": [109.021436, -102.948023],
            "dir": 1,
        },
        {
            "type": "line",
            "name": "s01_l03",
            "start": [109.021436, -102.948023],
            "end": [95.507114, -94.212414],
        },
        {
            "type": "arc",
            "name": "s01_a03",
            "center": [103.65, -81.615057],
            "start": [95.507114, -94.212414],
            "end": [88.65, -81.615057],
            "dir": -1,
        },
        {"type": "line", "name": "s01_l04", "start": [88.65, -81.615057], "end": [88.65, 9.794995]},
        {
            "type": "arc",
            "name": "s01_a04",
            "center": [94.65, 9.794995],
            "start": [88.65, 9.794995],
            "end": [91.72911, 15.036025],
            "dir": -1,
        },
        {
            "type": "line",
            "name": "s01_l05",
            "start": [91.72911, 15.036025],
            "end": [98.978299, 19.076087],
        },
        {
            "type": "arc",
            "name": "s01_a05",
            "center": [96.544223, 23.443613],
            "start": [98.978299, 19.076087],
            "end": [101.5261, 23.01828],
            "dir": 1,
        },
        {
            "type": "line",
            "name": "s01_l06",
            "start": [101.5261, 23.01828],
            "end": [108.413436, 103.688861],
        },
        {
            "type": "arc",
            "name": "s01_a06",
            "center": [111.402562, 103.433661],
            "start": [108.413436, 103.688861],
            "end": [108.530073, 104.298998],
            "dir": -1,
        },
        {
            "type": "line",
            "name": "s01_l07",
            "start": [108.530073, 104.298998],
            "end": [110.722489, 111.576726],
        },
        {
            "type": "arc",
            "name": "s01_a07",
            "center": [107.85, 112.442063],
            "start": [110.722489, 111.576726],
            "end": [110.85, 112.442063],
            "dir": 1,
        },
        {"type": "line", "name": "s01_l08", "start": [110.85, 112.442063], "end": [110.85, 125.44]},
        {
            "type": "arc",
            "name": "s01_a08",
            "center": [118.85, 125.44],
            "start": [110.85, 125.44],
            "end": [118.85, 133.44],
            "dir": -1,
        },
        {"type": "line", "name": "s01_l09", "start": [118.85, 133.44], "end": [125.0, 133.44]},
    ]


class Feat146SketchOffsetTests(unittest.TestCase):
    def test_s01_rim_3mm_offset_collapses_r3_and_closes_cleanly(self) -> None:
        entities = _s01_rim_entities() + [
            {
                "type": "offset",
                "name": "rim_wall",
                "distance": 3.0,
                "side": "right",
                "cap_ends": True,
            }
        ]
        dumped = validate_operations([{"op": "sketch", "label": "sk_rim", "entities": entities}])
        op = dumped[0]
        receipts = op.get("offset_receipt")
        self.assertIsInstance(receipts, list)
        self.assertEqual(len(receipts), 1)
        rcpt = receipts[0]
        self.assertTrue(rcpt["closed_wall"])
        self.assertEqual(rcpt["resolved_side"], "right")
        # Both R=3 concave arcs collapse cleanly into sharp intersections
        collapsed_names = [c["entity"] for c in rcpt["collapsed_arcs"]]
        self.assertEqual(collapsed_names, ["s01_a06"])
        # Note: s01_a06 is concave to the right (R-3=0 -> collapsed), while s01_a07 is convex (R+3=6)
        analysis = analyze_profile(op["entities"])
        self.assertEqual(analysis["closed_contour_count"], 1)
        self.assertEqual(analysis["open_contour_count"], 0)
        self.assertEqual(analysis["categories"]["self_intersecting"]["count"], 0)

    def test_offset_toward_point_and_away_from_point(self) -> None:
        base = [
            {"type": "line", "name": "l1", "start": [0.0, 0.0], "end": [20.0, 0.0]},
            {"type": "line", "name": "l2", "start": [20.0, 0.0], "end": [20.0, 10.0]},
        ]
        toward = validate_operations(
            [
                {
                    "op": "sketch",
                    "label": "sk_t",
                    "entities": base
                    + [
                        {
                            "type": "offset",
                            "name": "off_t",
                            "distance": 2.0,
                            "side": "toward_point",
                            "side_point": [10.0, 5.0],
                            "cap_ends": True,
                        }
                    ],
                }
            ]
        )
        self.assertEqual(toward[0]["offset_receipt"][0]["resolved_side"], "left")
        analysis = analyze_profile(toward[0]["entities"])
        self.assertEqual(analysis["closed_contour_count"], 1)
        self.assertEqual(analysis["open_contour_count"], 0)

        away = validate_operations(
            [
                {
                    "op": "sketch",
                    "label": "sk_a",
                    "entities": base
                    + [
                        {
                            "type": "offset",
                            "name": "off_a",
                            "distance": 2.0,
                            "side": "away_from_point",
                            "side_point": [10.0, 5.0],
                            "cap_ends": False,
                            "keep_original": False,
                        }
                    ],
                }
            ]
        )
        self.assertEqual(away[0]["offset_receipt"][0]["resolved_side"], "right")
        self.assertEqual(len(away[0]["entities"]), 2)

    def test_offset_validation_rejects_invalid_combinations(self) -> None:
        with self.assertRaisesRegex(ValueError, "side_point"):
            validate_operations(
                [
                    {
                        "op": "sketch",
                        "label": "sk_bad",
                        "entities": [
                            {"type": "line", "name": "l1", "start": [0, 0], "end": [10, 0]},
                            {
                                "type": "offset",
                                "name": "off1",
                                "distance": 2.0,
                                "side": "toward_point",
                            },
                        ],
                    }
                ]
            )
        with self.assertRaisesRegex(ValueError, "keep_original=true"):
            validate_operations(
                [
                    {
                        "op": "sketch",
                        "label": "sk_bad2",
                        "entities": [
                            {"type": "line", "name": "l1", "start": [0, 0], "end": [10, 0]},
                            {
                                "type": "offset",
                                "name": "off2",
                                "distance": 2.0,
                                "cap_ends": True,
                                "keep_original": False,
                            },
                        ],
                    }
                ]
            )


class Feat147SetMaterialToolTests(unittest.TestCase):
    def test_creo_set_material_registered_and_wraps_op(self) -> None:
        names = [fn.__name__ for fn, _ in server._TOOL_REGISTRY]
        self.assertIn("creo_set_material", names)
        captured: dict = {}

        async def fake_invoke(fn, ops, model_id, model_name, expected_revision):
            captured["ops"] = ops
            captured["model_id"] = model_id
            captured["expected_revision"] = expected_revision
            return {"job_id": "j_mat", "status": "queued"}

        with patch.object(server, "invoke", side_effect=fake_invoke):
            res = asyncio.run(
                tools_attributes.creo_set_material(
                    model_id="m1",
                    expected_revision=3,
                    name="STEEL_787",
                    density_g_cm3=7.87,
                    young_modulus_mpa=210000.0,
                    poisson_ratio=0.3,
                )
            )
        self.assertEqual(res["job_id"], "j_mat")
        self.assertEqual(
            captured["ops"],
            [
                {
                    "op": "set_material",
                    "name": "STEEL_787",
                    "density_g_cm3": 7.87,
                    "young_modulus_mpa": 210000.0,
                    "poisson_ratio": 0.3,
                }
            ],
        )


class Feat148CompactSketchAndWarningsTests(unittest.TestCase):
    def test_creo_create_sketch_defaults_to_compact_response_detail(self) -> None:
        captured: dict = {}

        async def fake_invoke(fn, ops, model_id, model_name, expected_revision, **kwargs):
            captured["response_detail"] = kwargs.get("response_detail")
            return {
                "job_id": "j_sk",
                "status": "queued",
                "response_detail": kwargs.get("response_detail"),
            }

        with patch.object(server, "invoke", side_effect=fake_invoke):
            res = asyncio.run(
                tools_sketch_solid.creo_create_sketch(
                    model_id="m1",
                    expected_revision=0,
                    label="sk1",
                    entities=[
                        Line(type="line", name="l1", start=[0, 0], end=[10, 0]),
                    ],
                )
            )
        self.assertEqual(captured["response_detail"], "compact")
        self.assertEqual(res["response_detail"], "compact")

    def test_compact_receipt_for_35_entity_sketch_is_under_2kb_and_keeps_warnings(self) -> None:
        entities = _s01_rim_entities() + [
            {
                "type": "offset",
                "name": "rim_wall",
                "distance": 3.0,
                "side": "right",
                "cap_ends": True,
            }
        ]
        dumped = validate_operations([{"op": "sketch", "label": "sk_rim", "entities": entities}])
        manifest = {
            "job_id": "job123",
            "kind": "generic",
            "model_id": "m1",
            "model_name": "rim",
            "status": "queued",
            "revision": 1,
            "operations": dumped,
            "operations_received": 1,
            "operations_accepted": 1,
            "warnings": [{"code": "TEST_WARN", "message": "example"}],
        }
        full_size = len(json.dumps(manifest))
        compact = submission_receipts.project_receipt(manifest, "compact")
        compact_size = len(json.dumps(compact))
        self.assertGreater(full_size, 5000)
        self.assertLess(compact_size, 2000)
        self.assertEqual(compact["warnings"], [{"code": "TEST_WARN", "message": "example"}])
        self.assertEqual(
            compact["operations_summary"][0]["entity_count"], len(dumped[0]["entities"])
        )
        self.assertEqual(compact["operations_summary"][0]["offset_receipt"][0]["closed_wall"], True)

    def test_major_arc_and_self_intersection_emit_top_level_warnings(self) -> None:
        # 335 deg major arc (reversed dir)
        dumped = validate_operations(
            [
                {
                    "op": "sketch",
                    "label": "sk_arc",
                    "entities": [
                        {
                            "type": "arc",
                            "name": "a_big",
                            "center": [0.0, 0.0],
                            "start": [10.0, 0.0],
                            "end": [9.063078, 4.226183],
                            "dir": -1,
                        }
                    ],
                }
            ]
        )
        warns = dumped[0].get("sketch_warnings") or []
        codes = [w["code"] for w in warns]
        self.assertIn("ARC_MAJOR_SWEEP", codes)

        # Self-intersecting bowtie
        bowtie = validate_operations(
            [
                {
                    "op": "sketch",
                    "label": "sk_bow",
                    "entities": [
                        {"type": "line", "name": "l1", "start": [0, 0], "end": [10, 10]},
                        {"type": "line", "name": "l2", "start": [10, 10], "end": [10, 0]},
                        {"type": "line", "name": "l3", "start": [10, 0], "end": [0, 10]},
                        {"type": "line", "name": "l4", "start": [0, 10], "end": [0, 0]},
                    ],
                }
            ]
        )
        bow_codes = [w["code"] for w in (bowtie[0].get("sketch_warnings") or [])]
        self.assertIn("SKETCH_SELF_INTERSECTION", bow_codes)


class Feat149PurgeLabelAndPatternCountsTests(unittest.TestCase):
    def test_tombstone_error_includes_label_blocked_reason(self) -> None:
        model = {
            "feature_tombstones": {
                "s06_carcass": {"feature_id": 44, "label": "s06_carcass", "type_name": "SKETCH"}
            }
        }
        with self.assertRaisesRegex(ValueError, "tombstone_of_feature_44"):
            feature_state.reject_tombstoned_labels(
                model, [{"op": "sketch", "label": "s06_carcass"}]
            )

    def test_purge_label_schema_and_tool(self) -> None:
        ops = validate_operations(
            [{"op": "feature_state", "action": "delete", "targets": ["sk1"], "purge_label": True}]
        )
        self.assertTrue(ops[0]["purge_label"])
        with self.assertRaisesRegex(
            ValueError, "purge_label=true is only valid with action='delete'"
        ):
            validate_operations(
                [
                    {
                        "op": "feature_state",
                        "action": "suppress",
                        "targets": ["sk1"],
                        "purge_label": True,
                    }
                ]
            )
        captured: dict = {}

        async def fake_invoke(fn, ops_in, model_id, model_name, expected_revision):
            captured["ops"] = ops_in
            return {"job_id": "j_del", "status": "queued"}

        with patch.object(server, "invoke", side_effect=fake_invoke):
            asyncio.run(
                tools_feature.creo_delete_feature(
                    model_id="m1", expected_revision=2, targets="sk1", purge_label=True
                )
            )
        self.assertTrue(captured["ops"][0]["purge_label"])

    def test_counts_separates_pattern_instances_and_native_feature_nodes(self) -> None:
        insp = {
            "model_type": "part",
            "features": [
                {"id": 1, "name": "RIGHT", "pattern_status": 0, "grppattern_status": 0},
                {"id": 2, "name": "BASE", "pattern_status": 0, "grppattern_status": 0},
                {"id": 3, "name": "LUG_1", "pattern_status": 1, "grppattern_status": 0},
                {"id": 4, "name": "LUG_2", "pattern_status": 2, "grppattern_status": 0},
                {"id": 5, "name": "LUG_3", "pattern_status": 2, "grppattern_status": 0},
                {"id": 6, "name": "GRP_M1", "pattern_status": 0, "grppattern_status": 2},
            ],
        }
        summary = model_queries.inspection_summary(insp)
        counts = summary["counts"]
        self.assertEqual(counts["features"], 6)
        self.assertEqual(counts["pattern_instances"], 3)
        self.assertEqual(counts["native_feature_nodes"], 3)


if __name__ == "__main__":
    unittest.main()
