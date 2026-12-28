"""BUG-394 native assembly handoff regression."""

import json
import unittest

from creo_mechdog.crosscad.exporter import normalize_creo_ir_source


class NativeHandoffTest(unittest.TestCase):
    def test_lock_and_cylinder_axis(self):
        face = {
            "surface_type": "CYLINDER",
            "axis": [0, 0, 1],
            "normal": [1, 0, 0],
            "near_mm": [9, 0, 12],
            "origin_mm": [2, 0, 3],
            "radius_mm": 7,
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
                    "assembly_reference": dict(face, owner_feature_id=40),
                    "component_reference": face,
                },
            ],
        )
        raw = {"model_type": "assembly", "components": [base, pin]}
        result = normalize_creo_ir_source(
            raw, schema_version="crosscad-ir/1.2", component_names={"TEMP": "mount_block"}
        )
        self.assertFalse(result.gaps)
        self.assertEqual(result.graph["document_type"], "assembly")
        self.assertNotIn("-0.0", json.dumps(result.graph))
        first, second, lock, insert = result.graph["nodes"]
        self.assertEqual(first["source"]["path"], "parts/mount_block.ir.json")
        self.assertEqual(second["rotation_order"], "row_major")
        self.assertEqual(lock["mate_type"], "lock")
        self.assertEqual(lock["sides"], [{"component": first["id"], "kind": "component"}])
        anchor = insert["sides"][0]["anchor"]
        self.assertEqual(anchor["dir"], [0, 0, 1])
        self.assertEqual(anchor["near"], [0.002, 0, 0.012])
        legacy = normalize_creo_ir_source(raw)
        self.assertEqual(len(legacy.graph["nodes"]), 3)
        self.assertNotIn("document_type", legacy.graph)
