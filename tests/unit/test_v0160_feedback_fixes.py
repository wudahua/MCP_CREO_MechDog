"""Regression tests for v0.160.0 feedback fixes (FEAT-305, BUG-423..BUG-426)."""

from __future__ import annotations

import asyncio
import math
import unittest
from pathlib import Path

from creo_mechdog import server as _server_facade  # noqa: F401
from creo_mechdog.crosscad import CrossCADCompilationError, compile_sw_graph
from creo_mechdog.endpoint_welding import prepare_operations
from creo_mechdog.schema import validate_operations
from creo_mechdog.server_parts import tools_model

REPO_ROOT = Path(__file__).resolve().parents[2]


def _belt_graph(
    *,
    schema_version: str = "crosscad-ir/1.4",
    curve_profile: list[dict] | None = None,
    leader_profile: list[dict] | None = None,
    pattern_extra: dict | None = None,
) -> dict:
    """Closed 2-line + 2-arc belt loop (straight 0.08 m, radius 0.02 m)."""
    if curve_profile is None:
        curve_profile = [
            {"kind": "line", "x1": -0.04, "y1": 0.02, "x2": 0.04, "y2": 0.02},
            {
                "kind": "arc",
                "cx": 0.04,
                "cy": 0.0,
                "x1": 0.04,
                "y1": 0.02,
                "x2": 0.04,
                "y2": -0.02,
                "dir": -1,
            },
            {"kind": "line", "x1": 0.04, "y1": -0.02, "x2": -0.04, "y2": -0.02},
            {
                "kind": "arc",
                "cx": -0.04,
                "cy": 0.0,
                "x1": -0.04,
                "y1": -0.02,
                "x2": -0.04,
                "y2": 0.02,
                "dir": -1,
            },
        ]
    if leader_profile is None:
        leader_profile = [{"kind": "circle", "cx": -0.04, "cy": 0.02, "radius": 0.002}]
    pat: dict = {
        "id": "n5",
        "type": "curve_pattern",
        "curve": "n1",
        "count": 12,
        "equal_spacing": True,
    }
    if pattern_extra is None:
        pat["features"] = ["n4"]
    else:
        pat.update(pattern_extra)
    return {
        "schema_version": schema_version,
        "units": "meters",
        "extrude_direction_basis": "sketch_frame",
        "nodes": [
            {
                "id": "n1",
                "type": "sketch",
                "ref": {"datum": "front"},
                "frame": {"origin": [0, 0, 0], "xdir": [1, 0, 0], "ydir": [0, 1, 0]},
                "profile": curve_profile,
            },
            {
                "id": "n2",
                "type": "sketch",
                "ref": {"datum": "front"},
                "frame": {"origin": [0, 0, 0], "xdir": [1, 0, 0], "ydir": [0, 1, 0]},
                "profile": [
                    {"kind": "rectangle", "cx": 0.0, "cy": 0.0, "width": 0.14, "height": 0.08}
                ],
            },
            {
                "id": "n3_base",
                "type": "extrude",
                "sketch": "n2",
                "operation": "boss",
                "end": "blind",
                "depth": 0.004,
            },
            {
                "id": "n3",
                "type": "sketch",
                "ref": {"datum": "front", "offset": 0.004},
                "frame": {"origin": [0, 0, 0.004], "xdir": [1, 0, 0], "ydir": [0, 1, 0]},
                "profile": leader_profile,
            },
            {
                "id": "n4",
                "type": "extrude",
                "sketch": "n3",
                "operation": "boss",
                "end": "blind",
                "depth": 0.005,
            },
            pat,
        ],
    }


