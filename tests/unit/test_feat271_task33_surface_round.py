"""FEAT-271 Task 3.3 offline unit tests: Quilt surface_round Chordal / Conic / G2.

Covers public Fail-Closed guards, parameter ranges and invalid combinations,
Chordal analytic chord verification, Conic rho geometry and tree readback
parsing (missing values stay None, never 0), probe envelope validation, native
probe guards and the offline self-check of the live acceptance driver.
"""

from __future__ import annotations

import importlib.util
import math
import os
import unittest
from pathlib import Path

os.environ.setdefault("CREO_MCP_TOOL_PROFILE", "full")

from creo_mechdog import bridge, generic_bridge, schema
from creo_mechdog.surface_round_probe import (
    CHORDAL_SHAPE_VALUE,
    CONIC_RHO_MAX,
    CONIC_RHO_MIN,
    CURV_CONTINUOUS_VALUE,
    PROBE_TOKEN,
    chord_between_tangent_points,
    chordal_expected_radius,
    circular_chord_for_radius,
    conic_midpoint_shoulder,
    conic_param_matches,
    conic_rho_for_circular_arc,
    infer_leg_value_meaning,
    judge_chordal_measurement,
    parse_round_tree_readback,
    reject_public_advanced_options,
    rho_from_shoulder_point,
    validate_surface_round_probe,
)

ROOT = Path(__file__).resolve().parents[2]


def base_round(**extra) -> dict:
    payload = {
        "op": "surface_round",
        "label": "round_test",
        "target": {"kind": "quilt_feature", "label": "u_quilt"},
        "references": [
            {"surfaces": [{"kind": "surface", "id": 11}, {"kind": "surface", "id": 22}]}
        ],
        "radius": 5.0,
    }
    payload.update(extra)
    return payload


