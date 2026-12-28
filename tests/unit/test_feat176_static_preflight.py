"""FEAT-176: Python static preflight + structured self-healing payload tests.

Covers the four preflight families (profile closure/duplicates/zero-length,
b_spline degeneracy and tangent conflicts, reference dependency order,
parameter bounds), the IR structured error contract, the MCP boundary
structured return, and the deferred-reload ``verify_mode`` pass-through
contract (the ``final_reload``/``every_step_reload`` executor behaviour itself
stays covered by the native gates and test_v068_perf_and_compact).
"""

from __future__ import annotations

import copy
import inspect
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from mcp.server.mcpserver.exceptions import ToolError

from creo_mechdog import generic_bridge, server
from creo_mechdog import static_preflight as sp
from creo_mechdog.ir_compiler import IRValidationError, compile_ir
from creo_mechdog.schema import validate_operations
from creo_mechdog.validation_errors import PreflightError

_OPEN_CHAIN = [
    {"type": "line", "name": "l1", "start": [0.0, 0.0], "end": [10.0, 0.0]},
    {"type": "line", "name": "l2", "start": [10.0, 0.0], "end": [10.0, 10.0]},
    {"type": "line", "name": "l3", "start": [10.0, 10.0], "end": [0.0, 10.0]},
]
_SQUARE = _OPEN_CHAIN + [
    {"type": "line", "name": "l4", "start": [0.0, 10.0], "end": [0.0, 0.0]},
]


def _sketch(label: str, entities: list[dict]) -> dict:
    return {
        "op": "sketch",
        "label": label,
        "plane": "XY",
        "dimensioning": "coordinates",
        "entities": entities,
    }


def _closed_ir() -> dict:
    return {
        "schema_version": "creo-ir/1.0",
        "units": "mm",
        "nodes": [
            {
                "id": "sk1",
                "type": "sketch",
                "plane": "XY",
                "entities": list(_SQUARE),
            },
            {"id": "boss", "type": "extrude", "sketch": "sk1", "depth": 5},
        ],
    }


class TestProfileClosurePreflight(unittest.TestCase):
    def test_open_contour_rejected_with_structured_payload(self) -> None:
        ops = [
            _sketch("sq", list(_OPEN_CHAIN)),
            {"op": "extrude", "label": "e1", "sketch": "sq", "depth": 5},
        ]
        with self.assertRaises(PreflightError) as ctx:
            validate_operations(ops)
        exc = ctx.exception
        self.assertIsInstance(exc, ValueError)
        self.assertIn("Solid extrude profile rejected", str(exc))
        self.assertTrue(exc.preflight_rejected)
        payload = exc.payload
        self.assertEqual(payload["status"], "rejected")
        self.assertEqual(payload["stage"], "python_preflight")
        self.assertFalse(payload["native_called"])
        self.assertFalse(payload["job_created"])
        codes = {issue["code"] for issue in exc.errors}
        self.assertIn("SKETCH_OPEN_CONTOUR", codes)
        self.assertIn("SKETCH_NO_CLOSED_CONTOUR", codes)
        for issue in exc.errors:
            self.assertIn("reason", issue)
            self.assertIn("suggested_fix", issue)
        first = exc.errors[0]
        self.assertEqual(first["op_index"], 1)
        self.assertEqual(first["label"], "e1")
        self.assertEqual(first["op"], "extrude")

    def test_duplicate_vertex_rejected_and_input_not_mutated(self) -> None:
        entities = list(_SQUARE) + [
            {"type": "line", "name": "l5", "start": [0.0, 0.0], "end": [5.0, 5.0]}
        ]
        ops = [
            _sketch("sq", entities),
            {"op": "extrude", "label": "e1", "sketch": "sq", "depth": 5},
        ]
        before = copy.deepcopy(ops)
        with self.assertRaises(PreflightError) as ctx:
            validate_operations(ops)
        codes = {issue["code"] for issue in ctx.exception.errors}
        self.assertTrue(
            codes & {"SKETCH_BRANCHED", "SKETCH_DUPLICATE_VERTEX", "SKETCH_DUPLICATE_EDGE"},
            f"expected a duplicate/branch code, got {codes}",
        )
        for issue in ctx.exception.errors:
            self.assertIn("suggested_fix", issue)
        self.assertEqual(ops, before, "preflight must never filter or rewrite the input")

    def test_zero_length_line_rejected_at_schema_boundary(self) -> None:
        ops = [
            _sketch(
                "sq",
                [{"type": "line", "name": "l1", "start": [1.0, 1.0], "end": [1.0, 1.0]}],
            )
        ]
        with self.assertRaisesRegex(ValueError, "endpoints coincide"):
            validate_operations(ops)

    def test_legal_open_sketch_without_consumer_passes(self) -> None:
        ops = [_sketch("curve_only", list(_OPEN_CHAIN))]
        result = validate_operations(ops)
        self.assertEqual(len(result), 1)

    def test_thin_multi_open_chain_keeps_legacy_text_and_adds_payload(self) -> None:
        entities = list(_OPEN_CHAIN) + [
            {"type": "line", "name": "m1", "start": [30.0, 0.0], "end": [40.0, 0.0]},
            {"type": "line", "name": "m2", "start": [40.0, 0.0], "end": [40.0, 10.0]},
        ]
        ops = [
            _sketch("two_chains", entities),
            {"op": "extrude", "label": "e1", "sketch": "two_chains", "depth": 5, "thin": 2.0},
        ]
        with self.assertRaisesRegex(ValueError, "THIN_MULTIPLE_OPEN_CONTOURS") as ctx:
            validate_operations(ops)
        exc = ctx.exception
        self.assertTrue(getattr(exc, "preflight_rejected", False))
        self.assertEqual(exc.errors[0]["code"], "THIN_MULTIPLE_OPEN_CONTOURS")
        self.assertEqual(exc.errors[0]["label"], "e1")


