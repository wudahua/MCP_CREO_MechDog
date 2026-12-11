"""Unit tests for FEAT-152, FEAT-153, and BUG-275 (hole placement, selector & callback guidance)."""

from __future__ import annotations

import unittest

from creo_mechdog import references, server
from creo_mechdog.schema import validate_operations


class HolePlacementAndSlotErrorsTests(unittest.TestCase):
    def test_point_without_kind_rejected_offline_with_slot_and_accepted_forms(self) -> None:
        with self.assertRaises(ValueError) as ctx:
            validate_operations(
                [
                    {
                        "op": "hole",
                        "label": "h1",
                        "placement": {"type": "point", "x": 10, "y": 10, "z": 10},
                        "reference1": {"kind": "datum_plane", "axis": "x"},
                        "reference2": {"kind": "datum_plane", "axis": "y"},
                        "diameter": 6,
                        "depth": 10,
                    }
                ]
            )
        msg = str(ctx.exception)
        self.assertIn("hole.placement", msg)
        self.assertIn("feature_face", msg)
        self.assertIn("point_on_face", msg)

    def test_feature_face_and_point_on_face_accepted_offline(self) -> None:
        ops1 = validate_operations(
            [
                {
                    "op": "hole",
                    "label": "h_ff",
                    "placement": {"kind": "feature_face", "feature": "ext1", "face": "top"},
                    "reference1": {"kind": "datum_plane", "axis": "x"},
                    "reference2": {"kind": "datum_plane", "axis": "y"},
                    "diameter": 6,
                    "depth": 10,
                }
            ]
        )
        self.assertEqual(ops1[0]["placement"]["kind"], "feature_face")

        ops2 = validate_operations(
            [
                {
                    "op": "hole",
                    "label": "h_pof",
                    "placement": {
                        "kind": "point_on_face",
                        "point_mm": [10.0, 10.0, 10.0],
                        "normal": [0, 0, 1],
                    },
                    "diameter": 6,
                    "depth": 10,
                }
            ]
        )
        self.assertEqual(ops2[0]["placement"]["kind"], "point_on_face")
        self.assertIsNone(ops2[0].get("reference1"))
        self.assertIsNone(ops2[0].get("reference2"))

    def test_references_creo_hole_documents_same_plan_alternatives(self) -> None:
        caps = references.reference_capabilities()
        self.assertIn("hole_same_plan_placement", caps["syntax"])
        self.assertIn("point_on_face", str(caps["syntax"]["hole_same_plan_placement"]))


class RoundMaterialDeltaRangeAndCallbackChecklistTests(unittest.IsolatedAsyncioTestCase):
    def test_expected_material_delta_mm3_validation(self) -> None:
        ops = validate_operations(
            [
                {
                    "op": "round",
                    "label": "r1",
                    "size": 2.0,
                    "references": [{"edge": {"kind": "edge", "id": 1}}],
                    "expected_material_delta_mm3": {"min": -20.0, "max": -5.0},
                }
            ]
        )
        self.assertEqual(ops[0]["expected_material_delta_mm3"], {"min": -20.0, "max": -5.0})

        with self.assertRaises(ValueError):
            validate_operations(
                [
                    {
                        "op": "round",
                        "label": "r_bad",
                        "size": 2.0,
                        "references": [{"edge": {"kind": "edge", "id": 1}}],
                        "expected_material_delta_mm3": {"min": 10.0, "max": 2.0},
                    }
                ]
            )

    async def test_capabilities_exposes_callback_checklist(self) -> None:
        from creo_mechdog import capability_pages

        capability_pages.reset_snapshot()
        caps = await server.creo_capabilities()
        cb = caps.get("direct_blend_callback") or caps["overview"]["direct_blend_callback"]
        self.assertIn("callback_readiness_reason", cb)
        self.assertIn("manual_setup_checklist", cb)
        self.assertEqual(len(cb["manual_setup_checklist"]), 3)


if __name__ == "__main__":
    unittest.main()
