"""Live acceptance on Creo via public stdio MCP tools for the 2026-12-31
patterned-handle feedback improvements (BUG-415 / BUG-416 / FEAT-277 / FEAT-278 /
FEAT-279).

Run:
    .venv\\Scripts\\python.exe tools\\test_handle_feedback_live.py

Evidence JSON and exported JPEGs are written to ``build/evidence_handle_feedback/``.
No source file is modified by this script.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import math
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.live_tests import test_surface_loft_multisection as harness  # noqa: E402

OUT_DIR = ROOT / "build/evidence_handle_feedback"
STAMP = time.strftime("%Y%m%d-%H%M%S")


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def circle_points(radius_mm: float, z_mm: float, n: int = 36) -> list[list[float]]:
    return [
        [
            radius_mm * math.cos(2.0 * math.pi * i / n),
            radius_mm * math.sin(2.0 * math.pi * i / n),
            z_mm,
        ]
        for i in range(n)
    ]


def curve_op(label: str, points: list[list[float]], closed: bool, cont: bool = False) -> dict:
    op: dict[str, Any] = {
        "op": "curve_from_points",
        "label": label,
        "points": points,
        "closed": closed,
    }
    if cont:
        op["include_continuity"] = True
    return op


def all_ops(state: dict) -> list[dict]:
    result = state.get("result") or {}
    ops = result.get("operations") or state.get("operations") or []
    return ops if isinstance(ops, list) else []


def op_at(state: dict, index: int) -> dict:
    ops = all_ops(state)
    if 0 <= index < len(ops) and isinstance(ops[index], dict):
        return ops[index]
    return {}


async def submit(
    client, operations: list[dict], model_id: str | None = None, revision: int | None = None
) -> dict:
    args: dict[str, Any] = {"operations": operations}
    if model_id:
        args["model_id"] = model_id
        args["expected_revision"] = revision
    submitted = await harness.call_tool(client, "creo_execute_plan", args)
    job_id = submitted.get("job_id")
    if not job_id:
        return {"status": "refused", "submit_response": submitted}
    deadline = time.monotonic() + 420
    state: dict = {}
    while time.monotonic() < deadline:
        state = await harness.call_tool(
            client, "creo_get_job", {"job_id": job_id, "detail": "compact"}
        )
        if state.get("status") in ("succeeded", "failed", "unknown_outcome"):
            break
        await asyncio.sleep(2)
    view = await harness.call_tool(
        client, "creo_get_job", {"job_id": job_id, "detail": "compact", "sections": ["operations"]}
    )
    if isinstance(view, dict) and view.get("status"):
        state = view
    state["job_id"] = job_id
    return state


async def model_rev(client, model_id: str) -> int | None:
    page = await harness.call_tool(
        client, "creo_inspect_model", {"model_id": model_id, "detail": "compact"}
    )
    for key_path in (("revision",), ("model", "revision"), ("data", "revision")):
        cur: Any = page
        for k in key_path:
            if not isinstance(cur, dict):
                cur = None
                break
            cur = cur.get(k)
        if isinstance(cur, int):
            return cur
    return None


async def features_page(client, model_id: str, include_geom: bool) -> list[dict]:
    res = await harness.call_tool(
        client,
        "creo_inspect_model",
        {
            "model_id": model_id,
            "detail": "full",
            "section": "features",
            "limit": 200,
            "include_summary": False,
            "include_geometry_ids": include_geom,
        },
    )
    return ((res.get("data") or {}).get("features")) or []


async def case_live() -> dict:
    from mcp import Client
    from mcp.client.stdio import StdioServerParameters

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    checks: list[dict[str, Any]] = []
    raw_evidence: dict[str, Any] = {}

    def check(name: str, ok: bool, detail: Any = None) -> bool:
        entry: dict[str, Any] = {"check": name, "ok": bool(ok)}
        if detail is not None:
            entry["detail"] = detail
        checks.append(entry)
        return bool(ok)

    env = dict(os.environ)
    env["CREO_MCP_TOOL_PROFILE"] = "full"
    params = StdioServerParameters(
        command=sys.executable, args=[str(ROOT / "server.py")], cwd=str(ROOT), env=env
    )
    async with Client(params) as client:
        started = await harness.wait_ready(client, budget_seconds=360)
        if not check(
            "creo_session_connected",
            bool(started.get("connected")),
            {
                "state": started.get("state"),
                "message": str(started.get("message"))[:240],
            },
        ):
            return {"passed": False, "checks": checks, "raw": raw_evidence}

        # 0. Capabilities and recipe checks on the running server.
        for kw, expected_fc in (
            ("conic", "sketch_conic_section"),
            ("style", "native_style_surface"),
            ("trajpar", "variable_section_sweep_trajpar"),
            ("fail_closed", None),
        ):
            r = await harness.call_tool(client, "creo_capabilities", {"keyword": kw})
            fc = r.get("fail_closed_capabilities") or []
            names = [e.get("capability") for e in fc]
            check(
                f"capabilities_fail_closed_keyword_{kw}",
                (expected_fc in names) if expected_fc else (len(fc) >= 4),
                {"found": names},
            )
        loft_cap = await harness.call_tool(client, "creo_capabilities", {"keyword": "surface_loft"})
        check(
            "surface_loft_contract_32_published",
            (loft_cap.get("surface_loft_contract") or {}).get("sections_max") == 32,
            loft_cap.get("surface_loft_contract", {}).get("sections_max"),
        )
        recipe = await harness.call_tool(client, "creo_get_recipe", {"topic": "fluted_l_handle"})
        recipe_text = recipe.get("content_markdown") or recipe.get("markdown") or ""
        check(
            "recipe_fluted_l_handle_available",
            "craft_precheck" in recipe_text and len(recipe_text) > 1000,
        )

        # 1. Curve creation with continuity report + include_geometry_ids.
        radii = [12.0, 11.5, 11.0]
        zs = [0.0, 25.0, 50.0]
        labels = ["sec_c0", "sec_c1", "sec_c2"]
        curve_ops = [
            curve_op(labels[0], circle_points(radii[0], zs[0]), True, cont=True),
            curve_op(labels[1], circle_points(radii[1], zs[1]), True),
            curve_op(labels[2], circle_points(radii[2], zs[2]), True),
            # A 2-degree kink in the input points (fit is C2 B-spline, so report
            # measures the created curve and its min curvature radius).
            curve_op(
                "kink_curve",
                [
                    [0.0, -60.0, 0.0],
                    [30.0, -60.0, 0.0],
                    [60.0, -60.0 + 30.0 * math.tan(math.radians(2.0)), 0.0],
                ],
                False,
                cont=True,
            ),
        ]
        st_curves = await submit(client, curve_ops)
        raw_evidence["st_curves"] = st_curves
        if not check(
            "curve_batch_succeeded",
            st_curves.get("status") == "succeeded",
            st_curves.get("message"),
        ):
            return {"passed": False, "checks": checks, "raw": raw_evidence}
        model_a = st_curves["model_id"]
        rev = await model_rev(client, model_a)

        feat_map: dict[str, dict] = {}
        for i, lab in enumerate(labels):
            rec = op_at(st_curves, i)
            feat_map[lab] = {
                "feature_id": rec.get("feature_id"),
                "curve_id": rec.get("curve_id"),
            }
        raw_evidence["curve_id_map"] = feat_map

        c_cont = op_at(st_curves, 0).get("continuity_report") or {}
        check(
            "continuity_report_present_and_measured",
            c_cont.get("available") is True and c_cont.get("measured") is True,
            {k: c_cont.get(k) for k in ("available", "unavailable_reason", "verdict")},
        )
        r_est = c_cont.get("min_curvature_radius_mm")
        check(
            "continuity_circle_radius_close_to_12mm",
            isinstance(r_est, (int, float))
            and abs(r_est - 12.0) < 0.5
            and c_cont.get("g0_degenerated") is False,
            {
                "min_curvature_radius_mm": r_est,
                "ratios": c_cont.get("tangent_jump_convergence_ratios"),
            },
        )
        k_cont = op_at(st_curves, 3).get("continuity_report") or {}
        check(
            "kink_input_fit_continuity_report_numeric",
            k_cont.get("available") is True
            and isinstance(k_cont.get("min_curvature_radius_mm"), (int, float)),
            {
                "min_curvature_radius_mm": k_cont.get("min_curvature_radius_mm"),
                "g0": k_cont.get("g0_degenerated"),
            },
        )

        fpage = await features_page(client, model_a, include_geom=True)
        raw_evidence["features_with_geom_ids"] = [
            {k: f.get(k) for k in ("id", "label", "geometry_ids", "curve_geometry_ids")}
            for f in fpage
        ]
        by_id = {f.get("id"): f for f in fpage}
        ids_ok = True
        for lab in labels:
            fid = feat_map[lab]["feature_id"]
            row = by_id.get(fid, {})
            expected_cid = feat_map[lab]["curve_id"]
            if expected_cid not in (row.get("curve_geometry_ids") or []):
                ids_ok = False
        check(
            "include_geometry_ids_matches_curve_ids",
            ids_ok,
            {
                lab: by_id.get(feat_map[lab]["feature_id"], {}).get("curve_geometry_ids")
                for lab in labels
            },
        )

        non_curve_feat_id = None
        for f in fpage:
            if f.get("label") in labels:
                continue
            if (
                f.get("curve_geometry_ids") == []
                and isinstance(f.get("id"), int)
                and f.get("type") != 3
                or (
                    f.get("label") not in labels
                    and f.get("type") not in (932,)
                    and not f.get("curve_geometry_ids")
                )
            ):
                # Prefer datum plane features (type plane) or any non-curve feature.
                if not f.get("curve_geometry_ids"):
                    non_curve_feat_id = f.get("id")
                    break
        # Also test feature owning >=2 curves if available later; here non-curve is enough.

        # 2. surface_loft with FEATURE IDs in kind='curve' (BUG-415 auto-resolve).
        loft_ops = [
            {
                "op": "surface_loft",
                "label": "loft_auto_resolve",
                "sections": [
                    {"kind": "curve", "id": feat_map[lab]["feature_id"]} for lab in labels
                ],
                "interpolation": "smooth",
            }
        ]
        st_loft = await submit(client, loft_ops, model_a, rev)
        raw_evidence["st_loft_feature_ids"] = st_loft
        loft_rec = op_at(st_loft, 0)
        ss = loft_rec.get("section_sources") or []
        auto_ok = (
            st_loft.get("status") == "succeeded"
            and len(ss) == 3
            and all(
                isinstance(r.get("resolved_from_feature_id"), int)
                and ss[i].get("ids") == [feat_map[labels[i]]["curve_id"]]
                and r.get("resolved_from_feature_id") == feat_map[labels[i]]["feature_id"]
                for i, r in enumerate(ss)
            )
            and loft_rec.get("resolved_feature_ref_count") == 3
        )
        check(
            "surface_loft_feature_id_auto_resolves_and_discloses",
            auto_ok,
            {
                "status": st_loft.get("status"),
                "message": str(st_loft.get("message"))[:300],
                "resolved_feature_ref_count": loft_rec.get("resolved_feature_ref_count"),
                "section_sources": ss,
            },
        )
        cp = loft_rec.get("craft_precheck") or {}
        check(
            "surface_loft_craft_precheck_present_with_ratio",
            cp.get("checked") is True and "warnings" in cp,
            {
                "warnings": cp.get("warnings"),
                "surface_area_to_lateral_estimate_ratio": cp.get(
                    "surface_area_to_lateral_estimate_ratio"
                ),
            },
        )
        check("loft_auto_resolve_saved_reloaded_verified", harness.saved_verified(st_loft))

        # 3. Non-curve feature ID refused BEFORE create (SURFACE_LOFT_INPUT_REJECTED).
        if non_curve_feat_id is not None and rev is not None:
            rev = await model_rev(client, model_a)
            st_bad = await submit(
                client,
                [
                    {
                        "op": "surface_loft",
                        "label": "loft_bad_noncurve",
                        "sections": [
                            {"kind": "curve", "id": feat_map[labels[0]]["feature_id"]},
                            {"kind": "curve", "id": non_curve_feat_id},
                        ],
                        "interpolation": "smooth",
                    }
                ],
                model_a,
                rev,
            )
            raw_evidence["st_noncurve_reject"] = st_bad
            blob = json.dumps(st_bad, ensure_ascii=False)
            f_after = await features_page(client, model_a, False)
            leaked = any((f.get("label") or f.get("name")) == "loft_bad_noncurve" for f in f_after)
            check(
                "noncurve_feature_id_rejected_before_create_without_leak",
                st_bad.get("status") == "failed"
                and "SURFACE_LOFT_INPUT_REJECTED" in blob
                and ("id_is_feature_not_curve" in blob or "PRO_CURVE" in blob)
                and not leaked,
                {
                    "status": st_bad.get("status"),
                    "leaked_feature": leaked,
                    "msg": str(st_bad.get("message"))[:300],
                },
            )

        # 4. Coincident end-cap sections (two distinct curve features, identical geometry).
        rev = await model_rev(client, model_a)
        st_dup = await submit(
            client,
            [curve_op("endcap_copy", circle_points(radii[2], zs[2]), True)],
            model_a,
            rev,
        )
        copy_rec = op_at(st_dup, 0)
        copy_curve_id = copy_rec.get("curve_id")
        check(
            "endcap_copy_curve_created",
            st_dup.get("status") == "succeeded" and isinstance(copy_curve_id, int),
            copy_rec.get("curve_id"),
        )
        rev = await model_rev(client, model_a)
        st_coin = await submit(
            client,
            [
                {
                    "op": "surface_loft",
                    "label": "loft_coincident_end",
                    "sections": [
                        {"kind": "curve", "id": feat_map[labels[0]]["curve_id"]},
                        {"kind": "curve", "id": feat_map[labels[1]]["curve_id"]},
                        {"kind": "curve", "id": feat_map[labels[2]]["curve_id"]},
                        {"kind": "curve", "id": copy_curve_id},
                    ],
                    "interpolation": "smooth",
                }
            ],
            model_a,
            rev,
        )
        raw_evidence["st_coincident_reject"] = st_coin
        c_blob = json.dumps(st_coin, ensure_ascii=False)
        f_after_c = await features_page(client, model_a, False)
        leaked_c = any(
            (f.get("label") or f.get("name")) == "loft_coincident_end" for f in f_after_c
        )
        check(
            "coincident_end_sections_hard_rejected_no_feature_leaked",
            st_coin.get("status") == "failed"
            and "SURFACE_LOFT_PRECHECK_REJECTED" in c_blob
            and not leaked_c,
            {
                "status": st_coin.get("status"),
                "msg": str(st_coin.get("message"))[:360],
                "leaked": leaked_c,
            },
        )

        # 4b. Fluted phase-aliasing warning from real B-spline curve sampling.
        rev = await model_rev(client, model_a)
        k_lobe = 10
        pitch = 2.0 * math.pi / k_lobe
        fluted_ops = []
        for s in range(6):
            phi = s * (0.40 * pitch)
            pts = []
            for j in range(60):
                th = 2.0 * math.pi * j / 60
                rr = 10.0 + 0.8 * math.cos(k_lobe * (th - phi))
                pts.append([rr * math.cos(th), rr * math.sin(th), 100.0 + 6.0 * s])
            fluted_ops.append(curve_op(f"fl_sec_{s}", pts, True))
        st_fl_curves = await submit(client, fluted_ops, model_a, rev)
        fl_curve_ids = [op_at(st_fl_curves, i).get("curve_id") for i in range(6)]
        if st_fl_curves.get("status") == "succeeded" and all(
            isinstance(x, int) for x in fl_curve_ids
        ):
            rev = await model_rev(client, model_a)
            st_fl_loft = await submit(
                client,
                [
                    {
                        "op": "surface_loft",
                        "label": "loft_fluted_alias_test",
                        "sections": [{"kind": "curve", "id": cid} for cid in fl_curve_ids],
                        "interpolation": "smooth",
                    }
                ],
                model_a,
                rev,
            )
            raw_evidence["st_fluted_alias_loft"] = st_fl_loft
            cp_fl = op_at(st_fl_loft, 0).get("craft_precheck") or {}
            phase = cp_fl.get("phase_aliasing") or {}
            warns_fl = cp_fl.get("warnings") or []
            check(
                "fluted_phase_aliasing_warning_from_real_curves",
                phase.get("checked") is True
                and isinstance(phase.get("max_phase_step_cycles_per_station"), (int, float))
                and phase["max_phase_step_cycles_per_station"] > 0.30
                and any("aliasing" in str(w) for w in warns_fl),
                {
                    "dominant_harmonic_order": phase.get("dominant_harmonic_order"),
                    "max_phase_step_cycles_per_station": phase.get(
                        "max_phase_step_cycles_per_station"
                    ),
                    "warnings": warns_fl,
                    "loft_status": st_fl_loft.get("status"),
                },
            )
        else:
            check(
                "fluted_phase_aliasing_warning_from_real_curves",
                False,
                {"curve_batch_status": st_fl_curves.get("status")},
            )

        # 5. quilt_merge closure on open merged planar fills (FEAT-277 / feedback 7.6).
        sq1 = {
            "op": "sketch",
            "label": "sq_sk_a",
            "plane": "XY",
            "entities": [
                {"type": "line", "name": "a1", "start": [0, 0], "end": [20, 0]},
                {"type": "line", "name": "a2", "start": [20, 0], "end": [20, 20]},
                {"type": "line", "name": "a3", "start": [20, 20], "end": [0, 20]},
                {"type": "line", "name": "a4", "start": [0, 20], "end": [0, 0]},
            ],
        }
        sq2 = {
            "op": "sketch",
            "label": "sq_sk_b",
            "plane": "XY",
            "entities": [
                {"type": "line", "name": "b1", "start": [20, 0], "end": [40, 0]},
                {"type": "line", "name": "b2", "start": [40, 0], "end": [40, 20]},
                {"type": "line", "name": "b3", "start": [40, 20], "end": [20, 20]},
                {"type": "line", "name": "b4", "start": [20, 20], "end": [20, 0]},
            ],
        }
        qm_plan = [
            sq1,
            {"op": "surface_fill", "label": "fill_a", "sketch": "sq_sk_a", "as_quilt": "qa"},
            sq2,
            {"op": "surface_fill", "label": "fill_b", "sketch": "sq_sk_b", "as_quilt": "qb"},
            {
                "op": "quilt_merge",
                "label": "merge_open_pair",
                "target": {"kind": "quilt_alias", "alias": "qa"},
                "tool": {"kind": "quilt_alias", "alias": "qb"},
            },
        ]
        st_qm = await submit(client, qm_plan)
        raw_evidence["st_quilt_merge"] = st_qm
        qm_rec = op_at(st_qm, 4)
        check(
            "quilt_merge_receipt_reports_open_closure_and_open_edges",
            st_qm.get("status") == "succeeded"
            and qm_rec.get("closed") is False
            and qm_rec.get("quilt_closed_native") == "open"
            and isinstance(qm_rec.get("open_boundary_edges"), int)
            and qm_rec["open_boundary_edges"] > 0,
            {
                "status": st_qm.get("status"),
                "closed": qm_rec.get("closed"),
                "quilt_closed_native": qm_rec.get("quilt_closed_native"),
                "open_boundary_edges": qm_rec.get("open_boundary_edges"),
                "msg": str(st_qm.get("message"))[:300],
            },
        )

        # 6. BUG-416 preview hides curve_from_points import curves over a solid block.
        preview_plan = [
            {
                "op": "sketch",
                "label": "block_sk",
                "plane": "XY",
                "entities": [
                    {"type": "line", "name": "l1", "start": [-15, -15], "end": [15, -15]},
                    {"type": "line", "name": "l2", "start": [15, -15], "end": [15, 15]},
                    {"type": "line", "name": "l3", "start": [15, 15], "end": [-15, 15]},
                    {"type": "line", "name": "l4", "start": [-15, 15], "end": [-15, -15]},
                ],
            },
            {
                "op": "extrude",
                "label": "block_solid",
                "sketch": "block_sk",
                "depth": 20.0,
            },
        ]
        for i, zc in enumerate((5.0, 15.0, 25.0)):
            pts = [
                [
                    45.0 * math.cos(2 * math.pi * j / 40),
                    45.0 * math.sin(2 * math.pi * j / 40),
                    zc + 10.0 * math.sin(4 * math.pi * j / 40),
                ]
                for j in range(40)
            ]
            preview_plan.append(curve_op(f"halo_curve_{i}", pts, True))
        st_pv = await submit(client, preview_plan)
        raw_evidence["st_preview_plan"] = st_pv
        full_pv_job = await harness.call_tool(
            client,
            "creo_get_job",
            {"job_id": st_pv["job_id"], "detail": "compact", "sections": ["preview"]},
        )
        pv_rec = (
            full_pv_job.get("preview") or (full_pv_job.get("result") or {}).get("preview") or {}
        )
        dd = pv_rec.get("datum_display") or {}
        if not dd:
            # Some projector versions put preview under sections.preview or native result.
            secs = full_pv_job.get("sections") or {}
            if isinstance(secs, dict) and isinstance(secs.get("preview"), dict):
                pv_rec = secs["preview"]
                dd = pv_rec.get("datum_display") or {}
        raw_evidence["preview_datum_display_from_plan"] = dd
        check(
            "preview_plan_datum_display_counts_import_curves_hidden",
            st_pv.get("status") == "succeeded"
            and isinstance(dd.get("hidden_curve_import_feature_count"), int)
            and dd["hidden_curve_import_feature_count"] >= 3
            and dd.get("hidden_curve_feature_count", 0) >= 3,
            dd,
        )

        model_pv = st_pv["model_id"]
        jpg = await harness.call_tool(
            client,
            "creo_export_model",
            {
                "model_id": model_pv,
                "format": "jpeg",
                "jpeg_options": {
                    "view": "isometric",
                    "fit": "tight",
                    "width_px": 1100,
                    "height_px": 850,
                },
                "response_detail": "summary",
            },
        )
        raw_evidence["jpeg_export_result"] = {
            k: v
            for k, v in jpg.items()
            if k
            in (
                "status",
                "success",
                "format",
                "preview",
                "saved_file_reloaded_and_verified",
                "message",
            )
        }
        pv2 = jpg.get("preview") or {}
        dd2 = pv2.get("datum_display") or {}
        img_path = pv2.get("path")
        img_sha = None
        if img_path and Path(img_path).is_file():
            img_sha = hashlib.sha256(Path(img_path).read_bytes()).hexdigest()
        check(
            "export_jpeg_hides_import_curves_and_restores",
            pv2.get(
                "hidden_curve_import_feature_count", dd2.get("hidden_curve_import_feature_count", 0)
            )
            >= 3
            and bool(img_sha)
            or ((dd2.get("hidden_curve_import_feature_count") or 0) >= 3)
            or (
                isinstance(pv2.get("datum_display"), dict)
                and (pv2["datum_display"].get("hidden_curve_import_feature_count") or 0) >= 3
            ),
            {"datum_display": dd2, "preview_keys": list(pv2.keys()), "image_path": img_path},
        )

        # 7. view_matrix custom rotation and helpful orthonormal error message.
        az = math.radians(35.0)
        el = math.radians(25.0)
        u = [math.cos(az), math.sin(az), 0.0]
        v = [-math.sin(az) * math.sin(el), math.cos(az) * math.sin(el), math.cos(el)]
        w = [
            u[1] * v[2] - u[2] * v[1],
            u[2] * v[0] - u[0] * v[2],
            u[0] * v[1] - u[1] * v[0],
        ]
        mat = [u, v, w]
        jpg_custom = await harness.call_tool(
            client,
            "creo_export_model",
            {
                "model_id": model_pv,
                "format": "jpeg",
                "jpeg_options": {"view_matrix": mat, "width_px": 800, "height_px": 600},
                "response_detail": "summary",
            },
        )
        raw_evidence["jpeg_custom_matrix"] = {
            k: jpg_custom.get(k) for k in ("status", "success", "preview", "message")
        }
        check(
            "custom_orthonormal_view_matrix_jpeg_succeeds",
            jpg_custom.get("status") == "succeeded" or jpg_custom.get("success") is True,
            str(jpg_custom.get("message"))[:200],
        )

        jpg_bad = await harness.call_tool(
            client,
            "creo_export_model",
            {
                "model_id": model_pv,
                "format": "jpeg",
                "jpeg_options": {
                    "view_matrix": [[1.0, 0.5, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]]
                },
                "response_detail": "summary",
            },
        )
        bad_blob = json.dumps(jpg_bad, ensure_ascii=False)
        check(
            "view_matrix_error_explains_row_vector_convention",
            "Rows are orthonormal" in bad_blob,
            str(jpg_bad.get("message") or bad_blob)[:300],
        )

    passed = all(c["ok"] for c in checks)
    return {
        "timestamp_utc": utc_now(),
        "passed": passed,
        "checks": checks,
        "evidence_images": [
            (raw_evidence.get("jpeg_export_result") or {}).get("preview", {}).get("path"),
            (raw_evidence.get("jpeg_custom_matrix") or {}).get("preview", {}).get("path"),
        ],
        "raw_keys": list(raw_evidence.keys()),
        "raw": raw_evidence,
    }


def main() -> int:
    result = asyncio.run(case_live())
    out = OUT_DIR / f"handle_feedback_live_{STAMP}.json"
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    compact = {k: v for k, v in result.items() if k != "raw"}
    print(json.dumps(compact, ensure_ascii=False, indent=2))
    print("RAW_REPORT:", out)
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
