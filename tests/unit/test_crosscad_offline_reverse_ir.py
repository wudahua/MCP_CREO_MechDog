"""Offline pure-Python regression tests for Batch O1/O2/O3 reverse IR & creo-analysis/1 (MIT)."""

from __future__ import annotations

import json
import math
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

from creo_mechdog.crosscad import (
    CREO_ANALYSIS_SCHEMA_VERSION,
    build_creo_analysis_doc,
    canonical_payload_sha256,
    compile_sw_graph,
    load_ir_with_envelope,
    normalize_creo_ir_source,
    plan_creo_analysis_assembly_build,
    summarize_analysis_doc,
    validate_creo_analysis_doc,
    validate_profile,
    verify_analysis_baseline,
    verify_embedded_baseline_from_job_result,
    verify_sw_analysis_job_result,
)
from creo_mechdog.crosscad.__main__ import main as crosscad_cli_main
from creo_mechdog.crosscad.compiler import _inject_revolve_centerlines

_HOP0_DIR = Path(r"D:/crosscad_p5_runtime/v01122_sw02611_work/step4_v2/hop0")


def _plate_baseline_raw(*, cg_x_mm: float = -0.7938876306540306) -> dict:
    return {
        "volume_mm3": 75978.76140340506,
        "surface_area_mm2": 13803.185789489239,
        "center_of_volume_mm": [cg_x_mm, 0.0, 10.0],
        "bbox_mm": {
            "min_mm": [-40.0, -25.0, 0.0],
            "max_mm": [40.0, 25.0, 20.0],
            "basis": "tessellated_solid_union",
        },
        "inertia": {
            "unit": "mm^5",
            "about_cg": {
                "ixx": 1.7e7,
                "iyy": 4.2e7,
                "izz": 5.4e7,
                "ixy": 0.0,
                "ixz": 0.0,
                "iyz": 0.0,
            },
            "principal_moments": [1.7e7, 4.2e7, 5.4e7],
        },
        "topology": {
            "solid_bodies": 1,
            "faces": 7,
            "edges": 14,
            "vertices": 8,
            "face_types": {"PLANE": 6, "CYLINDER": 1},
        },
    }


def _creo_front_frame() -> dict:
    return {
        "origin_mm": [0.0, 0.0, 0.0],
        "xdir": [0.0, -1.0, 0.0],
        "ydir": [1.0, 0.0, 0.0],
        "zdir": [0.0, 0.0, 1.0],
    }


def _system_axes(half_len: float = 15.0) -> list[dict]:
    return [
        {"id": 2, "kind": "coord_sys", "pnt_2d_mm": [0.0, 0.0]},
        {
            "id": 3,
            "kind": "centerline",
            "is_projection": False,
            "end1_2d_mm": [-half_len, 0.0],
            "end2_2d_mm": [half_len, 0.0],
        },
        {
            "id": 4,
            "kind": "centerline",
            "is_projection": False,
            "end1_2d_mm": [0.0, -half_len],
            "end2_2d_mm": [0.0, half_len],
        },
    ]


def _make_plate_raw(*, cg_x_mm: float = -0.7938876306540306) -> dict:
    return {
        "source_model_name": "feat235_plate",
        "creo_release_numeric": 42,
        "exporter_version": "1.1.0",
        "baseline": _plate_baseline_raw(cg_x_mm=cg_x_mm),
        "features": [
            {
                "feat_id": 1,
                "feat_name": "FRONT",
                "feat_type_name": "PRO_FEAT_DATUM",
                "suppressed": False,
            },
            {
                "feat_id": 49,
                "feat_name": "EXT_PLATE",
                "feat_type_name": "PRO_FEAT_PROTRUSION",
                "suppressed": False,
                "std_direction": 1,
                "section": {
                    "frame": _creo_front_frame(),
                    "entities": _system_axes(15.402781797457639)
                    + [
                        {
                            "id": 5,
                            "kind": "line",
                            "end1_2d_mm": [25.0, -40.0],
                            "end2_2d_mm": [25.0, 40.0],
                        },
                        {
                            "id": 6,
                            "kind": "line",
                            "end1_2d_mm": [25.0, 40.0],
                            "end2_2d_mm": [-25.0, 40.0],
                        },
                        {
                            "id": 7,
                            "kind": "line",
                            "end1_2d_mm": [-25.0, 40.0],
                            "end2_2d_mm": [-25.0, -40.0],
                        },
                        {
                            "id": 8,
                            "kind": "line",
                            "end1_2d_mm": [-25.0, -40.0],
                            "end2_2d_mm": [25.0, -40.0],
                        },
                    ],
                    "constraints": [
                        {
                            "id": 1,
                            "type_name": "HORIZONTAL_ENT",
                            "status_enabled": True,
                            "entity_ids": [3],
                            "point_types": [0],
                        },
                        {
                            "id": 2,
                            "type_name": "VERTICAL_ENT",
                            "status_enabled": True,
                            "entity_ids": [5],
                            "point_types": [0],
                        },
                    ],
                },
                "extrude": {
                    "depth_from_type": 1 << 12,
                    "depth_to_type": 1 << 18,
                    "depth_to_value_mm": 20.0,
                    "is_surface": False,
                    "is_cut": False,
                    "world_extent_along_zdir_mm": {"min_mm": 0.0, "max_mm": 20.0},
                },
            },
            {
                "feat_id": 91,
                "feat_name": "CUT_HOLE",
                "feat_type_name": "PRO_FEAT_CUT",
                "suppressed": False,
                "std_direction": -1,
                "section": {
                    "frame": {
                        "origin_mm": [0.0, 0.0, 20.0],
                        "xdir": [0.0, -1.0, 0.0],
                        "ydir": [1.0, 0.0, 0.0],
                        "zdir": [0.0, 0.0, 1.0],
                    },
                    "entities": _system_axes(15.402781797457639)
                    + [
                        {
                            "id": 5,
                            "kind": "circle",
                            "center_2d_mm": [0.0, 15.0],
                            "radius_mm": 8.0,
                        }
                    ],
                    "secdims": [
                        {
                            "id": 6,
                            "type_name": "DIM_RAD",
                            "is_angle": False,
                            "value": 8.0,
                            "entity_ids": [5],
                            "point_types": [0],
                        }
                    ],
                },
                "extrude": {
                    "depth_from_type": 1 << 12,
                    "depth_to_type": 1 << 20,
                    "is_surface": False,
                    "is_cut": True,
                },
            },
        ],
    }


def _make_surface_revolve_raw() -> dict:
    return {
        "source_model_name": "rt_surface_revolve",
        "creo_release_numeric": 42,
        "exporter_version": "1.1.0",
        "baseline": {"volume_mm3": None, "surface_area_mm2": 1884.9556},
        "features": [
            {
                "feat_id": 49,
                "feat_name": "SREV1",
                "feat_type_name": "PRO_FEAT_DATUM_SURF",
                "suppressed": False,
                "section": {
                    "frame": _creo_front_frame(),
                    "entities": _system_axes(5.82021167326228)
                    + [
                        {
                            "id": 5,
                            "kind": "line",
                            "end1_2d_mm": [0.0, 10.0],
                            "end2_2d_mm": [-30.0, 10.0],
                        },
                        {
                            "id": 6,
                            "kind": "centerline",
                            "is_projection": False,
                            "end1_2d_mm": [1.5, 0.0],
                            "end2_2d_mm": [-31.5, 0.0],
                        },
                    ],
                },
                "revolve": {
                    "angle_to_val_deg": 360.0,
                    "is_cut": False,
                    "is_surface": True,
                    "feature_axes": {
                        "datum_axes": [
                            {
                                "geometry_known": True,
                                "origin": [0.0, 0.0, 0.0],
                                "direction": [0.0, 1.0, 0.0],
                            }
                        ]
                    },
                },
            }
        ],
    }


def _make_sheet_metal_raw() -> dict:
    return {
        "source_model_name": "rt_sheet_metal",
        "creo_release_numeric": 42,
        "sheetmetal_thickness_mm": 1.0,
        "baseline": {"volume_mm3": 4000.0},
        "features": [
            {
                "feat_id": 49,
                "feat_name": "BASE_WALL",
                "feat_type_name": "PRO_FEAT_DATUM_SURF",
                "suppressed": False,
                "section": {
                    "frame": _creo_front_frame(),
                    "entities": _system_axes(12.240158140830394)
                    + [
                        {"id": 5, "kind": "line", "end1_2d_mm": [0, 0], "end2_2d_mm": [0, 80]},
                        {"id": 6, "kind": "line", "end1_2d_mm": [0, 80], "end2_2d_mm": [-50, 80]},
                        {"id": 7, "kind": "line", "end1_2d_mm": [-50, 80], "end2_2d_mm": [-50, 0]},
                        {"id": 8, "kind": "line", "end1_2d_mm": [-50, 0], "end2_2d_mm": [0, 0]},
                    ],
                },
            }
        ],
    }


def _make_surface_fill_raw() -> dict:
    return {
        "source_model_name": "rt_surface_fill",
        "creo_release_numeric": 42,
        "sheetmetal_thickness_mm": None,
        "baseline": {"surface_area_mm2": 800.0},
        "features": [
            {
                "feat_id": 49,
                "feat_name": "SFILL1",
                "feat_type_name": "PRO_FEAT_DATUM_SURF",
                "suppressed": False,
                "section": {
                    "frame": _creo_front_frame(),
                    "entities": _system_axes(7.757429335633458)
                    + [
                        {"id": 5, "kind": "line", "end1_2d_mm": [0, 0], "end2_2d_mm": [0, 40]},
                        {"id": 6, "kind": "line", "end1_2d_mm": [0, 40], "end2_2d_mm": [-20, 40]},
                        {"id": 7, "kind": "line", "end1_2d_mm": [-20, 40], "end2_2d_mm": [-20, 0]},
                        {"id": 8, "kind": "line", "end1_2d_mm": [-20, 0], "end2_2d_mm": [0, 0]},
                    ],
                },
            }
        ],
    }


