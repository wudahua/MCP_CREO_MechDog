"""Unit tests for CrossCAD SW->Creo offline compiler, CLI, and creo_execute_ir dispatch."""

from __future__ import annotations

import asyncio
import json
import math
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from creo_mechdog import config as md_config
from creo_mechdog import server
from creo_mechdog.crosscad import CrossCADCompilationError, compile_sw_graph

_FRAME_XY = {
    "origin": [0.0, 0.0, 0.0],
    "xdir": [1.0, 0.0, 0.0],
    "ydir": [0.0, 1.0, 0.0],
}
_FRAME_XZ = {
    "origin": [0.0, 0.0, 0.0],
    "xdir": [1.0, 0.0, 0.0],
    "ydir": [0.0, 0.0, 1.0],
}


def _graph(nodes: list[dict], **extra) -> dict:
    doc = {
        "schema_version": "0.8.0-mechdog-draft",
        "units": "meters",
        "nodes": nodes,
    }
    doc.update(extra)
    return doc


def _rect_sketch(nid: str, w: float = 0.08, h: float = 0.05, z: float = 0.0) -> dict:
    return {
        "id": nid,
        "type": "sketch",
        "frame": {"origin": [0.0, 0.0, z], "xdir": [1.0, 0.0, 0.0], "ydir": [0.0, 1.0, 0.0]},
        "profile": [{"kind": "rectangle", "cx": 0.0, "cy": 0.0, "width": w, "height": h}],
    }