class TestBSplineWarnings(unittest.TestCase):
    def test_collinear_control_points_warn(self) -> None:
        warnings = sp.bspline_preflight_warnings(
            {
                "type": "b_spline",
                "name": "bs1",
                "control_points": [[0, 0], [5, 5], [10, 10]],
            }
        )
        self.assertEqual([w["code"] for w in warnings], ["BSPLINE_COLLINEAR"])
        self.assertEqual(warnings[0]["severity"], "warning")
        self.assertIn("suggested_fix", warnings[0])

    def test_collinear_through_points_warn(self) -> None:
        warnings = sp.bspline_preflight_warnings(
            {
                "type": "b_spline",
                "name": "bs1",
                "through_points": [[0, 0], [5, 5], [10, 10]],
            }
        )
        self.assertEqual([w["code"] for w in warnings], ["BSPLINE_COLLINEAR"])

    def test_tangent_conflict_warns_with_flipped_fix(self) -> None:
        warnings = sp.bspline_preflight_warnings(
            {
                "type": "b_spline",
                "name": "bs2",
                "through_points": [[0, 0], [5, 5], [10, 0]],
                "start_tangent": [-1, 0],
                "end_tangent": [1, 0],
            }
        )
        codes = {w["code"] for w in warnings}
        self.assertIn("BSPLINE_TANGENT_DIRECTION_CONFLICT", codes)
        start = next(w for w in warnings if w["field"] == "start_tangent")
        self.assertEqual(start["suggested_fix"]["action"], "set_field")
        self.assertEqual(start["suggested_fix"]["field"], "start_tangent")
        flipped = start["suggested_fix"]["suggested_value"]
        self.assertGreater(flipped[0], 0)

    def test_bent_spline_and_perpendicular_tangent_stay_silent(self) -> None:
        bent = sp.bspline_preflight_warnings(
            {
                "type": "b_spline",
                "name": "bs1",
                "control_points": [[0, 0], [5, 8], [10, 10]],
            }
        )
        self.assertEqual(bent, [])
        semicircle = sp.bspline_preflight_warnings(
            {
                "type": "b_spline",
                "name": "bs2",
                "through_points": [[0, 0], [5, 5], [10, 0]],
                "start_tangent": [0, 1],
                "end_tangent": [0, -1],
            }
        )
        self.assertEqual(semicircle, [])

    def test_warnings_land_in_sketch_warnings(self) -> None:
        ops = [
            _sketch(
                "sq",
                [
                    {
                        "type": "b_spline",
                        "name": "bs1",
                        "control_points": [[0, 0], [5, 5], [10, 10]],
                        "degree": 2,
                        "knots": [0, 0, 0, 1, 1, 1],
                    }
                ],
            )
        ]
        result = validate_operations(ops)
        codes = {w["code"] for w in result[0].get("sketch_warnings", [])}
        self.assertIn("BSPLINE_COLLINEAR", codes)
        warning = next(w for w in result[0]["sketch_warnings"] if w["code"] == "BSPLINE_COLLINEAR")
        self.assertEqual(warning["label"], "sq")
        self.assertEqual(warning["op_index"], 0)
        self.assertIn("message", warning)