class BatchO1ExporterTests(unittest.TestCase):
    def test_system_axis_stripping_and_revolve_axis_snap(self) -> None:
        raw = {
            "source_model_name": "rev_snap_check",
            "baseline": {"volume_mm3": 100.0},
            "features": [
                {
                    "feat_id": 29,
                    "feat_name": "REV_BOSS",
                    "feat_type_name": "PRO_FEAT_PROTRUSION",
                    "suppressed": False,
                    "section": {
                        "frame": {
                            "origin_mm": [0.0, 0.0, -87.5],
                            "xdir": [0.0, 1.0, 0.0],
                            "ydir": [1.0, 0.0, 0.0],
                            "zdir": [0.0, 0.0, -1.0],
                        },
                        "entities": _system_axes(1646.193758)
                        + [
                            {
                                "id": 5,
                                "kind": "line",
                                "end1_2d_mm": [1508.5, -1851.0],
                                "end2_2d_mm": [1508.5, -1885.0],
                            },
                            {
                                "id": 6,
                                "kind": "line",
                                "end1_2d_mm": [1508.5, -1885.0],
                                "end2_2d_mm": [1608.5, -1885.0],
                            },
                            {
                                "id": 7,
                                "kind": "line",
                                "end1_2d_mm": [1608.5, -1885.0],
                                "end2_2d_mm": [1608.5, -1851.0],
                            },
                            {
                                "id": 8,
                                "kind": "line",
                                "end1_2d_mm": [1608.5, -1851.0],
                                "end2_2d_mm": [1508.5, -1851.0],
                            },
                            {
                                "id": 12,
                                "kind": "centerline",
                                "is_projection": False,
                                "end1_2d_mm": [1508.5, 94.25],
                                "end2_2d_mm": [1508.5, -1979.25],
                            },
                        ],
                    },
                    "revolve": {
                        "angle_to_val_deg": 360.0,
                        "is_cut": False,
                        "revolve_axis_ref": {
                            "origin_mm": [-1851.0, 1508.5, -87.5],
                            "direction": [-1.0, 0.0, 0.0],
                        },
                    },
                }
            ],
        }
        exp = normalize_creo_ir_source(raw)
        self.assertTrue(exp.ok, msg=exp.gaps)
        sk = exp.graph["nodes"][0]
        rev = exp.graph["nodes"][1]
        constrs = [p for p in sk["profile"] if p.get("construction")]
        # Only the user centerline remains; the two +/-1646 mm system axes are gone.
        self.assertEqual(len(constrs), 1)
        self.assertAlmostEqual(rev["axis"]["x1"], 1.5085, places=9)
        self.assertAlmostEqual(rev["axis"]["y1"], 0.09425, places=9)
        self.assertAlmostEqual(rev["axis"]["y2"], -1.97925, places=9)
        self.assertEqual(exp.intent_accounting[0]["dropped_system_axis_entities"], 2)

        # Ensure BUG-362 centerline promotion matches the snapped axis endpoints cleanly.
        compiled = compile_sw_graph(exp.graph)
        ops_copy = json.loads(json.dumps(compiled.raw_operations))
        _inject_revolve_centerlines(ops_copy)
        sk_op = next(o for o in ops_copy if o["op"] == "sketch")
        self.assertEqual(sum(1 for e in sk_op["entities"] if e.get("type") == "centerline"), 1)

    def test_cut_std_direction_fallback_mixed_two_sided_and_forward_features(self) -> None:
        raw = {
            "source_model_name": "cut_and_forward",
            "baseline": {"volume_mm3": 100.0},
            "features": [
                {
                    "feat_id": 10,
                    "feat_name": "CUT_BLIND_NO_EXTENT",
                    "feat_type_name": "PRO_FEAT_CUT",
                    "std_direction": -1,
                    "section": {
                        "frame": _creo_front_frame(),
                        "entities": [
                            {"id": 1, "kind": "circle", "center_2d_mm": [0, 0], "radius_mm": 5}
                        ],
                    },
                    "extrude": {
                        "depth_from_type": 1 << 12,
                        "depth_to_type": 1 << 18,
                        "depth_to_value_mm": 12.0,
                        "is_cut": True,
                    },
                },
                {
                    "feat_id": 11,
                    "feat_name": "CUT_UP_TO_SURF",
                    "feat_type_name": "PRO_FEAT_CUT",
                    "std_direction": -1,
                    "section": {
                        "frame": _creo_front_frame(),
                        "entities": [
                            {"id": 1, "kind": "circle", "center_2d_mm": [0, 0], "radius_mm": 5}
                        ],
                    },
                    "extrude": {
                        "depth_from_type": 1 << 12,
                        "depth_to_type": 1 << 22,
                        "is_cut": True,
                        "depth_to_ref": {
                            "surface_type": "PLANE",
                            "near_mm": [0.0, 0.0, 10.0],
                            "normal": [0.0, 0.0, 1.0],
                        },
                    },
                },
                {
                    "feat_id": 12,
                    "feat_name": "RND_FULL_AND_ARC",
                    "feat_type_name": "PRO_FEAT_ROUND",
                    "round": {
                        "sets": [
                            {
                                "set_index": 0,
                                "is_full_round": True,
                                "surfaces": [
                                    {
                                        "surface_type": "PLANE",
                                        "near_mm": [0, -10, 5],
                                        "normal": [0, -1, 0],
                                    },
                                    {
                                        "surface_type": "PLANE",
                                        "near_mm": [0, 10, 5],
                                        "normal": [0, 1, 0],
                                    },
                                    {
                                        "surface_type": "PLANE",
                                        "near_mm": [0, 0, 10],
                                        "normal": [0, 0, 1],
                                    },
                                ],
                            },
                            {
                                "set_index": 1,
                                "radii_or_legs_mm": [3.0],
                                "edges": [
                                    {
                                        "edge_id": 77,
                                        "geometry": "arc",
                                        "radius_mm": 800.0,
                                        "length_mm": math.pi * 800.0,
                                        "near_mm": [-800.0, 0.0, 494.0],
                                    }
                                ],
                            },
                        ]
                    },
                },
                {
                    "feat_id": 13,
                    "feat_name": "MIR_PART",
                    "feat_type_name": "PRO_FEAT_GEN_MERGE",
                    "mirror": {"plane": {"normal": [1.0, 0.0, 0.0], "origin_mm": [0, 0, 0]}},
                },
            ],
        }
        exp = normalize_creo_ir_source(raw)
        self.assertTrue(exp.ok, msg=exp.gaps)
        exts = [n for n in exp.graph["nodes"] if n["type"] == "extrude"]
        self.assertIs(exts[0]["reversed"], True)
        self.assertIs(exts[1]["reversed"], True)
        self.assertIn("up_to", exts[1])

        # Verify sketch.ref marks normal_flipped_vs_datum when frame normal opposes datum.
        flipped_raw = {
            "source_model_name": "flipped_ref",
            "baseline": {"volume_mm3": 100.0},
            "features": [
                {
                    "feat_id": 1,
                    "feat_name": "EXT_FLIP",
                    "feat_type_name": "PRO_FEAT_PROTRUSION",
                    "section": {
                        "frame": {
                            "origin_mm": [0.0, 0.0, 0.0],
                            "xdir": [1.0, 0.0, 0.0],
                            "ydir": [0.0, -1.0, 0.0],
                            "zdir": [0.0, 0.0, -1.0],
                        },
                        "entities": [
                            {"id": 1, "kind": "circle", "center_2d_mm": [0, 0], "radius_mm": 5}
                        ],
                    },
                    "extrude": {
                        "depth_from_type": 1 << 12,
                        "depth_to_type": 1 << 18,
                        "depth_to_value_mm": 10.0,
                        "is_cut": False,
                    },
                }
            ],
        }
        exp_flip = normalize_creo_ir_source(flipped_raw)
        self.assertIs(exp_flip.graph["nodes"][0]["ref"].get("normal_flipped_vs_datum"), True)

        full_r = next(n for n in exp.graph["nodes"] if "face_sets" in n)
        # Creo [s1, s2, replace] -> IR [[s1], [replace], [s2]]
        self.assertEqual(full_r["face_sets"][1][0]["near"], [0.0, 0.0, 0.01])

        arc_r = next(
            n for n in exp.graph["nodes"] if n["type"] == "fillet" and "face_sets" not in n
        )
        # Unmerged half-arc keeps kind="arc" (never falsely labeled "circle" with pi*R length).
        self.assertEqual(arc_r["edges"][0]["kind"], "arc")

        mir = next(n for n in exp.graph["nodes"] if n["type"] == "mirror")
        self.assertEqual(mir["plane"], {"datum": "right"})

        # Mixed two-sided extrude (TO_ALL + FROM_BLIND) emits GAP_MIXED_TWO_SIDED_EXTRUDE.
        mixed_raw = {
            "source_model_name": "mixed_ext",
            "baseline": {"volume_mm3": 100.0},
            "features": [
                {
                    "feat_id": 1,
                    "feat_name": "MIXED",
                    "feat_type_name": "PRO_FEAT_CUT",
                    "section": {
                        "frame": _creo_front_frame(),
                        "entities": [
                            {"id": 1, "kind": "circle", "center_2d_mm": [0, 0], "radius_mm": 5}
                        ],
                    },
                    "extrude": {
                        "depth_to_type": 1 << 20,
                        "depth_from_type": 1 << 7,
                        "depth_from_value_mm": 10.0,
                        "is_cut": True,
                    },
                }
            ],
        }
        exp_mix = normalize_creo_ir_source(mixed_raw)
        self.assertFalse(exp_mix.ok)
        self.assertEqual(exp_mix.gaps[0]["code"], "GAP_MIXED_TWO_SIDED_EXTRUDE")

    def test_assembly_source_cad_and_cli_blocks_residual_graph(self) -> None:
        asm_exp = normalize_creo_ir_source({"model_type": "assembly", "components": []})
        self.assertEqual(asm_exp.graph.get("source_cad"), "creo")

        with tempfile.TemporaryDirectory() as td:
            in_file = Path(td) / "srev.ir_source.json"
            out_file = Path(td) / "residual.graph.json"
            in_file.write_text(json.dumps(_make_surface_revolve_raw()), encoding="utf-8")
            rc = crosscad_cli_main(
                [
                    "normalize-creo",
                    str(in_file),
                    "--out",
                    str(out_file),
                    "--schema-version",
                    "crosscad-ir/1.0",
                ]
            )
            self.assertEqual(rc, 1)
            self.assertFalse(out_file.exists())