class PublicSchemaAndFailClosedTests(unittest.TestCase):
    def test_constant_round_dump_is_unchanged(self):
        ops = schema.validate_operations([base_round()])
        self.assertEqual(len(ops), 1)
        for key in (
            "round_type",
            "chordal",
            "chordal_length_mm",
            "conic",
            "conic_rho",
            "curvature_continuous",
            "g2",
        ):
            self.assertNotIn(key, ops[0])
        self.assertEqual(ops[0]["op"], "surface_round")
        self.assertEqual(ops[0]["radius"], 5.0)
        # Explicit nulls also stay non-leaky.
        ops2 = schema.validate_operations([base_round(conic_rho=None, g2=None)])
        self.assertEqual(ops2, ops)

    def test_public_mcp_tool_signature_is_constant_only(self):
        import asyncio
        import inspect

        from creo_mechdog import server

        params = list(inspect.signature(server.creo_surface_round).parameters)
        self.assertEqual(
            params,
            ["model_id", "expected_revision", "label", "target", "references", "radius"],
        )
        tools = {tool.name for tool in asyncio.run(server.mcp.list_tools())}
        self.assertIn("creo_surface_round", tools)

    def test_unverified_valid_requests_fail_closed_with_codes(self):
        cases = [
            (
                {"round_type": "chordal", "chordal_length_mm": 7.0710678},
                "SURFACE_ROUND_CHORDAL_UNVERIFIED",
            ),
            ({"chordal": True, "chordal_length_mm": 7.0710678}, "SURFACE_ROUND_CHORDAL_UNVERIFIED"),
            ({"round_type": "conic", "conic_rho": 0.4}, "SURFACE_ROUND_CONIC_UNVERIFIED"),
            ({"conic": True, "conic_rho": 0.25}, "SURFACE_ROUND_CONIC_UNVERIFIED"),
            ({"conic_rho": CONIC_RHO_MIN}, "SURFACE_ROUND_CONIC_UNVERIFIED"),
            ({"conic_rho": CONIC_RHO_MAX}, "SURFACE_ROUND_CONIC_UNVERIFIED"),
            ({"round_type": "g2"}, "SURFACE_ROUND_G2_UNVERIFIED"),
            ({"g2": True}, "SURFACE_ROUND_G2_UNVERIFIED"),
            ({"curvature_continuous": True}, "SURFACE_ROUND_G2_UNVERIFIED"),
        ]
        for extra, code in cases:
            with self.subTest(extra=extra):
                with self.assertRaises(ValueError) as ctx:
                    schema.validate_operations([base_round(**extra)])
                self.assertIn(code, str(ctx.exception))
                # No silent fallback: nothing about the request is coerced to radius-only.

    def test_parameter_boundaries_and_invalid_values(self):
        cases = [
            ({"conic_rho": 0.049999}, "SURFACE_ROUND_CONIC_RHO_RANGE"),
            ({"conic_rho": 0.950001}, "SURFACE_ROUND_CONIC_RHO_RANGE"),
            ({"conic_rho": 0.0}, "SURFACE_ROUND_CONIC_RHO_RANGE"),
            ({"conic_rho": 1.0}, "SURFACE_ROUND_CONIC_RHO_RANGE"),
            ({"conic_rho": -0.2}, "SURFACE_ROUND_CONIC_RHO_RANGE"),
            ({"conic_rho": float("nan")}, "SURFACE_ROUND_CONIC_RHO_INVALID"),
            ({"conic_rho": float("inf")}, "SURFACE_ROUND_CONIC_RHO_INVALID"),
            ({"conic_rho": True}, "SURFACE_ROUND_CONIC_RHO_INVALID"),
            ({"conic_rho": "0.4"}, "SURFACE_ROUND_CONIC_RHO_INVALID"),
            ({"conic": True}, "SURFACE_ROUND_CONIC_RHO_REQUIRED"),
            ({"round_type": "conic"}, "SURFACE_ROUND_CONIC_RHO_REQUIRED"),
            ({"chordal_length_mm": 0.0}, "SURFACE_ROUND_CHORDAL_LENGTH_RANGE"),
            ({"chordal_length_mm": -1.0}, "SURFACE_ROUND_CHORDAL_LENGTH_RANGE"),
            ({"chordal_length_mm": 10000.5}, "SURFACE_ROUND_CHORDAL_LENGTH_RANGE"),
            ({"chordal_length_mm": 1e12}, "SURFACE_ROUND_CHORDAL_LENGTH_RANGE"),
            ({"chordal_length_mm": float("nan")}, "SURFACE_ROUND_CHORDAL_LENGTH_INVALID"),
            ({"chordal_length_mm": float("inf")}, "SURFACE_ROUND_CHORDAL_LENGTH_INVALID"),
            ({"chordal_length_mm": True}, "SURFACE_ROUND_CHORDAL_LENGTH_INVALID"),
            ({"chordal_length_mm": "7"}, "SURFACE_ROUND_CHORDAL_LENGTH_INVALID"),
            ({"chordal": True}, "SURFACE_ROUND_CHORDAL_LENGTH_REQUIRED"),
            ({"round_type": "chordal", "radius": 5.0}, "SURFACE_ROUND_CHORDAL_LENGTH_REQUIRED"),
            ({"chordal": "yes"}, "SURFACE_ROUND_OPTION_TYPE"),
            ({"g2": 1}, "SURFACE_ROUND_OPTION_TYPE"),
            ({"round_type": "bezier"}, "SURFACE_ROUND_ROUND_TYPE_INVALID"),
        ]
        for extra, code in cases:
            with self.subTest(extra=extra):
                with self.assertRaises(ValueError) as ctx:
                    reject_public_advanced_options(base_round(**extra))
                self.assertIn(code, str(ctx.exception))

    def test_invalid_combinations_are_refused(self):
        cases = [
            {"chordal": True, "chordal_length_mm": 8.0, "conic_rho": 0.4},
            {"chordal": True, "chordal_length_mm": 8.0, "g2": True},
            {"conic_rho": 0.4, "curvature_continuous": True},
            {"round_type": "g2", "conic": True, "conic_rho": 0.4},
            {"round_type": "chordal", "chordal": False, "chordal_length_mm": 8.0},
            {"conic": False, "conic_rho": 0.4},
            {"g2": True, "curvature_continuous": False},
        ]
        for extra in cases:
            with self.subTest(extra=extra):
                with self.assertRaises(ValueError) as ctx:
                    schema.validate_operations([base_round(**extra)])
                self.assertIn("SURFACE_ROUND_COMBINATION_CONFLICT", str(ctx.exception))

    def test_edge_chains_and_bad_reference_shapes_refused_with_codes(self):
        cases = [
            ({"references": [{"edges": [1, 2]}]}, "SURFACE_ROUND_EDGE_CHAIN_UNSUPPORTED"),
            ({"references": [{"edge_chain": [1, 2]}]}, "SURFACE_ROUND_EDGE_CHAIN_UNSUPPORTED"),
            (
                {
                    "references": [
                        {"surfaces": [{"kind": "edge", "id": 1}, {"kind": "surface", "id": 2}]}
                    ]
                },
                "SURFACE_ROUND_EDGE_CHAIN_UNSUPPORTED",
            ),
            (
                {"references": [{"surfaces": [{"kind": "surface", "id": 1}]}]},
                "SURFACE_ROUND_REFERENCE_PAIR_INVALID",
            ),
            (
                {
                    "references": [
                        {
                            "surfaces": [
                                {"kind": "surface", "id": 1},
                                {"kind": "surface", "id": 2},
                                {"kind": "surface", "id": 3},
                            ]
                        }
                    ]
                },
                ValueError,
            ),
            (
                {
                    "references": [
                        {"surfaces": [{"kind": "surface", "id": 7}, {"kind": "surface", "id": 7}]}
                    ]
                },
                ValueError,
            ),
            ({"target": {"kind": "edge", "id": 3}}, ValueError),
            ({"chordal_length": 7.0}, ValueError),  # unknown alias refused by extra=forbid
        ]
        for extra, expected in cases:
            with self.subTest(extra=extra):
                with self.assertRaises(ValueError) as ctx:
                    schema.validate_operations([base_round(**extra)])
                if isinstance(expected, str):
                    self.assertIn(expected, str(ctx.exception))

    def test_public_submit_refuses_before_creating_any_job(self):
        jobs_dir = Path(bridge.JOBS)
        before = {p.name for p in jobs_dir.iterdir()} if jobs_dir.is_dir() else set()
        for extra, code in [
            ({"chordal_length_mm": 7.0}, "SURFACE_ROUND_CHORDAL_UNVERIFIED"),
            ({"conic_rho": 0.3}, "SURFACE_ROUND_CONIC_UNVERIFIED"),
            ({"g2": True}, "SURFACE_ROUND_G2_UNVERIFIED"),
        ]:
            with self.subTest(extra=extra):
                with self.assertRaises(ValueError) as ctx:
                    generic_bridge.submit([base_round(**extra)])
                self.assertIn(code, str(ctx.exception))
                after = {p.name for p in jobs_dir.iterdir()} if jobs_dir.is_dir() else set()
                self.assertEqual(after, before)

        # Probe envelope cannot enter through public validate_operations either.
        probe_env = {
            "token": PROBE_TOKEN,
            "mode": "chordal",
            "chordal_length_mm": 7.0,
        }
        with self.assertRaises(ValueError):
            schema.validate_operations([base_round(**{"surface_round_probe": probe_env})])


