"""BUG-309: regression tests ensuring creo_execute_ir does not fail double validation."""

from __future__ import annotations

import copy
import unittest
from unittest import mock

from creo_mechdog import server
from creo_mechdog.ir_compiler import compile_ir
from creo_mechdog.schema import validate_operations
from creo_mechdog.server_parts import tools_model


def _ir_extrude_and_round() -> dict:
    return {
        "schema_version": "creo-ir/1.0",
        "units": "mm",
        "model_name": "bug309_ir_ext",
        "nodes": [
            {
                "id": "sk1",
                "type": "sketch",
                "plane": "XY",
                "entities": [{"type": "rectangle", "name": "r", "min": [0, 0], "max": [30, 20]}],
            },
            {"id": "blk", "type": "extrude", "sketch": "sk1", "depth": 10},
            {
                "id": "rnd",
                "type": "round",
                "size": 2.0,
                "references": [
                    {
                        "edge": {
                            "kind": "semantic_ref",
                            "target": "edge",
                            "bbox_mm": {"min": [-0.5, -0.5, 9.5], "max": [30.5, 0.5, 10.5]},
                            "length_mm": 30.0,
                            "length_tolerance_mm": 0.2,
                        }
                    }
                ],
            },
        ],
    }


def _ir_chamfer_d1_d2() -> dict:
    return {
        "schema_version": "creo-ir/1.0",
        "units": "mm",
        "model_name": "bug309_ir_chm",
        "nodes": [
            {
                "id": "sk1",
                "type": "sketch",
                "plane": "XY",
                "entities": [{"type": "rectangle", "name": "r", "min": [0, 0], "max": [20, 20]}],
            },
            {"id": "blk", "type": "extrude", "sketch": "sk1", "depth": 10},
            {
                "id": "chm",
                "type": "chamfer",
                "chamfer_type": "d1_d2",
                "distance_1": 1.0,
                "distance_2": 2.0,
                "reference_surface": {"kind": "plane", "normal": [0, 0, 1], "offset": 10.0},
                "references": [
                    {
                        "edge": {
                            "kind": "semantic_ref",
                            "target": "edge",
                            "bbox_mm": {"min": [-0.5, -0.5, 9.5], "max": [20.5, 0.5, 10.5]},
                        }
                    }
                ],
            },
        ],
    }


def _ir_bspline_tangents() -> dict:
    return {
        "schema_version": "creo-ir/1.0",
        "units": "mm",
        "model_name": "bug309_ir_bs",
        "nodes": [
            {
                "id": "sk1",
                "type": "sketch",
                "plane": "XY",
                "entities": [
                    {"type": "line", "name": "l1", "start": [0, 0], "end": [0, 5]},
                    {
                        "type": "b_spline",
                        "name": "bs1",
                        "degree": 3,
                        "through_points": [[0, 5], [15, 10], [30, 5]],
                        "start_tangent": [1, 0.5],
                        "end_tangent": [1, -0.5],
                    },
                    {"type": "line", "name": "l2", "start": [30, 5], "end": [30, 0]},
                    {"type": "line", "name": "l3", "start": [30, 0], "end": [0, 0]},
                ],
            },
            {"id": "ext1", "type": "extrude", "sketch": "sk1", "depth": 5},
        ],
    }


class TestBug309ExecuteIRDoubleValidate(unittest.TestCase):
    def test_compiled_raw_operations_survive_submit_revalidation(self) -> None:
        for builder in (_ir_extrude_and_round, _ir_chamfer_d1_d2, _ir_bspline_tangents):
            compiled = compile_ir(builder())
            self.assertEqual(len(compiled.raw_operations), len(compiled.operations))
            revalidated = validate_operations(copy.deepcopy(compiled.raw_operations))
            self.assertEqual(len(revalidated), len(compiled.operations))

        # Confirm the old bug condition: validated_ops itself carries defaulted_fields
        # that StrictModel(extra="forbid") rejects if re-submitted.
        compiled_ext = compile_ir(_ir_extrude_and_round())
        self.assertIn("defaulted_fields", compiled_ext.operations[1])
        self.assertNotIn("defaulted_fields", compiled_ext.raw_operations[1])


class TestBug309ServerForwarding(unittest.IsolatedAsyncioTestCase):
    async def test_creo_execute_ir_forwards_raw_operations(self) -> None:
        crosscad_doc = {
            "schema_version": "crosscad-ir/1.0",
            "units": "meters",
            "model_name": "bug309_ir_ext",
            "nodes": [
                {"id": "b1", "type": "box", "width": 0.030, "depth": 0.020, "height": 0.010},
            ],
        }
        facade = mock.Mock()
        facade.invoke = mock.AsyncMock(return_value={"job_id": "j309", "status": "queued"})
        with mock.patch.object(tools_model, "_facade", facade):
            receipt = await server.creo_execute_ir(crosscad_doc)
        self.assertEqual(receipt["job_id"], "j309")
        forwarded_ops = facade.invoke.call_args.args[1]
        self.assertNotIn("defaulted_fields", forwarded_ops[1])
        # Passing forwarded_ops through general.submit's validator must succeed.
        validate_operations(copy.deepcopy(forwarded_ops))


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