def _flipped_frame_graph(
    *,
    reversed_flag: bool = True,
    source_cad: str = "solidworks",
    omit_basis: bool = True,
) -> dict:
    graph: dict = {
        "schema_version": "crosscad-ir/1.1",
        "units": "meters",
        "source_cad": source_cad,
        "nodes": [
            {
                "id": "sk_base",
                "type": "sketch",
                "ref": {"datum": "front", "offset": 0.0},
                "frame": {"origin": [0, 0, 0], "xdir": [1, 0, 0], "ydir": [0, -1, 0]},
                "profile": [{"kind": "rectangle", "cx": 0, "cy": 0, "width": 0.04, "height": 0.02}],
            },
            {
                "id": "boss",
                "type": "extrude",
                "sketch": "sk_base",
                "operation": "boss",
                "end": "blind",
                "depth": 0.01,
                "reversed": reversed_flag,
            },
        ],
    }
    if not omit_basis:
        graph["extrude_direction_basis"] = "sketch_frame"
    return graph


class CurvePatternArcChainTests(unittest.TestCase):
    def test_single_element_features_and_closed_line_arc_loop(self) -> None:
        res = compile_sw_graph(_belt_graph())
        cae = [op for op in res.raw_operations if op["op"] == "curve_array_extrude"]
        self.assertEqual(len(cae), 1)
        op = cae[0]
        self.assertTrue(op["closed"])
        self.assertEqual(op["count"], 12)
        self.assertEqual(op["skip_instances"], [1])
        # Array plane inherits leader sketch's Z=4 mm offset along curve normal.
        self.assertAlmostEqual(op["plane"]["origin"][2], 4.0, places=6)
        pts = op["path_points"]
        self.assertGreater(len(pts), 100)
        # Perimeter of 2x80 mm straights + 2x(pi*20 mm) semicircles = 160 + 40*pi
        expected_perim = 160.0 + 40.0 * math.pi
        perim = sum(math.dist(pts[i], pts[(i + 1) % len(pts)]) for i in range(len(pts)))
        self.assertAlmostEqual(perim, expected_perim, delta=0.5)

    def test_arc_3point_chain_supported(self) -> None:
        profile = [
            {"kind": "line", "x1": -0.03, "y1": 0.015, "x2": 0.03, "y2": 0.015},
            {
                "kind": "arc_3point",
                "x1": 0.03,
                "y1": 0.015,
                "xm": 0.045,
                "ym": 0.0,
                "x2": 0.03,
                "y2": -0.015,
            },
            {"kind": "line", "x1": 0.03, "y1": -0.015, "x2": -0.03, "y2": -0.015},
            {
                "kind": "arc_3point",
                "x1": -0.03,
                "y1": -0.015,
                "xm": -0.045,
                "ym": 0.0,
                "x2": -0.03,
                "y2": 0.015,
            },
        ]
        res = compile_sw_graph(_belt_graph(curve_profile=profile))
        cae = [op for op in res.raw_operations if op["op"] == "curve_array_extrude"]
        self.assertEqual(len(cae), 1)
        self.assertTrue(cae[0]["closed"])
        pts = cae[0]["path_points"]
        perim = sum(math.dist(pts[i], pts[(i + 1) % len(pts)]) for i in range(len(pts)))
        self.assertAlmostEqual(perim, 120.0 + 30.0 * math.pi, delta=0.5)

    def test_general_closed_planar_leader_profile(self) -> None:
        tooth = [
            {"kind": "line", "x1": -0.042, "y1": 0.018, "x2": -0.038, "y2": 0.018},
            {"kind": "line", "x1": -0.038, "y1": 0.018, "x2": -0.038, "y2": 0.022},
            {"kind": "line", "x1": -0.038, "y1": 0.022, "x2": -0.042, "y2": 0.022},
            {"kind": "line", "x1": -0.042, "y1": 0.022, "x2": -0.042, "y2": 0.018},
        ]
        res = compile_sw_graph(_belt_graph(leader_profile=tooth))
        cae = [op for op in res.raw_operations if op["op"] == "curve_array_extrude"]
        self.assertEqual(len(cae), 1)
        self.assertEqual(len(cae[0]["profile"]), 4)
        self.assertEqual(cae[0]["skip_instances"], [1])

    def test_multi_feature_and_bodies_still_fail_closed_with_hint(self) -> None:
        for extra in (
            {"features": ["n4", "n3_base"]},
            {"feature": "n4", "bodies": ["n3_base"]},
        ):
            with self.subTest(extra=extra), self.assertRaises(CrossCADCompilationError) as ctx:
                compile_sw_graph(_belt_graph(pattern_extra=extra))
            gap = ctx.exception.gaps[0]
            self.assertEqual(gap["code"], "GAP_EXT_PRECONDITION_FAILED")
            self.assertIn("curve_array_extrude", gap["hint"])

    def test_offset_curve_still_fail_closed_with_native_hint(self) -> None:
        with self.assertRaises(CrossCADCompilationError) as ctx:
            compile_sw_graph(_belt_graph(pattern_extra={"feature": "n4", "offset_curve": True}))
        self.assertEqual(ctx.exception.gaps[0]["code"], "GAP_UNSUPPORTED_SUBMODE")
        self.assertIn("curve_array_extrude", ctx.exception.gaps[0]["hint"])