class ChordalAnalyticMathTests(unittest.TestCase):
    def test_chord_between_points_and_circular_formulas(self):
        self.assertAlmostEqual(
            chord_between_tangent_points([0, 0, 0], [5.0, 5.0, 0.0]),
            5.0 * math.sqrt(2.0),
            places=12,
        )
        self.assertAlmostEqual(chord_between_tangent_points([1, 2, 3], [1, 2, 3]), 0.0, places=12)
        self.assertAlmostEqual(
            circular_chord_for_radius(5.0, 90.0), 5.0 * math.sqrt(2.0), places=12
        )
        self.assertAlmostEqual(circular_chord_for_radius(5.0, 120.0), 5.0, places=12)

    def test_chordal_radius_round_trip_and_invalid_domain(self):
        for angle in (20.0, 45.0, 60.0, 90.0, 120.0, 160.0):
            with self.subTest(angle=angle):
                chord = circular_chord_for_radius(6.0, angle)
                sol = chordal_expected_radius(chord, angle)
                self.assertAlmostEqual(sol["equivalent_radius_mm"], 6.0, places=10)
                self.assertAlmostEqual(
                    circular_chord_for_radius(sol["equivalent_radius_mm"], angle), chord, places=10
                )
        for bad_chord in (0.0, -3.0, float("nan")):
            with self.assertRaises(ValueError):
                chordal_expected_radius(bad_chord, 90.0)
        for bad_angle in (0.0, 180.0, -10.0, float("inf")):
            with self.assertRaises(ValueError):
                circular_chord_for_radius(5.0, bad_angle)
        for bad_r in (0.0, -5.0, float("nan")):
            with self.assertRaises(ValueError):
                circular_chord_for_radius(bad_r, 90.0)

    def test_judge_chordal_never_fakes_zero_error_on_missing(self):
        ok = judge_chordal_measurement(7.08, 7.0710678)
        self.assertTrue(ok["passed"])
        self.assertIsNotNone(ok["abs_error_mm"])
        bad = judge_chordal_measurement(8.5, 7.0710678)
        self.assertFalse(bad["passed"])
        self.assertEqual(bad["reason"], "chord_error_exceeds_tolerance")
        for missing in (None, float("nan"), float("inf"), True):
            out = judge_chordal_measurement(missing, 7.0710678)
            self.assertFalse(out["passed"])
            self.assertIsNone(out["measured_chord_mm"])
            self.assertIsNone(out["abs_error_mm"])
            self.assertEqual(out["reason"], "chord_not_measured")

    def test_infer_leg_value_meaning(self):
        chord_c = 5.0 * math.sqrt(2.0)
        self.assertEqual(infer_leg_value_meaning(chord_c, chord_c, 90.0)["matches"], "chord")
        self.assertEqual(infer_leg_value_meaning(chord_c, 5.0, 90.0)["matches"], "radius")
        unknown = infer_leg_value_meaning(None, 5.0, 90.0)
        self.assertEqual(unknown["matches"], "unknown")
        self.assertIsNone(unknown["measured_over_leg"])


