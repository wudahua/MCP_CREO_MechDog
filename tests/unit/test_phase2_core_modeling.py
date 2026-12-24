"""Offline unit tests for Phase 2: FEAT-114, FEAT-098, FEAT-101, FEAT-094."""

from __future__ import annotations

import unittest

from pydantic import ValidationError

from creo_mechdog.contour_union import auto_union_touching_contours
from creo_mechdog.loft_append import (
    CallbackFreeLoftLimitError,
    validate_callback_free_loft_limits,
)
from creo_mechdog.plan_mirror import adapt_feature_mirrors
from creo_mechdog.schema import validate_operations


class Feat114ContourUnionAndDatumCleanupTests(unittest.TestCase):
    def test_circle_plus_overlapping_rectangle_analytic_union(self) -> None:
        ops = [
            {
                "op": "sketch",
                "label": "sk_lug",
                "plane": "XY",
                "entities": [
                    {"type": "rectangle", "name": "r1", "min": [0.0, -5.0], "max": [20.0, 5.0]},
                    {"type": "circle", "name": "c1", "center": [20.0, 0.0], "radius": 8.0},
                ],
            }
        ]
        updated, adaptations = auto_union_touching_contours(ops)
        self.assertEqual(len(adaptations), 1)
        self.assertEqual(adaptations[0]["mode"], "analytic_line_arc_union")
        ents = updated[0]["entities"]
        types = {e["type"] for e in ents}
        self.assertEqual(types, {"line", "arc"})
        # Must pass schema validation cleanly
        validate_operations(updated)

    def test_two_overlapping_circles_analytic_union(self) -> None:
        ops = [
            {
                "op": "sketch",
                "label": "sk_fig8",
                "plane": "XY",
                "entities": [
                    {"type": "circle", "name": "c1", "center": [-6.0, 0.0], "radius": 10.0},
                    {"type": "circle", "name": "c2", "center": [6.0, 0.0], "radius": 10.0},
                ],
            }
        ]
        updated, adaptations = auto_union_touching_contours(ops)
        self.assertEqual(len(adaptations), 1)
        self.assertEqual(adaptations[0]["mode"], "analytic_line_arc_union")
        ents = updated[0]["entities"]
        self.assertTrue(all(e["type"] == "arc" for e in ents))
        self.assertGreaterEqual(len(ents), 4)
        validate_operations(updated)

    def test_feature_state_clean_orphan_datums_flag(self) -> None:
        ops_def = validate_operations(
            [{"op": "feature_state", "action": "delete", "targets": ["ext1"]}]
        )
        self.assertTrue(ops_def[0]["clean_orphan_datums"])
        ops_off = validate_operations(
            [
                {
                    "op": "feature_state",
                    "action": "delete",
                    "targets": ["ext1"],
                    "clean_orphan_datums": False,
                }
            ]
        )
        self.assertFalse(ops_off[0]["clean_orphan_datums"])


class Feat098AssociativeMirrorTests(unittest.TestCase):
    def test_associative_mirror_bypasses_static_plan_expansion(self) -> None:
        ops = [
            {
                "op": "sketch",
                "label": "sk1",
                "plane": "XY",
                "entities": [
                    {"type": "rectangle", "name": "r1", "min": [5.0, 0.0], "max": [15.0, 10.0]}
                ],
            },
            {"op": "extrude", "label": "ext1", "sketch": "sk1", "mode": "add", "depth": 12.0},
            {
                "op": "mirror",
                "label": "mir1",
                "plane": {"kind": "datum_plane", "axis": "x"},
                "references": [{"kind": "feature", "label": "ext1"}],
                "associative": True,
            },
        ]
        validated = validate_operations(ops)
        self.assertTrue(validated[2]["associative"])
        adapted, adaptations = adapt_feature_mirrors(ops)
        self.assertEqual(adaptations, [])
        self.assertEqual(len(adapted), 3)
        self.assertEqual(adapted[2]["op"], "mirror")
        self.assertTrue(adapted[2]["associative"])


