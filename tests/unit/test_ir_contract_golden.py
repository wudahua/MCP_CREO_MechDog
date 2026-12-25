"""Offline boundary-1 golden contract tests (Python IR/plan -> native payload)."""

from __future__ import annotations

import asyncio
import copy
import json
import os
import re
import sys
import tempfile
import unittest
from contextlib import nullcontext
from pathlib import Path
from unittest.mock import MagicMock, patch

import bridge
from creo_mechdog import generic_bridge, server
from creo_mechdog.schema import OPERATIONS, validate_operations
from tests.unit import golden_support
from tests.unit.golden_support import GOLDEN_ROOT, REPO_ROOT, assert_golden

if str(REPO_ROOT / "tools") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "tools"))

import package as pkg_tool  # noqa: E402

_LABEL_RE = re.compile(r"^[a-z][a-z0-9_]{0,27}$")


def _capture_ir_submit(ir_doc: dict, **kwargs) -> tuple[dict, dict]:
    """Compile an IR document and return (result, submitted_payload) for golden checks.

    Legacy ``creo-ir/1.0`` was retired from ``creo_execute_ir`` in v0.112.0 (FEAT-236);
    golden snapshots of ``compile_ir`` invoke the pure compiler directly while
    ``crosscad-ir/*`` documents route through ``server.creo_execute_ir``.
    """
    if ir_doc.get("schema_version") == "creo-ir/1.0":
        from creo_mechdog.ir_compiler import compile_ir

        compiled = compile_ir(ir_doc, allow_external_refs=kwargs.get("model_id") is not None)
        normalized_ops = validate_operations(copy.deepcopy(compiled.raw_operations))
        payload = {
            "entry": "creo_execute_ir",
            "model_id": kwargs.get("model_id"),
            "model_name": compiled.model_name,
            "expected_revision": kwargs.get("expected_revision"),
            "assertions": kwargs.get("assertions") or compiled.assertions,
            "model_type": compiled.model_type,
            "timeout_seconds": kwargs.get("timeout_seconds"),
            "response_detail": kwargs.get("response_detail", "full"),
            "verify_mode": kwargs.get("verify_mode", "final_reload"),
            "replace_if_exists": kwargs.get("replace_if_exists", False),
            "skip_preview": kwargs.get("skip_preview", False),
            "operations": normalized_ops,
        }
        result = {
            "job_id": "golden-job",
            "model_id": "golden-model",
            "status": "queued",
            "ir_compilation": {
                "operation_count": len(normalized_ops),
                "node_count": len(ir_doc.get("nodes") or []),
                "node_to_labels": compiled.node_to_labels,
            },
        }
        return result, payload
    with (
        patch.object(server.startup, "require_ready", return_value=None),
        patch.object(
            server.general,
            "submit",
            return_value={"job_id": "golden-job", "model_id": "golden-model", "status": "queued"},
        ) as mock_submit,
    ):
        result = asyncio.run(server.creo_execute_ir(ir_doc, **kwargs))
    mock_submit.assert_called_once()
    call_args, call_kwargs = mock_submit.call_args
    raw_ops = call_args[0]
    normalized_ops = validate_operations(copy.deepcopy(raw_ops))
    payload = {
        "entry": "creo_execute_ir",
        "model_id": call_args[1],
        "model_name": call_args[2],
        "expected_revision": call_args[3],
        "assertions": call_args[4],
        "model_type": call_kwargs.get("model_type"),
        "timeout_seconds": call_kwargs.get("timeout_seconds"),
        "response_detail": call_kwargs.get("response_detail"),
        "verify_mode": call_kwargs.get("verify_mode"),
        "replace_if_exists": call_kwargs.get("replace_if_exists"),
        "skip_preview": call_kwargs.get("skip_preview"),
        "operations": normalized_ops,
    }
    return result, payload


def _capture_plan_submit(raw_operations: list[dict], **kwargs) -> tuple[dict, dict]:
    """Run ``creo_execute_plan`` with ``submit`` mocked and return (tool_result, submitted_payload)."""
    typed_ops = OPERATIONS.validate_python(raw_operations)
    with (
        patch.object(server.startup, "require_ready", return_value=None),
        patch.object(
            server.general,
            "submit",
            return_value={"job_id": "golden-job", "model_id": "golden-model", "status": "queued"},
        ) as mock_submit,
    ):
        result = asyncio.run(server.creo_execute_plan(operations=typed_ops, **kwargs))
    mock_submit.assert_called_once()
    call_args, call_kwargs = mock_submit.call_args
    raw_ops = call_args[0]
    normalized_ops = validate_operations(copy.deepcopy(raw_ops))
    payload = {
        "entry": "creo_execute_plan",
        "model_id": call_args[1],
        "model_name": call_args[2],
        "expected_revision": call_args[3],
        "assertions": call_args[4],
        "model_type": call_kwargs.get("model_type"),
        "timeout_seconds": call_kwargs.get("timeout_seconds"),
        "response_detail": call_kwargs.get("response_detail"),
        "verify_mode": call_kwargs.get("verify_mode"),
        "replace_if_exists": call_kwargs.get("replace_if_exists"),
        "skip_preview": call_kwargs.get("skip_preview"),
        "operations": normalized_ops,
    }
    return result, payload