class BatchO2SelfRoundtripTests(unittest.TestCase):
    def test_four_embedded_samples_roundtrip(self) -> None:
        for name, raw, sv in [
            ("feat235_plate", _make_plate_raw(), "crosscad-ir/1.0"),
            ("feat235_plate", _make_plate_raw(), "crosscad-ir/1.1"),
            ("rt_sheet_metal", _make_sheet_metal_raw(), "crosscad-ir/1.0"),
            ("rt_sheet_metal", _make_sheet_metal_raw(), "crosscad-ir/1.1"),
            ("rt_surface_fill", _make_surface_fill_raw(), "crosscad-ir/1.0"),
            ("rt_surface_fill", _make_surface_fill_raw(), "crosscad-ir/1.1"),
            ("rt_surface_revolve", _make_surface_revolve_raw(), "crosscad-ir/1.1"),
        ]:
            with self.subTest(sample=name, sv=sv):
                exp = normalize_creo_ir_source(raw, schema_version=sv)
                self.assertTrue(exp.ok, msg=exp.gaps)
                rep = validate_profile(exp.graph)
                self.assertEqual(rep.errors, [])
                self.assertEqual(rep.gaps, [])
                compiled = compile_sw_graph(exp.graph)
                self.assertGreater(len(compiled.operations), 0)

        exp_bad = normalize_creo_ir_source(
            _make_surface_revolve_raw(), schema_version="crosscad-ir/1.0"
        )
        self.assertFalse(exp_bad.ok)

    def test_real_hop0_captures_when_present(self) -> None:
        if not _HOP0_DIR.is_dir():
            self.skipTest(f"External hop0 fixtures not present at {_HOP0_DIR}")
        for name, sv in [
            ("feat235_plate", "crosscad-ir/1.1"),
            ("rt_sheet_metal", "crosscad-ir/1.0"),
            ("rt_surface_fill", "crosscad-ir/1.1"),
            ("rt_surface_revolve", "crosscad-ir/1.1"),
        ]:
            path = _HOP0_DIR / f"{name}.ir_source.json"
            if not path.is_file():
                self.skipTest(f"Missing fixture {path}")
            raw = json.loads(path.read_text(encoding="utf-8"))
            raw = raw.get("ir_source", raw)
            exp = normalize_creo_ir_source(raw, schema_version=sv)
            self.assertTrue(exp.ok, msg=f"{name} gaps: {exp.gaps}")
            self.assertGreater(len(compile_sw_graph(exp.graph).operations), 0)


class BatchO3AnalysisEnvelopeTests(unittest.IsolatedAsyncioTestCase):
    def test_standard_vs_forensic_and_deterministic_summary(self) -> None:
        raw = _make_plate_raw()
        std_doc = build_creo_analysis_doc(raw, detail="standard", schema_version="crosscad-ir/1.1")
        for_doc = build_creo_analysis_doc(raw, detail="forensic", schema_version="crosscad-ir/1.1")
        self.assertEqual(std_doc["schema_version"], CREO_ANALYSIS_SCHEMA_VERSION)
        self.assertNotIn("evidence", std_doc["payload"]["documents"]["feat235_plate"])
        self.assertIn("evidence", for_doc["payload"]["documents"]["feat235_plate"])
        self.assertLess(len(json.dumps(std_doc)), len(json.dumps(for_doc)))

        val = validate_creo_analysis_doc(std_doc)
        self.assertTrue(val["ok"], msg=val)
        self.assertEqual(val["status"], "ready_to_build")
        self.assertFalse(val["native_called"])

        summ = summarize_analysis_doc(std_doc, node_id="n3")
        hole_center = next(p for p in summ["node_parameters"] if p["id"].endswith("_center_world"))
        self.assertEqual(hole_center["value"], [15.0, 0.0, 20.0])

    def test_gap_blocked_intent_check_tamper_and_mixed_keys(self) -> None:
        blocked = build_creo_analysis_doc(
            _make_surface_revolve_raw(), schema_version="crosscad-ir/1.0"
        )
        root_doc = blocked["payload"]["documents"]["rt_surface_revolve"]
        self.assertIsNone(root_doc["ir"]["graph"])
        self.assertTrue(root_doc["diagnostics"]["partial_nodes"])
        self.assertEqual(validate_creo_analysis_doc(blocked)["status"], "analysis_only")

        # Phase 8: consumer now lowers sketch constraints/dimensions into the native plan,
        # so require_intent=True succeeds with an executable graph.
        intent_kept = build_creo_analysis_doc(
            _make_plate_raw(), schema_version="crosscad-ir/1.1", require_intent=True
        )
        self.assertIsNotNone(intent_kept["payload"]["documents"]["feat235_plate"]["ir"]["graph"])
        self.assertEqual(validate_creo_analysis_doc(intent_kept)["status"], "ready_to_build")

        tampered = build_creo_analysis_doc(_make_plate_raw(), schema_version="crosscad-ir/1.1")
        tampered["payload"]["documents"]["feat235_plate"]["baseline"]["volume_m3"] = 0.001
        self.assertEqual(
            validate_creo_analysis_doc(tampered)["errors"][0]["code"], "INTEGRITY_MISMATCH"
        )

        mixed = build_creo_analysis_doc(_make_plate_raw(), schema_version="crosscad-ir/1.1")
        mixed["nodes"] = []
        rep_mix = validate_creo_analysis_doc(mixed)
        self.assertEqual(rep_mix["errors"][0]["code"], "MIXED_ENVELOPE_FORMAT")

    def test_sibling_file_isolation_and_cli_commands(self) -> None:
        doc = build_creo_analysis_doc(_make_plate_raw(), schema_version="crosscad-ir/1.1")
        with tempfile.TemporaryDirectory() as td:
            in_raw = Path(td) / "plate.ir_source.json"
            out_an = Path(td) / "plate.creo.analysis.json"
            # Plant conflicting sibling baseline and manifest files.
            (Path(td) / "plate.baseline.json").write_text(
                json.dumps({"source_cad": "sw_conflict", "volume_m3": 999.0}), encoding="utf-8"
            )
            (Path(td) / "manifest.json").write_text(
                json.dumps({"package_schema": "fake-pkg", "source_cad": "sw_conflict"}),
                encoding="utf-8",
            )
            in_raw.write_text(json.dumps(_make_plate_raw()), encoding="utf-8")
            self.assertEqual(
                crosscad_cli_main(["export-analysis", str(in_raw), "--out", str(out_an)]), 0
            )
            self.assertEqual(crosscad_cli_main(["preflight", str(out_an)]), 0)
            self.assertEqual(crosscad_cli_main(["inspect-analysis", str(out_an)]), 0)

            graph, _raw, rec = load_ir_with_envelope(out_an)
            self.assertEqual(rec["source_format"], "creo_analysis_v1")
            self.assertEqual(rec["source_cad"], "creo")
            self.assertNotIn("baseline_path", rec)
            self.assertNotIn("package_schema", rec)
            self.assertEqual(graph["schema_version"], "crosscad-ir/1.1")

            # Also verify tamper fails via CLI preflight
            doc["payload"]["root"] = "wrong"
            out_an.write_text(json.dumps(doc), encoding="utf-8")
            self.assertEqual(crosscad_cli_main(["preflight", str(out_an)]), 1)

    def test_assembly_closure_missing_child_and_verify_baseline_counterexample(self) -> None:
        plate_raw = _make_plate_raw()
        asm_raw = {
            "model_type": "assembly",
            "source_model_name": "bracket_asm",
            "baseline": {"volume_mm3": 75978.76140340506},
            "components": [
                {
                    "feature_id": 10,
                    "model_name": "feat235_plate",
                    "model_type": "part",
                    "suppressed": False,
                    "rotation_matrix_row_major": [[1, 0, 0], [0, 1, 0], [0, 0, 1]],
                    "translation_mm": [0.0, 0.0, 0.0],
                },
                {
                    "feature_id": 11,
                    "model_name": "feat235_plate",
                    "model_type": "part",
                    "suppressed": False,
                    "rotation_matrix_row_major": [[1, 0, 0], [0, 1, 0], [0, 0, 1]],
                    "translation_mm": [100.0, 0.0, 0.0],
                },
            ],
        }
        asm_ok = build_creo_analysis_doc(asm_raw, child_sources={"feat235_plate": plate_raw})
        self.assertEqual(validate_creo_analysis_doc(asm_ok)["status"], "ready_to_build")
        self.assertEqual(len(asm_ok["payload"]["documents"]), 2)

        asm_miss = build_creo_analysis_doc(asm_raw, child_sources={})
        self.assertEqual(validate_creo_analysis_doc(asm_miss)["status"], "analysis_only")
        self.assertIsNone(asm_miss["payload"]["documents"]["bracket_asm"]["ir"]["graph"])

        # Mirror-hole counter-example: identical volume/area, flipped cg_x -> must fail.
        doc = build_creo_analysis_doc(plate_raw)
        ok_meas = {
            "saved_file_reloaded_and_verified": True,
            "mass_properties": {
                "volume_mm3": 75978.76140340506,
                "surface_area_mm2": 13803.185789489239,
                "center_of_volume_mm": [-0.7938876306540306, 0.0, 10.0],
                "inertia": _plate_baseline_raw()["inertia"],
            },
            "inspection": {
                "bounding_box_mm": {"min": [-40.0, -25.0, 0.0], "max": [40.0, 25.0, 20.0]},
                "bounding_box_status": {"basis": "tessellated_solid_union"},
                "body_counts": {"with_material": 1},
                "surfaces": [{"surface_type": "PLANE"}] * 6
                + [
                    {
                        "surface_type": "CYLINDER",
                        "origin": [15.0, 0.0, 0.0],
                        "axis": [0.0, 0.0, 1.0],
                        "radius": 8.0,
                        "axis_span_mm": 20.0,
                    }
                ],
                "edges": [{}] * 14,
            },
        }
        ok_meas.update(status="succeeded", job_id="j", model_id="m", revision=1)
        self.assertEqual(verify_analysis_baseline(doc, ok_meas)["status"], "geometry_verified")
        bad_meas = json.loads(json.dumps(ok_meas))
        bad_meas["mass_properties"]["center_of_volume_mm"][0] = 0.7938876306540306
        self.assertEqual(verify_analysis_baseline(doc, bad_meas)["status"], "failed")
        self.assertEqual(
            verify_analysis_baseline(doc, ok_meas, saved_reloaded=False)["status"],
            "built_unverified",
        )

    async def test_creo_execute_ir_rejects_bad_inline_analysis_with_zero_calls(self) -> None:
        from creo_mechdog.server import creo_execute_ir

        blocked = build_creo_analysis_doc(
            _make_surface_revolve_raw(), schema_version="crosscad-ir/1.0"
        )
        tampered = build_creo_analysis_doc(_make_plate_raw())
        tampered["integrity"]["payload_sha256"] = canonical_payload_sha256({"tampered": True})
        with patch("creo_mechdog.server.invoke", new_callable=AsyncMock) as invoke:
            for bad in (blocked, tampered):
                res = await creo_execute_ir(ir=bad)
                self.assertTrue(res.is_error)
                self.assertFalse(res.structured_content["native_called"])
            invoke.assert_not_called()

        ok_doc = build_creo_analysis_doc(_make_plate_raw())
        with patch(
            "creo_mechdog.server.invoke",
            new_callable=AsyncMock,
            return_value={"job_id": "j_ok", "status": "queued"},
        ) as invoke:
            res = await creo_execute_ir(ir=ok_doc)
            self.assertEqual(res["ir_compilation"]["creo_analysis"]["root"], "feat235_plate")
            invoke.assert_awaited_once()


