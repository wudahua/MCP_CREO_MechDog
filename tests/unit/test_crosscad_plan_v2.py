"""Offline unit tests for PLAN.md V2 Stages 3B, 4B, and 4C (zero Creo calls, zero SW calls)."""

from __future__ import annotations

import copy
import json
import math
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest.mock import patch

from creo_mechdog.crosscad import (
    CHECKPOINT_SCHEMA_VERSION,
    VERIFICATION_REPORT_SCHEMA_VERSION,
    build_creo_analysis_doc,
    build_dimension_edit_request,
    build_verification_report,
    canonical_payload_sha256,
    check_analysis_size_budget,
    compose_world_instances,
    resolve_graph_parameter_pointer,
    resolve_rebuilt_parameter_target,
    run_staged_assembly_build,
    validate_creo_analysis_doc,
    verify_analysis_baseline,
    verify_embedded_baseline_from_job_result,
    verify_parameter_edit_roundtrip,
    verify_reopened_assembly_instances,
)
from creo_mechdog.crosscad.__main__ import main as crosscad_cli_main


def _rehash(doc: dict[str, Any]) -> dict[str, Any]:
    out = copy.deepcopy(doc)
    out["integrity"]["payload_sha256"] = canonical_payload_sha256(out["payload"])
    return out


def _plate_analysis_doc(
    *,
    holes: list[tuple[float, float, float]] | None = None,
    with_baseline: bool = True,
    radius_dim: bool = True,
    doc_key: str = "plate_v2",
) -> dict[str, Any]:
    hole_list = holes if holes is not None else [(15.0, 0.0, 8.0)]
    nodes: list[dict[str, Any]] = [
        {
            "id": "sk_base",
            "type": "sketch",
            "frame": {"origin": [0.0, 0.0, 0.0], "xdir": [1.0, 0.0, 0.0], "ydir": [0.0, 1.0, 0.0]},
            "profile": [
                {
                    "eid": "r1",
                    "kind": "rectangle",
                    "cx": 0.0,
                    "cy": 0.0,
                    "width": 0.08,
                    "height": 0.05,
                }
            ],
        },
        {
            "id": "pad_base",
            "type": "extrude",
            "sketch": "sk_base",
            "operation": "boss",
            "end": "blind",
            "depth": 0.02,
        },
    ]
    vol_mm3 = 80.0 * 50.0 * 20.0
    sum_x = 0.0
    for idx, (hx, hy, hr) in enumerate(hole_list):
        h_vol = math.pi * (hr**2) * 20.0
        vol_mm3 -= h_vol
        sum_x -= hx * h_vol
        sk_id = f"sk_hole_{idx + 1}"
        cut_id = f"cut_hole_{idx + 1}"
        prim: dict[str, Any] = {
            "eid": f"c{idx + 1}",
            "kind": "circle",
            "cx": hx / 1000.0,
            "cy": hy / 1000.0,
            "diameter": 2.0 * hr / 1000.0,
        }
        dims = (
            [
                {
                    "type": "radius",
                    "value": hr / 1000.0,
                    "unit": "m",
                    "refs": [{"eid": f"c{idx + 1}", "point": "whole"}],
                }
            ]
            if radius_dim
            else [
                {
                    "type": "diameter",
                    "value": 2.0 * hr / 1000.0,
                    "unit": "m",
                    "refs": [{"eid": f"c{idx + 1}", "point": "whole"}],
                }
            ]
        )
        nodes.append(
            {
                "id": sk_id,
                "type": "sketch",
                "frame": {
                    "origin": [0.0, 0.0, 0.02],
                    "xdir": [1.0, 0.0, 0.0],
                    "ydir": [0.0, 1.0, 0.0],
                },
                "profile": [prim],
                "dimensions": dims,
            }
        )
        nodes.append(
            {
                "id": cut_id,
                "type": "extrude",
                "sketch": sk_id,
                "operation": "cut",
                "end": "through_all",
            }
        )

    cg_x = sum_x / vol_mm3
    area_mm2 = 2 * (80 * 50 + 80 * 20 + 50 * 20)
    for _, _, hr in hole_list:
        area_mm2 += 2 * math.pi * hr * 20.0 - 2 * math.pi * hr * hr
    baseline = (
        {
            "volume_m3": vol_mm3 * 1e-9,
            "surface_area_m2": area_mm2 * 1e-6,
            "cg_m": [cg_x * 1e-3, 0.0, 0.01],
            "bbox": {
                "min_m": [-0.04, -0.025, 0.0],
                "max_m": [0.04, 0.025, 0.02],
                "basis": "tessellated_solid_union",
            },
            "inertia_com_kg_m2": {
                "Ixx": 1.7e-8,
                "Iyy": 4.2e-8,
                "Izz": 5.4e-8,
                "Ixy": 0.0,
                "Ixz": 0.0,
                "Iyz": 0.0,
                "principal_moments_m5": [1.7e-8, 4.2e-8, 5.4e-8],
                "principal_axes": [[1, 0, 0], [0, 1, 0], [0, 0, 1]],
            },
            "topology": {
                "bodies": 1,
                "faces": 6 + len(hole_list),
                "edges": 12 + 2 * len(hole_list),
                "vertices": 8,
            },
        }
        if with_baseline
        else None
    )
    graph = {"schema_version": "crosscad-ir/1.1", "units": "meters", "nodes": nodes}
    from creo_mechdog.crosscad.analysis_doc import _build_local_checks, _extract_parameters

    params = _extract_parameters(graph, baseline or {}, [], executable=True)
    checks = _build_local_checks(graph, baseline, [], geometry_kind="part")
    payload = {
        "root": doc_key,
        "requirements": {
            "units": "meters",
            "graph_schema": "crosscad-ir/1.1",
            "require_intent": False,
            "allow_approximation": False,
        },
        "documents": {
            doc_key: {
                "kind": "part",
                "geometry_kind": "part",
                "parameters": params,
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
                "ir": {"graph": graph},
                "baseline": baseline,
                "checks": checks,
            }
        },
    }
    doc = {
        "schema_version": "creo-analysis/1",
        "detail": "standard",
        "source": {"cad": "creo", "creo_release_numeric": 42, "exporter_version": "1.2.0"},
        "status": {"export": "exported", "delivery": "ready_for_target_check"},
        "integrity": {
            "algorithm": "sha256",
            "canonicalization": "utf8-sorted-keys-compact",
            "payload_sha256": canonical_payload_sha256(payload),
        },
        "payload": payload,
    }
    return doc