class CrossCADCompilerCoreNodesTests(unittest.TestCase):
    def test_sketch_primitives_and_extrude_variants(self) -> None:
        nodes = [
            {
                "id": "sk_prims",
                "type": "sketch",
                "frame": _FRAME_XY,
                "profile": [
                    {"kind": "rectangle", "width": 0.1, "height": 0.08},
                    {"kind": "circle", "cx": 0.03, "cy": 0.02, "diameter": 0.008},
                    {
                        "kind": "slot",
                        "x1": -0.03,
                        "y1": 0.02,
                        "x2": -0.015,
                        "y2": 0.02,
                        "width": 0.006,
                    },
                    {
                        "kind": "ellipse",
                        "cx": -0.025,
                        "cy": -0.02,
                        "x1": -0.015,
                        "y1": -0.02,
                        "x2": -0.025,
                        "y2": -0.015,
                    },
                    {"kind": "point", "x": 0.0, "y": 0.0},
                ],
            },
            {
                "id": "ext_mid",
                "type": "extrude",
                "sketch": "sk_prims",
                "operation": "boss",
                "end": "mid_plane",
                "depth": 0.02,
                "draft_angle": math.radians(3.0),
                "draft_outward": True,
            },
            {
                "id": "sk_open_prims",
                "type": "sketch",
                "frame": _FRAME_XY,
                "profile": [
                    {
                        "kind": "slot_arc",
                        "x1": 0.02,
                        "y1": 0.0,
                        "xm": 0.0,
                        "ym": 0.02,
                        "x2": -0.02,
                        "y2": 0.0,
                        "width": 0.004,
                    },
                    {
                        "kind": "arc",
                        "cx": 0.0,
                        "cy": 0.0,
                        "x1": 0.01,
                        "y1": 0.0,
                        "x2": 0.0,
                        "y2": 0.01,
                        "dir": 1,
                    },
                    {
                        "kind": "arc_3point",
                        "x1": 0.01,
                        "y1": 0.0,
                        "xm": 0.0,
                        "ym": 0.01,
                        "x2": -0.01,
                        "y2": 0.0,
                    },
                    {
                        "kind": "spline",
                        "degree": 2,
                        "control_points": [[0.0, 0.0], [0.01, 0.02], [0.03, 0.01]],
                        "knots": [0.0, 0.0, 0.0, 1.0, 1.0, 1.0],
                    },
                    {
                        "kind": "spline",
                        "points": [0.0, 0.0, 0.01, 0.005, 0.02, 0.0],
                    },
                ],
            },
            _rect_sketch("sk_cut", 0.02, 0.02, 0.01),
            {
                "id": "cut_thru",
                "type": "extrude",
                "sketch": "sk_cut",
                "operation": "cut",
                "end": "through_all",
            },
            _rect_sketch("sk_next", 0.01, 0.01, 0.01),
            {
                "id": "ext_next",
                "type": "extrude",
                "sketch": "sk_next",
                "operation": "boss",
                "end": "up_to_next",
            },
            _rect_sketch("sk_surf_to", 0.01, 0.01, 0.01),
            {
                "id": "ext_to_surf",
                "type": "extrude",
                "sketch": "sk_surf_to",
                "operation": "boss",
                "end": "up_to_surface",
                "up_to": {"face": {"near": [0.0, 0.0, 0.03]}},
            },
        ]
        compiled = compile_sw_graph(_graph(nodes))
        ops_by_label = {op.get("label"): op for op in compiled.raw_operations}
        self.assertEqual(ops_by_label["ext_mid"]["direction"], "symmetric")
        self.assertAlmostEqual(ops_by_label["ext_mid"]["depth"], 20.0)
        self.assertAlmostEqual(ops_by_label["ext_mid"]["draft_angle"], 3.0)
        open_types = [e["type"] for e in ops_by_label["sk_open_prims"]["entities"]]
        self.assertEqual(open_types, ["arc_slot", "arc", "arc", "b_spline", "b_spline"])
        self.assertEqual(ops_by_label["cut_thru"]["depth_type"], "through_all")
        self.assertEqual(ops_by_label["ext_next"]["depth_type"], "to_next")
        self.assertEqual(ops_by_label["ext_to_surf"]["depth_type"], "to_surface")
        self.assertTrue(any(w["code"] == "SKETCH_POINT_SKIPPED" for w in compiled.warnings))

    def test_revolve_axis_is_mirrored_into_sketch_as_centerline(self) -> None:
        # FEAT-237: the compiled sketch carries the axis as a construction centerline so the
        # native executor reuses it instead of inserting the axis into a solved sketch (that
        # re-solve moved real AyakXYZ n13 entities by 0.0225 mm and was refused).
        nodes = [
            {
                "id": "sk_c",
                "type": "sketch",
                "frame": _FRAME_XZ,
                "profile": [
                    {"kind": "line", "x1": 0.01, "y1": 0.0, "x2": 0.02, "y2": 0.0},
                    {"kind": "line", "x1": 0.02, "y1": 0.0, "x2": 0.02, "y2": 0.03},
                    {"kind": "line", "x1": 0.02, "y1": 0.03, "x2": 0.01, "y2": 0.03},
                    {"kind": "line", "x1": 0.01, "y1": 0.03, "x2": 0.01, "y2": 0.0},
                ],
            },
            {
                "id": "rev_c",
                "type": "revolve",
                "sketch": "sk_c",
                "operation": "boss",
                "axis": {"x1": 0.0, "y1": 0.0, "x2": 0.0, "y2": 0.03},
            },
        ]
        compiled = compile_sw_graph(_graph(nodes))
        ops = {op.get("label"): op for op in compiled.operations}
        entities = ops["sk_c"]["entities"]
        centerlines = [e for e in entities if e["type"] == "centerline"]
        self.assertEqual(len(centerlines), 1)
        self.assertEqual(centerlines[0]["start"], [0.0, 0.0])
        self.assertEqual(centerlines[0]["end"], [0.0, 30.0])
        self.assertEqual(ops["rev_c"]["axis"]["kind"], "sketch_points")
        # BUG-362: raw_operations is submitted directly by creo_execute_ir, so it must
        # also carry the injected centerline to avoid REVOLVE_SKETCH_POINTS_DISTORTED.
        raw = {op.get("label"): op for op in compiled.raw_operations}
        self.assertTrue(any(e["type"] == "centerline" for e in raw["sk_c"]["entities"]))

    def test_revolve_keeps_existing_sketch_centerline_without_duplication(self) -> None:
        nodes = [
            {
                "id": "sk_cl",
                "type": "sketch",
                "frame": _FRAME_XZ,
                "profile": [
                    {"kind": "line", "x1": 0.01, "y1": 0.0, "x2": 0.02, "y2": 0.0},
                    {"kind": "line", "x1": 0.02, "y1": 0.0, "x2": 0.02, "y2": 0.03},
                    {"kind": "line", "x1": 0.02, "y1": 0.03, "x2": 0.01, "y2": 0.03},
                    {"kind": "line", "x1": 0.01, "y1": 0.03, "x2": 0.01, "y2": 0.0},
                    {
                        "kind": "line",
                        "x1": 0.0,
                        "y1": 0.0,
                        "x2": 0.0,
                        "y2": 0.03,
                        "construction": True,
                    },
                ],
            },
            {
                "id": "rev_cl",
                "type": "revolve",
                "sketch": "sk_cl",
                "operation": "boss",
                "axis": {"x1": 0.0, "y1": 0.0, "x2": 0.0, "y2": 0.03},
            },
        ]
        compiled = compile_sw_graph(_graph(nodes))
        ops = {op.get("label"): op for op in compiled.operations}
        centerlines = [e for e in ops["sk_cl"]["entities"] if e["type"] == "centerline"]
        self.assertLessEqual(len(centerlines), 1)

    def test_revolve_fillet_chamfer_shell_hole_rib(self) -> None:
        nodes = [
            {
                "id": "sk_rev",
                "type": "sketch",
                "frame": _FRAME_XZ,
                "profile": [
                    {"kind": "line", "x1": 0.0, "y1": 0.0, "x2": 0.02, "y2": 0.0},
                    {"kind": "line", "x1": 0.02, "y1": 0.0, "x2": 0.02, "y2": 0.05},
                    {"kind": "line", "x1": 0.02, "y1": 0.05, "x2": 0.0, "y2": 0.05},
                    {"kind": "line", "x1": 0.0, "y1": 0.05, "x2": 0.0, "y2": 0.0},
                ],
            },
            {
                "id": "rev_main",
                "type": "revolve",
                "sketch": "sk_rev",
                "operation": "boss",
                "axis": {"x1": 0.0, "y1": 0.0, "x2": 0.0, "y2": 0.05},
                "angle": math.pi,
            },
            {
                "id": "fil_main",
                "type": "fillet",
                "radius": 0.002,
                "propagate_tangent": True,
                "edges": [{"near": [0.02, 0.0, 0.05]}],
            },
            {
                "id": "chm_eq",
                "type": "chamfer",
                "chamfer_type": "distance_angle",
                "distance": 0.001,
                "angle": math.pi / 4.0,
                "edges": [{"near": [0.02, 0.0, 0.02]}],
            },
            {
                "id": "chm_ang",
                "type": "chamfer",
                "chamfer_type": "distance_angle",
                "distance": 0.0015,
                "angle": math.radians(30.0),
                "edges": [{"near": [0.02, 0.0, 0.04]}],
            },
            {
                "id": "shl_body",
                "type": "shell",
                "thickness": 0.002,
                "remove_faces": [{"near": [0.0, 0.0, 0.05]}],
            },
            {
                "id": "hole_b",
                "type": "hole",
                "on": {"datum": "top", "offset": 0.02},
                "center": [0.005, 0.005],
                "diameter": 0.006,
                "through": True,
            },
            {
                "id": "hole_c",
                "type": "hole",
                "point": [0.01, 0.0, 0.025],
                "axis": [0.0, 0.0, 1.0],
                "diameter": 0.004,
                "depth": 0.01,
            },
            _rect_sketch("sk_rib", 0.01, 0.002, 0.01),
            {
                "id": "rib_1",
                "type": "rib",
                "sketch": "sk_rib",
                "thickness": 0.003,
                "two_sided": True,
            },
        ]
        compiled = compile_sw_graph(_graph(nodes))
        ops_by_label = {op.get("label"): op for op in compiled.raw_operations}
        self.assertAlmostEqual(ops_by_label["rev_main"]["angle"], 180.0)
        self.assertEqual(ops_by_label["fil_main"]["op"], "round")
        self.assertEqual(ops_by_label["fil_main"]["propagate"], "chain")
        self.assertEqual(ops_by_label["chm_eq"]["chamfer_type"], "equal_distance")
        self.assertEqual(ops_by_label["chm_ang"]["chamfer_type"], "distance_angle")
        self.assertAlmostEqual(ops_by_label["chm_ang"]["angle_deg"], 30.0)
        self.assertAlmostEqual(ops_by_label["shl_body"]["thickness"], 2.0)
        self.assertEqual(ops_by_label["hole_b"]["op"], "hole")
        self.assertEqual(ops_by_label["hole_c"]["op"], "extrude")
        self.assertEqual(ops_by_label["rib_1"]["side"], "symmetric")

    def test_box_mirror_linear_and_circular_patterns_d9(self) -> None:
        nodes = [
            {"id": "box_base", "type": "box", "width": 0.1, "depth": 0.06, "height": 0.02},
            _rect_sketch("sk_boss", 0.01, 0.01, 0.02),
            {
                "id": "ext_boss",
                "type": "extrude",
                "sketch": "sk_boss",
                "operation": "boss",
                "end": "blind",
                "depth": 0.01,
            },
            {
                "id": "mir_boss",
                "type": "mirror",
                "plane": {"datum": "right", "offset": 0.01},
                "features": ["ext_boss"],
            },
            {
                "id": "lpat_1",
                "type": "linear_pattern",
                "feature": "ext_boss",
                "direction": "x",
                "spacing": 0.015,
                "count": 3,
            },
            {
                "id": "cpat_full",
                "type": "circular_pattern",
                "feature": "ext_boss",
                "axis": {"datums": ["front", "right"]},
                "count": 6,
                "angle_deg": 360.0,
                "equal_spacing": True,
            },
            {
                "id": "cpat_span",
                "type": "circular_pattern",
                "features": ["ext_boss", "mir_boss"],
                "axis": {"datums": ["front", "right"]},
                "count": 4,
                "angle_deg": 120.0,
                "equal_spacing": True,
            },
            {
                "id": "cpat_inc",
                "type": "circular_pattern",
                "feature": "ext_boss",
                "axis": {"datums": ["front", "right"]},
                "count": 3,
                "angle_deg": 30.0,
                "equal_spacing": False,
            },
        ]
        compiled = compile_sw_graph(_graph(nodes))
        raw_by_label = {op.get("label"): op for op in compiled.raw_operations}
        self.assertEqual(raw_by_label["cpat_full"]["op"], "axis_pattern")
        self.assertTrue(raw_by_label["cpat_full"]["full_circle"])
        self.assertAlmostEqual(raw_by_label["cpat_span"]["total_angle_deg"], 120.0)
        self.assertAlmostEqual(raw_by_label["cpat_inc"]["increment_deg"], 30.0)
        self.assertTrue(any(op["op"] == "feature_group" for op in compiled.raw_operations))

    def test_circular_pattern_equal_spacing_defaults_true_bug387(self) -> None:
        nodes = [
            {"id": "box_base", "type": "box", "width": 0.1, "depth": 0.06, "height": 0.02},
            _rect_sketch("sk_boss", 0.01, 0.01, 0.02),
            {
                "id": "ext_boss",
                "type": "extrude",
                "sketch": "sk_boss",
                "operation": "boss",
                "end": "blind",
                "depth": 0.01,
            },
            {
                "id": "cpat_def_full",
                "type": "circular_pattern",
                "feature": "ext_boss",
                "axis": {"datums": ["top", "right"]},
                "count": 4,
                "angle_deg": 360.0,
            },
            {
                "id": "cpat_def_span",
                "type": "circular_pattern",
                "feature": "ext_boss",
                "axis": {"datums": ["top", "right"]},
                "count": 4,
                "angle_deg": 180.0,
            },
            {
                "id": "cpat_exp_false",
                "type": "circular_pattern",
                "feature": "ext_boss",
                "axis": {"datums": ["top", "right"]},
                "count": 4,
                "angle_deg": 45.0,
                "equal_spacing": False,
            },
        ]
        compiled = compile_sw_graph(_graph(nodes))
        raw_by_label = {op.get("label"): op for op in compiled.raw_operations}
        self.assertTrue(raw_by_label["cpat_def_full"]["full_circle"])
        self.assertNotIn("increment_deg", raw_by_label["cpat_def_full"])
        self.assertAlmostEqual(raw_by_label["cpat_def_span"]["total_angle_deg"], 180.0)
        self.assertNotIn("increment_deg", raw_by_label["cpat_def_span"])
        self.assertAlmostEqual(raw_by_label["cpat_exp_false"]["increment_deg"], 45.0)
        self.assertNotIn("full_circle", raw_by_label["cpat_exp_false"])

    def test_var_fillet_3d_control_points_emit_datum_points_bug390(self) -> None:
        graph = {
            "schema_version": "crosscad-ir/1.2",
            "units": "meters",
            "source_cad": "catia",
            "extrude_direction_basis": "sketch_frame",
            "nodes": [
                _rect_sketch("sk_base", 0.08, 0.06, 0.0),
                {
                    "id": "pad_1",
                    "type": "extrude",
                    "sketch": "sk_base",
                    "operation": "boss",
                    "end": "blind",
                    "reversed": False,
                    "depth": 0.02,
                },
                {
                    "id": "var_fillet_2",
                    "type": "var_fillet",
                    "edges": [{"near": [0.04, 0.03, 0.01]}],
                    "control_points": [
                        {"radius": 0.001, "point": [0.04, 0.03, 0.0]},
                        {"radius": 0.003, "point": [0.04, 0.03, 0.02]},
                    ],
                },
            ],
        }
        compiled = compile_sw_graph(graph)
        dp_ops = [op for op in compiled.raw_operations if op.get("op") == "datum_points"]
        self.assertEqual(len(dp_ops), 2)
        self.assertEqual(dp_ops[0]["points"][0]["position"], [40.0, 30.0, 0.0])
        self.assertEqual(dp_ops[1]["points"][0]["position"], [40.0, 30.0, 20.0])
        round_op = next(op for op in compiled.raw_operations if op.get("op") == "round")
        self.assertEqual(
            round_op["variable_radii"][0]["point"],
            {"kind": "datum_point_feature", "label": dp_ops[0]["label"]},
        )
        self.assertEqual(
            round_op["variable_radii"][1]["point"],
            {"kind": "datum_point_feature", "label": dp_ops[1]["label"]},
        )
        # Ensure datum_points ops precede the round op
        raw = compiled.raw_operations
        self.assertLess(raw.index(dp_ops[0]), raw.index(round_op))
        self.assertLess(raw.index(dp_ops[1]), raw.index(round_op))

    def test_circle_near_edge_anchor_emits_edge_filter_bug391(self) -> None:
        from creo_mechdog.crosscad.refs_map import edge_anchor_to_ref

        ref = edge_anchor_to_ref({"near": [0.012, 0.0, 0.012], "kind": "circle"})
        self.assertIn("edge", ref)
        ef = ref["edge"]
        self.assertEqual(ef["kind"], "edge_filter")
        self.assertEqual(ef["curve_type"], "circle")
        self.assertEqual(ef["near_point_mm"], [12.0, 0.0, 12.0])
        self.assertEqual(ef["expected_count"], 1)
        self.assertEqual(ef["expected_count_mode"], "closest")
        self.assertIs(ef["merge_same_circle"], True)

    def test_surfaces_knit_thicken_combine_and_move_copy(self) -> None:
        nodes = [
            _rect_sketch("sk_s1", 0.04, 0.04, 0.0),
            {"id": "se_1", "type": "surface_extrude", "sketch": "sk_s1", "depth": 0.02},
            _rect_sketch("sk_s2", 0.04, 0.04, 0.02),
            {"id": "sp_2", "type": "surface_planar", "sketch": "sk_s2"},
            _rect_sketch("sk_s3", 0.04, 0.04, 0.0),
            {"id": "sp_3", "type": "surface_planar", "sketch": "sk_s3"},
            {
                "id": "kn_all",
                "type": "knit_surface",
                "surfaces": ["se_1", "sp_2", "sp_3"],
                "try_to_form_solid": True,
            },
            {
                "id": "thk_1",
                "type": "thicken",
                "surface": "se_1",
                "thickness": 0.002,
                "side": "both",
            },
            {"id": "b_a", "type": "box", "width": 0.03, "depth": 0.03, "height": 0.02},
            {"id": "b_b", "type": "box", "width": 0.01, "depth": 0.01, "height": 0.03},
            {"id": "b_c", "type": "box", "width": 0.005, "depth": 0.005, "height": 0.03},
            {
                "id": "cmb_sub",
                "type": "combine",
                "combine_type": "subtract",
                "main_body": "b_a",
                "tool_bodies": ["b_b", "b_c"],
            },
            {
                "id": "mv_1",
                "type": "move_copy_body",
                "bodies": ["b_a"],
                "translate": [0.05, 0.0, 0.0],
                "copy": True,
                "num_copies": 2,
            },
        ]
        compiled = compile_sw_graph(_graph(nodes))
        ops_seq = [op["op"] for op in compiled.raw_operations]
        self.assertEqual(ops_seq.count("quilt_merge"), 2)
        self.assertIn("solidify", ops_seq)
        self.assertIn("thicken", ops_seq)
        self.assertEqual(ops_seq.count("boolean_bodies"), 2)
        self.assertEqual(ops_seq.count("geometry_transform"), 2)


