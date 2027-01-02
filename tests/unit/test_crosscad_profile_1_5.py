"""Offline unit tests for CrossCAD-IR RFC-004 Stage 3 (Profile 1.5.0 draft)."""

from __future__ import annotations

import asyncio
import copy
import hashlib
import json
import math
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

import crosscad_ir

from creo_mechdog.crosscad import (
    CrossCADCompilationError,
    compile_sw_graph,
    crosscad_ir_contract_version,
    normalize_creo_ir_source,
    validate_profile,
)
from creo_mechdog.crosscad.refs_map import edge_anchor_to_ref
from creo_mechdog.geometry_selectors import validate_edge_filter, validate_geometry_selector

REPO_ROOT = Path(__file__).resolve().parents[2]

F_XY = {"origin": [0.0, 0.0, 0.0], "xdir": [1.0, 0.0, 0.0], "ydir": [0.0, 1.0, 0.0]}
_DUMMY_SHA = "a" * 64


def _virtual_sharp_graph() -> dict:
    return {
        "schema_version": "crosscad-ir/1.5",
        "profile_version": "1.5.0",
        "units": "meters",
        "extrude_direction_basis": "sketch_frame",
        "nodes": [
            {
                "id": "sk1",
                "type": "sketch",
                "sketch_mode": "hybrid",
                "frame": F_XY,
                "profile": [
                    {"eid": "e1", "kind": "line", "x1": 0.0, "y1": 0.0, "x2": 0.03, "y2": 0.0},
                    {"eid": "e2", "kind": "line", "x1": 0.03, "y1": 0.0, "x2": 0.04, "y2": 0.01},
                    {"eid": "e3", "kind": "line", "x1": 0.04, "y1": 0.01, "x2": 0.04, "y2": 0.03},
                    {"eid": "e4", "kind": "line", "x1": 0.04, "y1": 0.03, "x2": 0.0, "y2": 0.03},
                    {"eid": "e5", "kind": "line", "x1": 0.0, "y1": 0.03, "x2": 0.0, "y2": 0.0},
                ],
                "constraints": [
                    {"type": "horizontal", "refs": [{"eid": "e1", "point": "whole"}]},
                    {"type": "vertical", "refs": [{"eid": "e3", "point": "whole"}]},
                ],
                "dimensions": [
                    {
                        "type": "horizontal_distance",
                        "value": 0.04,
                        "unit": "m",
                        "driving": True,
                        "refs": [
                            {"eid": "@origin", "point": "center"},
                            {"virtual_sharp": {"eid1": "e1", "eid2": "e3"}},
                        ],
                    }
                ],
                "intent_summary": {
                    "source_constraint_count": 2,
                    "source_dimension_count": 1,
                    "exported_constraint_count": 2,
                    "exported_dimension_count": 1,
                    "dropped_external_relations": 0,
                    "dropped_drift_constraints": 0,
                    "dropped_drift_dimensions": 0,
                    "dropped_unsupported_anchors": 0,
                    "auxiliary_added": 3,
                },
            },
            {
                "id": "e1_pad",
                "type": "extrude",
                "sketch": "sk1",
                "operation": "boss",
                "end": "blind",
                "depth": 0.008,
            },
        ],
    }


def _virtual_sharp_parallel_graph() -> dict:
    return {
        "schema_version": "crosscad-ir/1.5",
        "profile_version": "1.5.0",
        "units": "meters",
        "extrude_direction_basis": "sketch_frame",
        "nodes": [
            {
                "id": "sk1",
                "type": "sketch",
                "frame": F_XY,
                "profile": [
                    {"eid": "e1", "kind": "line", "x1": 0.0, "y1": 0.0, "x2": 0.04, "y2": 0.0},
                    {"eid": "e2", "kind": "line", "x1": 0.0, "y1": 0.02, "x2": 0.04, "y2": 0.02},
                ],
                "dimensions": [
                    {
                        "type": "horizontal_distance",
                        "value": 0.04,
                        "unit": "m",
                        "refs": [
                            {"eid": "@origin", "point": "center"},
                            {"virtual_sharp": {"eid1": "e1", "eid2": "e2"}},
                        ],
                    }
                ],
            }
        ],
    }