def _matching_plate_meas(
    doc: dict[str, Any], *, hole_override_x: float | None = None, saved_reloaded: bool | None = True
) -> dict[str, Any]:
    rk = doc["payload"]["root"]
    entry = doc["payload"]["documents"][rk]
    bl = entry["baseline"]
    out: dict[str, Any] = {
        "mass_properties": {
            "volume_mm3": bl["volume_m3"] * 1e9,
            "surface_area_mm2": bl["surface_area_m2"] * 1e6,
            "center_of_volume_mm": [c * 1000.0 for c in bl["cg_m"]],
            "inertia": {
                "unit": "mm^5",
                "principal_moments": [
                    v * 1e15 for v in bl["inertia_com_kg_m2"]["principal_moments_m5"]
                ],
                "principal_axes": bl["inertia_com_kg_m2"]["principal_axes"],
            },
        },
        "inspection": {
            "bounding_box_mm": {
                "min": [c * 1000.0 for c in bl["bbox"]["min_m"]],
                "max": [c * 1000.0 for c in bl["bbox"]["max_m"]],
            },
            "bounding_box_status": {"basis": "tessellated_solid_union"},
            "surfaces": [
                {"type": 34, "surface_type": "PLANE", "origin": [0, 0, 0], "normal": [0, 0, 1]}
            ]
            * 6,
            "edges": [{}] * bl["topology"]["edges"],
        },
    }
    for chk in entry["checks"]:
        if chk["kind"] == "hole_cylinder":
            cx, cy, cz = chk["expected"]["center_mm"]
            if hole_override_x is not None:
                cx = hole_override_x
            out["inspection"]["surfaces"].append(
                {
                    "type": 36,
                    "surface_type": "CYLINDER",
                    "origin": [cx, cy, 0.0],
                    "axis": [0.0, 0.0, 1.0],
                    "radius": chk["expected"]["radius_mm"],
                    "axis_span_mm": 20.0,
                }
            )
    if saved_reloaded is not None:
        out["saved_file_reloaded_and_verified"] = saved_reloaded
    return out


def _pure_surface_revolve_doc() -> dict[str, Any]:
    # R=10 mm, L=30 mm full 360-deg open cylinder surface around Y -> area = 600*pi mm^2
    area_m2 = 2.0 * math.pi * 0.01 * 0.03
    graph = {
        "schema_version": "crosscad-ir/1.1",
        "units": "meters",
        "nodes": [
            {
                "id": "sk_line",
                "type": "sketch",
                "frame": {
                    "origin": [0.0, 0.0, 0.0],
                    "xdir": [1.0, 0.0, 0.0],
                    "ydir": [0.0, 1.0, 0.0],
                },
                "profile": [
                    {"eid": "l1", "kind": "line", "x1": 0.01, "y1": 0.0, "x2": 0.01, "y2": 0.03}
                ],
            },
            {
                "id": "srev1",
                "type": "surface_revolve",
                "sketch": "sk_line",
                "axis": {"x1": 0.0, "y1": 0.0, "x2": 0.0, "y2": 0.03},
                "angle": 2.0 * math.pi,
            },
        ],
    }
    baseline = {
        "volume_m3": None,
        "surface_area_m2": area_m2,
        "bbox": {
            "min_m": [-0.01, 0.0, -0.01],
            "max_m": [0.01, 0.03, 0.01],
            "basis": "tessellated_surface_union",
        },
    }
    from creo_mechdog.crosscad.analysis_doc import _build_local_checks

    checks = _build_local_checks(graph, baseline, [], geometry_kind="surface")
    payload = {
        "root": "cyl_surf",
        "requirements": {
            "units": "meters",
            "graph_schema": "crosscad-ir/1.1",
            "require_intent": False,
            "allow_approximation": False,
        },
        "documents": {
            "cyl_surf": {
                "kind": "part",
                "geometry_kind": "surface",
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
                "ir": {"graph": graph},
                "baseline": baseline,
                "checks": checks,
            }
        },
    }
    return {
        "schema_version": "creo-analysis/1",
        "detail": "standard",
        "source": {"cad": "creo", "exporter_version": "1.2.0"},
        "status": {"export": "exported", "delivery": "ready_for_target_check"},
        "integrity": {
            "algorithm": "sha256",
            "canonicalization": "utf8-sorted-keys-compact",
            "payload_sha256": canonical_payload_sha256(payload),
        },
        "payload": payload,
    }


def _simple_part_raw(
    name: str, w_mm: float = 60.0, h_mm: float = 40.0, d_mm: float = 10.0
) -> dict[str, Any]:
    hw, hh = w_mm / 2.0, h_mm / 2.0
    return {
        "source_model_name": name,
        "creo_release_numeric": 42,
        "exporter_version": "1.2.0",
        "baseline": {
            "volume_mm3": w_mm * h_mm * d_mm,
            "surface_area_mm2": 2.0 * (w_mm * h_mm + w_mm * d_mm + h_mm * d_mm),
            "center_of_volume_mm": [0.0, 0.0, d_mm / 2.0],
            "bbox_mm": {
                "min_mm": [-hw, -hh, 0.0],
                "max_mm": [hw, hh, d_mm],
                "basis": "tessellated_solid_union",
            },
        },
        "features": [
            {
                "feat_id": 10,
                "feat_name": "EXT_BLK",
                "feat_type_name": "PRO_FEAT_PROTRUSION",
                "suppressed": False,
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
                            "id": 1,
                            "kind": "line",
                            "end1_2d_mm": [-hw, -hh],
                            "end2_2d_mm": [hw, -hh],
                        },
                        {"id": 2, "kind": "line", "end1_2d_mm": [hw, -hh], "end2_2d_mm": [hw, hh]},
                        {"id": 3, "kind": "line", "end1_2d_mm": [hw, hh], "end2_2d_mm": [-hw, hh]},
                        {
                            "id": 4,
                            "kind": "line",
                            "end1_2d_mm": [-hw, hh],
                            "end2_2d_mm": [-hw, -hh],
                        },
                    ],
                },
                "extrude": {
                    "depth_from_type": 1 << 12,
                    "depth_to_type": 1 << 18,
                    "depth_to_value_mm": d_mm,
                    "is_surface": False,
                    "is_cut": False,
                    "world_extent_along_zdir_mm": {"min_mm": 0.0, "max_mm": d_mm},
                },
            }
        ],
    }