class Stage1BAndStage2NativeShapesTests(unittest.TestCase):
    def test_v120_exporter_native_markers_full_round_and_mirror(self) -> None:
        raw = {
            "exporter": "creo_mechdog.export_ir_source",
            "exporter_version": "1.2.0",
            "source_model_name": "stage2_native_part",
            "length_unit": "mm",
            "scale_to_mm": 1.0,
            "creo_release_numeric": 42,
            "baseline": _plate_baseline_raw(),
            "features": [
                {
                    "feat_id": 40,
                    "feat_name": "SK_BASE",
                    "feat_type_name": "PRO_FEAT_CURVE",
                    "parent_feat_ids": [],
                    "section": {
                        "frame": {
                            "origin_mm": [0.0, 0.0, 0.0],
                            "xdir": [1.0, 0.0, 0.0],
                            "ydir": [0.0, 1.0, 0.0],
                            "zdir": [0.0, 0.0, 1.0],
                        },
                        "entities": [
                            {"id": 1, "kind": "coord_sys"},
                            {
                                "id": 2,
                                "kind": "centerline",
                                "is_system_axis": True,
                                "system_axis_source": "ProSectionEntityReferenceGet",
                                "end1_2d_mm": [-20.0, 0.0],
                                "end2_2d_mm": [20.0, 0.0],
                            },
                            {
                                "id": 3,
                                "kind": "line",
                                "end1_2d_mm": [0.0, -10.0],
                                "end2_2d_mm": [30.0, -10.0],
                            },
                            {
                                "id": 4,
                                "kind": "line",
                                "end1_2d_mm": [30.0, -10.0],
                                "end2_2d_mm": [30.0, 10.0],
                            },
                            {
                                "id": 5,
                                "kind": "line",
                                "end1_2d_mm": [30.0, 10.0],
                                "end2_2d_mm": [0.0, 10.0],
                            },
                            {
                                "id": 6,
                                "kind": "line",
                                "end1_2d_mm": [0.0, 10.0],
                                "end2_2d_mm": [0.0, -10.0],
                            },
                        ],
                    },
                },
                {
                    "feat_id": 49,
                    "feat_name": "EXT_BASE",
                    "feat_type_name": "PRO_FEAT_PROTRUSION",
                    "parent_feat_ids": [40],
                    "referenced_sketch_feat_id": 40,
                    "used_sketch_source": "PRO_E_SEC_USE_SKETCH",
                    "std_direction": 1,
                    "section": {
                        "frame": {
                            "origin_mm": [0.0, 0.0, 0.0],
                            "xdir": [1.0, 0.0, 0.0],
                            "ydir": [0.0, 1.0, 0.0],
                            "zdir": [0.0, 0.0, 1.0],
                        },
                        "entities": [
                            {
                                "id": 3,
                                "kind": "line",
                                "end1_2d_mm": [0.0, -10.0],
                                "end2_2d_mm": [30.0, -10.0],
                            },
                            {
                                "id": 4,
                                "kind": "line",
                                "end1_2d_mm": [30.0, -10.0],
                                "end2_2d_mm": [30.0, 10.0],
                            },
                            {
                                "id": 5,
                                "kind": "line",
                                "end1_2d_mm": [30.0, 10.0],
                                "end2_2d_mm": [0.0, 10.0],
                            },
                            {
                                "id": 6,
                                "kind": "line",
                                "end1_2d_mm": [0.0, 10.0],
                                "end2_2d_mm": [0.0, -10.0],
                            },
                        ],
                    },
                    "extrude": {
                        "depth_from_type": 0,
                        "depth_from_value_mm": 0.0,
                        "depth_to_type": 1,
                        "depth_to_value_mm": 12.0,
                        "is_surface": False,
                        "is_cut": False,
                        "extent_source": "history_after_self",
                        "world_extent_along_zdir_mm": {"min_mm": 0.0, "max_mm": 12.0},
                    },
                },
                {
                    "feat_id": 78,
                    "feat_name": "RND_FULL",
                    "feat_type_name": "PRO_FEAT_ROUND",
                    "parent_feat_ids": [49],
                    "round": {
                        "anchor_degraded": False,
                        "sets": [
                            {
                                "set_index": 0,
                                "is_full_round": True,
                                "anchor_source": "history_sample",
                                "anchor_degraded": False,
                                "anchor_unresolved": False,
                                "surfaces": [
                                    {
                                        "surface_id": 67,
                                        "surface_type": "PLANE",
                                        "near_mm": [15.0, 10.0, 6.0],
                                        "normal": [0.0, 1.0, 0.0],
                                        "anchor_source": "history_sample",
                                    },
                                    {
                                        "surface_id": 63,
                                        "surface_type": "PLANE",
                                        "near_mm": [15.0, -10.0, 6.0],
                                        "normal": [0.0, -1.0, 0.0],
                                        "anchor_source": "history_sample",
                                    },
                                    {
                                        "surface_id": 65,
                                        "surface_type": "PLANE",
                                        "near_mm": [30.0, 0.0, 6.0],
                                        "normal": [1.0, 0.0, 0.0],
                                        "anchor_source": "history_sample",
                                    },
                                ],
                            }
                        ],
                    },
                },
                {
                    "feat_id": 116,
                    "feat_name": "MIR_PART",
                    "feat_type_name": "PRO_FEAT_GEN_MERGE",
                    "parent_feat_ids": [78],
                    "mirror": {
                        "scope": "part",
                        "srf_trans_type": 4,
                        "bodies": [0],
                        "plane": {
                            "surface_type": "PLANE",
                            "origin_mm": [0.0, 0.0, 0.0],
                            "normal": [1.0, 0.0, 0.0],
                            "anchor_source": "history_sample",
                        },
                    },
                },
            ],
        }
        doc = build_creo_analysis_doc(raw, doc_key="stage2_part", schema_version="crosscad-ir/1.1")
        self.assertEqual(doc["source"]["exporter_version"], "1.2.0")
        vrep = validate_creo_analysis_doc(doc, run_compile_preflight=True)
        self.assertTrue(vrep["ok"], vrep)
        fmap = doc["payload"]["documents"]["stage2_part"]["feature_map"]
        ext_entry = next(e for e in fmap if e["source_id"] == 49)
        self.assertEqual(ext_entry["used_sketch_feat_id"], 40)
        nodes = doc["payload"]["documents"]["stage2_part"]["ir"]["graph"]["nodes"]
        full_rnd = next(n for n in nodes if n.get("type") == "fillet")
        self.assertNotIn("mode", full_rnd)
        self.assertEqual(len(full_rnd["face_sets"]), 3)
        self.assertTrue(any(n.get("type") == "mirror" for n in nodes))

    def test_case_insensitive_child_lookup_and_compile_assembly_doc_key(self) -> None:
        from creo_mechdog.crosscad.assembly_map import compile_assembly_fixed

        base_raw = _make_plate_raw()
        asm_raw = {
            "exporter": "creo_mechdog.export_ir_source",
            "exporter_version": "1.1.0",
            "source_model_name": "asm_case_test",
            "model_type": "assembly",
            "length_unit": "mm",
            "scale_to_mm": 1.0,
            "components": [
                {
                    "feature_id": 40,
                    "feat_name": "C_BASE",
                    "model_name": "C_ABCDEF1234567890_0",
                    "model_type": "part",
                    "suppressed": False,
                    "rotation_matrix_row_major": [
                        [1.0, 0.0, 0.0],
                        [0.0, 1.0, 0.0],
                        [0.0, 0.0, 1.0],
                    ],
                    "translation_mm": [0.0, 0.0, 0.0],
                }
            ],
            "constraints": [],
        }
        doc = build_creo_analysis_doc(
            asm_raw,
            doc_key="asm_root",
            schema_version="crosscad-ir/1.1",
            child_sources={"C_ABCDEF1234567890_0": base_raw},
        )
        vrep = validate_creo_analysis_doc(doc, run_compile_preflight=True)
        self.assertTrue(vrep["ok"], vrep)
        asm_graph = doc["payload"]["documents"]["asm_root"]["ir"]["graph"]
        comp_src = asm_graph["nodes"][0]["source"]
        self.assertIn("doc_key", comp_src)
        dk = comp_src["doc_key"]
        compiled = compile_assembly_fixed(
            asm_graph,
            {dk: {"model_id": "0" * 32, "revision": 1}},
        )
        self.assertEqual(len(compiled.operations), 1)
        self.assertEqual(compiled.operations[0]["source_model_id"], "0" * 32)


