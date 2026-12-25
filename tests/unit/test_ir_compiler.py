"""Unit tests for Creo Feature Graph IR compiler and zero-side-effect admission gate."""

from __future__ import annotations

import asyncio
import json
import unittest
from unittest.mock import patch

from creo_mechdog import server
from creo_mechdog.ir_compiler import (
    ACCEPTED_MODEL_TYPES,
    ACCEPTED_SCHEMA_VERSIONS,
    ACCEPTED_UNITS,
    SUPPORTED_NODE_TYPES,
    IRValidationError,
    compile_ir,
    load_ir_contract,
)


class IRCompilerTests(unittest.TestCase):
    def test_contract_arrays_match_compiler_constants(self) -> None:
        contract = load_ir_contract()
        subset = contract["covered_subset"]
        self.assertEqual(set(subset["schema_versions"]), set(ACCEPTED_SCHEMA_VERSIONS))
        self.assertEqual(set(subset["units"]), set(ACCEPTED_UNITS))
        self.assertEqual(set(subset["model_types"]), set(ACCEPTED_MODEL_TYPES))
        self.assertEqual(set(subset["node_types"]), set(SUPPORTED_NODE_TYPES))

    def test_valid_box_and_fillet_semantic_ref_lowering(self) -> None:
        ir = {
            "schema_version": "creo-ir/1.0",
            "units": "mm",
            "model_name": "ir_block",
            "assertions": {"require_solid": True},
            "nodes": [
                {
                    "id": "base_box",
                    "type": "box",
                    "width_mm": 80.0,
                    "depth_mm": 50.0,
                    "height_mm": 20.0,
                },
                {
                    "id": "top_edge_fillet",
                    "type": "fillet",
                    "radius": 2.0,
                    "references": [
                        {
                            "edge": {
                                "kind": "semantic_ref",
                                "target": "edge",
                                "bbox_mm": {"min": [-41, 24, 19], "max": [41, 26, 21]},
                                "length_mm": 80.0,
                                "length_tolerance_mm": 0.1,
                                "adjacent_normals": [[0, 0, 1], [0, 1, 0]],
                            }
                        }
                    ],
                },
            ],
        }
        compiled = compile_ir(ir)
        self.assertEqual(compiled.model_name, "ir_block")
        self.assertEqual([op["op"] for op in compiled.operations], ["sketch", "extrude", "round"])
        self.assertEqual(compiled.operations[2]["size"], 2.0)
        self.assertEqual(compiled.node_to_labels["base_box"], ["base_box_sk", "base_box"])

    def test_missing_units_rejected_offline(self) -> None:
        ir = {
            "schema_version": "creo-ir/1.0",
            "nodes": [
                {"id": "base", "type": "box", "width_mm": 40, "depth_mm": 30, "height_mm": 25}
            ],
        }
        with self.assertRaises(IRValidationError) as ctx:
            compile_ir(ir)
        self.assertEqual(ctx.exception.code, "IR_INVALID_UNITS")
        self.assertFalse(ctx.exception.payload["native_called"])

    def test_unknown_schema_version_rejected(self) -> None:
        ir = {
            "schema_version": "creo-ir/9.9",
            "units": "mm",
            "nodes": [
                {"id": "base", "type": "box", "width_mm": 40, "depth_mm": 30, "height_mm": 25}
            ],
        }
        with self.assertRaises(IRValidationError) as ctx:
            compile_ir(ir)
        self.assertEqual(ctx.exception.code, "IR_INVALID_SCHEMA_VERSION")

    def test_missing_sketch_ref_rejected_before_native(self) -> None:
        ir = {
            "schema_version": "creo-ir/1.0",
            "units": "mm",
            "nodes": [
                {
                    "id": "ext1",
                    "type": "extrude",
                    "sketch": "missing_sk",
                    "mode": "add",
                    "depth_type": "blind",
                    "depth": 10.0,
                }
            ],
        }
        with self.assertRaises(IRValidationError) as ctx:
            compile_ir(ir)
        self.assertEqual(ctx.exception.code, "IR_UNRESOLVED_NODE_REF")

    def test_tool_rejects_retired_creo_ir_with_zero_submit_calls(self) -> None:
        retired_ir = {
            "schema_version": "creo-ir/1.0",
            "units": "mm",
            "nodes": [{"id": "b1", "type": "box", "width_mm": 10, "depth_mm": 10, "height_mm": 10}],
        }
        with patch.object(server.general, "submit") as mock_submit:
            res = asyncio.run(server.creo_execute_ir(retired_ir))
        mock_submit.assert_not_called()
        self.assertTrue(getattr(res, "is_error", False))
        payload = json.loads(res.content[0].text)
        self.assertEqual(payload["error_code"], "IR_SCHEMA_VERSION_REMOVED")
        self.assertFalse(payload["native_called"])

    def test_tool_passes_model_type_as_keyword_not_readonly(self) -> None:
        valid_ir = {
            "schema_version": "crosscad-ir/1.0",
            "units": "meters",
            "model_name": "kw_check",
            "nodes": [{"id": "b1", "type": "box", "width": 0.01, "depth": 0.01, "height": 0.01}],
        }
        with (
            patch.object(server.startup, "require_ready", return_value=None),
            patch.object(
                server.general, "submit", return_value={"job_id": "j1", "model_id": "m1"}
            ) as mock_submit,
        ):
            res = asyncio.run(server.creo_execute_ir(valid_ir))
        mock_submit.assert_called_once()
        _, kwargs = mock_submit.call_args
        self.assertEqual(kwargs.get("model_type"), "part")
        self.assertNotIn("readonly", kwargs)
        self.assertEqual(res["ir_compilation"]["operation_count"], 2)


if __name__ == "__main__":
    unittest.main()
