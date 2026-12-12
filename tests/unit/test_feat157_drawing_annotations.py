"""Unit tests for FEAT-157 native drawing annotations and DRW copy import."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from pydantic import ValidationError

from creo_mechdog import generic_bridge, open_file
from creo_mechdog import server as _server  # noqa: F401
from creo_mechdog.schema import validate_operations
from creo_mechdog.server_parts import registry


class DrawingAnnotationsTest(unittest.TestCase):
    def test_existing_and_edge_dimension_routes(self):
        tolerance = dict(op="drawing_dimension_tolerance", mode="symmetric", upper=0.1, lower=-0.1)
        existing = validate_operations([{**tolerance, "dimension_id": 7}])[0]
        self.assertEqual(existing["dimension_id"], 7)
        self.assertTrue(existing["enable_tol_display"])
        self.assertNotIn("attachment", existing)
        # Multiple unlabeled tolerance ops in a single plan must not collide on label=None
        pair = validate_operations(
            [
                {**tolerance, "dimension_id": 7},
                {**tolerance, "dimension_id": 7, "mode": "limits", "upper": 0.13, "lower": -0.06},
            ]
        )
        self.assertEqual(len(pair), 2)
        created = validate_operations(
            [
                {
                    **tolerance,
                    "label": "bore_tol",
                    "enable_tol_display": False,
                    "attachment": {"view": 0, "edge_id": 42},
                    "position": [30, 50],
                }
            ]
        )[0]
        self.assertEqual(created["label"], "bore_tol")
        self.assertFalse(created["enable_tol_display"])
        self.assertEqual(created["attachment"]["parameter"], 0.5)
        for extra in (
            {"dimension_id": 7, "lower": 0.1},
            {"dimension_id": 7, "upper": -0.2},
            {"dimension_id": 7, "position": [30, 50]},
            {"attachment": {"view": 0, "edge_id": 42}},
        ):
            with self.subTest(extra=extra), self.assertRaises((ValidationError, ValueError)):
                validate_operations([{**tolerance, **extra}])

    def test_gdt_datum_and_diameter_rules(self):
        frame = dict(
            op="drawing_gtol",
            label="position",
            characteristic="position",
            diameter=True,
            tolerance=0.05,
            position=[140, 50],
            datums=["A", "B"],
        )
        self.assertEqual(validate_operations([frame])[0]["datums"], ["A", "B"])
        for invalid in (
            {"characteristic": "flatness"},
            {"characteristic": "parallelism", "datums": []},
            {"datums": ["A", "A"]},
            {"datums": ["a"]},
            {"tolerance": 0},
        ):
            with self.subTest(invalid=invalid), self.assertRaises((ValidationError, ValueError)):
                validate_operations([{**frame, **invalid}])

    def test_roughness_value_and_attachment_are_explicit(self):
        roughness = dict(op="drawing_roughness", label="finish", ra_um=1.6, position=[12, 15])
        result = validate_operations([roughness])[0]
        self.assertEqual(result["process"], "unspecified")
        self.assertNotIn("attachment", result)
        with self.assertRaises((ValidationError, ValueError)):
            validate_operations([{**roughness, "ra_um": 0}])
        with self.assertRaises((ValidationError, ValueError)):
            validate_operations(
                [{**roughness, "attachment": {"view": 0, "edge_id": 2, "parameter": 1.1}}]
            )

    def test_drawing_delete_supports_gtol_and_roughness(self):
        for kind in ("gtol", "roughness"):
            op = validate_operations([{"op": "drawing_delete", "kind": kind, "target": "ann_1"}])[0]
            self.assertEqual(op["kind"], kind)
            self.assertEqual(op["target"], "ann_1")

    def test_select_file_supports_drw_kinds(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            drw1 = root / "sample.drw.1"
            drw2 = root / "sample.drw.2"
            prt1 = root / "sample.prt.1"
            drw1.write_bytes(b"v1")
            drw2.write_bytes(b"v2")
            prt1.write_bytes(b"p1")
            selected, kind, version = open_file.select_file(
                str(root / "sample.drw"), kinds={"drw": "drawing"}
            )
            self.assertEqual(selected, drw2)
            self.assertEqual(kind, "drawing")
            self.assertIsNone(version)
            selected_explicit, _, version_explicit = open_file.select_file(
                str(drw1), kinds={"drw": "drawing"}
            )
            self.assertEqual(selected_explicit, drw1)
            self.assertEqual(version_explicit, 1)
            with self.assertRaises(ValueError):
                open_file.select_file(str(prt1), kinds={"drw": "drawing"})

    def test_submit_rejects_invalid_drawing_import_and_missing_symbol(self):
        import_op = [{"op": "drawing_import", "source_path": r"C:\missing\a.drw"}]
        with self.assertRaises(ValueError):
            generic_bridge.submit(import_op, model_id="a" * 32, model_type="drawing")
        with self.assertRaises(ValueError):
            generic_bridge.submit(import_op, readonly=True, model_type="drawing")
        with self.assertRaises(ValueError):
            generic_bridge.submit(import_op, model_type="part")
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(
                generic_bridge.bridge, "config", return_value={"creo_root": tmp}
            ):
                with self.assertRaises(ValueError) as ctx:
                    generic_bridge.submit(
                        [
                            {
                                "op": "drawing_roughness",
                                "label": "ra_top",
                                "ra_um": 3.2,
                                "position": [20, 20],
                            }
                        ],
                        model_id="a" * 32,
                        expected_revision=1,
                        model_type="drawing",
                    )
                self.assertIn("surface-finish symbol is unavailable", str(ctx.exception))

    def test_registry_exposes_four_annotation_tools(self):
        names = {fn.__name__ for fn, _ in registry.TOOLS}
        for expected in (
            "creo_import_drawing",
            "creo_drawing_dimension_tolerance",
            "creo_drawing_gtol",
            "creo_drawing_roughness",
        ):
            self.assertIn(expected, names)


if __name__ == "__main__":
    unittest.main()