class DatumPolicyAndHintsTests(unittest.TestCase):
    def test_datum_frame_policy_as_given_vs_auto_vs_sw_canonical(self) -> None:
        g = _flipped_frame_graph(reversed_flag=True)
        res_auto = compile_sw_graph(g, datum_frame_policy="auto")
        ext_auto = [op for op in res_auto.raw_operations if op["op"] == "extrude"][0]
        self.assertEqual(ext_auto["direction"], "positive")
        aligned = [
            w for w in res_auto.warnings if w["code"] == "CROSSCAD_FLIPPED_FRAME_REVERSED_ALIGNED"
        ]
        self.assertEqual(len(aligned), 1)
        self.assertIs(aligned[0]["calibrated_reversed"], False)
        self.assertIn("datum_frame_policy='as_given'", aligned[0]["message"])

        res_given = compile_sw_graph(g, datum_frame_policy="as_given")
        ext_given = [op for op in res_given.raw_operations if op["op"] == "extrude"][0]
        self.assertEqual(ext_given["direction"], "negative")
        self.assertFalse(
            any(w["code"] == "CROSSCAD_FLIPPED_FRAME_REVERSED_ALIGNED" for w in res_given.warnings)
        )

        g_creo = _flipped_frame_graph(reversed_flag=True, source_cad="creo", omit_basis=False)
        res_sw = compile_sw_graph(g_creo, datum_frame_policy="sw_canonical")
        ext_sw = [op for op in res_sw.raw_operations if op["op"] == "extrude"][0]
        self.assertEqual(ext_sw["direction"], "positive")

        with self.assertRaises(CrossCADCompilationError) as ctx:
            compile_sw_graph(g, datum_frame_policy="invalid")  # type: ignore[arg-type]
        self.assertEqual(ctx.exception.payload["error_code"], "IR_INVALID_INPUT")

    def test_execute_ir_forwards_datum_frame_policy_dry_run(self) -> None:
        g = _flipped_frame_graph(reversed_flag=True)
        out = asyncio.run(
            tools_model.creo_execute_ir(
                ir=g,
                dry_run=True,
                datum_frame_policy="as_given",
            )
        )
        self.assertEqual(out["status"], "dry_run")
        self.assertFalse(out["native_called"])
        ext = [op for op in out["operations"] if op["op"] == "extrude"][0]
        self.assertEqual(ext["direction"], "negative")

    def test_curve_geometry_pattern_contract_v151(self) -> None:
        def compile_pattern(**extra):
            return compile_sw_graph(_belt_graph(pattern_extra={"feature": "n4", **extra}))

        self.assertEqual(
            compile_pattern(geometry_pattern=False).operations, compile_pattern().operations
        )
        with self.assertRaises(CrossCADCompilationError) as unsupported:
            compile_pattern(geometry_pattern=True)
        self.assertIn("GAP_UNSUPPORTED_SUBMODE", {g["code"] for g in unsupported.exception.gaps})
        with self.assertRaises(CrossCADCompilationError) as invalid:
            compile_pattern(geometry_pattern=1)
        self.assertEqual(invalid.exception.payload["error_code"], "CROSSCAD_PROFILE_INVALID")

    def test_undeclared_vendor_field_hints_are_targeted(self) -> None:
        cases = [
            ("fillet", {"propagate": "single"}, "propagate_tangent"),
            ("extrude", {"thin_side": "side_one"}, "thin_type"),
            ("extrude", {"into_material": True}, "reversed"),
            ("curve_pattern", {"vendor_pattern": False}, "extensions."),
        ]
        for ntype, bad_field, expected_token in cases:
            with self.subTest(ntype=ntype, bad_field=bad_field):
                if ntype == "curve_pattern":
                    g = _belt_graph(pattern_extra={"feature": "n4", **bad_field})
                elif ntype == "fillet":
                    g = _flipped_frame_graph(omit_basis=False)
                    g["nodes"].append(
                        {
                            "id": "fil",
                            "type": "fillet",
                            "radius": 0.001,
                            "edges": [{"near": [0.02, 0.0, 0.01]}],
                            **bad_field,
                        }
                    )
                else:
                    g = _flipped_frame_graph(omit_basis=False)
                    g["nodes"][1].update(bad_field)
                with self.assertRaises(CrossCADCompilationError) as ctx:
                    compile_sw_graph(g)
                self.assertEqual(ctx.exception.payload["error_code"], "CROSSCAD_GAP_REJECTED")
                uvf = [g for g in ctx.exception.gaps if g["code"] == "UNDECLARED_VENDOR_FIELD"]
                self.assertTrue(uvf)
                self.assertIn(expected_token, uvf[0].get("hint", ""))

    def test_flip_side_to_cut_hint_and_twisted_sweep_hint(self) -> None:
        g = _flipped_frame_graph(omit_basis=False)
        g["nodes"][1]["operation"] = "cut"
        g["nodes"][1]["flip_side_to_cut"] = True
        with self.assertRaises(CrossCADCompilationError) as ctx:
            compile_sw_graph(g)
        self.assertIn("cut_side='outside'", ctx.exception.gaps[0]["hint"])

        g_sw = {
            "schema_version": "crosscad-ir/1.4",
            "units": "meters",
            "nodes": [
                {
                    "id": "p",
                    "type": "sketch",
                    "ref": {"datum": "front"},
                    "frame": {"origin": [0, 0, 0], "xdir": [1, 0, 0], "ydir": [0, 1, 0]},
                    "profile": [{"kind": "line", "x1": 0, "y1": 0, "x2": 0, "y2": 0.05}],
                },
                {
                    "id": "sw",
                    "type": "sweep",
                    "path": "p",
                    "circular_diameter": 0.004,
                    "twist_angle": 6.2831853,
                },
            ],
        }
        with self.assertRaises(CrossCADCompilationError) as ctx2:
            compile_sw_graph(g_sw)
        self.assertIn("helical_sweep", ctx2.exception.gaps[0]["hint"])