def _ok_plate_measurement() -> dict:
    return {
        "saved_file_reloaded_and_verified": True,
        "mass_properties": {
            "volume_mm3": 75978.76140340506,
            "surface_area_mm2": 13803.185789489239,
            "center_of_volume_mm": [-0.7938876306540306, 0.0, 10.0],
            "inertia": _plate_baseline_raw()["inertia"],
        },
        "inspection": {
            "bounding_box_mm": {"min": [-40.0, -25.0, 0.0], "max": [40.0, 25.0, 20.0]},
            "bounding_box_status": {"basis": "tessellated_solid_union"},
            "body_counts": {"with_material": 1},
            "surfaces": [{"surface_type": "PLANE"}] * 6
            + [
                {
                    "surface_type": "CYLINDER",
                    "origin": [15.0, 0.0, 0.0],
                    "axis": [0.0, 0.0, 1.0],
                    "radius": 8.0,
                    "axis_span_mm": 20.0,
                }
            ],
            "edges": [{}] * 14,
        },
    }


def _rehash_analysis_doc(doc: dict) -> dict:
    rehashed = json.loads(json.dumps(doc))
    rehashed["integrity"]["payload_sha256"] = canonical_payload_sha256(rehashed["payload"])
    return rehashed


def _make_nested_asm_analysis_doc(
    *,
    chiral_leaf: bool = False,
    blocked_leaf: bool = False,
    missing_leaf: bool = False,
    cycle: bool = False,
) -> dict:
    plate_doc = build_creo_analysis_doc(
        _make_plate_raw(), doc_key="plate_leaf", schema_version="crosscad-ir/1.1"
    )
    plate_entry = plate_doc["payload"]["documents"]["plate_leaf"]
    if blocked_leaf:
        plate_entry["ir"]["graph"] = None
        plate_entry["diagnostics"]["gaps"].append(
            {"code": "SYNTH_GAP", "message": "blocked leaf for test"}
        )

    sub_asm_entry = {
        "kind": "assembly",
        "parameters": [],
        "feature_map": [],
        "dependencies": [],
        "diagnostics": {
            "gaps": [],
            "errors": [],
            "warnings": [],
            "omitted_features": [],
            "partial_nodes": [],
            "approximation_used": False,
            "intent_accounting": [],
            "plan_unchanged_without_intent": None,
        },
        "ir": {
            "graph": {
                "schema_version": "crosscad-ir/1.1",
                "units": "meters",
                "source_cad": "creo",
                "nodes": [
                    {
                        "id": "c_leaf_a",
                        "type": "component",
                        "source": {"doc_key": "missing_leaf" if missing_leaf else "plate_leaf"},
                        "transform": [
                            -1.0 if chiral_leaf else 1.0,
                            0.0,
                            0.0,
                            0.0,
                            1.0,
                            0.0,
                            0.0,
                            0.0,
                            1.0,
                            0.0,
                            0.0,
                            0.0,
                            1.0,
                        ],
                    },
                    {
                        "id": "c_leaf_b",
                        "type": "component",
                        "source": {"doc_key": "plate_leaf"},
                        "transform": [1, 0, 0, 0, 1, 0, 0, 0, 1, 0.1, 0.0, 0.0, 1.0],
                    },
                    {
                        "id": "m_deferred",
                        "type": "mate",
                        "mate_type": "coincident",
                    },
                ],
            }
        },
        "baseline": None,
        "checks": [],
    }
    if cycle:
        sub_asm_entry["ir"]["graph"]["nodes"].append(
            {
                "id": "c_back",
                "type": "component",
                "source": {"doc_key": "root_asm"},
                "transform": [1, 0, 0, 0, 1, 0, 0, 0, 1, 0.0, 0.0, 0.0, 1.0],
            }
        )

    root_asm_entry = {
        "kind": "assembly",
        "parameters": [],
        "feature_map": [],
        "dependencies": [],
        "diagnostics": {
            "gaps": [],
            "errors": [],
            "warnings": [],
            "omitted_features": [],
            "partial_nodes": [],
            "approximation_used": False,
            "intent_accounting": [],
            "plan_unchanged_without_intent": None,
        },
        "ir": {
            "graph": {
                "schema_version": "crosscad-ir/1.1",
                "units": "meters",
                "source_cad": "creo",
                "nodes": [
                    {
                        "id": "c_sub",
                        "type": "component",
                        "source": {"doc_key": "sub_asm"},
                        "transform": [1, 0, 0, 0, 1, 0, 0, 0, 1, 0.0, 0.0, 0.05, 1.0],
                    }
                ],
            }
        },
        "baseline": {"volume_m3": 75978.76140340506 * 2 * 1e-9},
        "checks": [],
    }
    docs = {"sub_asm": sub_asm_entry, "root_asm": root_asm_entry}
    if not missing_leaf:
        docs["plate_leaf"] = plate_entry
    payload = {
        "root": "root_asm",
        "requirements": {
            "units": "meters",
            "graph_schema": "crosscad-ir/1.1",
            "require_intent": False,
            "allow_approximation": False,
        },
        "documents": docs,
    }
    return _rehash_analysis_doc(
        {
            "schema_version": CREO_ANALYSIS_SCHEMA_VERSION,
            "detail": "standard",
            "source": {"cad": "creo", "exporter_version": "1.2.0"},
            "status": {
                "export": "exported",
                "delivery": "ready_for_target_check",
                "source_completeness": "complete",
                "design_intent": "unverified",
                "native_rebuild": "not_run",
            },
            "integrity": {
                "algorithm": "sha256",
                "canonicalization": "utf8-sorted-keys-compact",
                "payload_sha256": "",
            },
            "payload": payload,
        }
    )


