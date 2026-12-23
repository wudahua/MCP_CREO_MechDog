"""Offline unit & cross-repo subprocess contract tests for M5 C3/C4 exporter (MIT)."""

from __future__ import annotations

import json
import math
import subprocess
import tempfile
import unittest
from pathlib import Path

from creo_mechdog import capabilities, compact_sections, generic_bridge
from creo_mechdog.crosscad import (
    compare_against_baseline,
    compile_sw_graph,
    creo_baseline_to_geometric,
    normalize_creo_ir_source,
    validate_profile,
)
from creo_mechdog.crosscad.baseline import extract_creo_measurement
from creo_mechdog.schema import validate_operations

SW_REPO = Path(r"D:\my\MCP_Solidworks_Mechdog")
SW_PYTHON = SW_REPO / ".venv" / "Scripts" / "python.exe"


def _sample_baseline_raw() -> dict:
    return {
        "volume_mm3": 60000.0,
        "surface_area_mm2": 9400.0,
        "center_of_volume_mm": [0.0, 0.0, 12.5],
        "bbox_mm": {
            "min_mm": [-30.0, -20.0, 0.0],
            "max_mm": [30.0, 20.0, 25.0],
            "basis": "tessellated_solid_union",
        },
        "inertia": {
            "unit": "mm^5",
            "about_cg": {
                "ixx": 1.1125e7,
                "iyy": 2.1125e7,
                "izz": 2.6000e7,
                "ixy": 0.0,
                "ixz": 0.0,
                "iyz": 0.0,
            },
            "principal_moments": [1.1125e7, 2.1125e7, 2.6000e7],
        },
        "topology": {
            "solid_bodies": 1,
            "faces": 6,
            "edges": 12,
            "vertices": 8,
            "face_types": {"PLANE": 6},
        },
    }


def _rect_section(origin_mm, width_mm, height_mm) -> dict:
    hw, hh = width_mm / 2.0, height_mm / 2.0
    return {
        "frame": {
            "origin_mm": list(origin_mm),
            "xdir": [1.0, 0.0, 0.0],
            "ydir": [0.0, 1.0, 0.0],
            "zdir": [0.0, 0.0, 1.0],
        },
        "entities": [
            {
                "id": 1,
                "kind": "coord_sys",
                "is_construction": False,
                "is_projection": False,
                "pnt_2d_mm": [0.0, 0.0],
            },
            {
                "id": 2,
                "kind": "line",
                "is_construction": False,
                "is_projection": False,
                "end1_2d_mm": [-hw, -hh],
                "end2_2d_mm": [hw, -hh],
            },
            {
                "id": 3,
                "kind": "line",
                "is_construction": False,
                "is_projection": False,
                "end1_2d_mm": [hw, -hh],
                "end2_2d_mm": [hw, hh],
            },
            {
                "id": 4,
                "kind": "line",
                "is_construction": False,
                "is_projection": False,
                "end1_2d_mm": [hw, hh],
                "end2_2d_mm": [-hw, hh],
            },
            {
                "id": 5,
                "kind": "line",
                "is_construction": False,
                "is_projection": False,
                "end1_2d_mm": [-hw, hh],
                "end2_2d_mm": [-hw, -hh],
            },
        ],
    }


def _circle_section(origin_mm, cx_mm, cy_mm, r_mm) -> dict:
    return {
        "frame": {
            "origin_mm": list(origin_mm),
            "xdir": [1.0, 0.0, 0.0],
            "ydir": [0.0, 1.0, 0.0],
            "zdir": [0.0, 0.0, 1.0],
        },
        "entities": [
            {
                "id": 1,
                "kind": "circle",
                "is_construction": False,
                "is_projection": False,
                "center_2d_mm": [cx_mm, cy_mm],
                "radius_mm": r_mm,
            }
        ],
    }


