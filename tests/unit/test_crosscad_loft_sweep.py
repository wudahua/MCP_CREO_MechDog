"""P5-B1 C1 loft / sweep compilation and fail-closed GAP regression tests (DEV-140)."""

from __future__ import annotations

import copy
import json
import unittest
from typing import Any

from creo_mechdog.crosscad import CrossCADCompilationError, compile_sw_graph
from creo_mechdog.crosscad.compiler import _CORE_COMPILED_NODES


def _rect_loop(x0: float, y0: float, x1: float, y1: float) -> list[dict[str, Any]]:
    return [
        {"kind": "line", "x1": x0, "y1": y0, "x2": x1, "y2": y0},
        {"kind": "line", "x1": x1, "y1": y0, "x2": x1, "y2": y1},
        {"kind": "line", "x1": x1, "y1": y1, "x2": x0, "y2": y1},
        {"kind": "line", "x1": x0, "y1": y1, "x2": x0, "y2": y0},
    ]


def _frame(origin: list[float], xdir: list[float], ydir: list[float]) -> dict[str, Any]:
    return {"origin": origin, "xdir": xdir, "ydir": ydir}


def _loft_graph(**loft_extra: Any) -> dict[str, Any]:
    loft: dict[str, Any] = {"id": "lf", "type": "loft", "profiles": ["s1", "s2"]}
    loft.update(loft_extra)
    return {
        "schema_version": "0.8.0-mechdog-draft",
        "units": "meters",
        "nodes": [
            {
                "id": "s1",
                "type": "sketch",
                "frame": _frame([0, 0, 0], [1, 0, 0], [0, 1, 0]),
                "profile": _rect_loop(-0.012, -0.012, 0.012, 0.012),
            },
            {
                "id": "s2",
                "type": "sketch",
                "frame": _frame([0, 0, 0.03], [1, 0, 0], [0, 1, 0]),
                "profile": [
                    {"kind": "circle", "cx": 0, "cy": 0, "diameter": 0.018},
                ],
            },
            {
                "id": "s3",
                "type": "sketch",
                "frame": _frame([0, 0, 0.06], [1, 0, 0], [0, 1, 0]),
                "profile": _rect_loop(-0.01, -0.01, 0.01, 0.01),
            },
            loft,
        ],
    }


def _sweep_graph(**sw_extra: Any) -> dict[str, Any]:
    sw: dict[str, Any] = {"id": "sw", "type": "sweep", "sketch": "ps", "path": "path"}
    sw.update(sw_extra)
    return {
        "schema_version": "0.8.0-mechdog-draft",
        "units": "meters",
        "nodes": [
            {
                "id": "path",
                "type": "sketch",
                "frame": _frame([0, 0, 0], [1, 0, 0], [0, 0, 1]),
                "profile": [
                    {"kind": "line", "x1": 0, "y1": 0, "x2": 0.05, "y2": 0},
                    {
                        "kind": "arc",
                        "x1": 0.05,
                        "y1": 0,
                        "x2": 0.06,
                        "y2": 0.01,
                        "cx": 0.05,
                        "cy": 0.01,
                        "dir": 1,
                    },
                    {"kind": "line", "x1": 0.06, "y1": 0.01, "x2": 0.06, "y2": 0.05},
                ],
            },
            {
                "id": "ps",
                "type": "sketch",
                "frame": _frame([0, 0, 0], [0, 0, -1], [0, 1, 0]),
                "profile": [{"kind": "circle", "cx": 0, "cy": 0, "diameter": 0.01}],
            },
            sw,
        ],
    }