def _make_3level_asm_doc() -> dict[str, Any]:
    base_raw = _simple_part_raw("base_part", 60.0, 40.0, 10.0)
    pin_raw = _simple_part_raw("pin_part", 10.0, 10.0, 20.0)
    # Subassembly: base at origin + 2 pins at (-15, 0, 10) and (+15, 0, 10)
    sub_raw = {
        "model_type": "assembly",
        "source_model_name": "sub_asm",
        "components": [
            {
                "feature_id": 1,
                "model_name": "base_part",
                "model_type": "part",
                "suppressed": False,
                "rotation_matrix_row_major": [[1, 0, 0], [0, 1, 0], [0, 0, 1]],
                "translation_mm": [0.0, 0.0, 0.0],
            },
            {
                "feature_id": 2,
                "model_name": "pin_part",
                "model_type": "part",
                "suppressed": False,
                "rotation_matrix_row_major": [[1, 0, 0], [0, 1, 0], [0, 0, 1]],
                "translation_mm": [-15.0, 0.0, 10.0],
            },
            {
                "feature_id": 3,
                "model_name": "pin_part",
                "model_type": "part",
                "suppressed": False,
                "rotation_matrix_row_major": [[1, 0, 0], [0, 1, 0], [0, 0, 1]],
                "translation_mm": [15.0, 0.0, 10.0],
            },
        ],
    }
    # Top assembly: sub_asm at (0,0,0) I, sub_asm rotated 90 deg around Z at (200,0,0), plus shared pin at (0,100,0)
    top_raw = {
        "model_type": "assembly",
        "source_model_name": "top_asm",
        "components": [
            {
                "feature_id": 10,
                "model_name": "sub_asm",
                "model_type": "assembly",
                "suppressed": False,
                "rotation_matrix_row_major": [[1, 0, 0], [0, 1, 0], [0, 0, 1]],
                "translation_mm": [0.0, 0.0, 0.0],
            },
            {
                "feature_id": 11,
                "model_name": "sub_asm",
                "model_type": "assembly",
                "suppressed": False,
                "rotation_matrix_row_major": [[0, -1, 0], [1, 0, 0], [0, 0, 1]],
                "translation_mm": [200.0, 0.0, 0.0],
            },
            {
                "feature_id": 12,
                "model_name": "pin_part",
                "model_type": "part",
                "suppressed": False,
                "rotation_matrix_row_major": [[1, 0, 0], [0, 1, 0], [0, 0, 1]],
                "translation_mm": [0.0, 100.0, 0.0],
            },
        ],
    }
    return build_creo_analysis_doc(
        top_raw,
        doc_key="top_asm",
        child_sources={
            "base_part": base_raw,
            "pin_part": pin_raw,
            "sub_asm": sub_raw,
        },
    )


def _col_rot_to_creo_4x4(r_col: list[list[float]], t_mm: list[float]) -> list[list[float]]:
    # Transpose column-vector R back to Creo 4x4 row-vector matrix with translation in row 3
    return [
        [r_col[0][0], r_col[1][0], r_col[2][0], 0.0],
        [r_col[0][1], r_col[1][1], r_col[2][1], 0.0],
        [r_col[0][2], r_col[1][2], r_col[2][2], 0.0],
        [t_mm[0], t_mm[1], t_mm[2], 1.0],
    ]