class ConicGeometryAndReadbackTests(unittest.TestCase):
    def test_rho_for_circular_arc_and_shoulder_round_trip(self):
        self.assertAlmostEqual(conic_rho_for_circular_arc(90.0), math.sqrt(2.0) - 1.0, places=12)
        apex = (10.0, 0.0, 0.0)
        a = (0.0, -5.0, 0.0)
        b = (0.0, 5.0, 0.0)
        for rho in (0.2, CONIC_RHO_MIN, math.sqrt(2.0) - 1.0, 0.5, 0.75, CONIC_RHO_MAX):
            with self.subTest(rho=rho):
                s = conic_midpoint_shoulder(apex, a, b, rho)
                self.assertAlmostEqual(chord_between_tangent_points(s, s), 0.0, places=12)
                recovered = rho_from_shoulder_point(apex, a, b, s)
                self.assertIsNotNone(recovered)
                self.assertAlmostEqual(recovered, rho, places=10)
        # Off-line and degenerate apex never produce a fake 0.
        self.assertIsNone(rho_from_shoulder_point(apex, a, b, (5.0, 3.0, 0.0)))
        self.assertIsNone(rho_from_shoulder_point(a, a, a, a))
        with self.assertRaises(ValueError):
            conic_midpoint_shoulder(apex, a, b, 0.0)
        with self.assertRaises(ValueError):
            conic_midpoint_shoulder(apex, a, b, 1.0)

    def test_parse_conic_and_g2_and_chordal_readback(self):
        conic_raw = {
            "available": True,
            "api": "ProFeatureElemtreeExtract",
            "shape_options": 0,
            "conic_type": 1,
            "conic_value": 0.25,
            "conic_dep_opt": 1,
            "leg_values": [5.0, 5.0],
        }
        parsed = parse_round_tree_readback(conic_raw)
        self.assertTrue(parsed["available"])
        self.assertTrue(parsed["is_conic_enabled"])
        self.assertFalse(parsed["is_curvature_continuous"])
        self.assertFalse(parsed["is_chordal_shape"])
        self.assertEqual(conic_param_matches(0.25, conic_raw)["passed"], True)
        mismatch = conic_param_matches(0.30, conic_raw)
        self.assertFalse(mismatch["passed"])
        self.assertAlmostEqual(mismatch["abs_error"], 0.05, places=9)

        g2_raw = {
            "available": True,
            "shape_options": 0,
            "conic_type": CURV_CONTINUOUS_VALUE,
            "conic_value": None,
        }
        g2p = parse_round_tree_readback(g2_raw)
        self.assertTrue(g2p["is_curvature_continuous"])
        self.assertFalse(g2p["is_conic_enabled"])
        self.assertIsNone(g2p["conic_value"])
        self.assertIsNone(conic_param_matches(0.41421356, g2_raw)["abs_error"])

        ch_raw = {"available": True, "shape_options": CHORDAL_SHAPE_VALUE, "conic_type": 2}
        chp = parse_round_tree_readback(ch_raw)
        self.assertTrue(chp["is_chordal_shape"])
        self.assertFalse(chp["is_conic_enabled"])

    def test_missing_tree_readback_keeps_unknown_none_not_zero_or_false(self):
        raw = {
            "available": False,
            "reason": "extract failed",
            "extract_code": -18,
            "create_fallback_code": -18,
            "shape_options": None,
            "conic_type": None,
            "conic_value": None,
            "conic_dep_opt": None,
            "leg_values": None,
        }
        p = parse_round_tree_readback(raw)
        self.assertFalse(p["available"])
        self.assertIsNone(p["conic_value"])
        self.assertIsNone(p["conic_type"])
        self.assertIsNone(p["is_conic_enabled"])
        self.assertIsNone(p["is_curvature_continuous"])
        self.assertIsNone(p["is_chordal_shape"])
        self.assertEqual(p["leg_values"], [])
        m = conic_param_matches(0.3, raw)
        self.assertFalse(m["passed"])
        self.assertIsNone(m["abs_error"])

        for weird in (
            None,
            {},
            "bad",
            {"conic_value": True, "conic_type": True, "shape_options": "x"},
        ):
            wp = parse_round_tree_readback(weird)
            self.assertFalse(wp["available"])
            self.assertIsNone(wp["conic_value"])


