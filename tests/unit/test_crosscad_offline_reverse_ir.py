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
    summarize_analysis_doc,
    validate_creo_analysis_doc,
    validate_profile,
    verify_analysis_baseline,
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

        full_r = next(n for n in exp.graph["nodes"] if n.get("mode") == "full_round")
        # Creo [s1, s2, replace] -> IR [[s1], [replace], [s2]]
        self.assertEqual(full_r["face_sets"][1][0]["near"], [0.0, 0.0, 0.01])

        arc_r = next(
            n for n in exp.graph["nodes"] if n["type"] == "fillet" and n.get("mode") != "full_round"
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

        intent_blocked = build_creo_analysis_doc(
            _make_plate_raw(), schema_version="crosscad-ir/1.1", require_intent=True
        )
        self.assertIsNone(intent_blocked["payload"]["documents"]["feat235_plate"]["ir"]["graph"])
        self.assertEqual(validate_creo_analysis_doc(intent_blocked)["status"], "analysis_only")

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
                "surfaces": [{"surface_type": "PLANE"}] * 6 + [{"surface_type": "CYLINDER"}],
                "edges": [{}] * 14,
            },
        }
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
        self.assertEqual(full_rnd["mode"], "full_round")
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


if __name__ == "__main__":
    unittest.main()