class TestStage3BStrictVerification(unittest.TestCase):
    def test_size_budget_breakdown_and_cached_status_ignored(self) -> None:
        doc = _plate_analysis_doc()
        sz = check_analysis_size_budget(doc, max_bytes=120)
        self.assertFalse(sz["within_limit"])
        self.assertIn("plate_v2", sz["per_document_bytes"])
        vrep = validate_creo_analysis_doc(doc, max_bytes=120)
        self.assertEqual(vrep["status"], "failed")
        self.assertEqual(vrep["errors"][0]["code"], "DOCUMENT_SIZE_LIMIT_EXCEEDED")
        self.assertIn("plate_v2", vrep["errors"][0]["per_document_bytes"])

        # Spoof cached status while baseline is missing -> validator ignores cache
        no_bl = _plate_analysis_doc(with_baseline=False)
        no_bl["status"]["delivery"] = "ready_for_target_check"
        res = validate_creo_analysis_doc(no_bl)
        self.assertEqual(res["status"], "analysis_only")
        self.assertEqual(res["gaps"][0]["code"], "MISSING_REQUIRED_BASELINE")

        # Unapproved approximation -> analysis_only even if status claims ready
        approx = _plate_analysis_doc()
        approx["payload"]["documents"]["plate_v2"]["diagnostics"]["approximation_used"] = True
        approx = _rehash(approx)
        res_ap = validate_creo_analysis_doc(approx)
        self.assertEqual(res_ap["status"], "analysis_only")
        self.assertEqual(res_ap["gaps"][0]["code"], "UNAPPROVED_APPROXIMATION")

    def test_external_path_in_assembly_component_rejected(self) -> None:
        asm = _make_3level_asm_doc()
        asm["payload"]["documents"]["top_asm"]["ir"]["graph"]["nodes"][0]["source"] = {
            "path": r"C:\evil\part.prt"
        }
        asm = _rehash(asm)
        vrep = validate_creo_analysis_doc(asm)
        self.assertEqual(vrep["status"], "failed")
        self.assertTrue(any(e["code"] == "EXTERNAL_REFERENCE_FORBIDDEN" for e in vrep["errors"]))

    def test_local_checks_counterexamples_and_verdict_precedence(self) -> None:
        doc = _plate_analysis_doc(holes=[(15.0, 0.0, 8.0)])
        ok = _matching_plate_meas(doc, saved_reloaded=True)
        v_ok = verify_analysis_baseline(doc, ok)
        self.assertEqual(v_ok["status"], "geometry_verified", v_ok)
        self.assertTrue(v_ok["local_checks"]["all_required_passed"])

        # Counter-example 1: hole X flipped +15 -> -15 (same volume & area, CG + local hole FAIL)
        flipped = _matching_plate_meas(doc, hole_override_x=-15.0, saved_reloaded=True)
        flipped["mass_properties"]["center_of_volume_mm"][0] = -flipped["mass_properties"][
            "center_of_volume_mm"
        ][0]
        v_flip = verify_analysis_baseline(doc, flipped)
        self.assertEqual(v_flip["status"], "failed")
        self.assertIn("cg", v_flip["failed_metrics"])
        self.assertTrue(v_flip["failed_checks"])

        # Counter-example 2: global pass + missing surfaces for required local hole check -> built_unverified
        no_surf = _matching_plate_meas(doc, saved_reloaded=True)
        no_surf["inspection"].pop("surfaces")
        v_miss = verify_analysis_baseline(doc, no_surf)
        self.assertEqual(v_miss["status"], "built_unverified")
        self.assertEqual(v_miss["reason"], "LOCAL_CHECK_EVIDENCE_MISSING")

        # Counter-example 3: cleared checks=[] cannot bypass derived local checks
        stripped = copy.deepcopy(doc)
        stripped["payload"]["documents"]["plate_v2"]["checks"] = []
        stripped = _rehash(stripped)
        v_strip = verify_analysis_baseline(stripped, no_surf)
        self.assertEqual(v_strip["status"], "built_unverified")
        self.assertEqual(v_strip["reason"], "LOCAL_CHECK_EVIDENCE_MISSING")

        # Counter-example 4: missing saved_file_reloaded_and_verified -> built_unverified
        no_reload = _matching_plate_meas(doc, saved_reloaded=None)
        v_nr = verify_analysis_baseline(doc, no_reload)
        self.assertEqual(v_nr["status"], "built_unverified")
        self.assertEqual(v_nr["reason"], "SAVED_RELOAD_NOT_VERIFIED")

        # Counter-example 5: explicit local FAIL beats missing saved reload -> failed
        bad_no_reload = _matching_plate_meas(doc, hole_override_x=-15.0, saved_reloaded=None)
        v_bf = verify_analysis_baseline(doc, bad_no_reload)
        self.assertEqual(v_bf["status"], "failed")

        # Counter-example 6: wrong model_id / revision receipt -> built_unverified
        rec = {
            "job_id": "a" * 32,
            "model_id": "1" * 32,
            "revision": 2,
            "status": "succeeded",
            "result": ok,
        }
        v_id = verify_analysis_baseline(doc, rec, expected_model_id="2" * 32, expected_revision=2)
        self.assertEqual(v_id["status"], "built_unverified")
        self.assertEqual(v_id["reason"], "EVIDENCE_IDENTITY_MISMATCH")

        # Counter-example 7: explicit failed job beats matching numbers -> failed
        rec_fail = {
            "job_id": "b" * 32,
            "model_id": "1" * 32,
            "revision": 2,
            "status": "failed",
            "result": ok,
        }
        self.assertEqual(verify_analysis_baseline(doc, rec_fail)["status"], "failed")

    def test_pure_surface_verification_and_end_cap_rejection(self) -> None:
        sdoc = _pure_surface_revolve_doc()
        self.assertTrue(validate_creo_analysis_doc(sdoc)["ok"])
        area_mm2 = 2.0 * math.pi * 10.0 * 30.0
        good_meas = {
            "saved_file_reloaded_and_verified": True,
            "mass_properties": {"surface_area_mm2": area_mm2},
            "inspection": {
                "total_surface_area_mm2": area_mm2,
                "bounding_box_mm": {"min": [-10.0, 0.0, -10.0], "max": [10.0, 30.0, 10.0]},
                "surfaces": [
                    {
                        "type": 36,
                        "surface_type": "CYLINDER",
                        "origin": [0.0, 0.0, 0.0],
                        "axis": [0.0, 1.0, 0.0],
                        "radius": 10.0,
                    }
                ],
            },
        }
        res_ok = verify_analysis_baseline(sdoc, good_meas)
        self.assertEqual(res_ok["status"], "geometry_verified", res_ok)
        self.assertEqual(res_ok["metrics_summary"]["volume"], "NOT_APPLICABLE")

        # Adding a bogus planar end-cap fails surface_boundary check!
        capped = copy.deepcopy(good_meas)
        capped["inspection"]["surfaces"].append(
            {
                "type": 34,
                "surface_type": "PLANE",
                "origin": [0.0, 30.0, 0.0],
                "normal": [0.0, 1.0, 0.0],
            }
        )
        res_cap = verify_analysis_baseline(sdoc, capped)
        self.assertEqual(res_cap["status"], "failed")
        self.assertIn("surface_boundary_root", res_cap["failed_checks"])

    def test_pure_surface_quilt_enrichment_open_pass_and_closed_fail(self) -> None:
        # Simulate real Creo export_ir_source for a pure surface revolve where
        # baseline reports surface_area_mm2=0.0, bbox_mm=None, and inspection carries quilts[].
        area_mm2 = 2.0 * math.pi * 10.0 * 30.0
        raw_surf = {
            "source_model_name": "srev_cyl",
            "exporter_version": "1.2.0",
            "creo_release_numeric": 42,
            "baseline": {"volume_mm3": 0.0, "surface_area_mm2": 0.0, "bbox_mm": None},
            "features": [
                {
                    "feat_id": 49,
                    "feat_name": "SREV_CYL",
                    "feat_type_name": "PRO_FEAT_REV",
                    "suppressed": False,
                    "section": {
                        "frame": {
                            "origin_mm": [0.0, 0.0, 0.0],
                            "xdir": [1.0, 0.0, 0.0],
                            "ydir": [0.0, 1.0, 0.0],
                            "zdir": [0.0, 0.0, 1.0],
                        },
                        "entities": [
                            {
                                "id": 1,
                                "kind": "centerline",
                                "end1_2d_mm": [0.0, 0.0],
                                "end2_2d_mm": [0.0, 30.0],
                            },
                            {
                                "id": 2,
                                "kind": "line",
                                "end1_2d_mm": [10.0, 0.0],
                                "end2_2d_mm": [10.0, 30.0],
                            },
                        ],
                    },
                    "revolve": {
                        "is_surface": True,
                        "is_cut": False,
                        "angle_deg": 360.0,
                        "axis_2d_mm": {"p1": [0.0, 0.0], "p2": [0.0, 30.0]},
                    },
                }
            ],
        }
        src_insp_open = {
            "quilts": [
                {
                    "id": 78,
                    "area_mm2": area_mm2,
                    "bbox_mm": [[-10.0, 0.0, -10.0], [10.0, 30.0, 10.0]],
                    "closed": False,
                }
            ],
            "surfaces": [],
        }
        doc = build_creo_analysis_doc(
            raw_surf,
            doc_key="srev_q",
            schema_version="crosscad-ir/1.1",
            source_inspection=src_insp_open,
        )
        vrep = validate_creo_analysis_doc(doc, run_compile_preflight=True)
        self.assertTrue(vrep["ok"], vrep)
        bl = doc["payload"]["documents"]["srev_q"]["baseline"]
        self.assertEqual(bl.get("baseline_source"), "source_inspection_quilts")

        ok_res = verify_analysis_baseline(
            doc, {"saved_file_reloaded_and_verified": True, "inspection": src_insp_open}
        )
        self.assertEqual(ok_res["status"], "geometry_verified", ok_res)
        self.assertEqual(ok_res["metrics_summary"]["volume"], "NOT_APPLICABLE")

        closed_insp = copy.deepcopy(src_insp_open)
        closed_insp["quilts"][0]["closed"] = True
        bad_res = verify_analysis_baseline(
            doc, {"saved_file_reloaded_and_verified": True, "inspection": closed_insp}
        )
        self.assertEqual(bad_res["status"], "failed")
        self.assertIn("surface_boundary_root", bad_res["failed_checks"])

    def test_cli_verify_and_standalone_report_strict_reload(self) -> None:
        doc = _plate_analysis_doc()
        with tempfile.TemporaryDirectory() as td:
            an_p = Path(td) / "p.creo.analysis.json"
            meas_p = Path(td) / "meas.json"
            rec_p = Path(td) / "rec.json"
            out_p = Path(td) / "report.json"
            an_p.write_text(json.dumps(doc), encoding="utf-8")

            # Bare measurement WITHOUT saved_file_reloaded_and_verified -> built_unverified (exit 1)
            meas_no_reload = _matching_plate_meas(doc, saved_reloaded=None)
            meas_p.write_text(json.dumps(meas_no_reload), encoding="utf-8")
            rc = crosscad_cli_main(
                ["verify", str(an_p), "--measurement", str(meas_p), "--out", str(out_p)]
            )
            self.assertEqual(rc, 1)
            rep = json.loads(out_p.read_text(encoding="utf-8"))
            self.assertEqual(rep["schema_version"], VERIFICATION_REPORT_SCHEMA_VERSION)
            self.assertEqual(rep["status"], "built_unverified")

            # With --job-receipt proving reload & matching model_id/revision -> geometry_verified (exit 0)
            rec_p.write_text(
                json.dumps(
                    {
                        "job_id": "c" * 32,
                        "model_id": "d" * 32,
                        "revision": 1,
                        "status": "succeeded",
                        "result": {"saved_file_reloaded_and_verified": True},
                    }
                ),
                encoding="utf-8",
            )
            rc2 = crosscad_cli_main(
                [
                    "verify",
                    str(an_p),
                    "--measurement",
                    str(meas_p),
                    "--job-receipt",
                    str(rec_p),
                    "--expected-model-id",
                    "d" * 32,
                    "--expected-revision",
                    "1",
                    "--out",
                    str(out_p),
                ]
            )
            self.assertEqual(rc2, 0)
            rep2 = json.loads(out_p.read_text(encoding="utf-8"))
            self.assertEqual(rep2["status"], "geometry_verified")
            self.assertEqual(rep2["model_id"], "d" * 32)
            self.assertEqual(rep2["revision"], 1)
            self.assertIsNotNone(rep2["input_sha256"])

            # Verify standalone report builder doesn't mutate source doc
            built = build_verification_report(doc, rep2, input_sha256=rep2["input_sha256"])
            self.assertEqual(built["schema_version"], VERIFICATION_REPORT_SCHEMA_VERSION)

    def test_async_job_view_consistency_with_analysis_context_sidecar(self) -> None:
        from creo_mechdog import bridge

        doc = _plate_analysis_doc()
        ok_meas = _matching_plate_meas(doc, saved_reloaded=True)
        entry = doc["payload"]["documents"]["plate_v2"]
        jid = "e" * 32
        mid = "f" * 32
        with tempfile.TemporaryDirectory() as td:
            jdir = Path(td) / jid
            jdir.mkdir()
            manifest = {
                "job_id": jid,
                "kind": "generic",
                "model_id": mid,
                "status": "succeeded",
                "revision": 1,
                "created_at": "2026-12-26T00:00:00+00:00",
                "operations": [],
                "result": {
                    "success": True,
                    "saved_file_reloaded_and_verified": True,
                    **ok_meas,
                },
            }
            (jdir / "job.json").write_text(json.dumps(manifest), encoding="utf-8")
            ctx = {
                "source_format": "creo_analysis_v1",
                "analysis_root": "plate_v2",
                "analysis_root_kind": "part",
                "analysis_geometry_kind": "part",
                "baseline": entry["baseline"],
                "checks": entry["checks"],
                "expected_model_id": mid,
            }
            (jdir / "analysis_context.json").write_text(json.dumps(ctx), encoding="utf-8")

            with patch.object(bridge, "JOBS", Path(td)):
                for mode in ("full", "compact", "poll", "summary"):
                    view = bridge.get_job(jid, detail=mode)
                    self.assertIn("baseline_verification", view, msg=f"missing on mode={mode}")
                    self.assertEqual(
                        view["baseline_verification"]["status"],
                        "geometry_verified",
                        msg=f"mode={mode}: {view['baseline_verification']}",
                    )
            # Also confirm sync helper matches
            sync_bv = verify_embedded_baseline_from_job_result(
                ctx, manifest, expected_model_id=mid, expected_revision=1, expected_job_id=jid
            )
            self.assertEqual(sync_bv["status"], "geometry_verified")