class CrossCADFailClosedTests(unittest.TestCase):
    def test_multi_gap_rejection_lists_all_gaps_without_stopping_early(self) -> None:
        nodes = [
            {"id": "b1", "type": "box", "width": 0.04, "depth": 0.04, "height": 0.01},
            {"id": "hem_1", "type": "hem", "edges": [{"near": [0.02, 0.0, 0.01]}]},
            {
                "id": "chm_dd",
                "type": "chamfer",
                "chamfer_type": "distance_distance",
                "distance": 0.002,
                "distance2": 0.004,
                "edges": [{"near": [0.02, 0.0, 0.0]}],
            },
            {
                "id": "mv_rot",
                "type": "move_copy_body",
                "bodies": ["b1"],
                "translate": [0.01, 0.0, 0.0],
                "rotate": [0.1, 0.05, 0.0],
            },
            {
                "id": "sk_closed",
                "type": "sketch",
                "frame": _FRAME_XY,
                "profile": [
                    {
                        "kind": "spline",
                        "points": [0.0, 0.0, 0.01, 0.01, 0.02, 0.0],
                        "closed": True,
                    }
                ],
            },
        ]
        with self.assertRaises(CrossCADCompilationError) as ctx:
            compile_sw_graph(_graph(nodes))
        payload = ctx.exception.payload
        self.assertFalse(payload["native_called"])
        gap_ids = {g["node_id"] for g in payload["gaps"]}
        # Closed spline with points[] is now supported (Profile 1.4 PRO_2D_SPLINE_TAN_PERIODIC),
        # while hem_1, chm_dd, and mv_rot remain fail-closed GAPs collected in one pass.
        self.assertTrue({"hem_1", "chm_dd", "mv_rot"}.issubset(gap_ids))
        self.assertNotIn("sk_closed", gap_ids)
        self.assertEqual(len(payload["compatibility"]), 5)