class TestReferenceOrder(unittest.TestCase):
    def test_defined_later_reference_rejected(self) -> None:
        plan = [
            {"op": "extrude", "label": "e1", "sketch": "sk_later", "depth": 5},
            {"op": "sketch", "label": "sk_later", "plane": "XY", "entities": []},
        ]
        issues = sp.collect_reference_order_issues(plan, known_labels=None)
        self.assertEqual([i["code"] for i in issues], ["REFERENCE_DEFINED_LATER"])
        self.assertEqual(issues[0]["reference"], "sk_later")
        self.assertEqual(issues[0]["op_index"], 0)
        fix = issues[0]["suggested_fix"]
        self.assertEqual(fix["action"], "reorder_operations")
        self.assertEqual(fix["move_op_index"], 1)

    def test_defined_later_shadowed_by_existing_alias_passes(self) -> None:
        plan = [
            {"op": "round", "label": "r1", "feature": "boss"},
            {
                "op": "feature_state",
                "label": "fs",
                "operation": "delete",
                "targets": [{"kind": "feature", "label": "boss"}],
            },
            {"op": "extrude", "label": "boss", "sketch": "sk", "depth": 5},
        ]
        issues = sp.collect_reference_order_issues(plan, known_labels={"boss"})
        self.assertEqual(issues, [])

    def test_unresolved_new_model_rejected_with_close_match(self) -> None:
        plan = [{"op": "extrude", "label": "e1", "sketch": "skatch", "depth": 5}]
        issues = sp.collect_reference_order_issues(plan, known_labels=set(), check_unresolved=True)
        self.assertEqual([i["code"] for i in issues], ["REFERENCE_UNRESOLVED"])
        fix = issues[0]["suggested_fix"]
        self.assertEqual(fix["action"], "set_field")
        self.assertIsInstance(fix["close_matches"], list)

    def test_existing_model_keeps_native_name_authority(self) -> None:
        # An existing model may have an empty alias table while its features
        # stay name-resolvable natively: the unresolved check stays off there.
        plan = [{"op": "extrude", "label": "e1", "sketch": "native_named_sketch", "depth": 5}]
        issues = sp.collect_reference_order_issues(plan, known_labels={"aaa"})
        self.assertEqual(issues, [])
        issues = sp.collect_reference_order_issues(plan, known_labels=set())
        self.assertEqual(issues, [])

    def test_builtin_names_pass(self) -> None:
        plan = [
            {"op": "sketch", "label": "sk", "plane": "XY", "entities": list(_SQUARE)},
            {
                "op": "extrude",
                "label": "e1",
                "sketch": "sk",
                "depth": 5,
                "placement": {"kind": "datum_plane", "label": "TOP"},
            },
        ]
        issues = sp.collect_reference_order_issues(plan, known_labels=set(), check_unresolved=True)
        self.assertEqual(issues, [])

    def test_internal_names_resolve_to_their_producer(self) -> None:
        plan = [
            {
                "op": "sheetmetal_planar_wall",
                "label": "wall1",
                "profile": [[0, 0], [20, 0], [20, 10]],
                "thickness": 1.5,
            },
            {"op": "dimensions", "feature": "wall1_sk"},
            {
                "op": "sheetmetal_base_flange",
                "label": "base",
                "profile": {"profile": [[0, 0], [20, 0]], "direction": 1},
                "thickness": 1.5,
            },
            {"op": "update_sketch_dimensions", "sketch": "base_sk", "values": {}},
        ]
        issues = sp.collect_reference_order_issues(plan, known_labels=set(), check_unresolved=True)
        self.assertEqual(issues, [])

    def test_feature_state_targets_are_not_order_checked(self) -> None:
        plan = [
            {
                "op": "feature_state",
                "label": "fs",
                "operation": "delete",
                "targets": [{"kind": "feature", "label": "old"}],
            },
            {"op": "sketch", "label": "old", "plane": "XY", "entities": []},
        ]
        issues = sp.collect_reference_order_issues(plan, known_labels=None)
        self.assertEqual(issues, [])