class OfflineVerifyAndAssemblyPlanTests(unittest.IsolatedAsyncioTestCase):
    def test_cli_verify_pass_fail_unverified_bundle_and_tamper(self) -> None:
        doc = build_creo_analysis_doc(_make_plate_raw())
        ok_meas = _ok_plate_measurement()
        with tempfile.TemporaryDirectory() as td:
            an_path = Path(td) / "plate.creo.analysis.json"
            meas_path = Path(td) / "meas.json"
            insp_path = Path(td) / "insp.json"
            out_path = Path(td) / "verify_report.json"
            an_path.write_text(json.dumps(doc), encoding="utf-8")
            meas_path.write_text(json.dumps(ok_meas), encoding="utf-8")

            rc = crosscad_cli_main(
                ["verify", str(an_path), "--measurement", str(meas_path), "--out", str(out_path)]
            )
            self.assertEqual(rc, 1)
            self.assertEqual(json.loads(out_path.read_text("utf8"))["status"], "built_unverified")
            ok_meas.update(status="succeeded", job_id="j", model_id="m", revision=1)
            meas_path.write_text(json.dumps(ok_meas), encoding="utf-8")
            rc = crosscad_cli_main(
                ["verify", str(an_path), "--measurement", str(meas_path), "--out", str(out_path)]
            )
            self.assertEqual(rc, 0)
            rep = json.loads(out_path.read_text(encoding="utf-8"))
            self.assertEqual(rep["status"], "geometry_verified")
            self.assertEqual(rep["verdict"], "geometry_equivalent")

            # Separate --measurement + --inspection bundle + job receipt unwrap
            job_mp = {
                "job_id": "j",
                "model_id": "m",
                "revision": 1,
                "status": "succeeded",
                "result": {
                    "saved_file_reloaded_and_verified": True,
                    "mass_properties": ok_meas["mass_properties"],
                },
            }
            meas_path.write_text(json.dumps(job_mp), encoding="utf-8")
            insp_path.write_text(
                json.dumps({"inspection": ok_meas["inspection"]}), encoding="utf-8"
            )
            rc_split = crosscad_cli_main(
                [
                    "verify",
                    str(an_path),
                    "--measurement",
                    str(meas_path),
                    "--inspection",
                    str(insp_path),
                ]
            )
            self.assertEqual(rc_split, 0)

            # Out-of-tolerance cg_x -> exit 1 + failed
            bad_meas = json.loads(json.dumps(ok_meas))
            bad_meas["mass_properties"]["center_of_volume_mm"][0] = 0.7938876306540306
            meas_path.write_text(json.dumps(bad_meas), encoding="utf-8")
            self.assertEqual(
                crosscad_cli_main(
                    [
                        "verify",
                        str(an_path),
                        "--measurement",
                        str(meas_path),
                        "--out",
                        str(out_path),
                    ]
                ),
                1,
            )
            self.assertEqual(json.loads(out_path.read_text(encoding="utf-8"))["status"], "failed")

            # --not-saved-reloaded -> exit 1 + built_unverified
            meas_path.write_text(json.dumps(ok_meas), encoding="utf-8")
            self.assertEqual(
                crosscad_cli_main(
                    [
                        "verify",
                        str(an_path),
                        "--measurement",
                        str(meas_path),
                        "--not-saved-reloaded",
                        "--out",
                        str(out_path),
                    ]
                ),
                1,
            )
            self.assertEqual(
                json.loads(out_path.read_text(encoding="utf-8"))["status"], "built_unverified"
            )

            # Tampered payload_sha256 -> exit 1 + INVALID_ANALYSIS_DOC
            tampered = json.loads(json.dumps(doc))
            tampered["integrity"]["payload_sha256"] = "0" * 64
            an_path.write_text(json.dumps(tampered), encoding="utf-8")
            self.assertEqual(
                crosscad_cli_main(
                    [
                        "verify",
                        str(an_path),
                        "--measurement",
                        str(meas_path),
                        "--out",
                        str(out_path),
                    ]
                ),
                1,
            )
            self.assertEqual(
                json.loads(out_path.read_text(encoding="utf-8"))["error_code"],
                "INVALID_ANALYSIS_DOC",
            )

    async def test_creo_execute_ir_auto_baseline_verification_states(self) -> None:
        from creo_mechdog.server import creo_execute_ir

        ok_doc = build_creo_analysis_doc(_make_plate_raw())
        ok_meas = _ok_plate_measurement()

        cases = [
            (
                {"job_id": "j1", "status": "queued"},
                "not_run",
                "JOB_NOT_TERMINAL",
            ),
            (
                {"job_id": "j2", "status": "failed"},
                "failed",
                "JOB_FAILED",
            ),
            (
                {
                    "job_id": "j3",
                    "status": "succeeded",
                    "result": {
                        **ok_meas,
                        "saved_file_reloaded_and_verified": False,
                    },
                },
                "built_unverified",
                "SAVED_RELOAD_NOT_VERIFIED",
            ),
            (
                {
                    "job_id": "j4",
                    "status": "succeeded",
                    "result": {
                        "saved_file_reloaded_and_verified": True,
                        "inspection": {"volume_mm3": 75978.76140340506},
                    },
                },
                "built_unverified",
                "MEASUREMENT_INCOMPLETE",
            ),
            (
                {
                    "job_id": "j5",
                    "status": "succeeded",
                    "result": {
                        "saved_file_reloaded_and_verified": True,
                        **ok_meas,
                    },
                },
                "geometry_verified",
                None,
            ),
        ]
        for mocked_ret, exp_status, exp_reason in cases:
            mocked_ret.update(model_id="m", revision=1)
            with patch(
                "creo_mechdog.server.invoke",
                new_callable=AsyncMock,
                return_value=mocked_ret,
            ):
                res = await creo_execute_ir(ir=ok_doc)
            bv = res["ir_compilation"]["creo_analysis"]["baseline_verification"]
            self.assertEqual(bv["status"], exp_status, msg=bv)
            self.assertEqual(bv.get("reason"), exp_reason, msg=bv)

        # Out-of-tolerance volume mismatch -> failed
        bad_meas = json.loads(json.dumps(ok_meas))
        bad_meas["mass_properties"]["volume_mm3"] = 99999.0
        with patch(
            "creo_mechdog.server.invoke",
            new_callable=AsyncMock,
            return_value={
                "job_id": "j6",
                "status": "succeeded",
                "result": {"saved_file_reloaded_and_verified": True, **bad_meas},
            },
        ):
            res = await creo_execute_ir(ir=ok_doc)
        bv_bad = res["ir_compilation"]["creo_analysis"]["baseline_verification"]
        self.assertEqual(bv_bad["status"], "failed")
        self.assertIn("volume", bv_bad.get("failed_metrics", []))

        # Direct helper test: missing embedded baseline -> built_unverified
        no_bl_meta = {
            "analysis_root": "plate_no_bl",
            "analysis_root_kind": "part",
            "baseline": None,
        }
        bv_no_bl = verify_embedded_baseline_from_job_result(
            no_bl_meta,
            {"status": "succeeded", "result": {"saved_file_reloaded_and_verified": True}},
        )
        self.assertEqual(bv_no_bl["status"], "built_unverified")
        self.assertEqual(bv_no_bl["reason"], "EMBEDDED_BASELINE_MISSING")

        # Real compact job shape carries `inspection_summary` (no `inspection` or `mass_properties`)
        compact_job = {
            "status": "succeeded",
            "result": {
                "saved_file_reloaded_and_verified": True,
                "inspection_summary": {
                    "volume_mm3": 12000.0,
                    "total_surface_area_mm2": 3800.0,
                    "center_of_gravity_mm": [0.0, 0.0, 5.0],
                    "bounding_box_mm": {"min": [-20.0, -15.0, 0.0], "max": [20.0, 15.0, 10.0]},
                    "bounding_box_status": {"basis": "tessellated_solid_union"},
                },
            },
        }
        bl_meta = {
            "analysis_root": "blk",
            "analysis_root_kind": "part",
            "baseline": {
                "volume_m3": 80000.0 * 1e-9,  # mismatched vs 12000 mm^3
                "surface_area_m2": 3800.0 * 1e-6,
                "cg_m": [0.0, 0.0, 0.005],
                "bounding_box": {
                    "min": [-0.02, -0.015, 0.0],
                    "max": [0.02, 0.015, 0.01],
                    "basis": "tessellated_solid_union",
                },
            },
        }
        bv_sum = verify_embedded_baseline_from_job_result(bl_meta, compact_job)
        self.assertEqual(bv_sum["status"], "failed")
        self.assertIn("volume", bv_sum["failed_metrics"])
        self.assertEqual(bv_sum["metrics_summary"]["surface_area"], "PASS")

    async def test_creo_execute_ir_dry_run_sheetmetal_replace_hem_and_asm_audit(self) -> None:
        from creo_mechdog.crosscad import audit_assembly_transforms_against_recipe
        from creo_mechdog.server import creo_execute_ir
        from creo_mechdog.server_parts import tools_server, tools_sheetmetal

        # 1. creo_execute_ir(dry_run=True) with zero invoke calls
        ok_doc = build_creo_analysis_doc(_make_plate_raw())
        with patch("creo_mechdog.server.invoke", new_callable=AsyncMock) as invoke:
            dry = await creo_execute_ir(ir=ok_doc, dry_run=True)
            invoke.assert_not_called()
        self.assertEqual(dry["status"], "dry_run")
        self.assertFalse(dry["native_called"])
        self.assertGreater(dry["operation_count"], 0)
        self.assertEqual(dry["ir_compilation"]["creo_analysis"]["root"], "feat235_plate")

        # 2. creo_new_sheetmetal(replace_if_exists=True) forwards flag
        with patch(
            "creo_mechdog.server.invoke",
            new_callable=AsyncMock,
            return_value={"job_id": "j_sm", "status": "queued"},
        ) as invoke:
            await tools_sheetmetal.creo_new_sheetmetal(
                model_name="sm_rep", template="native_planar", replace_if_exists=True
            )
            self.assertIs(invoke.call_args.kwargs.get("replace_if_exists"), True)

        # 3. creo_capabilities(category="sheetmetal", keyword="hem") flags unavailable_exact_match
        cap = tools_server._category_capabilities_response("sheetmetal", {}, keyword="hem")
        self.assertIn("unavailable_exact_match", cap)
        self.assertFalse(cap["unavailable_exact_match"]["available"])

        # 4. audit_assembly_transforms_against_recipe: row_major vs column_major vs double-parent
        # Asymmetric rotation (90 deg about Z): row-major Rz(90) = [0,-1,0, 1,0,0, 0,0,1]
        # Its column-major packing is [0,1,0, -1,0,0, 0,0,1]
        part_baselines = {
            "asym_part": {"volume_m3": 1e-4, "mass_kg": 0.1, "cg_m": [0.1, 0.0, 0.0]},
            "heavy_part": {"volume_m3": 1e-4, "mass_kg": 0.119, "cg_m": [0.0, 0.0, 0.0]},
        }
        asm_graph_col = {
            "nodes": [
                {
                    "id": "c1",
                    "type": "component",
                    "source": {"path": "asym_part.SLDPRT"},
                    "transform": [0, 1, 0, -1, 0, 0, 0, 0, 1, 0.0, 0.0, 0.0, 1.0],
                },
                {
                    "id": "c2",
                    "type": "component",
                    "source": {"path": "heavy_part.SLDPRT"},
                    "transform": [1, 0, 0, 0, 1, 0, 0, 0, 1, 0.0, 0.0, 0.2, 1.0],
                },
            ]
        }
        # True world CG for c1 under column-major Rz(+90) is (0, 0.1, 0)
        tot_m = 0.219
        true_cg = [0.0, 0.1 * 0.1 / tot_m, 0.119 * 0.2 / tot_m]
        asm_recipe = {
            "mass_properties": {"volume_m3": 2e-4, "cg": true_cg},
        }
        aud_col = audit_assembly_transforms_against_recipe(
            asm_graph_col, asm_recipe, part_baselines
        )
        self.assertEqual(aud_col["recommended_rotation_order"], "column_major")
        self.assertTrue(aud_col["density_non_uniform"])
        self.assertIn(
            "TRANSFORM_ROTATION_ORDER_MISMATCH",
            [d["code"] for d in aud_col["diagnostics"]],
        )

        # Double-added parent translation -> volume exact, both CG orders wrong
        asm_graph_bad = json.loads(json.dumps(asm_graph_col))
        asm_graph_bad["nodes"][0]["transform"][11] = 0.5
        aud_sus = audit_assembly_transforms_against_recipe(
            asm_graph_bad, asm_recipe, part_baselines
        )
        self.assertEqual(aud_sus["status"], "suspect")
        self.assertIn(
            "SUSPECTED_UNCOMPOSED_SUBASSEMBLY_TRANSFORM",
            [d["code"] for d in aud_sus["diagnostics"]],
        )

        # Dict cg ({x, y, z}) + sheet_metal underscore metadata & construction lines
        dict_pb = {
            "asym_part": {
                "recipe": {
                    "mass_properties": {
                        "volume_m3": 1e-4,
                        "mass_kg": 0.1,
                        "cg": {"x": 0.1, "y": 0.0, "z": 0.0},
                    }
                }
            },
            "heavy_part": {
                "recipe": {
                    "mass_properties": {
                        "volume_m3": 1e-4,
                        "mass_kg": 0.119,
                        "cg": {"x": 0.0, "y": 0.0, "z": 0.0},
                    }
                }
            },
        }
        dict_rec = {
            "mass_properties": {
                "volume_m3": 2e-4,
                "cg": {"x": true_cg[0], "y": true_cg[1], "z": true_cg[2]},
            }
        }
        aud_dict = audit_assembly_transforms_against_recipe(asm_graph_col, dict_rec, dict_pb)
        self.assertEqual(aud_dict["recommended_rotation_order"], "column_major")

        sm_with_notes_and_constr = {
            "schema_version": "0.8.0-mechdog-draft",
            "units": "meters",
            "nodes": [
                {
                    "id": "n1",
                    "type": "sketch",
                    "frame": {"origin": [0, 0, 0], "xdir": [1, 0, 0], "ydir": [0, 1, 0]},
                    "profile": [
                        {"kind": "line", "x1": -0.375, "y1": -0.25, "x2": 0.375, "y2": -0.25},
                        {"kind": "line", "x1": -0.375, "y1": -0.25, "x2": -0.375, "y2": 0.25},
                        {"kind": "line", "x1": -0.375, "y1": 0.25, "x2": 0.375, "y2": 0.25},
                        {"kind": "line", "x1": 0.375, "y1": -0.25, "x2": 0.375, "y2": 0.25},
                        {
                            "kind": "line",
                            "x1": -0.375,
                            "y1": -0.25,
                            "x2": 0.375,
                            "y2": 0.25,
                            "construction": True,
                        },
                    ],
                    "_source_feature": "sk1",
                },
                {
                    "id": "n2",
                    "type": "sheet_metal",
                    "sketch": "n1",
                    "thickness": 0.002,
                    "bend_radius": 0.05,
                    "k_factor": 0.5,
                    "_note": "doc note",
                },
            ],
        }
        from creo_mechdog.crosscad import CrossCADCompilationError

        with self.assertRaises(CrossCADCompilationError):
            compile_sw_graph(sm_with_notes_and_constr)
        del sm_with_notes_and_constr["nodes"][0]["_source_feature"]
        del sm_with_notes_and_constr["nodes"][1]["_note"]
        sm_comp = compile_sw_graph(sm_with_notes_and_constr)
        self.assertEqual(sm_comp.model_type, "sheetmetal")

    def test_plan_assembly_one_level_nested_registry_and_fail_closed(self) -> None:
        # 1-level assembly with duplicate part instances
        plate_raw = _make_plate_raw()
        asm_raw = {
            "model_type": "assembly",
            "source_model_name": "bracket_asm",
            "baseline": {"volume_mm3": 75978.76140340506 * 2},
            "components": [
                {
                    "feature_id": 10,
                    "model_name": "feat235_plate",
                    "model_type": "part",
                    "suppressed": False,
                    "rotation_matrix_row_major": [[1, 0, 0], [0, 1, 0], [0, 0, 1]],
                    "translation_mm": [0.0, 0.0, 0.0],
                },
                {
                    "feature_id": 11,
                    "model_name": "feat235_plate",
                    "model_type": "part",
                    "suppressed": False,
                    "rotation_matrix_row_major": [[1, 0, 0], [0, 1, 0], [0, 0, 1]],
                    "translation_mm": [100.0, 0.0, 0.0],
                },
            ],
        }
        asm_1lvl = build_creo_analysis_doc(asm_raw, child_sources={"feat235_plate": plate_raw})
        plan1 = plan_creo_analysis_assembly_build(asm_1lvl)
        self.assertTrue(plan1["ok"], msg=plan1)
        self.assertFalse(plan1["native_called"])
        self.assertEqual(plan1["build_order"], ["feat235_plate", "bracket_asm"])
        self.assertEqual(plan1["counts"]["definition_count"], 2)
        self.assertEqual(plan1["counts"]["total_component_instances"], 2)
        self.assertTrue(plan1["uses_placeholder_ids"])
        self.assertFalse(plan1["ready_for_direct_native_submit"])
        self.assertEqual(plan1["steps"][0]["instance_count"], 2)
        self.assertEqual(len(plan1["reopen_verification_checklist"]), 2)

        # Deterministic placeholder IDs across repeated calls
        plan1_again = plan_creo_analysis_assembly_build(asm_1lvl)
        self.assertEqual(plan1["placeholder_registry"], plan1_again["placeholder_registry"])

        # 2-level nested subassembly -> leaf -> sub_asm -> root_asm
        nested_ok = _make_nested_asm_analysis_doc()
        plan_nested = plan_creo_analysis_assembly_build(nested_ok)
        self.assertTrue(plan_nested["ok"], msg=plan_nested)
        self.assertEqual(plan_nested["build_order"], ["plate_leaf", "sub_asm", "root_asm"])
        self.assertEqual(plan_nested["counts"]["part_definition_count"], 1)
        self.assertEqual(plan_nested["counts"]["subassembly_definition_count"], 1)
        self.assertEqual(plan_nested["counts"]["total_component_instances"], 3)
        self.assertEqual(plan_nested["counts"]["total_deferred_mates"], 1)
        self.assertEqual([s["depth"] for s in plan_nested["steps"]], [0, 1, 2])

        # Explicit registry + allow_placeholder_ids=False -> ready_for_direct_native_submit=True
        reg = {
            "plate_leaf": {"model_id": "1" * 32},
            "sub_asm": "2" * 32,
            "root_asm": {"model_id": "3" * 32},
        }
        plan_reg = plan_creo_analysis_assembly_build(
            nested_ok, part_registry=reg, allow_placeholder_ids=False
        )
        self.assertTrue(plan_reg["ok"], msg=plan_reg)
        self.assertFalse(plan_reg["uses_placeholder_ids"])
        self.assertTrue(plan_reg["ready_for_direct_native_submit"])

        # Strict registry missing child -> fail-closed
        plan_miss_reg = plan_creo_analysis_assembly_build(
            nested_ok, part_registry={"root_asm": "3" * 32}, allow_placeholder_ids=False
        )
        self.assertFalse(plan_miss_reg["ok"])
        self.assertEqual(plan_miss_reg["gaps"][0]["code"], "MISSING_PART_REGISTRATION")

        # Nested blocked leaf, missing leaf, chiral mirror, cycle, and part-root
        self.assertFalse(
            plan_creo_analysis_assembly_build(_make_nested_asm_analysis_doc(blocked_leaf=True))[
                "ok"
            ]
        )
        self.assertFalse(
            plan_creo_analysis_assembly_build(_make_nested_asm_analysis_doc(missing_leaf=True))[
                "ok"
            ]
        )
        chiral = _make_nested_asm_analysis_doc(chiral_leaf=True)
        plan_chiral = plan_creo_analysis_assembly_build(chiral)
        self.assertFalse(plan_chiral["ok"])
        self.assertEqual(plan_chiral["error_code"], "CHIRAL_MIRROR_TRANSFORM")

        plan_cycle = plan_creo_analysis_assembly_build(_make_nested_asm_analysis_doc(cycle=True))
        self.assertFalse(plan_cycle["ok"])
        self.assertEqual(plan_cycle["error_code"], "ASSEMBLY_CYCLE_DETECTED")

        part_only = build_creo_analysis_doc(plate_raw)
        plan_part = plan_creo_analysis_assembly_build(part_only)
        self.assertFalse(plan_part["ok"])
        self.assertEqual(plan_part["error_code"], "ROOT_NOT_ASSEMBLY")

        # CLI plan-assembly: ok writes --out; chiral fails and does NOT write --out
        with tempfile.TemporaryDirectory() as td:
            in_asm = Path(td) / "nested.creo.analysis.json"
            reg_file = Path(td) / "registry.json"
            out_plan = Path(td) / "build_plan.json"
            chiral_out = Path(td) / "chiral_plan.json"

            in_asm.write_text(json.dumps(nested_ok), encoding="utf-8")
            reg_file.write_text(json.dumps(reg), encoding="utf-8")
            self.assertEqual(
                crosscad_cli_main(
                    [
                        "plan-assembly",
                        str(in_asm),
                        "--registry",
                        str(reg_file),
                        "--strict-registry",
                        "--out",
                        str(out_plan),
                    ]
                ),
                0,
            )
            written = json.loads(out_plan.read_text(encoding="utf-8"))
            self.assertTrue(written["ready_for_direct_native_submit"])

            in_asm.write_text(json.dumps(chiral), encoding="utf-8")
            self.assertEqual(
                crosscad_cli_main(["plan-assembly", str(in_asm), "--out", str(chiral_out)]),
                1,
            )
            self.assertFalse(chiral_out.exists())