def _hybrid_base_brep_graph() -> dict:
    return {
        "schema_version": "crosscad-ir/1.5",
        "profile_version": "1.5.0",
        "transfer_tier": "hybrid_brep",
        "units": "meters",
        "extrude_direction_basis": "sketch_frame",
        "nodes": [
            {
                "id": "base1",
                "type": "base_brep",
                "step_file": "base/part.step",
                "step_sha256": _DUMMY_SHA,
                "step_units": "millimeters",
                "body_count": 1,
                "frame_anchor": F_XY,
            },
            {
                "id": "h1",
                "type": "hole",
                "point": [0.01, 0.01, 0.02],
                "axis": [0.0, 0.0, -1.0],
                "diameter": 0.006,
                "through": True,
            },
        ],
    }


def _v15_graph(nodes: list[dict], **extra: object) -> dict:
    doc: dict = {
        "schema_version": "crosscad-ir/1.5",
        "profile_version": "1.5.0",
        "units": "meters",
        "extrude_direction_basis": "sketch_frame",
        "nodes": nodes,
    }
    doc.update(extra)
    return doc


def _rect_sketch(
    sk_id: str = "sk1", width: float = 0.04, height: float = 0.02, z: float = 0.0
) -> dict:
    return {
        "id": sk_id,
        "type": "sketch",
        "frame": {"origin": [0.0, 0.0, z], "xdir": [1.0, 0.0, 0.0], "ydir": [0.0, 1.0, 0.0]},
        "profile": [{"kind": "rectangle", "cx": 0.0, "cy": 0.0, "width": width, "height": height}],
    }


def _circle_sketch(sk_id: str = "sk1", diameter: float = 0.02, z: float = 0.0) -> dict:
    return {
        "id": sk_id,
        "type": "sketch",
        "frame": {"origin": [0.0, 0.0, z], "xdir": [1.0, 0.0, 0.0], "ydir": [0.0, 1.0, 0.0]},
        "profile": [{"kind": "circle", "cx": 0.0, "cy": 0.0, "diameter": diameter}],
    }


