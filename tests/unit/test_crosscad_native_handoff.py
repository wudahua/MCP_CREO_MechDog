"""BUG-394 / BUG-395 native assembly handoff regression."""

import json
import re
import unittest

import crosscad_ir

from creo_mechdog.crosscad.exporter import normalize_creo_ir_source


class NativeHandoffTest(unittest.TestCase):
    def test_lock_and_cylinder_axis(self):
        hole_face = {
            "surface_type": "CYLINDER",
            "axis": [0, 0, -1],
            "normal": [1, 0, 0],
            "near_mm": [9, 0, 12],
            "origin_mm": [2, 0, 3],
            "radius_mm": 7,
        }
        pin_face = {
            "surface_type": "CYLINDER",
            "axis": [0, 0, 1],
            "normal": [1, 0, 0],
            "near_mm": [9, 0, 12],
            "origin_mm": [2, 0, 3],
            "radius_mm": 7,
        }
        top_plane = {
            "surface_type": "PLANE",
            "surface_orient": "out",
            "normal": [0, 0, 1],
            "near_mm": [0, 0, 20],
            "origin_mm": [0, 0, 20],
            "owner_feature_id": 40,
        }
        bottom_plane = {
            "surface_type": "PLANE",
            "surface_orient": "in",
            "normal": [0, 0, -1],
            "near_mm": [0, -1, 0],
            "origin_mm": [0, 0, 0],
            "owner_feature_id": 43,
        }
        base = {
            "rotation_matrix_row_major": [[1, 0, 0], [0, 1, 0], [0, 0, 1]],
            "translation_mm": [-0.0, 0, 0],
            "feature_id": 40,
            "model_name": "TEMP",
            "fixed": True,
            "constraints": [{"type_name": "fix"}],
        }
        pin = dict(
            base,
            feature_id=43,
            model_name="pin",
            fixed=False,
            constraints=[
                {"type_name": "default", "inactive": True},
                {
                    "type_name": "insert",
                    "assembly_reference": dict(hole_face, owner_feature_id=40),
                    "component_reference": pin_face,
                },
                {
                    "type_name": "mate",
                    "assembly_side": "yellow",
                    "component_side": "yellow",
                    "assembly_reference": top_plane,
                    "component_reference": bottom_plane,
                },
            ],
        )
        raw = {"model_type": "assembly", "components": [base, pin]}
        result = normalize_creo_ir_source(
            raw, schema_version="crosscad-ir/1.2", component_names={"TEMP": "mount_block"}
        )
        self.assertFalse(result.gaps)
        self.assertEqual(result.graph["document_type"], "assembly")
        self.assertIsNone(re.search(r"-0\.0(?![0-9])", json.dumps(result.graph)))
        report = crosscad_ir.validate(result.graph)
        self.assertTrue(report.ok, report.to_dict())
        self.assertEqual(report.gaps, [])
        first, second, lock, insert, coincident = result.graph["nodes"]
        self.assertEqual(first["source"]["path"], "parts/mount_block.ir.json")
        self.assertEqual(second["rotation_order"], "row_major")
        self.assertEqual(lock["mate_type"], "lock")
        self.assertEqual(lock["sides"], [{"component": first["id"], "kind": "component"}])
        # BUG-395: concentric omits alignment, canonicalizes axis dir, and adds kind="axis".
        self.assertNotIn("alignment", insert)
        self.assertEqual([s["kind"] for s in insert["sides"]], ["axis", "axis"])
        for side in insert["sides"]:
            self.assertEqual(side["anchor"]["dir"], [0.0, 0.0, 1.0])
            self.assertEqual(side["anchor"]["near"], [0.002, 0, 0.012])
        # BUG-395: coincident adds kind="face" and preserves opposing outward normals.
        self.assertEqual(coincident["alignment"], "anti_aligned")
        self.assertEqual([s["kind"] for s in coincident["sides"]], ["face", "face"])
        self.assertEqual(coincident["sides"][0]["anchor"]["dir"], [0.0, 0.0, 1.0])
        self.assertEqual(coincident["sides"][1]["anchor"]["dir"], [0.0, 0.0, -1.0])
        legacy = normalize_creo_ir_source(raw)
        self.assertEqual(len(legacy.graph["nodes"]), 4)
        self.assertNotIn("document_type", legacy.graph)