class IRContractGoldenTests(unittest.TestCase):
    def test_golden_ir_box_extrude_hole(self) -> None:
        ir_doc = {
            "schema_version": "creo-ir/1.0",
            "units": "mm",
            "model_name": "golden_block_hole",
            "assertions": {"require_solid": True},
            "nodes": [
                {
                    "id": "base_block",
                    "type": "box",
                    "width_mm": 80.0,
                    "depth_mm": 60.0,
                    "height_mm": 20.0,
                },
                {
                    "id": "mount_hole",
                    "type": "hole",
                    "placement": {
                        "kind": "feature_face",
                        "feature": "base_block",
                        "face": "top",
                    },
                    "reference1": {"kind": "datum_plane", "axis": "x"},
                    "reference2": {"kind": "datum_plane", "axis": "y"},
                    "offset1": 15.0,
                    "offset2": -10.0,
                    "diameter": 10.0,
                    "depth": 12.0,
                },
            ],
        }
        result, payload = _capture_ir_submit(ir_doc)
        self.assertEqual([op["op"] for op in payload["operations"]], ["sketch", "extrude", "hole"])
        for op in payload["operations"]:
            self.assertRegex(op["label"], _LABEL_RE)
        self.assertEqual(
            result["ir_compilation"]["node_to_labels"],
            {"base_block": ["base_block_sk", "base_block"], "mount_hole": ["mount_hole"]},
        )
        assert_golden(self, "ir/ir_box_extrude_hole", payload)

    def test_golden_ir_round_chamfer_dry_run(self) -> None:
        ir_doc = {
            "schema_version": "creo-ir/1.0",
            "units": "mm",
            "model_name": "golden_dressup_dry_run",
            "nodes": [
                {
                    "id": "base_block",
                    "type": "box",
                    "width_mm": 80.0,
                    "depth_mm": 50.0,
                    "height_mm": 20.0,
                },
                {
                    "id": "top_fillet",
                    "type": "fillet",
                    "radius": 2.0,
                    "dry_run": True,
                    "references": [
                        {
                            "edge": {
                                "kind": "edge_filter",
                                "on_face": {
                                    "kind": "plane",
                                    "normal": [0.0, 0.0, 1.0],
                                    "offset": 20.0,
                                },
                                "exclude_tangent_edges": True,
                            }
                        }
                    ],
                },
                {
                    "id": "front_chamfer",
                    "type": "chamfer",
                    "distance": 1.5,
                    "dry_run": True,
                    "references": [
                        {
                            "edge": {
                                "kind": "semantic_ref",
                                "target": "edge",
                                "bbox_mm": {
                                    "min": [-40.5, 24.5, 19.5],
                                    "max": [40.5, 25.5, 20.5],
                                },
                                "length_mm": 80.0,
                                "length_tolerance_mm": 0.1,
                                "adjacent_normals": [[0.0, 0.0, 1.0], [0.0, 1.0, 0.0]],
                            }
                        }
                    ],
                },
            ],
        }
        _, payload = _capture_ir_submit(ir_doc)
        self.assertEqual(
            [op["op"] for op in payload["operations"]],
            ["sketch", "extrude", "round", "chamfer"],
        )
        round_op, chamfer_op = payload["operations"][2], payload["operations"][3]
        self.assertTrue(round_op["dry_run"])
        self.assertEqual(round_op["size"], 2.0)
        self.assertEqual(round_op["references"][0]["edge"]["kind"], "edge_filter")
        self.assertTrue(chamfer_op["dry_run"])
        self.assertEqual(chamfer_op["size"], 1.5)
        self.assertEqual(chamfer_op["references"][0]["edge"]["kind"], "semantic_ref")
        assert_golden(self, "ir/ir_round_chamfer_dry_run", payload)

    def test_golden_ir_b_spline_non_rational_tangents(self) -> None:
        def _make_ir(end_tangent: list[float]) -> dict:
            return {
                "schema_version": "creo-ir/1.0",
                "units": "mm",
                "model_name": "golden_bspline_tangent",
                "nodes": [
                    {
                        "id": "spline_sk",
                        "type": "sketch",
                        "plane": "XY",
                        "dimensioning": "coordinates",
                        "entities": [
                            {
                                "type": "b_spline",
                                "name": "cam_curve",
                                "degree": 3,
                                "through_points": [
                                    [0.0, 0.0],
                                    [20.0, 15.0],
                                    [50.0, 10.0],
                                ],
                                "parametrization": "centripetal",
                                "start_tangent": [1.0, 0.0],
                                "end_tangent": end_tangent,
                            },
                            {
                                "type": "line",
                                "name": "close_right",
                                "start": [50.0, 10.0],
                                "end": [50.0, 0.0],
                            },
                            {
                                "type": "line",
                                "name": "close_bottom",
                                "start": [50.0, 0.0],
                                "end": [0.0, 0.0],
                            },
                        ],
                    }
                ],
            }

        _, payload = _capture_ir_submit(_make_ir([0.0, -1.0]))
        spline = payload["operations"][0]["entities"][0]
        self.assertEqual(spline["type"], "b_spline")
        self.assertEqual(len(spline["control_points"]), 5)
        self.assertEqual(len(spline["knots"]), 9)
        self.assertIsNone(spline.get("weights"))
        self.assertNotIn("weights", spline)
        self.assertNotIn("through_points", spline)
        self.assertNotIn("start_tangent", spline)
        self.assertNotIn("end_tangent", spline)

        _, alt_payload = _capture_ir_submit(_make_ir([1.0, 1.0]))
        alt_spline = alt_payload["operations"][0]["entities"][0]
        self.assertNotEqual(spline["control_points"], alt_spline["control_points"])

        assert_golden(self, "ir/ir_b_spline_tangent", payload)

    def test_golden_plan_sheetmetal(self) -> None:
        operations = [
            {
                "op": "sheetmetal_planar_wall",
                "label": "base_wall",
                "plane": "XY",
                "length": 120.0,
                "width": 80.0,
                "thickness": 2.0,
                "direction": "positive",
            }
        ]
        _, payload = _capture_plan_submit(
            operations,
            model_name="golden_sheetmetal",
            model_type="sheetmetal",
            verify_mode="final_reload",
            skip_preview=True,
        )
        self.assertEqual(payload["model_type"], "sheetmetal")
        self.assertTrue(payload["skip_preview"])
        self.assertEqual(payload["operations"][0]["op"], "sheetmetal_planar_wall")
        assert_golden(self, "ir/plan_sheetmetal", payload)

    def test_golden_plan_assembly(self) -> None:
        src_a = "a" * 32
        src_b = "b" * 32
        operations = [
            {
                "op": "assemble_component",
                "label": "base_part",
                "source_model_id": src_a,
                "placement": "fixed",
                "translation": [10.0, 20.0, 0.0],
                "rotation": [0.0, 0.0, 90.0],
            },
            {
                "op": "assemble_component",
                "label": "top_part",
                "source_model_id": src_b,
                "placement": "constraints",
                "constraints": [
                    {
                        "type": "mate",
                        "assembly_component": "base_part",
                        "assembly_reference": {
                            "kind": "geometry_selector",
                            "target": "surface",
                            "points_mm": [[0.0, 0.0, 10.0]],
                            "axis": [0.0, 0.0, 1.0],
                            "tolerance_mm": 0.01,
                        },
                        "component_reference": {
                            "kind": "geometry_selector",
                            "target": "surface",
                            "points_mm": [[0.0, 0.0, 0.0]],
                            "axis": [0.0, 0.0, -1.0],
                            "tolerance_mm": 0.01,
                        },
                    }
                ],
            },
        ]
        _, payload = _capture_plan_submit(
            operations,
            model_name="golden_assembly",
            model_type="assembly",
            replace_if_exists=True,
        )
        self.assertEqual(payload["model_type"], "assembly")
        self.assertTrue(payload["replace_if_exists"])
        self.assertEqual(len(payload["operations"]), 2)
        assert_golden(self, "ir/plan_assembly", payload)

    def test_golden_plan_submit_adapter_pipeline(self) -> None:
        operations = [
            {
                "op": "sketch",
                "label": "lug_sk",
                "plane": "XY",
                "dimensioning": "coordinates",
                "entities": [
                    {
                        "type": "rectangle",
                        "name": "lug_rect",
                        "min": [10.0, -5.0],
                        "max": [25.0, 5.0],
                    }
                ],
            },
            {
                "op": "extrude",
                "label": "lug_add",
                "sketch": "lug_sk",
                "mode": "add",
                "depth_type": "blind",
                "depth": 12.0,
                "mirror_plane": "YZ",
            },
            {
                "op": "sketch",
                "label": "rib_sk",
                "plane": "XY",
                "dimensioning": "coordinates",
                "entities": [
                    {
                        "type": "rectangle",
                        "name": "rib_rect",
                        "min": [-4.0, -4.0],
                        "max": [4.0, 4.0],
                    }
                ],
            },
            {
                "op": "extrude",
                "label": "rib_sym",
                "sketch": "rib_sk",
                "mode": "add",
                "depth_type": "blind",
                "depth": 10.0,
                "direction": "symmetric",
                "draft_angle": 2.0,
            },
        ]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            models_dir = root / "models"
            jobs_dir = root / "jobs"
            creo_root = root / "creo"
            models_dir.mkdir()
            jobs_dir.mkdir()
            tpl_dir = creo_root / "Common Files" / "templates"
            tpl_dir.mkdir(parents=True)
            (tpl_dir / "mmns_part_solid_abs.prt").write_bytes(b"")

            with (
                patch.object(bridge, "ROOT", root),
                patch.object(generic_bridge, "MODELS", models_dir),
                patch.object(bridge, "JOBS", jobs_dir),
                patch.object(bridge, "config", return_value={"creo_root": str(creo_root)}),
                patch.object(bridge, "admission_holder", return_value=None),
                patch.object(
                    bridge, "spawn_detached_runner", return_value=(MagicMock(pid=99999), False)
                ),
                patch.object(bridge, "toolkit_lock", return_value=nullcontext()),
                patch.object(bridge, "build_native", return_value=Path("creo_executor.exe")),
            ):
                receipt = generic_bridge.submit(
                    operations,
                    model_name="adapter_pipeline",
                    verify_mode="final_reload",
                    skip_preview=True,
                )
                request = bridge.read_json(bridge.job_path(receipt["job_id"]) / "request.json")
                manifest = bridge.read_json(bridge.job_path(receipt["job_id"]) / "job.json")

        snapshot_payload = {
            "operations_received": manifest["operations_received"],
            "operations_accepted": manifest["operations_accepted"],
            "mirror_adaptation": request["mirror_adaptation"],
            "expansion_map": request["expansion_map"],
            "readonly": request["readonly"],
            "verify_mode": request["verify_mode"],
            "skip_preview": request["skip_preview"],
            "operations": request["operations"],
        }
        self.assertEqual(snapshot_payload["operations_received"], 4)
        self.assertEqual(snapshot_payload["operations_accepted"], 7)
        self.assertEqual(
            [op["op"] for op in snapshot_payload["operations"]],
            ["sketch", "extrude", "sketch", "extrude", "sketch", "extrude", "extrude"],
        )
        assert_golden(self, "ir/plan_submit_adapters", snapshot_payload)

    def test_offline_rejects_through_points_with_weights_and_bad_tangent_degree(self) -> None:
        bad_weights_ir = {
            "schema_version": "creo-ir/1.0",
            "units": "mm",
            "nodes": [
                {
                    "id": "sk1",
                    "type": "sketch",
                    "plane": "XY",
                    "entities": [
                        {
                            "type": "b_spline",
                            "name": "s1",
                            "degree": 3,
                            "through_points": [[0.0, 0.0], [10.0, 5.0], [20.0, 0.0]],
                            "weights": [1.0, 1.0, 1.0],
                        }
                    ],
                }
            ],
        }
        bad_degree_ir = {
            "schema_version": "creo-ir/1.0",
            "units": "mm",
            "nodes": [
                {
                    "id": "sk1",
                    "type": "sketch",
                    "plane": "XY",
                    "entities": [
                        {
                            "type": "b_spline",
                            "name": "s1",
                            "degree": 1,
                            "through_points": [[0.0, 0.0], [10.0, 5.0], [20.0, 0.0]],
                            "start_tangent": [1.0, 0.0],
                        }
                    ],
                }
            ],
        }
        bad_model_type_ir = {
            "schema_version": "creo-ir/1.0",
            "units": "mm",
            "model_type": "invalid",
            "nodes": [{"id": "b1", "type": "box", "width_mm": 10, "depth_mm": 10, "height_mm": 10}],
        }
        from creo_mechdog.ir_compiler import IRValidationError, compile_ir

        with patch.object(server.general, "submit") as mock_submit:
            for doc, expected_code in (
                (bad_weights_ir, "IR_SCHEMA_VALIDATION_FAILED"),
                (bad_degree_ir, "IR_SCHEMA_VALIDATION_FAILED"),
                (bad_model_type_ir, "IR_INVALID_MODEL_TYPE"),
            ):
                with self.subTest(expected_code=expected_code):
                    with self.assertRaises(IRValidationError) as ctx:
                        compile_ir(doc)
                    self.assertEqual(ctx.exception.code, expected_code)
                    res = asyncio.run(server.creo_execute_ir(doc))
                    self.assertTrue(getattr(res, "is_error", False))
                    body = json.loads(res.content[0].text)
                    self.assertEqual(body["error_code"], "IR_SCHEMA_VERSION_REMOVED")
                    self.assertFalse(body["native_called"])
        mock_submit.assert_not_called()

    def test_missing_golden_fails_without_creating_file(self) -> None:
        missing_name = "ir/__nonexistent_golden_guard__"
        missing_file = GOLDEN_ROOT / f"{missing_name}.json"
        self.assertFalse(missing_file.exists())
        prior = os.environ.pop("UPDATE_GOLDEN", None)
        try:
            with self.assertRaises(AssertionError):
                assert_golden(self, missing_name, {"check": True})
            self.assertFalse(missing_file.exists())
        finally:
            if prior is not None:
                os.environ["UPDATE_GOLDEN"] = prior

    def test_z_golden_files_included_in_source_package_allowlist(self) -> None:
        if os.environ.get("UPDATE_GOLDEN") == "1":
            return
        packaged = {p.resolve() for p in pkg_tool.source_files(REPO_ROOT)}
        golden_files = sorted(GOLDEN_ROOT.rglob("*.json"))
        self.assertGreaterEqual(len(golden_files), 6)
        for path in golden_files:
            with self.subTest(golden=path.relative_to(REPO_ROOT).as_posix()):
                self.assertIn(path.resolve(), packaged)