class TestParameterBounds(unittest.TestCase):
    def test_zero_depth_and_negative_thickness_rejected_with_fix(self) -> None:
        issues = sp.collect_parameter_bound_issues(
            [
                {"op": "extrude", "label": "e1", "sketch": "sk", "depth": 0.0},
                {"op": "sheetmetal_wall", "label": "w1", "sketch": "sk", "thickness": -0.5},
            ]
        )
        self.assertEqual(len(issues), 2)
        by_field = {i["field"]: i for i in issues}
        self.assertGreater(by_field["depth"]["suggested_fix"]["suggested_value"], 0)
        self.assertAlmostEqual(by_field["thickness"]["suggested_fix"]["suggested_value"], 0.5)
        for issue in issues:
            self.assertEqual(issue["code"], "PARAM_OUT_OF_RANGE")
            self.assertIn("label", issue)

    def test_non_finite_parameter_rejected(self) -> None:
        issues = sp.collect_parameter_bound_issues(
            [{"op": "extrude", "label": "e1", "sketch": "sk", "depth": float("nan")}]
        )
        self.assertEqual(len(issues), 1)
        self.assertIn("finite", issues[0]["reason"])

    def test_valid_constructed_operations_pass(self) -> None:
        issues = sp.collect_parameter_bound_issues(
            [{"op": "extrude", "label": "e1", "sketch": "sk", "depth": 5.0, "offset": 0.0}]
        )
        self.assertEqual(issues, [])


class TestIRStructuredErrors(unittest.TestCase):
    def test_ir_schema_error_carries_node_field_and_fix(self) -> None:
        ir = _closed_ir()
        ir["nodes"][1]["depth"] = 0
        with self.assertRaises(IRValidationError) as ctx:
            compile_ir(ir)
        exc = ctx.exception
        self.assertEqual(exc.code, "IR_SCHEMA_VALIDATION_FAILED")
        self.assertEqual(exc.payload["status"], "rejected")
        self.assertFalse(exc.payload["native_called"])
        issue = exc.errors[0]
        self.assertEqual(issue["node_id"], "boss")
        self.assertEqual(issue["label"], "boss")
        self.assertEqual(issue["field"], "depth")
        self.assertIn("suggested_fix", issue)
        self.assertNotIn("input", issue)
        self.assertNotIn("ctx", issue)

    def test_ir_defined_later_reference_rejected(self) -> None:
        ir = {
            "schema_version": "creo-ir/1.0",
            "units": "mm",
            "nodes": [
                {"id": "boss", "type": "extrude", "sketch": "sk1", "depth": 5},
                {"id": "sk1", "type": "sketch", "plane": "XY", "entities": list(_SQUARE)},
            ],
        }
        with self.assertRaises(IRValidationError) as ctx:
            compile_ir(ir, allow_external_refs=True)
        exc = ctx.exception
        self.assertEqual(exc.code, "IR_PREFLIGHT_REJECTED")
        self.assertEqual(exc.errors[0]["code"], "REFERENCE_DEFINED_LATER")
        self.assertEqual(exc.errors[0]["node_id"], "boss")

    def test_ir_invalid_param_code_preserved(self) -> None:
        ir = {
            "schema_version": "creo-ir/1.0",
            "units": "mm",
            "nodes": [
                {"id": "box_a", "type": "box", "width_mm": 10, "depth_mm": 10, "height_mm": 0}
            ],
        }
        with self.assertRaises(IRValidationError) as ctx:
            compile_ir(ir)
        self.assertEqual(ctx.exception.code, "IR_INVALID_PARAM")

    def test_ir_warnings_attach_to_compiled_ir(self) -> None:
        ir = _closed_ir()
        ir["nodes"][0]["entities"] = [
            {
                "type": "b_spline",
                "name": "bs1",
                "control_points": [[0, 0], [5, 5], [10, 10]],
                "degree": 2,
                "knots": [0, 0, 0, 1, 1, 1],
            },
            {"type": "line", "name": "l1", "start": [10, 10], "end": [10, 0]},
            {"type": "line", "name": "l2", "start": [10, 0], "end": [0, 0]},
        ]
        compiled = compile_ir(ir)
        codes = {w["code"] for w in compiled.warnings}
        self.assertIn("BSPLINE_COLLINEAR", codes)