class ArcSemicircleAndMicroSegmentTests(unittest.TestCase):
    def test_exact_semicircle_fp_noise_with_explicit_dir_has_no_warning(self) -> None:
        # Sweep slightly above 180 deg by ~0.000002 deg with explicit dir=-1
        eps_rad = math.radians(180.000002)
        ops = validate_operations(
            [
                {
                    "op": "sketch",
                    "label": "sk_semi",
                    "plane": {"kind": "datum_plane", "axis": "z"},
                    "entities": [
                        {
                            "type": "arc",
                            "name": "a1",
                            "center": [0.0, 0.0],
                            "start": [20.0, 0.0],
                            "end": [20.0 * math.cos(-eps_rad), 20.0 * math.sin(-eps_rad)],
                            "dir": -1,
                        }
                    ],
                }
            ]
        )
        warns = ops[0].get("sketch_warnings") or []
        self.assertFalse(any(w["code"] == "ARC_MAJOR_SWEEP" for w in warns))
        self.assertFalse(any(w["code"] == "ARC_SEMICIRCLE_DIRECTION_AMBIGUOUS" for w in warns))

    def test_exact_semicircle_default_dir_warns_ambiguous(self) -> None:
        ops = validate_operations(
            [
                {
                    "op": "sketch",
                    "label": "sk_semi_def",
                    "plane": {"kind": "datum_plane", "axis": "z"},
                    "entities": [
                        {
                            "type": "arc",
                            "name": "a1",
                            "center": [0.0, 0.0],
                            "start": [20.0, 0.0],
                            "end": [-20.0, -1e-6],
                        }
                    ],
                }
            ]
        )
        warns = ops[0].get("sketch_warnings") or []
        self.assertTrue(any(w["code"] == "ARC_SEMICIRCLE_DIRECTION_AMBIGUOUS" for w in warns))
        self.assertFalse(any(w["code"] == "ARC_MAJOR_SWEEP" for w in warns))

    def test_micro_segment_warning_is_non_blocking(self) -> None:
        ops = [
            {
                "op": "sketch",
                "label": "sk_micro",
                "plane": "XY",
                "entities": [
                    {"type": "line", "name": "step_1", "start": [0.0, 0.0], "end": [0.01, 0.0]},
                    {"type": "line", "name": "main", "start": [0.01, 0.0], "end": [10.0, 0.0]},
                ],
            }
        ]
        prepared = prepare_operations(ops)
        self.assertEqual(len(prepared[0]["entities"]), 2)
        codes = [w["code"] for w in (prepared[0].get("sketch_warnings") or [])]
        self.assertIn("MICRO_SEGMENT_WARNING", codes)