class ProbeEnvelopeValidationTests(unittest.TestCase):
    def valid(self, **extra) -> dict:
        payload = {"token": PROBE_TOKEN, "mode": "chordal", "chordal_length_mm": 7.0}
        payload.update(extra)
        return payload

    def test_valid_envelopes_normalize_cleanly(self):
        c = validate_surface_round_probe(self.valid())
        self.assertEqual(c["leg_value_mode"], "chord")
        c2 = validate_surface_round_probe(
            self.valid(leg_value_mode="explicit_leg_value", leg1_mm=5.0)
        )
        self.assertEqual(c2["leg_value_mode"], "explicit_leg_value")

        ci = validate_surface_round_probe(
            {
                "token": PROBE_TOKEN,
                "mode": "conic",
                "conic_rho": 0.4142,
                "conic_dep_opt": "independent",
            }
        )
        self.assertEqual(ci["conic_dep_opt"], "independent")
        self.assertIsNone(ci["leg2_mm"])
        cd = validate_surface_round_probe(
            {"token": PROBE_TOKEN, "mode": "conic", "conic_rho": 0.3, "conic_dep_opt": "dependent"}
        )
        self.assertEqual(cd["conic_dep_opt"], "dependent")

        g2 = validate_surface_round_probe(
            {"token": PROBE_TOKEN, "mode": "g2", "include_conic_dep_opt": True}
        )
        self.assertTrue(g2["include_conic_dep_opt"])

        cc = validate_surface_round_probe(
            {"token": PROBE_TOKEN, "mode": "constant_control", "create_seam_copies": True}
        )
        self.assertEqual(cc["mode"], "constant_control")
        self.assertNotIn("leg_value_mode", cc)
        self.assertTrue(cc["create_seam_copies"])

    def test_envelope_rejections(self):
        cases = [
            (self.valid(token="wrong"), "SURFACE_ROUND_PROBE_TOKEN_INVALID"),
            (self.valid(unknown_key=1), "SURFACE_ROUND_PROBE_UNKNOWN_FIELD"),
            (self.valid(mode="solid_conic"), "SURFACE_ROUND_PROBE_MODE_INVALID"),
            (self.valid(conic_rho=0.3), "SURFACE_ROUND_PROBE_MODE_FIELD_CONFLICT"),
            (self.valid(chordal_length_mm=None), "SURFACE_ROUND_CHORDAL_LENGTH_REQUIRED"),
            (
                self.valid(leg_value_mode="explicit_leg_value"),
                "SURFACE_ROUND_PROBE_LEG1_REQUIRED",
            ),
            (
                {"token": PROBE_TOKEN, "mode": "conic"},
                "SURFACE_ROUND_CONIC_RHO_REQUIRED",
            ),
            (
                {
                    "token": PROBE_TOKEN,
                    "mode": "conic",
                    "conic_rho": 0.3,
                    "conic_dep_opt": "dependent",
                    "leg2_mm": 4.0,
                },
                "SURFACE_ROUND_PROBE_MODE_FIELD_CONFLICT",
            ),
            (
                {
                    "token": PROBE_TOKEN,
                    "mode": "conic",
                    "conic_rho": 0.3,
                    "conic_dep_opt": "independent",
                    "include_rolling_ball": False,
                },
                "SURFACE_ROUND_COMBINATION_CONFLICT",
            ),
            (self.valid(include_rolling_ball=1), "SURFACE_ROUND_PROBE_FIELD_TYPE"),
            (self.valid(leg1_mm=50000.0), "SURFACE_ROUND_PROBE_LEG_RANGE"),
            (self.valid(attach_type="loose"), "SURFACE_ROUND_PROBE_ATTACH_INVALID"),
        ]
        for payload, code in cases:
            with self.subTest(code=code, payload=payload):
                with self.assertRaises(ValueError) as ctx:
                    validate_surface_round_probe(payload)
                self.assertIn(code, str(ctx.exception))
        with self.assertRaises(ValueError):
            validate_surface_round_probe("not a dict")