class ExecuteIRDispatchAndCLITests(unittest.TestCase):
    def test_execute_ir_sw_graph_and_ir_file_analysis_json(self) -> None:
        sw_graph = _graph(
            [
                {"id": "b1", "type": "box", "width": 0.05, "depth": 0.04, "height": 0.02},
            ],
            model_name="sw_box",
        )
        with (
            patch.object(server.startup, "require_ready", return_value=None),
            patch.object(
                server.general, "submit", return_value={"job_id": "j1", "model_id": "m1"}
            ) as mock_submit,
        ):
            res = asyncio.run(server.creo_execute_ir(sw_graph))
        mock_submit.assert_called_once()
        self.assertEqual(res["ir_compilation"]["compiler"], "crosscad")
        self.assertNotIn("deprecation", res["ir_compilation"])

        with tempfile.TemporaryDirectory() as tmp:
            analysis_path = Path(tmp) / "part.analysis.json"
            analysis_path.write_text(json.dumps({"artifact": {"ir": sw_graph}}), encoding="utf-8")
            with (
                patch.object(server.startup, "require_ready", return_value=None),
                patch.object(
                    server.general, "submit", return_value={"job_id": "j2", "model_id": "m2"}
                ) as mock_submit,
            ):
                res_file = asyncio.run(server.creo_execute_ir(ir_file=str(analysis_path)))
            mock_submit.assert_called_once()
            self.assertEqual(res_file["ir_file"]["source_format"], "analysis_json")
            self.assertEqual(res_file["ir_compilation"]["compiler"], "crosscad")

    def test_execute_ir_legacy_creo_ir_retired_d19(self) -> None:
        legacy_ir = {
            "schema_version": "creo-ir/1.0",
            "units": "mm",
            "model_name": "legacy_box",
            "nodes": [{"id": "b1", "type": "box", "width_mm": 10, "depth_mm": 10, "height_mm": 10}],
        }
        with patch.object(server.general, "submit") as mock_submit:
            res = asyncio.run(server.creo_execute_ir(legacy_ir))
        mock_submit.assert_not_called()
        self.assertTrue(getattr(res, "is_error", False))
        payload = json.loads(res.content[0].text)
        self.assertEqual(payload["error_code"], "IR_SCHEMA_VERSION_REMOVED")
        self.assertFalse(payload["native_called"])
        self.assertIn("FEAT-236", payload["message"])

    def test_execute_ir_rejects_bad_inputs_and_gaps_offline(self) -> None:
        with patch.object(server.general, "submit") as mock_submit:
            r_none = asyncio.run(server.creo_execute_ir())
            r_both = asyncio.run(server.creo_execute_ir(ir={}, ir_file="C:/missing.json"))
            r_ver = asyncio.run(
                server.creo_execute_ir({"schema_version": "9.9.9", "units": "meters", "nodes": []})
            )
            r_gap = asyncio.run(
                server.creo_execute_ir(
                    _graph([{"id": "h1", "type": "hem", "edges": [{"near": [0.01, 0.0, 0.0]}]}])
                )
            )
        mock_submit.assert_not_called()
        for res in (r_none, r_both, r_ver, r_gap):
            self.assertTrue(getattr(res, "is_error", False))

    def test_compact_tools_include_ir_and_match_profile(self) -> None:
        with patch.dict(os.environ, {"CREO_MCP_TOOL_PROFILE": "compact"}):
            tools = asyncio.run(server.mcp.list_tools())
        self.assertEqual({t.name for t in tools}, md_config.COMPACT_TOOL_SET)
        self.assertIn("creo_execute_ir", {t.name for t in tools})
        self.assertEqual(len(tools), 24)

    def test_cli_compile_success_and_gap_rejection(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            ok_in = tmp_dir / "ok.json"
            ok_out = tmp_dir / "ok_plan.json"
            ok_rep = tmp_dir / "ok_report.json"
            ok_in.write_text(
                json.dumps(
                    _graph(
                        [{"id": "b1", "type": "box", "width": 0.05, "depth": 0.04, "height": 0.02}]
                    )
                ),
                encoding="utf-8",
            )
            proc_ok = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "creo_mechdog.crosscad",
                    "compile",
                    str(ok_in),
                    "--out",
                    str(ok_out),
                    "--report",
                    str(ok_rep),
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=False,
            )
            self.assertEqual(proc_ok.returncode, 0, proc_ok.stderr)
            self.assertTrue(ok_out.is_file())
            self.assertTrue(ok_rep.is_file())

            bad_in = tmp_dir / "bad.json"
            bad_out = tmp_dir / "bad_plan.json"
            bad_rep = tmp_dir / "bad_report.json"
            bad_in.write_text(
                json.dumps(
                    _graph([{"id": "h1", "type": "hem", "edges": [{"near": [0.01, 0.0, 0.0]}]}])
                ),
                encoding="utf-8",
            )
            proc_bad = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "creo_mechdog.crosscad",
                    "compile",
                    str(bad_in),
                    "--out",
                    str(bad_out),
                    "--report",
                    str(bad_rep),
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=False,
            )
            self.assertEqual(proc_bad.returncode, 1)
            self.assertFalse(bad_out.exists())
            self.assertTrue(bad_rep.is_file())
            rep_data = json.loads(bad_rep.read_text(encoding="utf-8"))
            self.assertEqual(rep_data["error_code"], "CROSSCAD_GAP_REJECTED")
            self.assertFalse(rep_data["native_called"])


