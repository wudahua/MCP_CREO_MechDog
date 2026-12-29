"""DEV-148 (R-T05): explainable inspection_summary.single_material_solid verdict."""

from __future__ import annotations

import unittest

from creo_mechdog import bridge
from creo_mechdog.results.model_summary import (
    derive_single_material_solid,
    inspection_summary,
    normalize_summary,
)


def _part_inspection(*, has_solid, bodies_obj, active, with_material, lumps=1, disconnected=False):
    bc = {
        "objects": bodies_obj,
        "records": bodies_obj,
        "active": active,
        "with_material": with_material,
        "without_material": bodies_obj - with_material,
    }
    if lumps is not None:
        bc["connected_lumps"] = lumps
    if disconnected is not None:
        bc["disconnected_lump_detected"] = disconnected
    return {
        "model_type": "part",
        "healthy": True,
        "has_solid": has_solid,
        "bodies": [{"id": i} for i in range(bodies_obj)],
        "surfaces": [{"id": 1}] if has_solid else [],
        "edges": [],
        "quilts": [],
        "body_counts": bc,
    }


class SingleMaterialSolidTests(unittest.TestCase):
    def test_empty_body_plus_single_solid_is_true_and_preserves_raw_counts(self):
        summary = inspection_summary(
            _part_inspection(
                has_solid=True, bodies_obj=2, active=1, with_material=1, lumps=1, disconnected=False
            )
        )
        self.assertEqual(summary["counts"]["bodies"], 2)
        self.assertEqual(summary["body_counts"]["with_material"], 1)
        self.assertEqual(summary["body_counts"]["without_material"], 1)
        self.assertIs(summary["single_material_solid"], True)
        self.assertEqual(
            summary["single_material_solid_reason"],
            "single_material_body_single_connected_lump",
        )

    def test_pure_surface_is_false(self):
        summary = inspection_summary(
            _part_inspection(
                has_solid=False,
                bodies_obj=1,
                active=1,
                with_material=0,
                lumps=0,
                disconnected=False,
            )
        )
        self.assertIs(summary["single_material_solid"], False)
        self.assertEqual(summary["single_material_solid_reason"], "no_material_bodies")

    def test_two_material_bodies_is_false(self):
        summary = inspection_summary(
            _part_inspection(
                has_solid=True, bodies_obj=2, active=2, with_material=2, lumps=2, disconnected=False
            )
        )
        self.assertIs(summary["single_material_solid"], False)
        self.assertEqual(summary["single_material_solid_reason"], "multiple_material_bodies")

    def test_single_body_multiple_lumps_is_false(self):
        summary = inspection_summary(
            _part_inspection(
                has_solid=True, bodies_obj=1, active=1, with_material=1, lumps=2, disconnected=True
            )
        )
        self.assertIs(summary["single_material_solid"], False)
        self.assertEqual(summary["single_material_solid_reason"], "disconnected_lump_detected")

    def test_missing_connectivity_is_none_with_reason(self):
        summary = inspection_summary(
            _part_inspection(
                has_solid=True,
                bodies_obj=1,
                active=1,
                with_material=1,
                lumps=None,
                disconnected=None,
            )
        )
        self.assertIsNone(summary["single_material_solid"])
        self.assertEqual(summary["single_material_solid_reason"], "missing_connectivity_data")

    def test_conflicting_evidence_is_none_with_reason(self):
        verdict, reason = derive_single_material_solid(
            {
                "model_type": "part",
                "has_solid": True,
                "body_counts": {
                    "with_material": 0,
                    "connected_lumps": 0,
                    "disconnected_lump_detected": False,
                },
            }
        )
        self.assertIsNone(verdict)
        self.assertIn("conflicting", reason)

        verdict2, reason2 = derive_single_material_solid(
            {
                "model_type": "part",
                "has_solid": True,
                "body_counts": {
                    "with_material": 1,
                    "connected_lumps": 2,
                    "disconnected_lump_detected": False,
                },
            }
        )
        self.assertIsNone(verdict2)
        self.assertIn("conflicting", reason2)

    def test_assembly_is_none_not_applicable(self):
        summary = normalize_summary({"model_type": "assembly", "counts": {"components": 2}})
        self.assertIsNone(summary["single_material_solid"])
        self.assertEqual(summary["single_material_solid_reason"], "not_applicable_for_assembly")

    def test_summary_job_exposes_single_material_solid(self):
        insp = _part_inspection(
            has_solid=True, bodies_obj=2, active=1, with_material=1, lumps=1, disconnected=False
        )
        manifest = {
            "job_id": "e" * 32,
            "kind": "generic",
            "model_id": "f" * 32,
            "status": "succeeded",
            "revision": 1,
            "operations": [],
            "result": {"success": True, "inspection": insp},
        }
        s = bridge.summary_job(manifest)
        self.assertIs(s["result"]["single_material_solid"], True)
        self.assertEqual(
            s["result"]["single_material_solid_reason"],
            "single_material_body_single_connected_lump",
        )