class NativeAndLayoutGuardTests(unittest.TestCase):
    def test_native_probe_guards_and_sdk_elements_present(self):
        native = (ROOT / "native/surface_round.cpp").read_text(encoding="utf-8")
        self.assertLessEqual(len(native.splitlines()), 2000)
        for required in (
            "feat271-task33-surface-round-probe-v1",
            "reject_public_advanced_fields_native(op);",
            "PRO_ROUND_TYPE_CHORDAL",
            "PRO_ROUND_CURV_CONTINUOUS",
            "PRO_ROUND_CONIC_ENABLE",
            "PRO_E_RNDCH_CONIC_VALUE",
            "PRO_E_RNDCH_CONIC_DEP_OPT",
            "PRO_E_RNDCH_LEG2",
            "PRO_E_RNDCH_BALL_SPINE",
            "ProFeatureElemtreeExtract",
            "ProFeatureElemtreeCreate",
            "ProEdgeXyzdataEval",
            "ProEdgeParamEval",
            "ProSurfaceToNURBS",
            "ProImportfeatCreate",
            "SURFACE_ROUND_CHORDAL_UNVERIFIED",
            "SURFACE_ROUND_CONIC_UNVERIFIED",
            "SURFACE_ROUND_G2_UNVERIFIED",
            "SURFACE_ROUND_PROBE_TOKEN_INVALID",
        ):
            self.assertIn(required, native)

    def test_constant_tree_and_public_boundary_unchanged(self):
        native = (ROOT / "native/surface_round.cpp").read_text(encoding="utf-8")
        self.assertIn("integer(set, PRO_E_RNDCH_SHAPE_OPTIONS, PRO_ROUND_TYPE_CONSTANT);", native)
        self.assertIn("PRO_E_RNDCH_ATTACH_TYPE, PRO_ROUND_ATTACHED", native)
        generic = (ROOT / "native/generic.cpp").read_text(encoding="utf-8")
        self.assertNotIn('#include "surface_round.cpp"', generic)
        math_h = (ROOT / "native/surface_round_math.h").read_text(encoding="utf-8")
        self.assertNotIn("#include <Pro", math_h)  # pure header has zero Toolkit includes


class LiveDriverOfflineSelfCheckTests(unittest.TestCase):
    def test_live_driver_default_offline_mode_passes(self):
        path = ROOT / "tools/live_tests/test_feat271_task33_surface_round_live.py"
        spec = importlib.util.spec_from_file_location("task33_live_driver", path)
        self.assertIsNotNone(spec)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        result = mod.run_offline_checks()
        self.assertTrue(result["success"], json_dump_brief(result))
        self.assertEqual(result["failures"], 0)
        self.assertGreaterEqual(result["checks"], 30)


def json_dump_brief(obj: dict) -> str:
    import json

    return json.dumps(obj, ensure_ascii=False, default=str)[:2000]


if __name__ == "__main__":
    unittest.main()