class GoldenSupportUnitTests(unittest.TestCase):
    def test_normalize_for_golden_scrubs_volatile_paths_and_floats(self) -> None:
        payload = {
            "z_key": 1,
            "a_key": {
                "timestamp": 123456.789,
                "created_at": "2026-12-16T00:00:00Z",
                "started_at": None,
                "elapsed_seconds": 1.25,
            },
            "paths": [
                f"{REPO_ROOT}\\models\\part.prt.1",
                f"{REPO_ROOT.as_posix()}/jobs/j1/out.json",
            ],
            "nums": (-0.0, 1.23456789, True, 42),
        }
        normalized = golden_support.normalize_for_golden(payload)
        self.assertEqual(list(normalized.keys()), ["a_key", "nums", "paths", "z_key"])
        self.assertEqual(normalized["a_key"]["timestamp"], "<VOLATILE>")
        self.assertEqual(normalized["a_key"]["created_at"], "<VOLATILE>")
        self.assertIsNone(normalized["a_key"]["started_at"])
        self.assertEqual(normalized["a_key"]["elapsed_seconds"], "<VOLATILE>")
        self.assertEqual(
            normalized["paths"],
            ["<REPO_ROOT>\\models\\part.prt.1", "<REPO_ROOT>/jobs/j1/out.json"],
        )
        self.assertEqual(normalized["nums"], [0.0, 1.234568, True, 42])
        self.assertIs(normalized["nums"][2], True)

    def test_assert_golden_write_match_and_diff_failure(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            temp_golden = Path(tmp)
            prior = os.environ.pop("UPDATE_GOLDEN", None)
            try:
                with patch.object(golden_support, "GOLDEN_ROOT", temp_golden):
                    os.environ["UPDATE_GOLDEN"] = "1"
                    golden_support.assert_golden(self, "sub/sample", {"b": 2, "a": 1.5})
                    written = temp_golden / "sub" / "sample.json"
                    self.assertTrue(written.is_file())

                    os.environ.pop("UPDATE_GOLDEN", None)
                    golden_support.assert_golden(self, "sub/sample", {"a": 1.5, "b": 2})

                    with self.assertRaises(AssertionError) as ctx:
                        golden_support.assert_golden(self, "sub/sample", {"a": 1.5, "b": 99})
                    msg = str(ctx.exception)
                    self.assertIn("--- expected:sample.json", msg)
                    self.assertIn("+++ actual", msg)
            finally:
                os.environ.pop("UPDATE_GOLDEN", None)
                if prior is not None:
                    os.environ["UPDATE_GOLDEN"] = prior


if __name__ == "__main__":
    unittest.main()