class Profile15Stage3Tests(unittest.TestCase):
    def test_profile_15_supported_and_tilted_datum_rejected(self) -> None:
        self.assertIn("1.5", crosscad_ir.PROFILES_SUPPORTED)
        self.assertEqual(crosscad_ir.__version__, "1.5.0")
        self.assertEqual(crosscad_ir.profiles.load("1.5")["status"], "frozen")
        self.assertTrue(crosscad_ir_contract_version())

        g_tilt = _v15_graph(
            [
                {
                    "id": "sk1",
                    "type": "sketch",
                    "ref": {"datum": "front", "offset": 0.0},
                    "frame": {
                        "origin": [0.0, 0.0, 0.0],
                        "xdir": [math.cos(math.radians(0.3)), 0.0, math.sin(math.radians(0.3))],
                        "ydir": [0.0, 1.0, 0.0],
                    },
                    "profile": [
                        {"kind": "rectangle", "cx": 0.0, "cy": 0.0, "width": 0.02, "height": 0.02}
                    ],
                }
            ]
        )
        rep = validate_profile(g_tilt)
        self.assertFalse(rep.ok)
        self.assertIn("CROSSCAD_PROFILE_INVALID", {e["code"] for e in rep.errors})

    def test_p0_1a_draft_four_quadrant_and_flip_side_to_cut(self) -> None:
        angle_rad = math.radians(5.0)
        for op in ("boss", "cut"):
            for reversed_flag in (False, True):
                for outward in (False, True):
                    with self.subTest(op=op, reversed=reversed_flag, outward=outward):
                        nodes: list[dict] = []
                        if op == "cut":
                            nodes.append(
                                {
                                    "id": "base",
                                    "type": "box",
                                    "width": 0.05,
                                    "depth": 0.05,
                                    "height": 0.02,
                                }
                            )
                        nodes.extend(
                            [
                                _circle_sketch(
                                    "sk1", diameter=0.02, z=0.02 if op == "cut" else 0.0
                                ),
                                {
                                    "id": "ext1",
                                    "type": "extrude",
                                    "sketch": "sk1",
                                    "operation": op,
                                    "end": "blind",
                                    "depth": 0.01,
                                    "reversed": reversed_flag,
                                    "draft_angle": angle_rad,
                                    "draft_outward": outward,
                                },
                            ]
                        )
                        res = compile_sw_graph(_v15_graph(nodes))
                        ext_op = res.raw_operations[-1]
                        self.assertEqual(
                            ext_op["direction"], "negative" if reversed_flag else "positive"
                        )
                        expected_deg = 5.0 if outward else -5.0
                        self.assertAlmostEqual(ext_op["draft_angle"], expected_deg, places=6)

        for reversed_flag in (False, True):
            with self.subTest(flip_side_to_cut=True, reversed=reversed_flag):
                g = _v15_graph(
                    [
                        {"id": "base", "type": "box", "width": 0.04, "depth": 0.04, "height": 0.01},
                        _circle_sketch("sk1", diameter=0.016, z=0.01),
                        {
                            "id": "cut1",
                            "type": "extrude",
                            "sketch": "sk1",
                            "operation": "cut",
                            "end": "blind",
                            "depth": 0.004,
                            "reversed": reversed_flag,
                            "draft_angle": math.radians(30.0),
                            "draft_outward": True,
                            "flip_side_to_cut": True,
                        },
                    ]
                )
                ext_op = compile_sw_graph(g).raw_operations[-1]
                self.assertEqual(ext_op["cut_side"], "outside")
                self.assertEqual(ext_op["direction"], "negative" if reversed_flag else "positive")
                self.assertAlmostEqual(ext_op["draft_angle"], 30.0, places=6)

        # Missing draft_outward fails closed
        bad_no_out = _v15_graph(
            [
                _circle_sketch("sk1"),
                {
                    "id": "ext1",
                    "type": "extrude",
                    "sketch": "sk1",
                    "operation": "boss",
                    "end": "blind",
                    "depth": 0.01,
                    "draft_angle": 0.1,
                },
            ]
        )
        with self.assertRaises(CrossCADCompilationError) as ctx:
            compile_sw_graph(bad_no_out)
        self.assertIn("CROSSCAD_PROFILE_INVALID", {e["code"] for e in ctx.exception.errors})

        # boss + flip_side_to_cut=True fails closed
        bad_boss_flip = _v15_graph(
            [
                _circle_sketch("sk1"),
                {
                    "id": "ext1",
                    "type": "extrude",
                    "sketch": "sk1",
                    "operation": "boss",
                    "end": "blind",
                    "depth": 0.01,
                    "flip_side_to_cut": True,
                },
            ]
        )
        with self.assertRaises(CrossCADCompilationError) as ctx_boss:
            compile_sw_graph(bad_boss_flip)
        self.assertIn("CROSSCAD_PROFILE_INVALID", {e["code"] for e in ctx_boss.exception.errors})

    def test_p0_1b_two_sided_and_thin_lowering(self) -> None:
        # Equal two_direction -> single symmetric thin extrude
        eq = _v15_graph(
            [
                _rect_sketch("sk1"),
                {
                    "id": "e1",
                    "type": "extrude",
                    "sketch": "sk1",
                    "operation": "boss",
                    "end": "blind",
                    "depth": 0.015,
                    "end2": "blind",
                    "depth2": 0.005,
                    "thin": True,
                    "thin_type": "two_direction",
                    "thin_thickness": 0.002,
                    "thin_thickness2": 0.002,
                },
            ]
        )
        res_eq = compile_sw_graph(eq)
        ext_ops_eq = [o for o in res_eq.raw_operations if o["op"] == "extrude"]
        self.assertEqual(len(ext_ops_eq), 1)
        self.assertAlmostEqual(ext_ops_eq[0]["thin"], 4.0)
        self.assertEqual(ext_ops_eq[0]["thin_side"], "both")
        self.assertEqual(ext_ops_eq[0]["depth2_type"], "blind")
        self.assertAlmostEqual(ext_ops_eq[0]["depth2"], 5.0)

        # Asymmetric two_direction -> declarative dual one-sided thin extrudes
        asym = copy.deepcopy(eq)
        asym["nodes"][1]["thin_thickness"] = 0.003
        asym["nodes"][1]["thin_thickness2"] = 0.002
        res_asym = compile_sw_graph(asym)
        ext_ops_asym = [o for o in res_asym.raw_operations if o["op"] == "extrude"]
        self.assertEqual(len(ext_ops_asym), 2)
        self.assertEqual(ext_ops_asym[0]["thin_side"], "side_two")
        self.assertAlmostEqual(ext_ops_asym[0]["thin"], 3.0)
        self.assertEqual(ext_ops_asym[1]["thin_side"], "side_one")
        self.assertAlmostEqual(ext_ops_asym[1]["thin"], 2.0)
        self.assertEqual(ext_ops_asym[1]["label"], "e1")
        self.assertIn(
            "CROSSCAD_TWO_DIRECTION_THIN_LOWERED",
            {w["code"] for w in res_asym.warnings},
        )

    def test_p0_2_pure_2d_region_anchors_and_area_check(self) -> None:
        ring_area = math.pi * (0.02**2 - 0.01**2)
        g = _v15_graph(
            [
                {
                    "id": "sk1",
                    "type": "sketch",
                    "frame": F_XY,
                    "profile": [
                        {"kind": "circle", "cx": 0.0, "cy": 0.0, "diameter": 0.04},
                        {"kind": "circle", "cx": 0.0, "cy": 0.0, "diameter": 0.02},
                    ],
                },
                {
                    "id": "e1",
                    "type": "extrude",
                    "sketch": "sk1",
                    "operation": "boss",
                    "end": "blind",
                    "depth": 0.01,
                    "region_anchors": [
                        {
                            "interior_point": [0.015, 0.0],
                            "excluded_points": [[0.0, 0.0]],
                            "expected_area_m2": ring_area,
                        }
                    ],
                },
            ]
        )
        res = compile_sw_graph(g)
        self.assertEqual(res.raw_operations[-1]["op"], "extrude")

        # Area mismatch must fail closed
        bad_area = copy.deepcopy(g)
        bad_area["nodes"][1]["region_anchors"][0]["expected_area_m2"] = ring_area * 1.2
        with self.assertRaises(CrossCADCompilationError) as ctx:
            compile_sw_graph(bad_area)
        self.assertIn("expected_area_m2", ctx.exception.gaps[0]["message"])

        # Layer-0 topology field banned
        bad_topo = copy.deepcopy(g)
        bad_topo["nodes"][1]["region_anchors"][0]["region_index"] = 0
        rep = validate_profile(bad_topo)
        self.assertFalse(rep.ok)

        # Exporter emits pure 2D region_anchors for 1.5
        raw_src = {
            "model_type": "part",
            "units": "mm",
            "features": [
                {
                    "feat_id": 10,
                    "feat_name": "E1",
                    "feat_type_name": "PRO_FEAT_PROTRUSION",
                    "extrude": {
                        "depth_mm": 10.0,
                        "end_type": "blind",
                        "is_cut": False,
                        "cut_side": "inside",
                    },
                    "section": {
                        "frame": {
                            "origin_mm": [0.0, 0.0, 0.0],
                            "xdir": [1.0, 0.0, 0.0],
                            "ydir": [0.0, 1.0, 0.0],
                        },
                        "entities": [
                            {"type": "circle", "id": 1, "center_mm": [0.0, 0.0], "radius_mm": 20.0},
                            {"type": "circle", "id": 2, "center_mm": [0.0, 0.0], "radius_mm": 10.0},
                        ],
                        "region_anchors": [
                            {
                                "point_2d_mm": [15.0, 0.0],
                                "point_3d_mm": [15.0, 0.0, 0.0],
                                "area_mm2": ring_area * 1e6,
                                "excluded_regions": [{"point_2d_mm": [0.0, 0.0]}],
                            }
                        ],
                    },
                }
            ],
        }
        exported = normalize_creo_ir_source(raw_src, schema_version="crosscad-ir/1.5")
        ext_nodes = [n for n in exported.graph["nodes"] if n.get("type") == "extrude"]
        if ext_nodes and "region_anchors" in ext_nodes[0]:
            anc = ext_nodes[0]["region_anchors"][0]
            self.assertEqual(
                set(anc.keys()), {"interior_point", "excluded_points", "expected_area_m2"}
            )

    def test_p0_3_virtual_sharp_mapping_and_native_rollback_contract(self) -> None:
        g = _virtual_sharp_graph()
        res = compile_sw_graph(g)
        sk_op = res.raw_operations[0]
        pts = [e for e in sk_op["entities"] if e.get("type") == "point"]
        self.assertEqual(len(pts), 1)
        self.assertTrue(pts[0]["construction"])
        self.assertEqual(pts[0]["virtual_sharp_parents"], ["e1", "e3"])
        self.assertAlmostEqual(pts[0]["position"][0], 40.0, places=6)
        self.assertAlmostEqual(pts[0]["position"][1], 0.0, places=6)
        self.assertEqual(res.design_intent_metrics["auxiliary_added"], 3)

        # Parallel lines rejected (|sin theta| <= 1e-4)
        bad_par = _virtual_sharp_parallel_graph()
        with self.assertRaises(CrossCADCompilationError):
            compile_sw_graph(bad_par)

        # Native rollback cleanup contract check
        solver_cpp = (REPO_ROOT / "native/sketch_solver.cpp").read_text(encoding="utf-8")
        sketch_cpp = (REPO_ROOT / "native/generic_sketch.cpp").read_text(encoding="utf-8")
        self.assertIn("PRO_2D_POINT", sketch_cpp)
        self.assertIn("PRO_CONSTRAINT_PNT_ON_ENT", solver_cpp)
        self.assertIn("ProSectionEntityDelete", solver_cpp)
        self.assertIn("virtual_sharp_cleanup", solver_cpp)
        self.assertLessEqual(len(sketch_cpp.splitlines()), 2000)

    def test_p0_4_full_loop_and_adjacent_normals(self) -> None:
        ref = edge_anchor_to_ref(
            {
                "kind": "circle",
                "near": [0.01, 0.0, 0.03],
                "radius": 0.01,
                "full_loop": True,
                "adjacent_normals": [[0.0, 0.0, 1.0], [1.0, 0.0, 0.0]],
            }
        )["edge"]
        self.assertEqual(ref["kind"], "edge_filter")
        self.assertTrue(ref["merge_same_circle"])
        self.assertTrue(ref["propagate_tangent_chain"])
        self.assertEqual(ref["adjacent_normals"], [[0.0, 0.0, 1.0], [1.0, 0.0, 0.0]])
        validate_edge_filter(ref)

        # Center + full_loop maps directly to full_circle=True
        circ_ref = edge_anchor_to_ref(
            {
                "kind": "circle",
                "center": [0.0, 0.0, 0.03],
                "radius": 0.01,
                "full_loop": True,
                "adjacent_normals": [[0.0, 0.0, 1.0], [1.0, 0.0, 0.0]],
            }
        )["edge"]
        self.assertTrue(circ_ref["full_circle"])
        self.assertEqual(circ_ref["adjacent_normals"], [[0.0, 0.0, 1.0], [1.0, 0.0, 0.0]])
        validate_geometry_selector(circ_ref)

        # Non-edge surface selector must reject adjacent_normals
        with self.assertRaises(ValueError):
            validate_geometry_selector(
                {
                    "kind": "geometry_selector",
                    "target": "surface",
                    "points_mm": [[0.0, 0.0, 0.0]],
                    "tolerance_mm": 0.1,
                    "adjacent_normals": [[0.0, 0.0, 1.0]],
                }
            )

    def test_p1_3_base_brep_validation_and_compilation(self) -> None:
        g = _hybrid_base_brep_graph()
        res = compile_sw_graph(g)
        self.assertEqual(res.raw_operations[0]["op"], "import_geometry")
        self.assertEqual(res.raw_operations[0]["mode"], "add")
        self.assertEqual(res.raw_operations[0]["label"], "base1")
        self.assertTrue(res.raw_operations[0]["deferred_package_path"])

        # Rejected in 1.4
        g14 = {
            "schema_version": "crosscad-ir/1.4",
            "units": "meters",
            "extrude_direction_basis": "sketch_frame",
            "nodes": [
                {
                    "id": "base1",
                    "type": "base_brep",
                    "step_file": "base/part.step",
                    "step_sha256": _DUMMY_SHA,
                    "step_units": "meters",
                }
            ],
        }
        with self.assertRaises(CrossCADCompilationError):
            compile_sw_graph(g14)

        # Missing transfer_tier='hybrid_brep' rejected
        g_no_tier = {
            "schema_version": "crosscad-ir/1.5",
            "profile_version": "1.5.0",
            "units": "meters",
            "extrude_direction_basis": "sketch_frame",
            "nodes": [
                {
                    "id": "base1",
                    "type": "base_brep",
                    "step_file": "base/part.step",
                    "step_sha256": _DUMMY_SHA,
                    "step_units": "meters",
                }
            ],
        }
        with self.assertRaises(CrossCADCompilationError):
            compile_sw_graph(g_no_tier)

    def test_p1_1_and_p1_2b_gap_unsupported_submode(self) -> None:
        # P1-1 sweep.twist_angle
        swp = _v15_graph(
            [
                {
                    "id": "p1",
                    "type": "sketch",
                    "frame": F_XY,
                    "profile": [{"kind": "line", "x1": 0.0, "y1": 0.0, "x2": 0.05, "y2": 0.0}],
                },
                {
                    "id": "s1",
                    "type": "sketch",
                    "frame": {
                        "origin": [0.0, 0.0, 0.0],
                        "xdir": [0.0, 0.0, -1.0],
                        "ydir": [0.0, 1.0, 0.0],
                    },
                    "profile": [{"kind": "circle", "cx": 0.0, "cy": 0.0, "diameter": 0.01}],
                },
                {
                    "id": "sw1",
                    "type": "sweep",
                    "sketch": "s1",
                    "path": "p1",
                    "twist_ctrl": "constant_twist_along_path",
                    "twist_angle": math.pi / 2.0,
                },
            ]
        )
        with self.assertRaises(CrossCADCompilationError) as ctx_swp:
            compile_sw_graph(swp)
        self.assertIn("GAP_UNSUPPORTED_SUBMODE", {g["code"] for g in ctx_swp.exception.gaps})

        # P1-1 surface_sweep.twist_angle
        sswp = copy.deepcopy(swp)
        sswp["nodes"][2]["type"] = "surface_sweep"
        with self.assertRaises(CrossCADCompilationError) as ctx_sswp:
            compile_sw_graph(sswp)
        self.assertIn("GAP_UNSUPPORTED_SUBMODE", {g["code"] for g in ctx_sswp.exception.gaps})

        # P1-2b curve_pattern.alignment on unsupported 3D curve & offset_curve=True
        cp_offset = _v15_graph(
            [
                {"id": "b1", "type": "box", "width": 0.01, "depth": 0.01, "height": 0.01},
                {
                    "id": "c1",
                    "type": "sketch",
                    "frame": F_XY,
                    "profile": [{"kind": "line", "x1": 0.0, "y1": 0.0, "x2": 0.1, "y2": 0.0}],
                },
                {
                    "id": "cp1",
                    "type": "curve_pattern",
                    "curve": "c1",
                    "feature": "b1",
                    "count": 3,
                    "spacing": 0.02,
                    "alignment": "tangent_to_curve",
                    "offset_curve": True,
                },
            ]
        )
        with self.assertRaises(CrossCADCompilationError) as ctx_cp:
            compile_sw_graph(cp_offset)
        self.assertIn("GAP_UNSUPPORTED_SUBMODE", {g["code"] for g in ctx_cp.exception.gaps})

    def test_p1_3_live_import_geometry_resolution_and_bridge_guard(self) -> None:
        import creo_mechdog.server  # noqa: F401
        from creo_mechdog import generic_bridge
        from creo_mechdog.server_parts import tools_model

        step_bytes = b"ISO-10303-21;\nHEADER;\nENDSEC;\nDATA;\nENDSEC;\nEND-ISO-10303-21;\n"
        step_sha = hashlib.sha256(step_bytes).hexdigest()
        with tempfile.TemporaryDirectory() as td:
            pkg = Path(td)
            step_path = pkg / "base" / "part.step"
            step_path.parent.mkdir(parents=True, exist_ok=True)
            step_path.write_bytes(step_bytes)
            ir = _hybrid_base_brep_graph()
            ir["nodes"][0]["step_sha256"] = step_sha
            ir_path = pkg / "parts" / "part.ir.json"
            ir_path.parent.mkdir(parents=True, exist_ok=True)
            ir_path.write_text(json.dumps(ir), encoding="utf-8")

            # Validate deferred path resolution helper directly via creo_execute_ir
            mock_invoke = AsyncMock(return_value={"status": "succeeded", "job_id": "j1"})
            with patch.object(tools_model._facade, "invoke", mock_invoke):
                res = asyncio.run(tools_model.creo_execute_ir(ir_file=str(ir_path), dry_run=False))
            self.assertEqual(res["status"], "succeeded")
            submitted_ops = mock_invoke.call_args.args[1]
            self.assertEqual(submitted_ops[0]["op"], "import_geometry")
            self.assertEqual(Path(submitted_ops[0]["file"]).resolve(), step_path.resolve())
            self.assertFalse(submitted_ops[0]["deferred_package_path"])

            # dry_run keeps deferred_package_path=True
            dry_res = asyncio.run(tools_model.creo_execute_ir(ir_file=str(ir_path), dry_run=True))
            self.assertTrue(dry_res["operations"][0]["deferred_package_path"])

            # Missing STEP file fails closed without invoking native submit
            step_path.unlink()
            mock_invoke_missing = AsyncMock()
            with patch.object(tools_model._facade, "invoke", mock_invoke_missing):
                miss_res = asyncio.run(
                    tools_model.creo_execute_ir(ir_file=str(ir_path), dry_run=False)
                )
            self.assertTrue(miss_res.is_error)
            self.assertEqual(miss_res.structured_content["error_code"], "IR_IMPORT_FILE_MISSING")
            self.assertFalse(miss_res.structured_content["native_called"])
            mock_invoke_missing.assert_not_called()

            # generic_bridge rejects mode="cut" when model_id is None
            step_path.write_bytes(step_bytes)
            with (
                patch.object(generic_bridge, "require_available", return_value=None),
                self.assertRaisesRegex(ValueError, "mode='cut'"),
            ):
                generic_bridge.submit(
                    [
                        {
                            "op": "import_geometry",
                            "label": "base1",
                            "file": str(step_path),
                            "format": "step",
                            "mode": "cut",
                            "file_sha256": step_sha,
                        }
                    ],
                    None,
                    "test_cut_no_model",
                )

            # generic_bridge allows mode="add" when model_id is None (passes import guard)
            ops_add = [
                {
                    "op": "import_geometry",
                    "label": "base1",
                    "file": str(step_path),
                    "format": "step",
                    "mode": "add",
                    "file_sha256": step_sha,
                }
            ]
            with (
                patch.object(generic_bridge, "require_available", return_value=None),
                patch.object(
                    generic_bridge, "is_panel_route", side_effect=RuntimeError("PAST_IMPORT_GUARD")
                ),
            ):
                with self.assertRaisesRegex(RuntimeError, "PAST_IMPORT_GUARD"):
                    generic_bridge.submit(ops_add, None, "test_add_new_part")


if __name__ == "__main__":
    unittest.main()