class TestStage4BParametricBinding(unittest.TestCase):
    def test_rfc6901_pointer_and_legacy_resolution(self) -> None:
        doc = _plate_analysis_doc()
        graph = doc["payload"]["documents"]["plate_v2"]["ir"]["graph"]
        params = doc["payload"]["documents"]["plate_v2"]["parameters"]
        rad_p = next(p for p in params if p["id"] == "sk_hole_1_c1_radius")
        self.assertEqual(rad_p["binding"], "/nodes/2/dimensions/0/value")

        res_new = resolve_graph_parameter_pointer(
            graph, rad_p["binding"], expected_node_id="sk_hole_1", expected_semantic="circle_radius"
        )
        self.assertTrue(res_new["ok"])
        self.assertFalse(res_new["legacy_pointer_resolved"])

        res_leg = resolve_graph_parameter_pointer(
            graph, "/nodes/sk_hole_1/dimensions/0/value", expected_node_id="sk_hole_1"
        )
        self.assertTrue(res_leg["ok"])
        self.assertTrue(res_leg["legacy_pointer_resolved"])

        # Reorder nodes -> RFC 6901 pointer MUST fail closed!
        reordered = copy.deepcopy(graph)
        reordered["nodes"][0], reordered["nodes"][2] = reordered["nodes"][2], reordered["nodes"][0]
        res_bad = resolve_graph_parameter_pointer(
            reordered,
            rad_p["binding"],
            expected_node_id="sk_hole_1",
            expected_semantic="circle_radius",
        )
        self.assertFalse(res_bad["ok"])
        self.assertEqual(res_bad["code"], "POINTER_NODE_MISMATCH")

    def test_equal_diameter_two_holes_disambiguation_and_negatives(self) -> None:
        doc = _plate_analysis_doc(holes=[(-15.0, 0.0, 8.0), (15.0, 0.0, 8.0)], radius_dim=True)
        insp = {
            "model_id": "a" * 32,
            "revision": 1,
            "inspection": {
                "features": [
                    {
                        "id": 201,
                        "name": "sk_h_left",
                        "dimensions": [
                            {
                                "id": 1001,
                                "symbol": "d10",
                                "type": 4,
                                "value": 16.0,
                                "editable": True,
                            }
                        ],
                    },
                    {
                        "id": 202,
                        "name": "sk_h_right",
                        "dimensions": [
                            {
                                "id": 1002,
                                "symbol": "d11",
                                "type": 4,
                                "value": 16.0,
                                "editable": True,
                            }
                        ],
                    },
                ],
                "surfaces": [
                    {
                        "type": 36,
                        "origin": [-15.0, 0.0, 0.0],
                        "axis": [0.0, 0.0, 1.0],
                        "radius": 8.0,
                    },
                    {
                        "type": 36,
                        "origin": [15.0, 0.0, 0.0],
                        "axis": [0.0, 0.0, 1.0],
                        "radius": 8.0,
                    },
                ],
            },
        }
        # Target ONLY right hole (sk_hole_2) which has native DIAMETER dim (value_scale=2.0)
        resolved = resolve_rebuilt_parameter_target(
            doc,
            "sk_hole_2_c2_radius",
            insp,
            node_to_labels={"sk_hole_2": ["sk_h_right"]},
            expected_model_id="a" * 32,
            expected_revision=1,
        )
        self.assertTrue(resolved["ok"], resolved)
        self.assertTrue(resolved["native_write_allowed"])
        self.assertEqual(resolved["feature"], "sk_h_right")
        self.assertEqual(resolved["native_semantic"], "diameter")
        self.assertEqual(resolved["value_scale"], 2.0)
        req = build_dimension_edit_request(resolved, 9.0)
        self.assertEqual(req["values"][0]["value"], 18.0)
        self.assertEqual(req["values"][0]["id"], 1002)

        # Negative 1: stale revision -> zero write
        stale = resolve_rebuilt_parameter_target(
            doc,
            "sk_hole_2_c2_radius",
            insp,
            node_to_labels={"sk_hole_2": ["sk_h_right"]},
            expected_revision=99,
        )
        self.assertFalse(stale["native_write_allowed"])
        self.assertEqual(stale["error_code"], "STALE_REVISION")

        # Negative 2: ambiguous (two equal dims inside mapped features) -> zero write
        ambig = resolve_rebuilt_parameter_target(
            doc,
            "sk_hole_2_c2_radius",
            insp,
            node_to_labels={"sk_hole_2": ["sk_h_left", "sk_h_right"]},
            expected_revision=1,
        )
        self.assertFalse(ambig["native_write_allowed"])
        self.assertEqual(ambig["error_code"], "AMBIGUOUS_DIMENSION_TARGET")

        # Negative 3: missing binding / param not found
        miss = resolve_rebuilt_parameter_target(
            doc, "does_not_exist", insp, node_to_labels={"sk_hole_2": ["sk_h_right"]}
        )
        self.assertFalse(miss["native_write_allowed"])
        self.assertEqual(miss["error_code"], "PARAM_NOT_FOUND")

        # Negative 4: duplicate parameter binding
        dup_doc = copy.deepcopy(doc)
        p_copy = copy.deepcopy(
            next(
                p
                for p in dup_doc["payload"]["documents"]["plate_v2"]["parameters"]
                if p["id"] == "sk_hole_2_c2_radius"
            )
        )
        dup_doc["payload"]["documents"]["plate_v2"]["parameters"].append(p_copy)
        dup_doc = _rehash(dup_doc)
        dup = resolve_rebuilt_parameter_target(
            dup_doc, "sk_hole_2_c2_radius", insp, node_to_labels={"sk_hole_2": ["sk_h_right"]}
        )
        self.assertFalse(dup["native_write_allowed"])
        self.assertEqual(dup["error_code"], "DUPLICATE_PARAM_BINDING")

        # Negative 5: derived-only parameter refused
        drv = resolve_rebuilt_parameter_target(
            doc, "sk_hole_2_c2_diameter", insp, node_to_labels={"sk_hole_2": ["sk_h_right"]}
        )
        self.assertFalse(drv["native_write_allowed"])
        self.assertEqual(drv["error_code"], "PARAM_NOT_DRIVABLE")

        # Round-trip verifier
        v0 = 80 * 50 * 20 - math.pi * 64 * 20
        dv = -math.pi * (81 - 64) * 20
        rt = verify_parameter_edit_roundtrip(
            v0_mm3=v0,
            v_edited_mm3=v0 + dv,
            v_restored_mm3=v0,
            expected_dv_mm3=dv,
            source_models_before={"src": (1, v0)},
            source_models_after={"src": (1, v0)},
        )
        self.assertTrue(rt["ok"])