class ExportIrSourceContractTests(unittest.TestCase):
    def test_op_registered_and_readonly_exempt(self) -> None:
        self.assertIn("export_ir_source", capabilities.REGISTERED_OPERATIONS)
        self.assertIn("export_ir_source", generic_bridge.INSPECTION_ONLY_OPERATIONS)
        self.assertIn("ir_source", compact_sections.OPERATION_KEYS)
        ops = validate_operations([{"op": "export_ir_source"}])
        self.assertEqual(ops[0]["op"], "export_ir_source")
        self.assertTrue(ops[0]["include_history_anchors"])
        self.assertTrue(ops[0]["include_constraints"])
        self.assertTrue(ops[0]["include_suppressed"])

    def test_op_rejects_bad_bool(self) -> None:
        with self.assertRaises(Exception):
            validate_operations([{"op": "export_ir_source", "include_suppressed": "yes"}])


class CrossCADM5ExporterTests(unittest.TestCase):
    def test_extrude_fillet_chamfer_hole_shell_and_suppressed(self) -> None:
        raw = {
            "source_model_name": "m5_unit_box",
            "creo_release_numeric": 42,
            "baseline": _sample_baseline_raw(),
            "features": [
                {
                    "feat_id": 1,
                    "feat_name": "FRONT",
                    "feat_type_name": "PRO_FEAT_DATUM",
                    "suppressed": False,
                },
                {
                    "feat_id": 20,
                    "feat_name": "SUPP_FEAT",
                    "feat_type_name": "PRO_FEAT_ROUND",
                    "suppressed": True,
                },
                {
                    "feat_id": 30,
                    "feat_name": "EXT_BASE",
                    "feat_type_name": "PRO_FEAT_PROTRUSION",
                    "suppressed": False,
                    "std_direction": 1,
                    "section": _rect_section([0, 0, 0], 60.0, 40.0),
                    "extrude": {
                        "depth_from_type": 1 << 12,
                        "depth_to_type": 1 << 18,
                        "depth_to_value_mm": 25.0,
                        "is_surface": False,
                        "is_cut": False,
                        "world_extent_along_zdir_mm": {"min_mm": 0.0, "max_mm": 25.0},
                    },
                },
                {
                    "feat_id": 40,
                    "feat_name": "RND_HALF_ARC",
                    "feat_type_name": "PRO_FEAT_ROUND",
                    "suppressed": False,
                    "round": {
                        "sets": [
                            {
                                "set_index": 0,
                                "radii_or_legs_mm": [3.0],
                                "anchor_source": "history_sample",
                                "anchor_degraded": False,
                                "anchor_unresolved": False,
                                "edges": [
                                    {
                                        "edge_id": 101,
                                        "geometry": "arc",
                                        "center_mm": [0.0, 0.0, 25.0],
                                        "radius_mm": 10.0,
                                        "length_mm": math.pi * 10.0,
                                        "near_mm": [10.0, 0.0, 25.0],
                                        "anchor_source": "history_sample",
                                    },
                                    {
                                        "edge_id": 102,
                                        "geometry": "arc",
                                        "center_mm": [0.0, 0.0, 25.0],
                                        "radius_mm": 10.0,
                                        "length_mm": math.pi * 10.0,
                                        "near_mm": [-10.0, 0.0, 25.0],
                                        "anchor_source": "history_sample",
                                    },
                                ],
                            }
                        ]
                    },
                },
                {
                    "feat_id": 50,
                    "feat_name": "CHM_TOP",
                    "feat_type_name": "PRO_FEAT_CHAMFER",
                    "suppressed": False,
                    "chamfer": {
                        "sets": [
                            {
                                "set_index": 0,
                                "radii_or_legs_mm": [2.0],
                                "chamfer_scheme_int": 602,
                                "anchor_source": "history_sample",
                                "anchor_degraded": False,
                                "anchor_unresolved": False,
                                "edges": [
                                    {
                                        "edge_id": 201,
                                        "geometry": "line",
                                        "length_mm": 40.0,
                                        "near_mm": [30.0, 0.0, 25.0],
                                        "end1_mm": [30.0, -20.0, 25.0],
                                        "end2_mm": [30.0, 20.0, 25.0],
                                        "anchor_source": "history_sample",
                                    }
                                ],
                            }
                        ]
                    },
                },
                {
                    "feat_id": 60,
                    "feat_name": "HOLE_SIMPLE",
                    "feat_type_name": "PRO_FEAT_HOLE",
                    "suppressed": False,
                    "hole": {
                        "diameter_mm": 8.0,
                        "depth_mm": 10.0,
                        "through": False,
                        "has_counterbore": False,
                        "has_countersink": False,
                        "primary_face": {
                            "surface_type": "PLANE",
                            "origin_mm": [0.0, 0.0, 25.0],
                            "normal": [0.0, 0.0, 1.0],
                        },
                        "cylinder_surface": {
                            "surface_type": "CYLINDER",
                            "origin_mm": [12.0, -5.0, 20.0],
                            "axis": [0.0, 0.0, -1.0],
                        },
                    },
                },
                {
                    "feat_id": 70,
                    "feat_name": "SHELL_1",
                    "feat_type_name": "PRO_FEAT_SHELL",
                    "suppressed": False,
                    "shell": {
                        "thickness_mm": 2.0,
                        "outward": False,
                        "anchor_degraded": False,
                        "remove_faces": [
                            {
                                "surface_type": "PLANE",
                                "near_mm": [0.0, 0.0, 25.0],
                                "normal": [0.0, 0.0, 1.0],
                                "anchor_source": "history_sample",
                            }
                        ],
                    },
                },
            ],
        }
        exp = normalize_creo_ir_source(raw, source_sha256="a" * 64)
        self.assertTrue(exp.ok, msg=exp.gaps)
        self.assertEqual(len(exp.omitted_features), 1)
        self.assertEqual(exp.omitted_features[0]["feat_id"], 20)

        rep = validate_profile(exp.graph)
        self.assertEqual(rep.errors, [])
        self.assertEqual(rep.gaps, [])

        # Half-arcs deduplicated into a single full circle anchor
        fillet = next(n for n in exp.graph["nodes"] if n["type"] == "fillet")
        self.assertEqual(len(fillet["edges"]), 1)
        self.assertEqual(fillet["edges"][0]["kind"], "circle")
        self.assertAlmostEqual(fillet["edges"][0]["length"], 2.0 * math.pi * 0.01, places=6)

        # Chamfer uses radians (pi/4)
        chm = next(n for n in exp.graph["nodes"] if n["type"] == "chamfer")
        self.assertAlmostEqual(chm["angle"], math.pi / 4.0, places=9)
        self.assertAlmostEqual(chm["distance"], 0.002, places=9)

        # Hole placed cleanly on front offset 0.025 m
        hole = next(n for n in exp.graph["nodes"] if n["type"] == "hole")
        self.assertEqual(hole["on"], {"datum": "front", "offset": 0.025})
        self.assertAlmostEqual(hole["center"][0], 0.012, places=9)
        self.assertAlmostEqual(hole["center"][1], -0.005, places=9)

        # Compiles cleanly back through Creo C1 compiler
        compiled = compile_sw_graph(exp.graph)
        self.assertGreater(len(compiled.operations), 0)

    def test_revolve_arc_and_b_spline_normalization(self) -> None:
        raw = {
            "source_model_name": "m5_revolve_arc",
            "baseline": _sample_baseline_raw(),
            "features": [
                {
                    "feat_id": 10,
                    "feat_name": "REV_HALF",
                    "feat_type_name": "PRO_FEAT_PROTRUSION",
                    "suppressed": False,
                    "section": {
                        "frame": {
                            "origin_mm": [0.0, 0.0, 0.0],
                            "xdir": [1.0, 0.0, 0.0],
                            "ydir": [0.0, 0.0, 1.0],
                            "zdir": [0.0, -1.0, 0.0],
                        },
                        "entities": [
                            {"kind": "line", "end1_2d_mm": [0, 0], "end2_2d_mm": [10, 0]},
                            {
                                "kind": "arc",
                                "center_2d_mm": [10, 5],
                                "radius_mm": 5,
                                "start_angle_rad": -math.pi / 2,
                                "end_angle_rad": math.pi / 2,
                            },
                            {"kind": "line", "end1_2d_mm": [10, 10], "end2_2d_mm": [0, 10]},
                            {"kind": "line", "end1_2d_mm": [0, 10], "end2_2d_mm": [0, 0]},
                            {
                                "kind": "centerline",
                                "end1_2d_mm": [0, -5],
                                "end2_2d_mm": [0, 15],
                                "is_construction": True,
                            },
                        ],
                    },
                    "revolve": {
                        "angle_to_val_deg": 180.0,
                        "is_cut": False,
                    },
                }
            ],
        }
        exp = normalize_creo_ir_source(raw)
        self.assertTrue(exp.ok, msg=exp.gaps)
        rev = next(n for n in exp.graph["nodes"] if n["type"] == "revolve")
        self.assertAlmostEqual(rev["angle"], math.pi, places=9)
        sk = next(n for n in exp.graph["nodes"] if n["type"] == "sketch")
        self.assertTrue(any(p["kind"] == "arc_3point" for p in sk["profile"]))
        rep = validate_profile(exp.graph)
        self.assertEqual(rep.errors, [])

    def test_d12_patterns_circular_keeps_degrees(self) -> None:
        raw = {
            "source_model_name": "m5_patterns",
            "baseline": _sample_baseline_raw(),
            "features": [
                {
                    "feat_id": 10,
                    "feat_name": "PIN_LEADER",
                    "feat_type_name": "PRO_FEAT_PROTRUSION",
                    "suppressed": False,
                    "is_pattern_leader": True,
                    "is_pattern_member": False,
                    "pattern": {
                        "pattern_type": "direction",
                        "count_dir1": 4,
                        "spacing_dir1_mm": 20.0,
                        "member_feat_ids": [10, 11, 12, 13],
                        "member_centroids": [
                            {"feat_id": 10, "centroid_mm": [-30.0, 0.0, 5.0]},
                            {"feat_id": 11, "centroid_mm": [-10.0, 0.0, 5.0]},
                        ],
                    },
                    "section": _circle_section([0, 0, 0], -30.0, 0.0, 4.0),
                    "extrude": {
                        "depth_to_type": 1 << 18,
                        "depth_to_value_mm": 10.0,
                        "is_cut": False,
                    },
                },
                {
                    "feat_id": 11,
                    "feat_name": "PIN_M1",
                    "feat_type_name": "PRO_FEAT_PROTRUSION",
                    "suppressed": False,
                    "is_pattern_member": True,
                },
                {
                    "feat_id": 20,
                    "feat_name": "HOLE_LEADER",
                    "feat_type_name": "PRO_FEAT_CUT",
                    "suppressed": False,
                    "is_pattern_leader": True,
                    "is_pattern_member": False,
                    "pattern": {
                        "pattern_type": "axis",
                        "count_dir1": 6,
                        "angular_extent_deg": 360.0,
                        "axis_ref": {
                            "origin_mm": [0.0, 0.0, 0.0],
                            "direction": [0.0, 0.0, 1.0],
                        },
                        "member_feat_ids": [20, 21, 22, 23, 24, 25],
                    },
                    "section": _circle_section([0, 0, 10], 25.0, 0.0, 3.0),
                    "extrude": {
                        "depth_to_type": 1 << 20,
                        "is_cut": True,
                    },
                },
            ],
        }
        exp = normalize_creo_ir_source(raw)
        self.assertTrue(exp.ok, msg=exp.gaps)
        lpat = next(n for n in exp.graph["nodes"] if n["type"] == "linear_pattern")
        self.assertEqual(lpat["direction"], "x")
        self.assertAlmostEqual(lpat["spacing"], 0.02, places=9)
        self.assertEqual(lpat["count"], 4)

        cpat = next(n for n in exp.graph["nodes"] if n["type"] == "circular_pattern")
        # D9 CRITICAL: angle_deg MUST be in degrees (360.0), NOT radians!
        self.assertAlmostEqual(cpat["angle_deg"], 360.0, places=9)
        self.assertTrue(cpat["equal_spacing"])
        self.assertEqual(cpat["axis"], {"datums": ["top", "right"]})
        self.assertEqual(validate_profile(exp.graph).errors, [])

    def test_d12_reference_pattern_and_fill_gap_and_draft_gap(self) -> None:
        raw = {
            "source_model_name": "m5_gaps",
            "baseline": _sample_baseline_raw(),
            "features": [
                {
                    "feat_id": 10,
                    "feat_name": "DRAFT_1",
                    "feat_type_name": "PRO_FEAT_DRAFT",
                    "suppressed": False,
                    "draft": {"angle_1_deg": 3.0},
                },
                {
                    "feat_id": 20,
                    "feat_name": "FILL_LDR",
                    "feat_type_name": "PRO_FEAT_PROTRUSION",
                    "suppressed": False,
                    "is_pattern_leader": True,
                    "pattern": {"pattern_type": "fill", "count_dir1": 5, "member_count": 5},
                    "section": _circle_section([0, 0, 0], 10.0, 10.0, 2.0),
                    "extrude": {"depth_to_type": 1 << 18, "depth_to_value_mm": 5.0, "is_cut": False},
                },
                {
                    "feat_id": 30,
                    "feat_name": "REF_LDR",
                    "feat_type_name": "PRO_FEAT_PROTRUSION",
                    "suppressed": False,
                    "is_pattern_leader": True,
                    "pattern": {"pattern_type": "reference", "member_feat_ids": [30, 31]},
                    "section": _circle_section([0, 0, 0], 20.0, 0.0, 2.0),
                    "extrude": {"depth_to_type": 1 << 18, "depth_to_value_mm": 5.0, "is_cut": False},
                },
                {
                    "feat_id": 31,
                    "feat_name": "REF_M1",
                    "feat_type_name": "PRO_FEAT_PROTRUSION",
                    "suppressed": False,
                    "is_pattern_member": True,
                    "section": _circle_section([0, 0, 0], -20.0, 0.0, 2.0),
                    "extrude": {"depth_to_type": 1 << 18, "depth_to_value_mm": 5.0, "is_cut": False},
                },
            ],
        }
        exp = normalize_creo_ir_source(raw)
        self.assertFalse(exp.ok)
        gap_codes = {g["code"] for g in exp.gaps}
        self.assertIn("GAP_UNSUPPORTED_NODE_DRAFT", gap_codes)
        self.assertIn("GAP_CREO_PATTERN_TYPE", gap_codes)
        self.assertIn("unmapped_drafts", exp.graph["extensions"]["creo"])
        self.assertTrue(
            any(n.get("expanded_from_reference_pattern") is True for n in exp.graph["nodes"])
        )

    def test_degraded_anchor_emits_gap_never_fake_zero(self) -> None:
        raw = {
            "source_model_name": "m5_degraded",
            "baseline": _sample_baseline_raw(),
            "features": [
                {
                    "feat_id": 10,
                    "feat_name": "RND_BAD",
                    "feat_type_name": "PRO_FEAT_ROUND",
                    "suppressed": False,
                    "round": {
                        "sets": [
                            {
                                "set_index": 0,
                                "radii_or_legs_mm": [2.0],
                                "anchor_degraded": True,
                                "anchor_unresolved": True,
                                "edges": [],
                            }
                        ]
                    },
                }
            ],
        }
        exp = normalize_creo_ir_source(raw)
        self.assertFalse(exp.ok)
        self.assertEqual(exp.gaps[0]["code"], "ANCHOR_UNRESOLVED")
        self.assertEqual(exp.graph["nodes"], [])

    def test_baseline_round_trip_creo_and_sw_subprocess(self) -> None:
        raw = {
            "source_model_name": "m5_base_check",
            "creo_release_numeric": 42,
            "baseline": _sample_baseline_raw(),
            "features": [
                {
                    "feat_id": 1,
                    "feat_name": "EXT_BASE",
                    "feat_type_name": "PRO_FEAT_PROTRUSION",
                    "suppressed": False,
                    "section": _rect_section([0, 0, 0], 60.0, 40.0),
                    "extrude": {"depth_to_type": 1 << 18, "depth_to_value_mm": 25.0, "is_cut": False},
                }
            ],
        }
        exp = normalize_creo_ir_source(raw, source_sha256="b" * 64)
        self.assertTrue(exp.ok)
        gb = creo_baseline_to_geometric(exp.baseline)
        # Check exact self-comparison via Creo baseline.py
        mp = {
            "volume_mm3": 60000.0,
            "surface_area_mm2": 9400.0,
            "center_of_volume_mm": [0.0, 0.0, 12.5],
            "inertia": _sample_baseline_raw()["inertia"],
        }
        insp = {
            "bounding_box_mm": {"min": [-30.0, -20.0, 0.0], "max": [30.0, 20.0, 25.0]},
            "bounding_box_status": {"basis": "tessellated_solid_union"},
            "body_counts": {"with_material": 1},
            "surfaces": [{"surface_type": "PLANE"}] * 6,
            "edges": [{}] * 12,
        }
        meas = extract_creo_measurement(mp, insp)
        cmp_res = compare_against_baseline(gb, meas, native_executed=True, saved_reloaded=True)
        self.assertIn(cmp_res["verdict"], ("strict_topology_pass", "geometry_equivalent"))

        if SW_PYTHON.is_file():
            with tempfile.TemporaryDirectory() as td:
                gpath = Path(td) / "g.json"
                bpath = Path(td) / "b.json"
                gpath.write_text(json.dumps(exp.graph), encoding="utf-8")
                bpath.write_text(json.dumps(exp.baseline), encoding="utf-8")
                script = (
                    "import json, sys; "
                    f"sys.path.insert(0, r'{SW_REPO / 'compiler/solidworks/pycompiler'}'); "
                    f"sys.path.insert(0, r'{SW_REPO / 'cad-planner'}'); "
                    "import ir_schema; "
                    "from validation.engine import validate_against_external_baseline; "
                    f"g = json.load(open(r'{gpath}', encoding='utf-8')); "
                    f"b = json.load(open(r'{bpath}', encoding='utf-8')); "
                    "errs = ir_schema.validate(g, require_sketch_frame=True); "
                    "ev = {'mass_properties': {'volume_m3': b['volume_m3'], "
                    "'surface_area_m2': b['surface_area_m2'], "
                    "'cg': {'x': b['cg'][0], 'y': b['cg'][1], 'z': b['cg'][2]}, 'density': 1.0, "
                    "'inertia_com_kg_m2': b['inertia_com_kg_m2'], "
                    "'inertia_product_sign': b['inertia_product_sign']}, "
                    "'geometry': {**b['bounding_box'], 'bounding_box': b['bounding_box'], "
                    "'bodies': b['topology']['bodies'], 'faces': b['topology']['faces'], "
                    "'edges': b['topology']['edges'], 'vertices': b['topology']['vertices']}}; "
                    "res = validate_against_external_baseline(b, ev, tolerance_tier='core'); "
                    "print(json.dumps({'ir_errors': errs, 'verdict': res.get('verdict'), "
                    "'classification': res.get('classification')}))"
                )
                proc = subprocess.run(
                    [str(SW_PYTHON), "-c", script],
                    capture_output=True,
                    text=True,
                    timeout=30,
                )
                self.assertEqual(proc.returncode, 0, msg=proc.stderr or proc.stdout)
                out = json.loads(proc.stdout.strip())
                self.assertEqual(out["ir_errors"], [], msg=out)
                self.assertEqual(out["verdict"], "PASS", msg=out)
                self.assertIn(
                    out["classification"],
                    ("strict_topology_pass", "geometry_equivalent"),
                )


if __name__ == "__main__":
    unittest.main()