class NativeGuardsAndSkillDocsTests(unittest.TestCase):
    def test_native_round_and_selector_guards_present(self) -> None:
        round_cpp = (REPO_ROOT / "native" / "generic_round.cpp").read_text(encoding="utf-8")
        sel_cpp = (REPO_ROOT / "native" / "geometry_selectors.cpp").read_text(encoding="utf-8")
        self.assertIn("selector_failed_refs", round_cpp)
        self.assertIn("reference_resolution_failed", round_cpp)
        self.assertIn("some_references_failed_selector_resolution_in_skip_failed_mode", round_cpp)
        self.assertIn("max_abs_pt > 10000.0", sel_cpp)
        self.assertIn("Matched faces mix plane and cylinder types", sel_cpp)

    def test_skill_docs_cover_v0160_lessons(self) -> None:
        skill = (REPO_ROOT / ".agents" / "skills" / "creo-modeling" / "SKILL.md").read_text(
            encoding="utf-8"
        )
        interop = (
            REPO_ROOT
            / ".agents"
            / "skills"
            / "creo-modeling"
            / "references"
            / "crosscad_interop.md"
        ).read_text(encoding="utf-8")
        rnd = (
            REPO_ROOT / ".agents" / "skills" / "creo-modeling" / "references" / "round.md"
        ).read_text(encoding="utf-8")
        asm = (
            REPO_ROOT / ".agents" / "skills" / "creo-modeling" / "references" / "assembly.md"
        ).read_text(encoding="utf-8")
        self.assertIn("datum_frame_policy", skill)
        self.assertIn("IR Layer 1 规范字段 vs Creo 原生计划字段速查", interop)
        self.assertIn("reference_resolution_failed", rnd)
        self.assertIn("deduplicate_same_circle=false", rnd)
        self.assertIn("compile_assembly_mates", asm)


if __name__ == "__main__":
    unittest.main()