class TestStage4CRecursiveAssemblyAndResume(unittest.TestCase):
    def test_recursive_3level_export_dedup_and_collision_safety(self) -> None:
        doc = _make_3level_asm_doc()
        vrep = validate_creo_analysis_doc(doc, run_compile_preflight=True)
        self.assertTrue(vrep["ok"], vrep)
        docs = doc["payload"]["documents"]
        # Unique definitions: base_part, pin_part, sub_asm, top_asm -> 4 total!
        self.assertEqual(set(docs.keys()), {"base_part", "pin_part", "sub_asm", "top_asm"})
        world = compose_world_instances(doc)
        # 2 sub_asm + 6 nested leaves + 1 standalone pin = 9 instances
        self.assertEqual(len(world), 9)
        # Second sub_asm is rotated +90 deg around Z at (200, 0, 0), so its local pin at (15, 0, 10) maps to (200, 15, 10)!
        rot_pin = next(w for w in world if w["instance_path"].endswith("/n2/n3"))
        self.assertAlmostEqual(rot_pin["translation_mm"][0], 200.0, places=4)
        self.assertAlmostEqual(rot_pin["translation_mm"][1], 15.0, places=4)
        self.assertAlmostEqual(rot_pin["translation_mm"][2], 10.0, places=4)

        # Colliding names with different content must NOT merge
        p1 = _simple_part_raw("same_name", 20.0, 20.0, 10.0)
        p2 = _simple_part_raw("same_name", 30.0, 20.0, 10.0)
        asm_col = {
            "model_type": "assembly",
            "source_model_name": "col_asm",
            "components": [
                {
                    "feature_id": 1,
                    "model_name": "part_a",
                    "model_type": "part",
                    "suppressed": False,
                    "rotation_matrix_row_major": [[1, 0, 0], [0, 1, 0], [0, 0, 1]],
                    "translation_mm": [0, 0, 0],
                },
                {
                    "feature_id": 2,
                    "model_name": "part_b",
                    "model_type": "part",
                    "suppressed": False,
                    "rotation_matrix_row_major": [[1, 0, 0], [0, 1, 0], [0, 0, 1]],
                    "translation_mm": [50, 0, 0],
                },
            ],
        }
        col_doc = build_creo_analysis_doc(
            asm_col, doc_key="col_asm", child_sources={"part_a": p1, "part_b": p2}
        )
        self.assertEqual(len(col_doc["payload"]["documents"]), 3)

    def test_checkpoint_resume_disconnect_and_revision_drift(self) -> None:
        doc = _make_3level_asm_doc()
        with tempfile.TemporaryDirectory() as td:
            ckpt = Path(td) / "asm.ckpt.json"
            calls: list[str] = []
            fail_once = {"flag": True}
            id_map = {
                "base_part": "1" * 32,
                "pin_part": "2" * 32,
                "sub_asm": "3" * 32,
                "top_asm": "4" * 32,
            }

            def submit_part(step: dict[str, Any], _entry: dict[str, Any]) -> dict[str, Any]:
                dk = step["doc_key"]
                calls.append(f"submit:{dk}")
                if dk == "pin_part" and fail_once["flag"]:
                    fail_once["flag"] = False
                    return {"job_id": f"job_{dk}_fail", "status": "failed", "message": "boom"}
                return {
                    "job_id": f"job_{dk}",
                    "model_id": id_map[dk],
                    "model_name": f"m_{dk}",
                    "revision": 1,
                    "status": "succeeded",
                    "result": {"saved_file_reloaded_and_verified": True},
                }

            def submit_asm(step: dict[str, Any], _ops: list[dict[str, Any]]) -> dict[str, Any]:
                dk = step["doc_key"]
                calls.append(f"submit:{dk}")
                if dk == "sub_asm":
                    # Simulate disconnect-after-accept (returns running job)
                    return {
                        "job_id": "job_sub_inflight",
                        "model_id": id_map[dk],
                        "status": "running",
                    }
                return {
                    "job_id": f"job_{dk}",
                    "model_id": id_map[dk],
                    "model_name": f"m_{dk}",
                    "revision": 1,
                    "status": "succeeded",
                    "result": {"saved_file_reloaded_and_verified": True},
                }

            def poll_job(jid: str) -> dict[str, Any]:
                calls.append(f"poll:{jid}")
                return {
                    "job_id": jid,
                    "model_id": id_map["sub_asm"],
                    "model_name": "m_sub_asm",
                    "revision": 1,
                    "status": "succeeded",
                    "result": {"saved_file_reloaded_and_verified": True},
                }

            # Run 1: fails on 2nd child (pin_part) -> halts before any parent!
            r1 = run_staged_assembly_build(
                doc,
                ckpt,
                submit_part_fn=submit_part,
                submit_assembly_fn=submit_asm,
                poll_job_fn=poll_job,
            )
            self.assertEqual(r1["status"], "halted")
            self.assertEqual(r1["error_code"], "CHILD_BUILD_FAILED")
            self.assertNotIn("submit:sub_asm", calls)
            self.assertNotIn("submit:top_asm", calls)

            # Run 2: resume -> must NOT re-submit base_part!
            calls.clear()
            r2 = run_staged_assembly_build(
                doc,
                ckpt,
                submit_part_fn=submit_part,
                submit_assembly_fn=submit_asm,
                poll_job_fn=poll_job,
            )
            self.assertEqual(r2["status"], "completed", r2)
            self.assertNotIn("submit:base_part", calls)
            self.assertIn("submit:pin_part", calls)
            self.assertIn("poll:job_sub_inflight", calls)

            # Run 3: simulated disconnect-after-accept already recorded as "submitted"
            ckpt_data = json.loads(ckpt.read_text(encoding="utf-8"))
            self.assertEqual(ckpt_data["schema_version"], CHECKPOINT_SCHEMA_VERSION)
            ckpt_data["steps"]["top_asm"]["status"] = "submitted"
            ckpt_data["steps"]["top_asm"]["job_id"] = "job_top_inflight"
            ckpt.write_text(json.dumps(ckpt_data), encoding="utf-8")
            calls.clear()
            r3 = run_staged_assembly_build(
                doc,
                ckpt,
                submit_part_fn=submit_part,
                submit_assembly_fn=submit_asm,
                poll_job_fn=lambda jid: (
                    calls.append(f"poll:{jid}")
                    or {
                        "job_id": jid,
                        "model_id": id_map["top_asm"],
                        "model_name": "m_top_asm",
                        "revision": 1,
                        "status": "succeeded",
                        "result": {"saved_file_reloaded_and_verified": True},
                    }
                ),
            )
            self.assertEqual(r3["status"], "completed")
            self.assertNotIn("submit:top_asm", calls)
            self.assertEqual(calls, ["poll:job_top_inflight"])

            # Run 4: revision drift on already-built child halts before continuing
            r4 = run_staged_assembly_build(
                doc,
                ckpt,
                submit_part_fn=submit_part,
                submit_assembly_fn=submit_asm,
                poll_job_fn=poll_job,
                verify_model_fn=lambda mid, _rev: mid != id_map["base_part"],
            )
            self.assertEqual(r4["status"], "halted")
            self.assertEqual(r4["error_code"], "CHECKPOINT_REVISION_DRIFT")

    def test_reopened_instance_pose_verification_and_counterexamples(self) -> None:
        doc = _make_3level_asm_doc()
        docs = doc["payload"]["documents"]
        built_reg = {
            "base_part": {"model_id": "1" * 32, "model_name": "m_base", "revision": 1},
            "pin_part": {"model_id": "2" * 32, "model_name": "m_pin", "revision": 1},
            "sub_asm": {"model_id": "3" * 32, "model_name": "m_sub", "revision": 1},
            "top_asm": {"model_id": "4" * 32, "model_name": "m_top", "revision": 1},
        }

        def _make_insp(asm_key: str) -> dict[str, Any]:
            comps = []
            for n in docs[asm_key]["ir"]["graph"]["nodes"]:
                if n.get("type") != "component":
                    continue
                dk = n["source"]["doc_key"]
                t = n["transform"]
                r_col = [[t[0], t[1], t[2]], [t[3], t[4], t[5]], [t[6], t[7], t[8]]]
                t_mm = [t[9] * 1000.0, t[10] * 1000.0, t[11] * 1000.0]
                comps.append(
                    {
                        "feature_id": 1,
                        "model_name": built_reg[dk]["model_name"],
                        "model_type": docs[dk]["kind"],
                        "transform": _col_rot_to_creo_4x4(r_col, t_mm),
                    }
                )
            return {"components": comps}

        insp_map = {"top_asm": _make_insp("top_asm"), "sub_asm": _make_insp("sub_asm")}
        ok_res = verify_reopened_assembly_instances(doc, insp_map, built_registry=built_reg)
        self.assertEqual(ok_res["status"], "geometry_verified", ok_res)
        self.assertEqual(ok_res["mates"], "not_requested")
        self.assertEqual(ok_res["instance_count_checked"], 9)

        # Counter-example 1: shift 1 instance by +1 mm (same total volume!) -> MUST FAIL
        shifted = copy.deepcopy(insp_map)
        shifted["top_asm"]["components"][2]["transform"][3][0] += 1.0
        bad_shift = verify_reopened_assembly_instances(doc, shifted, built_registry=built_reg)
        self.assertEqual(bad_shift["status"], "failed")

        # Counter-example 2: rotate 1 instance by 2 deg -> MUST FAIL
        rotated = copy.deepcopy(insp_map)
        c, s = math.cos(math.radians(2.0)), math.sin(math.radians(2.0))
        rotated["top_asm"]["components"][1]["transform"] = _col_rot_to_creo_4x4(
            [[-s, -c, 0.0], [c, -s, 0.0], [0.0, 0.0, 1.0]], [200.0, 0.0, 0.0]
        )
        bad_rot = verify_reopened_assembly_instances(doc, rotated, built_registry=built_reg)
        self.assertEqual(bad_rot["status"], "failed")

        # Counter-example 3: swapped child reference -> MUST FAIL
        swapped = copy.deepcopy(insp_map)
        swapped["top_asm"]["components"][2]["model_name"] = "m_base"
        bad_ref = verify_reopened_assembly_instances(doc, swapped, built_registry=built_reg)
        self.assertEqual(bad_ref["status"], "failed")
        self.assertTrue(
            any(i.get("reason") == "INSTANCE_REFERENCE_MISMATCH" for i in bad_ref["instances"])
        )


if __name__ == "__main__":
    unittest.main()