class CrossCADLoftCompileTests(unittest.TestCase):
    def test_supported_set_includes_loft_and_sweep(self) -> None:
        supported = set(_CORE_COMPILED_NODES)
        self.assertIn("loft", supported)
        self.assertIn("sweep", supported)

    def test_parallel_two_section_loft_compiles_plan_op(self) -> None:
        compiled = compile_sw_graph(_loft_graph())
        self.assertEqual(compiled.schema_version, "0.8.0-mechdog-draft")
        loft_ops = [op for op in compiled.operations if op["op"] == "loft"]
        self.assertEqual(len(loft_ops), 1)
        op = loft_ops[0]
        self.assertEqual(op["sections"], ["s1", "s2"])
        self.assertEqual(op["interpolation"], "straight")
        self.assertEqual(op["mode"], "add")
        self.assertFalse(op["new_body"])
        self.assertEqual(op["label"], "lf")
        self.assertEqual(compiled.node_to_labels["lf"], ["lf"])
        compiled_entry = next(c for c in compiled.compatibility if c["node_id"] == "lf")
        self.assertEqual(compiled_entry["status"], "compiled")

    def test_loft_descending_monotonic_two_section_compiles(self) -> None:
        g = _loft_graph()
        for node, z in zip(g["nodes"][:2], [0.06, 0.01]):
            node["frame"]["origin"][2] = z
        compiled = compile_sw_graph(g)
        op = next(op for op in compiled.operations if op["op"] == "loft")
        self.assertEqual(op["interpolation"], "straight")

    def test_loft_more_than_two_sections_and_smooth_fail_closed(self) -> None:
        # SW v0.17.4 loft tool ignores interpolation and builds a smooth B-spline loft that diverges
        # from Creo Blend on >2 sections (measured ~3.93% volume delta in live probe).
        self.assert_gap(_loft_graph(profiles=["s1", "s2", "s3"]), "GAP_EXT_PRECONDITION_FAILED")
        self.assert_gap(
            _loft_graph(profiles=["s1", "s2", "s3"], interpolation="smooth"),
            "GAP_EXT_PRECONDITION_FAILED",
        )
        self.assert_gap(_loft_graph(interpolation="smooth"), "GAP_EXT_PRECONDITION_FAILED")

    def test_loft_eccentric_section_centers_fail_closed(self) -> None:
        # 5 mm lateral offset on eccentric circles caused a measured ~9.7% volume delta live.
        g = _loft_graph()
        g["nodes"][1]["frame"]["origin"][0] = 0.005
        gap = self.assert_gap(g, "GAP_EXT_PRECONDITION_FAILED")
        self.assertIn("coaxial", gap["message"])

        # Sub-0.05 mm coaxial jitter stays admitted.
        g_ok = _loft_graph()
        g_ok["nodes"][1]["frame"]["origin"][0] = 0.00001
        self.assertTrue(any(op["op"] == "loft" for op in compile_sw_graph(g_ok).operations))

        # Eccentricity inside sketch-local profile (circle cx in meters, 4 mm offset) is also caught.
        g_cx = _loft_graph()
        g_cx["nodes"][1]["profile"][0]["cx"] = 0.004
        self.assert_gap(g_cx, "GAP_EXT_PRECONDITION_FAILED")

    def test_loft_along_x_normal_yz_frames(self) -> None:
        g = _loft_graph()
        for node, x in zip(g["nodes"][:2], [0.0, 0.02]):
            node["frame"] = _frame([x, 0, 0], [0, 1, 0], [0, 0, 1])
        compiled = compile_sw_graph(g)
        self.assertTrue(any(op["op"] == "loft" for op in compiled.operations))

    def test_loft_deterministic_recompilation(self) -> None:
        a = compile_sw_graph(_loft_graph()).operations
        b = compile_sw_graph(_loft_graph()).operations
        self.assertEqual(json.dumps(a, sort_keys=True), json.dumps(b, sort_keys=True))

    def assert_gap(self, graph: dict[str, Any], code: str, node_id: str = "lf") -> dict[str, Any]:
        with self.assertRaises(CrossCADCompilationError) as ctx:
            compile_sw_graph(graph)
        err = ctx.exception
        self.assertEqual(err.code, "CROSSCAD_GAP_REJECTED")
        self.assertFalse(err.payload["native_called"])
        matching = [g for g in err.gaps if g["node_id"] == node_id and g["code"] == code]
        self.assertTrue(
            matching,
            f"expected gap {code} on {node_id}, got {json.dumps(err.gaps, ensure_ascii=False)}",
        )
        return matching[0]

    def test_loft_profile_count_limits_fail_closed(self) -> None:
        g = _loft_graph(profiles=["s1"])
        self.assert_gap(g, "GAP_EXT_PRECONDITION_FAILED")
        # >20 sections is rejected by LoftOp schema boundary before Creo is touched.
        many = _loft_graph()
        for i in range(21):
            many["nodes"].insert(
                0,
                {
                    "id": f"m{i}",
                    "type": "sketch",
                    "frame": _frame([0, 0, i * 0.01], [1, 0, 0], [0, 1, 0]),
                    "profile": [{"kind": "circle", "cx": 0, "cy": 0, "diameter": 0.01}],
                },
            )
        many["nodes"][-1]["profiles"] = [f"m{i}" for i in range(21)]
        self.assert_gap(many, "GAP_EXT_PRECONDITION_FAILED")

    def test_loft_distinct_and_earlier_sketch_refs(self) -> None:
        self.assert_gap(_loft_graph(profiles=["s1", "s1"]), "GAP_EXT_PRECONDITION_FAILED")
        self.assert_gap(_loft_graph(profiles=["s1", "later"]), "GAP_EXT_PRECONDITION_FAILED")
        forward = _loft_graph()
        forward["nodes"] = [
            forward["nodes"][0],
            forward["nodes"][3],
            forward["nodes"][1],
            forward["nodes"][2],
        ]
        self.assert_gap(forward, "GAP_EXT_PRECONDITION_FAILED")

    def test_loft_advanced_options_fail_closed(self) -> None:
        for extra, code in [
            ({"guide_curves": ["gsk"]}, "GAP_EXT_PRECONDITION_FAILED"),
            ({"closed_loft": True}, "GAP_EXT_PRECONDITION_FAILED"),
            ({"closed": True}, "GAP_EXT_PRECONDITION_FAILED"),
            ({"operation": "cut"}, "GAP_EXT_PRECONDITION_FAILED"),
            ({"merge_result": False}, "GAP_EXT_PRECONDITION_FAILED"),
            ({"new_body": True}, "GAP_EXT_PRECONDITION_FAILED"),
            ({"thin": True, "thin_thickness": 0.002}, "GAP_UNSUPPORTED_SUBMODE"),
            ({"start_tangency": "tangent"}, "GAP_EXT_PRECONDITION_FAILED"),
            ({"end_tangency": "curvature"}, "GAP_EXT_PRECONDITION_FAILED"),
            ({"reverse_start_tangent": True}, "GAP_EXT_PRECONDITION_FAILED"),
            ({"interpolation": "cubic"}, "GAP_EXT_PRECONDITION_FAILED"),
        ]:
            with self.subTest(extra=extra):
                self.assert_gap(_loft_graph(**extra), code)

    def test_sw_v0174_undeclared_tangency_lengths_rejected(self) -> None:
        with self.assertRaises(CrossCADCompilationError) as caught:
            compile_sw_graph(
                _loft_graph(
                    start_tangency="none",
                    end_tangency="none",
                    start_tangent_length=1.0,
                    end_tangent_length=1.0,
                    merge_result=True,
                )
            )
        self.assertEqual(caught.exception.code, "CROSSCAD_GAP_REJECTED")
        self.assertEqual(caught.exception.gaps[0]["code"], "UNDECLARED_VENDOR_FIELD")

    def test_loft_non_parallel_or_non_monotonic_fail_closed(self) -> None:
        non_parallel = _loft_graph()
        non_parallel["nodes"][1]["frame"] = _frame([0, 0, 0.03], [0, 0, 1], [0, 1, 0])
        self.assert_gap(non_parallel, "GAP_EXT_PRECONDITION_FAILED")

        non_mono = _loft_graph()
        non_mono["nodes"][1]["frame"]["origin"][2] = 0.0
        self.assert_gap(non_mono, "GAP_EXT_PRECONDITION_FAILED")

    def test_loft_open_section_rejected_offline_without_native_calls(self) -> None:
        g = _loft_graph()
        g["nodes"][1]["profile"] = [{"kind": "line", "x1": -0.01, "y1": 0, "x2": 0.01, "y2": 0}]
        with self.assertRaises(CrossCADCompilationError) as ctx:
            compile_sw_graph(g)
        self.assertFalse(ctx.exception.payload["native_called"])


