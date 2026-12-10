"""Unit tests for FEAT-124: ExtrudeOp depth_type='to_surface' and depth2_type='to_surface'."""

from __future__ import annotations

import unittest

from pydantic import ValidationError

from creo_mechdog.results.annotations import EXTRUDE_DEPTH2_TYPES, EXTRUDE_DEPTH_TYPES
from creo_mechdog.schema import ExtrudeOp


class TestExtrudeToSurfaceSchema(unittest.TestCase):
    def test_to_surface_add_and_cut_and_surface_accepted(self) -> None:
        ref = {"kind": "datum_plane", "label": "stop_plane"}
        for mode in ("add", "cut", "surface"):
            op = ExtrudeOp(
                op="extrude",
                label="ext1",
                sketch="sk1",
                mode=mode,
                depth_type="to_surface",
                to_surface_ref=ref,
            )
            self.assertEqual(op.depth_type, "to_surface")
            self.assertEqual(op.to_surface_ref, ref)

    def test_depth2_to_surface_accepted_with_blind_or_to_surface_side1(self) -> None:
        ref1 = {"kind": "datum_plane", "label": "p_pos"}
        ref2 = {"kind": "datum_plane", "label": "p_neg"}
        op1 = ExtrudeOp(
            op="extrude",
            label="ext_two_surf",
            sketch="sk1",
            depth_type="to_surface",
            to_surface_ref=ref1,
            depth2_type="to_surface",
            depth2_surface_ref=ref2,
        )
        self.assertEqual(op1.depth2_type, "to_surface")
        self.assertEqual(op1.depth2_surface_ref, ref2)

        op2 = ExtrudeOp(
            op="extrude",
            label="ext_blind_and_surf",
            sketch="sk1",
            depth=10.0,
            depth2_type="to_surface",
            depth2_surface_ref=ref2,
        )
        self.assertEqual(op2.depth, 10.0)
        self.assertEqual(op2.depth2_type, "to_surface")

    def test_to_surface_validation_rejects_missing_or_conflicting_fields(self) -> None:
        ref = {"kind": "datum_plane", "label": "stop_plane"}
        with self.assertRaises(ValidationError):
            ExtrudeOp(op="extrude", label="bad1", sketch="sk1", depth_type="to_surface")
        with self.assertRaises(ValidationError):
            ExtrudeOp(
                op="extrude",
                label="bad2",
                sketch="sk1",
                depth_type="to_surface",
                to_surface_ref=ref,
                direction="symmetric",
            )
        with self.assertRaises(ValidationError):
            ExtrudeOp(op="extrude", label="bad3", sketch="sk1", depth=10.0, to_surface_ref=ref)
        with self.assertRaises(ValidationError):
            ExtrudeOp(
                op="extrude",
                label="bad4",
                sketch="sk1",
                depth=10.0,
                depth2_type="to_surface",
            )
        with self.assertRaises(ValidationError):
            ExtrudeOp(
                op="extrude",
                label="bad5",
                sketch="sk1",
                depth=10.0,
                depth2=5.0,
                depth2_type="to_surface",
                depth2_surface_ref=ref,
            )
        with self.assertRaises(ValidationError):
            ExtrudeOp(
                op="extrude",
                label="bad6",
                sketch="sk1",
                depth=10.0,
                depth2_surface_ref=ref,
            )

    def test_annotations_include_to_surface(self) -> None:
        self.assertIn("to_surface", EXTRUDE_DEPTH_TYPES)
        self.assertIn("to_surface", EXTRUDE_DEPTH2_TYPES)


if __name__ == "__main__":
    unittest.main()