class CrossCADM2LiveFixTests(unittest.TestCase):
    def test_cut_into_material_and_flipped_frame_explicit_reversed(self) -> None:
        # 1) Omitted reversed on cut -> into_material=True
        g_omitted = _graph(
            [
                _rect_sketch("sk_b", 0.04, 0.04, 0.0),
                {
                    "id": "ext_b",
                    "type": "extrude",
                    "sketch": "sk_b",
                    "operation": "boss",
                    "end": "blind",
                    "depth": 0.01,
                },
                _rect_sketch("sk_c", 0.01, 0.01, 0.01),
                {
                    "id": "cut_c",
                    "type": "extrude",
                    "sketch": "sk_c",
                    "operation": "cut",
                    "end": "blind",
                    "depth": 0.005,
                },
            ]
        )
        compiled_om = compile_sw_graph(g_omitted)
        cut_op = next(op for op in compiled_om.raw_operations if op.get("label") == "cut_c")
        self.assertTrue(cut_op.get("into_material"))
        self.assertNotIn("direction", cut_op)

        # 2) Explicit reversed=False on flipped top frame (ydir=[0,0,1], normal=-Y) -> negative (+Y)
        g_flipped = _graph(
            [
                {
                    "id": "sk_base",
                    "type": "sketch",
                    "ref": {"datum": "top", "offset": 0.0},
                    "frame": {
                        "origin": [0.0, 0.0, 0.0],
                        "xdir": [1.0, 0.0, 0.0],
                        "ydir": [0.0, 0.0, -1.0],
                    },
                    "profile": [{"kind": "circle", "cx": 0.0, "cy": 0.0, "diameter": 0.02}],
                },
                {
                    "id": "ext_base",
                    "type": "extrude",
                    "sketch": "sk_base",
                    "operation": "boss",
                    "end": "blind",
                    "depth": 0.01,
                },
                {
                    "id": "sk_cut",
                    "type": "sketch",
                    "ref": {"datum": "top", "offset": 0.0},
                    "frame": {
                        "origin": [0.0, 0.0, 0.0],
                        "xdir": [1.0, 0.0, 0.0],
                        "ydir": [0.0, 0.0, 1.0],
                    },
                    "profile": [{"kind": "circle", "cx": 0.0, "cy": 0.0, "diameter": 0.01}],
                },
                {
                    "id": "cut_flip",
                    "type": "extrude",
                    "sketch": "sk_cut",
                    "operation": "cut",
                    "end": "blind",
                    "depth": 0.005,
                    "reversed": False,
                },
            ]
        )
        compiled_fl = compile_sw_graph(g_flipped)
        cut_fl = next(op for op in compiled_fl.raw_operations if op.get("label") == "cut_flip")
        self.assertEqual(cut_fl.get("direction"), "negative")

    def test_fillet_propagate_tangent_default_and_edge_ambiguity_nearest(self) -> None:
        g_default = _graph(
            [
                _rect_sketch("sk_b", 0.04, 0.04, 0.0),
                {
                    "id": "ext_b",
                    "type": "extrude",
                    "sketch": "sk_b",
                    "operation": "boss",
                    "end": "blind",
                    "depth": 0.02,
                },
                {
                    "id": "fil_def",
                    "type": "fillet",
                    "radius": 0.002,
                    "edges": [{"near": [0.02, 0.0, 0.02]}],
                },
                {
                    "id": "fil_single",
                    "type": "fillet",
                    "radius": 0.002,
                    "propagate_tangent": False,
                    "edges": [{"near": [-0.02, 0.0, 0.02]}],
                },
            ]
        )
        compiled = compile_sw_graph(g_default)
        by_lbl = {op.get("label"): op for op in compiled.raw_operations}
        self.assertEqual(by_lbl["fil_def"].get("propagate"), "chain")
        self.assertEqual(by_lbl["fil_single"].get("propagate"), "single")
        self.assertEqual(by_lbl["fil_def"]["references"][0]["edge"]["ambiguity"], "nearest")

    def test_mirror_non_extrude_feature_emits_offline_gap(self) -> None:
        # v0.113.0 (FEAT-245): mirror of linear_pattern now compiles cleanly,
        # while mirror of dress-up features (e.g. fillet) still emits an offline GAP.
        g_lp = _graph(
            [
                _rect_sketch("sk_b", 0.08, 0.04, 0.0),
                {
                    "id": "ext_b",
                    "type": "extrude",
                    "sketch": "sk_b",
                    "operation": "boss",
                    "end": "blind",
                    "depth": 0.01,
                },
                _rect_sketch("sk_p", 0.01, 0.01, 0.01),
                {
                    "id": "ext_p",
                    "type": "extrude",
                    "sketch": "sk_p",
                    "operation": "boss",
                    "end": "blind",
                    "depth": 0.01,
                },
                {
                    "id": "lpat_p",
                    "type": "linear_pattern",
                    "feature": "ext_p",
                    "direction": "x",
                    "spacing": 0.015,
                    "count": 2,
                },
                {
                    "id": "mir_pat",
                    "type": "mirror",
                    "plane": {"datum": "right", "offset": 0.0},
                    "features": ["lpat_p"],
                },
            ]
        )
        compiled = compile_sw_graph(g_lp)
        self.assertIn("mir_pat", [op.get("label") for op in compiled.raw_operations])

        g_fil = _graph(
            [
                {"id": "b1", "type": "box", "width": 0.04, "depth": 0.04, "height": 0.02},
                {
                    "id": "fil_p",
                    "type": "fillet",
                    "radius": 0.002,
                    "edges": [{"near": [0.02, 0.0, 0.02]}],
                },
                {
                    "id": "mir_fil",
                    "type": "mirror",
                    "plane": {"datum": "right", "offset": 0.0},
                    "features": ["fil_p"],
                },
            ]
        )
        with self.assertRaises(CrossCADCompilationError) as ctx:
            compile_sw_graph(g_fil)
        self.assertEqual(ctx.exception.payload["error_code"], "CROSSCAD_GAP_REJECTED")
        self.assertTrue(
            any(
                g_item["node_id"] == "mir_fil" and g_item["code"] == "GAP_UNSUPPORTED_SUBMODE"
                for g_item in ctx.exception.gaps
            )
        )

    def test_helix_accepts_canonical_sw_defined_by_and_legacy_aliases(self) -> None:
        cases = [
            (
                "pitch_and_revolution",
                {"pitch": 0.008, "revolutions": 3.0},
                8.0,
                3.0,
            ),
            (
                "height_and_revolution",
                {"height": 0.024, "revolutions": 3.0},
                8.0,
                3.0,
            ),
            (
                "height_and_pitch",
                {"height": 0.024, "pitch": 0.008},
                8.0,
                3.0,
            ),
            (
                "pitch_revolutions",
                {"pitch": 0.008, "revolutions": 2.0},
                8.0,
                2.0,
            ),
            (
                None,
                {"pitch": 0.008, "revolutions": 2.5},
                8.0,
                2.5,
            ),
        ]
        for defined_by, dims, exp_pitch, exp_turns in cases:
            with self.subTest(defined_by=defined_by):
                h_node = {"id": "hx1", "type": "helix", "sketch": "sk_h", **dims}
                if defined_by is not None:
                    h_node["defined_by"] = defined_by
                g = _graph(
                    [
                        {
                            "id": "sk_h",
                            "type": "sketch",
                            "frame": _FRAME_XY,
                            "profile": [{"kind": "circle", "cx": 0.0, "cy": 0.0, "diameter": 0.02}],
                        },
                        h_node,
                        {
                            "id": "sp1",
                            "type": "sweep",
                            "path": "hx1",
                            "circular_diameter": 0.003,
                            "operation": "boss",
                        },
                    ]
                )
                compiled = compile_sw_graph(g)
                hs = next(op for op in compiled.raw_operations if op["op"] == "helical_sweep")
                self.assertAlmostEqual(hs["pitch"], exp_pitch, places=6)
                self.assertAlmostEqual(hs["turns"], exp_turns, places=6)
                self.assertAlmostEqual(hs["radius"], 10.0, places=6)

    def test_curve_pattern_reads_canonical_end_through_all_without_depth(self) -> None:
        g = _graph(
            [
                _rect_sketch("sk_b", 0.12, 0.08, 0.0),
                {
                    "id": "ext_b",
                    "type": "extrude",
                    "sketch": "sk_b",
                    "operation": "boss",
                    "end": "blind",
                    "depth": 0.01,
                },
                {
                    "id": "sk_path",
                    "type": "sketch",
                    "frame": {
                        "origin": [0.0, 0.0, 0.01],
                        "xdir": [1.0, 0.0, 0.0],
                        "ydir": [0.0, 1.0, 0.0],
                    },
                    "profile": [
                        {"kind": "line", "x1": -0.04, "y1": 0.0, "x2": 0.04, "y2": 0.0},
                    ],
                },
                {
                    "id": "sk_hole",
                    "type": "sketch",
                    "frame": {
                        "origin": [0.0, 0.0, 0.01],
                        "xdir": [1.0, 0.0, 0.0],
                        "ydir": [0.0, 1.0, 0.0],
                    },
                    "profile": [{"kind": "circle", "cx": -0.04, "cy": 0.0, "diameter": 0.008}],
                },
                {
                    "id": "cut_hole",
                    "type": "extrude",
                    "sketch": "sk_hole",
                    "operation": "cut",
                    "end": "through_all",
                },
                {
                    "id": "cpat",
                    "type": "curve_pattern",
                    "feature": "cut_hole",
                    "curve": "sk_path",
                    "count": 4,
                    "equal_spacing": True,
                },
            ]
        )
        compiled = compile_sw_graph(g)
        cae = next(op for op in compiled.raw_operations if op["op"] == "curve_array_extrude")
        self.assertEqual(cae["mode"], "cut")
        self.assertEqual(cae["depth_type"], "through_all")
        self.assertEqual(cae["count"], 4)
        self.assertEqual(cae["skip_instances"], [1])


if __name__ == "__main__":
    unittest.main()