class Feedback20261226FixesTests(unittest.IsolatedAsyncioTestCase):
    def test_pure_assembly_hint_warns_row_major_transform_13(self) -> None:
        from creo_mechdog.crosscad.compiler import CrossCADCompilationError

        asm_graph = {
            "schema_version": "crosscad-ir/1.1",
            "units": "meters",
            "nodes": [
                {
                    "id": "c1",
                    "type": "component",
                    "source": {"path": "part.SLDPRT"},
                    "transform": [1, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0, 1],
                }
            ],
        }
        with self.assertRaises(CrossCADCompilationError) as ctx:
            compile_sw_graph(asm_graph)
        hint = ctx.exception.gaps[0]["hint"]
        self.assertIn("row-major", hint)
        self.assertIn("plan-assembly", hint)
        self.assertNotIn("transform_13=..., rotation_convention='column'", hint)

    async def test_sw_analysis_json_baseline_verification_and_warning_promotion(self) -> None:
        from creo_mechdog.server import creo_execute_ir

        plate_graph = build_creo_analysis_doc(_make_plate_raw())["payload"]["documents"][
            "feat235_plate"
        ]["ir"]["graph"]
        sw_doc = {
            "recipe": {
                "mass_properties": {
                    "volume_m3": 75978.76140340506 * 1e-9,
                    "surface_area_m2": 13803.185789489239 * 1e-6,
                    "cg": [-0.7938876306540306 * 1e-3, 0.0, 10.0 * 1e-3],
                },
                "geometry": {
                    "bodies": 1,
                    "faces": 7,
                    "edges": 14,
                    "bbox": {
                        "min_x": -0.04,
                        "min_y": -0.025,
                        "min_z": 0.0,
                        "max_x": 0.04,
                        "max_y": 0.025,
                        "max_z": 0.02,
                        "basis": "extreme_point",
                    },
                },
            },
            "ir": {"graph": plate_graph},
        }
        ok_meas = _ok_plate_measurement()
        # Direct helper: matching volume/area/cg/bbox (inertia missing -> built_unverified)
        bv_ok = verify_sw_analysis_job_result(
            sw_doc,
            {
                "status": "succeeded",
                "result": {"saved_file_reloaded_and_verified": True, **ok_meas},
            },
        )
        self.assertIsNotNone(bv_ok)
        self.assertIn(bv_ok["status"], ("built_unverified", "geometry_verified"))

        # Mismatched volume -> failed + top-level BASELINE_DEVIATION_EXCEEDED warning via creo_execute_ir
        bad_sw_doc = json.loads(json.dumps(sw_doc))
        bad_sw_doc["recipe"]["mass_properties"]["volume_m3"] *= 1.5
        with tempfile.TemporaryDirectory() as td:
            sw_path = Path(td) / "partial_part.analysis.json"
            sw_path.write_text(json.dumps(bad_sw_doc), encoding="utf-8")
            with patch(
                "creo_mechdog.server.invoke",
                new_callable=AsyncMock,
                return_value={
                    "job_id": "j_sw_bad",
                    "status": "succeeded",
                    "result": {"saved_file_reloaded_and_verified": True, **ok_meas},
                },
            ):
                res = await creo_execute_ir(ir_file=str(sw_path))
        sw_bv = res["ir_compilation"]["sw_analysis_baseline_verification"]
        self.assertEqual(sw_bv["status"], "failed")
        self.assertIn("volume", sw_bv["failed_metrics"])
        warn_codes = [w.get("code") for w in (res.get("warnings") or []) if isinstance(w, dict)]
        self.assertIn("BASELINE_DEVIATION_EXCEEDED", warn_codes)

    def test_sheetmetal_allows_trailing_cut_and_rejects_extra_sheet_op(self) -> None:
        sm_graph = {
            "schema_version": "crosscad-ir/1.1",
            "units": "meters",
            "nodes": [
                {
                    "id": "sk_base",
                    "type": "sketch",
                    "frame": {"origin": [0, 0, 0], "xdir": [1, 0, 0], "ydir": [0, 1, 0]},
                    "profile": [
                        {
                            "kind": "rectangle",
                            "cx": 0.04,
                            "cy": 0.025,
                            "width": 0.08,
                            "height": 0.05,
                        }
                    ],
                },
                {
                    "id": "sm_wall",
                    "type": "sheet_metal",
                    "sketch": "sk_base",
                    "thickness": 0.002,
                    "bend_radius": 0.002,
                    "k_factor": 0.4,
                },
                {
                    "id": "sm_flange",
                    "type": "edge_flange",
                    "edge": {"near": [0.04, 0.05, 0.002]},
                    "length": 0.02,
                    "angle": math.pi / 2,
                    "bend_radius": 0.002,
                },
                {
                    "id": "sk_cut",
                    "type": "sketch",
                    "frame": {"origin": [0, 0, 0.002], "xdir": [1, 0, 0], "ydir": [0, 1, 0]},
                    "profile": [{"kind": "circle", "cx": 0.04, "cy": 0.02, "radius": 0.005}],
                },
                {
                    "id": "cut_hole",
                    "type": "extrude",
                    "sketch": "sk_cut",
                    "operation": "cut",
                    "end": "through_all",
                },
            ],
        }
        compiled = compile_sw_graph(sm_graph)
        self.assertEqual(compiled.model_type, "sheetmetal")
        ops = [op["op"] for op in compiled.raw_operations]
        self.assertEqual(ops, ["sheetmetal_planar_wall", "sheetmetal_flange", "sketch", "extrude"])
        self.assertEqual(compiled.raw_operations[-1]["mode"], "cut")

        # Second edge_flange after edge_flange must still fail closed
        from creo_mechdog.crosscad.compiler import CrossCADCompilationError

        bad_sm = json.loads(json.dumps(sm_graph))
        bad_sm["nodes"].append(
            {
                "id": "sm_flange2",
                "type": "edge_flange",
                "edge": {"near": [0.04, 0.0, 0.002]},
                "length": 0.02,
                "angle": math.pi / 2,
                "bend_radius": 0.002,
            }
        )
        with self.assertRaises(CrossCADCompilationError):
            compile_sw_graph(bad_sm)

    def test_circle_edge_anchor_compiles_to_full_circle_geometry_selector(self) -> None:
        graph = {
            "schema_version": "crosscad-ir/1.1",
            "units": "meters",
            "nodes": [
                {
                    "id": "sk1",
                    "type": "sketch",
                    "frame": {"origin": [0, 0, 0], "xdir": [1, 0, 0], "ydir": [0, 1, 0]},
                    "profile": [
                        {"kind": "rectangle", "cx": 0.0, "cy": 0.0, "width": 0.06, "height": 0.04}
                    ],
                },
                {
                    "id": "pad1",
                    "type": "extrude",
                    "sketch": "sk1",
                    "operation": "boss",
                    "depth": 0.01,
                },
                {
                    "id": "sk_h",
                    "type": "sketch",
                    "frame": {"origin": [0, 0, 0.01], "xdir": [1, 0, 0], "ydir": [0, 1, 0]},
                    "profile": [{"kind": "circle", "cx": 0.0, "cy": 0.0, "radius": 0.005}],
                },
                {
                    "id": "cut_h",
                    "type": "extrude",
                    "sketch": "sk_h",
                    "operation": "cut",
                    "end": "through_all",
                },
                {
                    "id": "ch1",
                    "type": "chamfer",
                    "chamfer_type": "distance_angle",
                    "distance": 0.001,
                    "angle": math.pi / 4,
                    "edges": [
                        {
                            "kind": "circle",
                            "center": [0.0, 0.0, 0.01],
                            "radius": 0.005,
                            "axis": [0, 0, 1],
                            "full_circle": True,
                        }
                    ],
                },
            ],
        }
        compiled = compile_sw_graph(graph)
        ch_op = next(op for op in compiled.raw_operations if op["op"] == "chamfer")
        edge_sel = ch_op["references"][0]["edge"]
        self.assertEqual(edge_sel["center_mm"], [0.0, 0.0, 10.0])
        self.assertAlmostEqual(edge_sel["radius_mm"], 5.0)
        self.assertEqual(edge_sel["axis"], [0.0, 0.0, 1.0])
        self.assertTrue(edge_sel["full_circle"])

    def test_revolve_auto_closes_open_axis_contour_only_on_axis(self) -> None:
        open_on_axis = {
            "schema_version": "crosscad-ir/1.1",
            "units": "meters",
            "nodes": [
                {
                    "id": "sk_rev",
                    "type": "sketch",
                    "frame": {"origin": [0, 0, 0], "xdir": [1, 0, 0], "ydir": [0, 1, 0]},
                    "profile": [
                        {"kind": "line", "x1": 0.005, "y1": 0.0, "x2": 0.005, "y2": 0.01},
                        {"kind": "line", "x1": 0.005, "y1": 0.01, "x2": 0.025, "y2": 0.01},
                        {"kind": "line", "x1": 0.025, "y1": 0.01, "x2": 0.025, "y2": 0.0},
                        {
                            "kind": "line",
                            "x1": 0.0,
                            "y1": 0.0,
                            "x2": 0.03,
                            "y2": 0.0,
                            "construction": True,
                        },
                    ],
                },
                {
                    "id": "rev1",
                    "type": "revolve",
                    "sketch": "sk_rev",
                    "operation": "boss",
                    "angle": 2 * math.pi,
                    "axis": {"x1": 0.0, "y1": 0.0, "x2": 0.03, "y2": 0.0},
                },
            ],
        }
        compiled = compile_sw_graph(open_on_axis)
        wcodes = [w.get("code") for w in compiled.warnings]
        self.assertIn("REVOLVE_AXIS_CLOSURE_ADDED", wcodes)
        sk_ents = compiled.raw_operations[0]["entities"]
        self.assertTrue(
            any(e.get("name") == "rev_axis_close" and e.get("type") == "line" for e in sk_ents)
        )

        # Open contour whose endpoints are NOT on the axis must stay unclosed and fail preflight
        from creo_mechdog.crosscad.compiler import CrossCADCompilationError

        off_axis = json.loads(json.dumps(open_on_axis))
        off_axis["nodes"][0]["profile"][0]["y1"] = 0.003
        with self.assertRaises(CrossCADCompilationError):
            compile_sw_graph(off_axis)

        # Thin revolve must NOT auto-close
        thin_rev = json.loads(json.dumps(open_on_axis))
        thin_rev["nodes"][1]["thin"] = True
        thin_rev["nodes"][1]["thin_thickness"] = 0.002
        thin_rev["nodes"][1]["thin_type"] = "one_direction"
        with self.assertRaises(CrossCADCompilationError) as caught:
            compile_sw_graph(thin_rev)
        self.assertEqual(caught.exception.code, "CROSSCAD_GAP_REJECTED")
        self.assertNotIn(
            "REVOLVE_AXIS_CLOSURE_ADDED", [w.get("code") for w in caught.exception.warnings]
        )


if __name__ == "__main__":
    unittest.main()