class TestServerInvokeContract(unittest.IsolatedAsyncioTestCase):
    async def test_preflight_error_returns_structured_calltoolresult(self) -> None:
        def boom() -> None:
            raise PreflightError(
                "bad plan",
                errors=[{"code": "X", "reason": "r", "suggested_fix": {"action": "a"}}],
            )

        result = await server.invoke(boom)
        self.assertTrue(result.is_error)
        self.assertEqual(result.structured_content["error_code"], "PYTHON_PREFLIGHT_REJECTED")
        self.assertFalse(result.structured_content["native_called"])
        self.assertEqual(json.loads(result.content[0].text), result.structured_content)

    async def test_plain_value_error_still_raises_toolerror(self) -> None:
        def boom() -> None:
            raise ValueError("legacy text")

        with self.assertRaises(ToolError):
            await server.invoke(boom)


class TestVerifyModeContract(unittest.IsolatedAsyncioTestCase):
    def test_batch_tools_default_to_final_reload(self) -> None:
        for name in (
            "creo_execute_plan",
            "creo_execute_ir",
            "creo_set_dimensions",
            "creo_set_sketch_dimensions",
        ):
            func = getattr(server, name)
            param = inspect.signature(func).parameters["verify_mode"]
            self.assertEqual(param.default, "final_reload", name)

    async def test_execute_ir_passes_verify_mode_to_submit(self) -> None:
        from creo_mechdog.server_parts import tools_model

        crosscad_doc = {
            "schema_version": "crosscad-ir/1.0",
            "units": "meters",
            "nodes": [
                {"id": "b1", "type": "box", "width": 0.01, "depth": 0.01, "height": 0.005},
            ],
        }
        facade = mock.Mock()
        facade.invoke = mock.AsyncMock(return_value={"job_id": "j"})
        with mock.patch.object(tools_model, "_facade", facade):
            await server.creo_execute_ir(crosscad_doc, verify_mode="every_step_reload")
        self.assertTrue(facade.invoke.called)
        kwargs = facade.invoke.call_args.kwargs
        self.assertEqual(kwargs.get("verify_mode"), "every_step_reload")


class TestSubmitRejectsBeforeChannel(unittest.TestCase):
    def test_rejected_plan_never_touches_the_toolkit_channel(self) -> None:
        plan = [
            _sketch("sq", list(_SQUARE)),
            {"op": "extrude", "label": "e1", "sketch": "missing_sketch", "depth": 5},
        ]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            template_dir = root / "Common Files" / "templates"
            template_dir.mkdir(parents=True)
            (template_dir / "mmns_part_solid_abs.prt").write_bytes(b"")
            (template_dir / "mmns_sheetmetal_abs.prt").write_bytes(b"")
            with (
                # Keep the real lock implementation, scoped to this temporary
                # fixture so a live Creo prompt cannot block the offline test.
                mock.patch.object(generic_bridge.bridge, "ROOT", root),
                mock.patch.object(
                    generic_bridge.bridge,
                    "config",
                    return_value={"creo_root": str(root)},
                ),
                mock.patch.object(
                    generic_bridge.bridge,
                    "admission_holder",
                    side_effect=AssertionError("Toolkit channel touched"),
                ) as admission,
                mock.patch.object(
                    generic_bridge.bridge,
                    "job_path",
                    side_effect=AssertionError("job directory created"),
                ) as job_path,
            ):
                with self.assertRaises(PreflightError) as ctx:
                    generic_bridge.submit(plan, None, "probe_model", None, None)
        self.assertEqual(ctx.exception.errors[0]["code"], "REFERENCE_UNRESOLVED")
        self.assertFalse(ctx.exception.payload["native_called"])
        self.assertFalse(ctx.exception.payload["job_created"])
        admission.assert_not_called()
        job_path.assert_not_called()


class TestProfileIssueListCompat(unittest.TestCase):
    def test_validate_solid_profile_still_raises_plain_valueerror_text(self) -> None:
        from creo_mechdog.profile_diagnostics import solid_profile_issues, validate_solid_profile

        with self.assertRaisesRegex(ValueError, "open"):
            validate_solid_profile(_OPEN_CHAIN, "auto", "extrude")
        issues = solid_profile_issues(_OPEN_CHAIN, "auto", "extrude")
        self.assertTrue(issues)
        self.assertIn("suggested_fix", issues[0])
        self.assertEqual(solid_profile_issues(_SQUARE, "auto", "extrude"), [])


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