class Feat101BoundaryBlendContinuityTests(unittest.TestCase):
    def test_tangent_stretch_accepted_and_unmeasured_guide_refused(self) -> None:
        ops = validate_operations(
            [
                {
                    "op": "surface_loft",
                    "label": "sl1",
                    "sections": [{"kind": "edge", "id": 10}, {"kind": "edge", "id": 11}],
                    "boundary_conditions": [
                        {"boundary": "first_section", "condition": "tangent", "stretch": 1.5},
                        {"boundary": "last_section", "condition": "tangent", "stretch": 0.8},
                    ],
                }
            ]
        )
        bcs = ops[0]["boundary_conditions"]
        self.assertEqual(len(bcs), 2)
        self.assertAlmostEqual(bcs[0]["stretch"], 1.5)
        self.assertAlmostEqual(bcs[1]["stretch"], 0.8)
        with self.assertRaises(ValidationError):
            validate_operations(
                [
                    {
                        "op": "surface_loft",
                        "label": "sl_guide",
                        "sections": [{"kind": "edge", "id": 10}, {"kind": "edge", "id": 11}],
                        "guides": [{"kind": "edge", "id": 12}, {"kind": "edge", "id": 13}],
                        "boundary_conditions": [
                            {"boundary": "first_guide", "condition": "tangent"}
                        ],
                    }
                ]
            )

    def test_invalid_stretch_and_curvature_fail_closed(self) -> None:
        with self.assertRaises(ValidationError):
            validate_operations(
                [
                    {
                        "op": "surface_loft",
                        "label": "sl_bad_s",
                        "sections": [{"kind": "edge", "id": 10}, {"kind": "edge", "id": 11}],
                        "boundary_conditions": [
                            {"boundary": "first_section", "condition": "tangent", "stretch": 0.0}
                        ],
                    }
                ]
            )
        with self.assertRaises(ValidationError):
            validate_operations(
                [
                    {
                        "op": "surface_loft",
                        "label": "sl_curv",
                        "sections": [{"kind": "edge", "id": 10}, {"kind": "edge", "id": 11}],
                        "boundary_conditions": [
                            {"boundary": "first_section", "condition": "curvature"}
                        ],
                    }
                ]
            )


class Feat094CallbackFreeLoftAppendTests(unittest.TestCase):
    def test_7_and_8_smooth_sections_accepted(self) -> None:
        secs7 = [{"offset": float(i * 10), "entities": []} for i in range(7)]
        secs8 = [{"offset": float(i * 10), "entities": []} for i in range(8)]
        r7 = validate_callback_free_loft_limits(secs7, interpolation="smooth", mode="add")
        r8 = validate_callback_free_loft_limits(secs8, interpolation="smooth", mode="new_body")
        self.assertEqual(r7["section_count"], 7)
        self.assertEqual(r8["section_count"], 8)

    def test_9_smooth_or_7_straight_or_guides_fail_closed(self) -> None:
        secs9 = [{"offset": float(i * 10), "entities": []} for i in range(9)]
        with self.assertRaises(CallbackFreeLoftLimitError) as ctx9:
            validate_callback_free_loft_limits(secs9, interpolation="smooth")
        self.assertEqual(ctx9.exception.code, "LOFT_CALLBACK_FREE_LIMIT_EXCEEDED")

        secs7 = [{"offset": float(i * 10), "entities": []} for i in range(7)]
        with self.assertRaises(CallbackFreeLoftLimitError) as ctx7:
            validate_callback_free_loft_limits(secs7, interpolation="straight")
        self.assertEqual(ctx7.exception.code, "LOFT_CALLBACK_FREE_LIMIT_EXCEEDED")

        secs2 = [{"offset": 0.0, "entities": []}, {"offset": 20.0, "entities": []}]
        with self.assertRaises(CallbackFreeLoftLimitError) as ctxg:
            validate_callback_free_loft_limits(secs2, interpolation="straight", guides=["g1"])
        self.assertEqual(ctxg.exception.code, "LOFT_CALLBACK_FREE_GUIDES_UNSUPPORTED")


if __name__ == "__main__":
    unittest.main()