class CrossCADSweepCompileTests(unittest.TestCase):
    def assert_gap(self, graph: dict[str, Any], code: str, node_id: str = "sw") -> dict[str, Any]:
        with self.assertRaises(CrossCADCompilationError) as ctx:
            compile_sw_graph(graph)
        err = ctx.exception
        self.assertEqual(err.code, "CROSSCAD_GAP_REJECTED")
        self.assertFalse(err.payload["native_called"])
        matching = [g for g in err.gaps if g["node_id"] == node_id and g["code"] == code]
        self.assertTrue(
            matching,
            f"expected gap {code} on {node_id}, got {json.dumps(err.gaps, ensure_ascii=False)}",
        )
        return matching[0]

    def test_planar_l_path_with_arc_and_sketch_profile_compiles(self) -> None:
        compiled = compile_sw_graph(_sweep_graph())
        sweep_ops = [op for op in compiled.operations if op["op"] == "sweep"]
        self.assertEqual(len(sweep_ops), 1)
        op = sweep_ops[0]
        self.assertEqual(op["trajectory"], "path")
        self.assertEqual(op["mode"], "add")
        self.assertEqual(op["profile"][0]["type"], "circle")
        self.assertAlmostEqual(op["profile"][0]["radius"], 5.0)
        # Path starts at (0,0,0) along X; centered circle profile omits profile_frame (BUG-366).
        self.assertEqual(op["profile"][0]["center"], [0.0, 0.0])
        self.assertNotIn("profile_frame", op)

    def test_in_plane_offset_profile_origin_is_translated_to_path_start(self) -> None:
        g = _sweep_graph()
        # Shift profile sketch origin by +3 mm along its xdir (world +Z -> xdir=[0,0,-1] gives -3 mm world Z).
        g["nodes"][1]["frame"]["origin"] = [0, 0.004, -0.003]
        compiled = compile_sw_graph(g)
        op = next(o for o in compiled.operations if o["op"] == "sweep")
        # Entity (cx,cy) was (0,0); offset from path start (0,0,0) in (xdir, ydir) is (3mm, 4mm).
        self.assertAlmostEqual(op["profile"][0]["center"][0], 3.0, places=6)
        self.assertAlmostEqual(op["profile"][0]["center"][1], 4.0, places=6)
        self.assertEqual(op["profile_frame"]["u_axis"], [0.0, 0.0, -1.0])

    def test_rectangle_profile_expands_to_lines_for_rotation(self) -> None:
        g = _sweep_graph()
        g["nodes"][1]["profile"] = _rect_loop(-0.004, -0.003, 0.004, 0.003)
        compiled = compile_sw_graph(g)
        op = next(o for o in compiled.operations if o["op"] == "sweep")
        self.assertEqual(len(op["profile"]), 4)
        self.assertTrue(all(e["type"] == "line" for e in op["profile"]))
        self.assertEqual(op["profile_frame"]["u_axis"], [0.0, 0.0, -1.0])

    def test_circular_diameter_and_cut_mode(self) -> None:
        # circular_diameter must not set sketch; build clean graph directly.
        g = {
            "schema_version": "0.8.0-mechdog-draft",
            "units": "meters",
            "nodes": [
                _sweep_graph()["nodes"][0],
                {
                    "id": "sw",
                    "type": "sweep",
                    "circular_diameter": 0.008,
                    "path": "path",
                    "operation": "cut",
                },
            ],
        }
        compiled = compile_sw_graph(g)
        op = next(o for o in compiled.operations if o["op"] == "sweep")
        self.assertEqual(op["mode"], "cut")
        self.assertAlmostEqual(op["profile"][0]["radius"], 4.0)
        self.assertNotIn("profile_frame", op)

    def test_unordered_sketch_profile_lines_still_walk_from_profile_plane_end(self) -> None:
        g = _sweep_graph()
        # Reverse the profile list order (line at far end first, start segment last).
        g["nodes"][0]["profile"] = list(reversed(g["nodes"][0]["profile"]))
        compiled = compile_sw_graph(g)
        op = next(o for o in compiled.operations if o["op"] == "sweep")
        self.assertEqual(op["profile"][0]["center"], [0.0, 0.0])

    def test_sweep_advanced_options_fail_closed(self) -> None:
        for extra, code in [
            ({"twist_ctrl": "twist_along_path"}, "GAP_EXT_PRECONDITION_FAILED"),
            ({"twist_angle": 1.5707963}, "GAP_EXT_PRECONDITION_FAILED"),
            ({"twist_turns": 2}, "GAP_EXT_PRECONDITION_FAILED"),
            ({"guide_curves": ["g1"]}, "GAP_EXT_PRECONDITION_FAILED"),
            ({"thin": True, "thin_thickness": 0.001}, "GAP_UNSUPPORTED_SUBMODE"),
            ({"operation": "surface"}, "GAP_EXT_PRECONDITION_FAILED"),
            ({"is_surface": True}, "GAP_EXT_PRECONDITION_FAILED"),
            ({"circular_diameter": -0.01}, "GAP_EXT_PRECONDITION_FAILED"),
        ]:
            with self.subTest(extra=extra):
                self.assert_gap(_sweep_graph(**extra), code)

    def test_sweep_missing_profile_or_both_modes_fail_closed(self) -> None:
        self.assert_gap(_sweep_graph(circular_diameter=0.01), "GAP_EXT_PRECONDITION_FAILED")
        missing = _sweep_graph()
        del missing["nodes"][-1]["sketch"]
        self.assert_gap(missing, "GAP_EXT_PRECONDITION_FAILED")

    def test_sweep_non_adjacent_profile_sketch_compiles_bug388(self) -> None:
        g = _sweep_graph()
        g["nodes"].insert(
            2,
            {
                "id": "mid_sk",
                "type": "sketch",
                "frame": _frame([0.1, 0, 0], [1, 0, 0], [0, 1, 0]),
                "profile": [{"kind": "circle", "cx": 0, "cy": 0, "diameter": 0.01}],
            },
        )
        compiled = compile_sw_graph(g)
        self.assertTrue(any(op.get("op") == "sweep" for op in compiled.raw_operations))

        same_ref = _sweep_graph(sketch="path_sk")
        self.assert_gap(same_ref, "GAP_EXT_PRECONDITION_FAILED")

        fwd_ref = _sweep_graph()
        prof_node = fwd_ref["nodes"].pop(1)
        fwd_ref["nodes"].append(prof_node)
        with self.assertRaises(CrossCADCompilationError) as ctx:
            compile_sw_graph(fwd_ref)
        codes = {e["code"] for e in ctx.exception.payload.get("errors") or []} | {
            gap["code"] for gap in ctx.exception.payload.get("gaps") or []
        }
        self.assertTrue(
            bool(codes & {"FORWARD_OR_UNKNOWN_REF", "GAP_EXT_PRECONDITION_FAILED"}),
            codes,
        )

    def test_sweep_non_sketch_or_missing_path_fails_closed(self) -> None:
        g = _sweep_graph(path="nope")
        self.assert_gap(g, "GAP_EXT_PRECONDITION_FAILED")
        # Path sketch_3d is outside C1 B1 path admission.
        g2 = _sweep_graph(path="sk3d")
        g2["nodes"].insert(
            0,
            {
                "id": "sk3d",
                "type": "sketch_3d",
                "profile": [{"kind": "line", "start": [0, 0, 0], "end": [0.05, 0, 0]}],
            },
        )
        self.assert_gap(g2, "GAP_EXT_PRECONDITION_FAILED")

    def test_sweep_closed_or_branched_or_spline_path_fail_closed(self) -> None:
        closed = _sweep_graph()
        closed["nodes"][0]["profile"] = _rect_loop(0, 0, 0.05, 0.05)
        # Profile plane is at x=0; closed loop has no degree-1 endpoints.
        self.assert_gap(closed, "GAP_EXT_PRECONDITION_FAILED")

        branched = _sweep_graph()
        branched["nodes"][0]["profile"].append(
            {"kind": "line", "x1": 0, "y1": 0, "x2": -0.02, "y2": 0.02}
        )
        self.assert_gap(branched, "GAP_EXT_PRECONDITION_FAILED")

        spline_path = _sweep_graph()
        spline_path["nodes"][0]["profile"] = [
            {"kind": "spline", "points": [0.0, 0.0, 0.02, 0.01, 0.05, 0.03]}
        ]
        self.assert_gap(spline_path, "GAP_EXT_PRECONDITION_FAILED")

    def test_sweep_path_not_starting_on_profile_plane_fails_closed(self) -> None:
        g = _sweep_graph()
        # Path lies on plane xdir/y = XY with start at y=+0.02, away from profile plane y=0.
        # Shift the whole path sketch along world +X (profile plane normal) by 20 mm off the profile plane.
        g["nodes"][0]["frame"]["origin"] = [0.02, 0, 0]
        gap = self.assert_gap(g, "GAP_EXT_PRECONDITION_FAILED")
        self.assertIn("profile sketch plane", gap["message"])

    def test_sweep_non_perpendicular_profile_plane_fails_closed(self) -> None:
        g = _sweep_graph()
        # Path local xdir=[1,0,0] maps to world +X so start tangent is +X; profile normal +Z is perpendicular -> GAP.
        g["nodes"][1]["frame"] = _frame([0, 0, 0], [1, 0, 0], [0, 1, 0])
        self.assert_gap(g, "GAP_EXT_PRECONDITION_FAILED")

    def test_ellipse_to_circle_loft_and_combine_subtract_zero_warnings(self) -> None:
        g = {
            "schema_version": "crosscad-ir/1.2",
            "units": "meters",
            "source_cad": "catia",
            "extrude_direction_basis": "sketch_frame",
            "nodes": [
                {
                    "id": "sk_base",
                    "type": "sketch",
                    "ref": {"datum": "front"},
                    "frame": _frame([0, 0, 0], [1, 0, 0], [0, 1, 0]),
                    "profile": [
                        {
                            "kind": "ellipse",
                            "cx": 0.0,
                            "cy": 0.0,
                            "x1": 0.022,
                            "y1": 0.0,
                            "x2": 0.0,
                            "y2": 0.014,
                        }
                    ],
                },
                {
                    "id": "sk_top",
                    "type": "sketch",
                    "ref": {"datum": "front", "offset": 0.03},
                    "frame": _frame([0, 0, 0.03], [1, 0, 0], [0, 1, 0]),
                    "profile": [{"kind": "circle", "cx": 0.0, "cy": 0.0, "radius": 0.012}],
                },
                {"id": "loft_body", "type": "loft", "profiles": ["sk_base", "sk_top"]},
                {
                    "id": "sk_tool",
                    "type": "sketch",
                    "ref": {"datum": "front"},
                    "frame": _frame([0, 0, 0], [1, 0, 0], [0, 1, 0]),
                    "profile": [
                        {
                            "kind": "rectangle",
                            "cx": 0.0,
                            "cy": 0.0,
                            "width": 0.008,
                            "height": 0.008,
                        }
                    ],
                },
                {
                    "id": "pad_1",
                    "type": "extrude",
                    "sketch": "sk_tool",
                    "operation": "boss",
                    "end": "blind",
                    "reversed": False,
                    "depth": 0.035,
                    "merge_result": False,
                },
                {
                    "id": "comb_2",
                    "type": "combine",
                    "main_body": "loft_body",
                    "tool_bodies": ["pad_1"],
                    "combine_type": "subtract",
                },
            ],
        }
        compiled = compile_sw_graph(g)
        self.assertEqual(compiled.warnings, [])
        self.assertEqual(
            [op["op"] for op in compiled.operations if op["op"] == "loft"],
            ["loft"],
        )

    def test_invalid_inputs_never_raise_unhandled_key_errors(self) -> None:
        weird = _loft_graph()
        weird["nodes"][-1]["profiles"] = "not_a_list"
        with self.assertRaises(CrossCADCompilationError):
            compile_sw_graph(weird)
        weird_sw = copy.deepcopy(_sweep_graph())
        weird_sw["nodes"][-1]["circular_diameter"] = "bad"
        weird_sw["nodes"][-1]["sketch"] = None
        with self.assertRaises(CrossCADCompilationError):
            compile_sw_graph(weird_sw)


if __name__ == "__main__":
    unittest.main()
