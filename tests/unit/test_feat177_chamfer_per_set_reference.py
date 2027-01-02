"""FEAT-177: per-set reference_surface on d1_d2 chamfer reference sets.

With reference_mode='sequential' each reference set may carry its own
``reference_surface`` so one chamfer op can chamfer edges on different faces
(each expanded chamfer feature writes its own PRO_E_RNDCH_REFERENCE_SURFACE);
the operation-level field stays the per-set fallback and the missing-surface
refusal keeps the SDK-based FEAT-071 wording.
"""

from __future__ import annotations

import unittest
from unittest import mock

from mcp.server.mcpserver.exceptions import ToolError
from pydantic import ValidationError

import server
from creo_mechdog.schema import ChamferOp, validate_operations
from tools.native_code import read_native

TOP_FACE = {"kind": "surface", "id": 12}
BOTTOM_FACE = {"kind": "surface", "id": 34}
MISSING_SURFACE_ERROR = (
    "chamfer_type='d1_d2' requires reference_surface: the SDK-required "
    "PRO_E_RNDCH_REFERENCE_SURFACE; it is not inferred from reference order"
)


def edge_set(edge_id, surface=None):
    reference = {"edge": {"kind": "edge", "id": edge_id}}
    if surface is not None:
        reference["reference_surface"] = surface
    return reference


def d1_payload(references, **overrides):
    payload = {
        "op": "chamfer",
        "label": "hole_break",
        "references": references,
        "chamfer_type": "d1_d2",
        "distance_1": 1.0,
        "distance_2": 1.0,
        "reference_mode": "sequential",
    }
    payload.update(overrides)
    return payload


class PerSetReferenceSurfaceSchemaTests(unittest.TestCase):
    def test_each_set_serializes_its_own_reference_surface(self):
        # Two end faces of one through hole: each sequential feature gets its own
        # PRO_E_RNDCH_REFERENCE_SURFACE from its own set.
        references = [edge_set(7, TOP_FACE), edge_set(8, BOTTOM_FACE)]
        dumped = validate_operations([d1_payload(references)])[0]
        self.assertEqual(dumped["references"], references)
        self.assertEqual(dumped["references"][0]["reference_surface"], TOP_FACE)
        self.assertEqual(dumped["references"][1]["reference_surface"], BOTTOM_FACE)
        self.assertEqual(dumped["reference_mode"], "sequential")

    def test_set_without_surface_falls_back_to_the_operation_level(self):
        references = [edge_set(7, TOP_FACE), edge_set(8)]
        dumped = validate_operations([d1_payload(references, reference_surface=BOTTOM_FACE)])[0]
        self.assertEqual(dumped["reference_surface"], BOTTOM_FACE)
        self.assertEqual(dumped["references"][0]["reference_surface"], TOP_FACE)
        self.assertNotIn("reference_surface", dumped["references"][1])

    def test_missing_reference_surface_everywhere_keeps_the_sdk_error(self):
        for references in (
            [edge_set(7)],
            [edge_set(7, TOP_FACE), edge_set(8)],
            [edge_set(7), edge_set(8, BOTTOM_FACE)],
        ):
            with self.subTest(references=references):
                with self.assertRaises(ValidationError) as ctx:
                    ChamferOp.model_validate(d1_payload(references))
                self.assertIn(MISSING_SURFACE_ERROR, str(ctx.exception))

    def test_per_set_surfaces_are_refused_outside_sequential(self):
        for mode in (None, "single_feature", "batch"):
            payload = d1_payload([edge_set(7, TOP_FACE), edge_set(8, BOTTOM_FACE)])
            if mode is None:
                payload.pop("reference_mode")
            else:
                payload["reference_mode"] = mode
            with self.subTest(mode=mode):
                with self.assertRaises(ValidationError) as ctx:
                    ChamferOp.model_validate(payload)
                message = str(ctx.exception)
                self.assertIn("per-set reference_surface", message)
                self.assertIn("reference_mode='sequential'", message)
        # The refusal is uniform: even one set with its own surface needs
        # reference_mode='sequential', so the contract never depends on set count.
        with self.assertRaises(ValidationError) as ctx:
            ChamferOp.model_validate(
                d1_payload([edge_set(7, TOP_FACE)], reference_mode="single_feature")
            )
        self.assertIn("reference_mode='sequential'", str(ctx.exception))

    def test_per_set_selector_must_identify_one_surface(self):
        ambiguous = {
            "kind": "geometry_selector",
            "target": "surface",
            "axis": [0, 0, 1],
            "radius_mm": 5,
            "center_mm": [0, 0, 0],
            "coaxial": "any",
            "tolerance_mm": 0.001,
        }
        with self.assertRaises(ValidationError) as ctx:
            ChamferOp.model_validate(d1_payload([edge_set(7, ambiguous)]))
        self.assertIn("must name one face", str(ctx.exception))

    def test_single_set_and_legacy_usage_are_unchanged(self):
        references = [edge_set(7)]
        payload = {
            "op": "chamfer",
            "label": "break_edge",
            "references": references,
            "chamfer_type": "d1_d2",
            "distance_1": 2.0,
            "distance_2": 3.0,
            "reference_surface": TOP_FACE,
        }
        self.assertEqual(
            validate_operations([payload]),
            [
                {
                    "op": "chamfer",
                    "label": "break_edge",
                    "references": references,
                    "distance_1": 2.0,
                    "distance_2": 3.0,
                    "reference_surface": TOP_FACE,
                }
            ],
        )
        legacy = {
            "op": "chamfer",
            "label": "bevel",
            "size": 1.5,
            "references": [{"edge": {"kind": "edge", "id": 7}}],
        }
        self.assertEqual(validate_operations([legacy]), [legacy])

    def test_legacy_chamfer_types_are_unaffected(self):
        # equal_distance keeps ignoring wrapper keys it never reads, exactly as
        # before FEAT-177; only d1_d2 consumes per-set reference_surface.
        payload = {
            "op": "chamfer",
            "label": "bevel",
            "size": 1.0,
            "references": [edge_set(7, TOP_FACE)],
        }
        dumped = validate_operations([payload])[0]
        self.assertEqual(dumped["size"], 1.0)
        self.assertEqual(dumped["references"], payload["references"])


class StandaloneToolContractTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.enterContext(mock.patch.object(server.startup, "require_ready"))

    async def submit(self, **arguments):
        def validated_submit(operations, *_args):
            return {"job_id": "fixture", "operations": validate_operations(operations)}

        with mock.patch.object(server.general, "submit", side_effect=validated_submit) as submit:
            result = await server.creo_chamfer("model", 7, "hole_break", **arguments)
        return result, submit.call_args.args[0]

    async def test_standalone_forwards_per_set_reference_surfaces(self):
        references = [edge_set(7, TOP_FACE), edge_set(8, BOTTOM_FACE)]
        result, submitted = await self.submit(
            references=references,
            chamfer_type="d1_d2",
            distance_1=1.0,
            distance_2=1.0,
            reference_mode="sequential",
        )
        self.assertEqual(submitted[0]["references"], references)
        self.assertEqual(result["operations"][0]["references"], references)

    async def test_standalone_refuses_per_set_surfaces_outside_sequential(self):
        with self.assertRaisesRegex(ToolError, "reference_mode='sequential'"):
            await self.submit(
                references=[edge_set(7, TOP_FACE), edge_set(8, BOTTOM_FACE)],
                chamfer_type="d1_d2",
                distance_1=1.0,
                distance_2=1.0,
            )


class NativeTreeContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.full_source = read_native("generic.cpp")
        source = cls.full_source
        start = source.index("J generic_round(")
        end = source.find("J generic_shell(", start)
        if end == -1:
            end = len(source)
        cls.source = source[start:end]

    def test_each_set_writes_its_own_reference_surface_with_operation_fallback(self):
        for token in (
            'refs.contains("reference_surface")',
            'refs.at("reference_surface")',
            "PRO_E_RNDCH_REFERENCE_SURFACE",
            'op.at(angle_chamfer ? "angle_reference" : "reference_surface")',
        ):
            with self.subTest(token=token):
                self.assertIn(token, self.source)

    def test_expanded_edge_wrappers_keep_the_set_reference_surface(self):
        # The shared wrapper helper sits outside generic_round(), so it is read
        # from the whole generic family.
        self.assertIn(
            'expanded["reference_surface"] = source_set.at("reference_surface");', self.full_source
        )
        self.assertIn("resolved_refs.push_back(expanded_edge_set(refs, eid));", self.source)
        compact_source = "".join(self.source.split())
        self.assertIn(
            "resolved_refs.push_back(expanded_edge_set(refs,mid.get<int>()));", compact_source
        )


if __name__ == "__main__":
    unittest.main()
