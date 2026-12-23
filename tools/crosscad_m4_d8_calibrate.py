"""M4 Step 1: Live D8 Mate Alignment & Offset Sign Calibration on Creo 10 (MIT).

Builds two clean calibration parts (``d8_base_block`` and ``d8_slider_pin``) and
measures exact solved poses, face normals, gap distances, and angle residuals for:
  - Case A: ``coincident`` (``mate`` / ``align`` on solid faces & datum planes)
  - Case B: ``distance`` (``mate_offset`` / ``align_offset`` with +10 / -10 mm & red datum)
  - Case C: ``concentric`` (``insert`` with yellow/yellow vs yellow/red)
  - Case D: ``parallel`` (``angle`` 0/180/45 deg), ``perpendicular``, ``tangent``
  - Case E: FEAT-225 ``lock`` / ``fixed`` / mixed ``lock`` + ``mate`` in 3-part assembly

Saves raw measured truth table to:
  D:\\机械三维软件互通项目研究\\crosscad_bridge\\reports\\m4\\d8_calibration_report.json
"""

from __future__ import annotations

import asyncio
import json
import math
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
BRIDGE_ROOT = Path(r"D:\机械三维软件互通项目研究\crosscad_bridge")
REPORT_DIR = BRIDGE_ROOT / "reports" / "m4"
REPORT_PATH = REPORT_DIR / "d8_calibration_report.json"

for _p in (str(REPO_ROOT / "src"), str(BRIDGE_ROOT)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from orchestrator.creo_client import CreoSerialClient  # noqa: E402

from creo_mechdog.crosscad.assembly_map import extract_creo_assembly_poses  # noqa: E402


def _dot(a: list[float], b: list[float]) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _matvec(r: list[list[float]], v: list[float]) -> list[float]:
    return [
        r[0][0] * v[0] + r[0][1] * v[1] + r[0][2] * v[2],
        r[1][0] * v[0] + r[1][1] * v[1] + r[1][2] * v[2],
        r[2][0] * v[0] + r[2][1] * v[1] + r[2][2] * v[2],
    ]


def _xf_pt(r: list[list[float]], t: list[float], p: list[float]) -> list[float]:
    rv = _matvec(r, p)
    return [rv[0] + t[0], rv[1] + t[1], rv[2] + t[2]]


def _rect_sketch(x0: float, y0: float, x1: float, y1: float) -> list[dict[str, Any]]:
    return [
        {"type": "line", "name": "e1", "start": [x0, y0], "end": [x1, y0]},
        {"type": "line", "name": "e2", "start": [x1, y0], "end": [x1, y1]},
        {"type": "line", "name": "e3", "start": [x1, y1], "end": [x0, y1]},
        {"type": "line", "name": "e4", "start": [x0, y1], "end": [x0, y0]},
    ]


async def _exec_plan(
    client: CreoSerialClient,
    *,
    operations: list[dict[str, Any]],
    model_name: str | None = None,
    model_type: str = "part",
    model_id: str | None = None,
    expected_revision: int | None = None,
    replace_if_exists: bool = False,
    verify_mode: str = "final_reload",
) -> tuple[bool, dict[str, Any]]:
    args: dict[str, Any] = {
        "operations": operations,
        "verify_mode": verify_mode,
        "wait_seconds": 30,
    }
    if model_id is not None:
        args["model_id"] = model_id
        if expected_revision is not None:
            args["expected_revision"] = expected_revision
    else:
        args["model_name"] = model_name
        args["model_type"] = model_type
        args["replace_if_exists"] = replace_if_exists
    is_err, init = await client.call_tool("creo_execute_plan", args)
    if is_err:
        return True, init
    term = await client.wait_job_with_recovery(init, timeout_s=180.0)
    ok = term.get("status") == "succeeded"
    return not ok, term


async def _build_parts(client: CreoSerialClient) -> tuple[str, str]:
    # d8_base_block: x[-40,40], y[-30,30], z[0,20], through-hole R=8 at (20,0) along Z.
    xy_plane = {"origin": [0.0, 0.0, 0.0], "u_axis": [1.0, 0.0, 0.0], "v_axis": [0.0, 1.0, 0.0]}
    base_ops = [
        {
            "op": "sketch",
            "label": "sk_base",
            "plane": xy_plane,
            "entities": _rect_sketch(-40.0, -30.0, 40.0, 30.0),
        },
        {
            "op": "extrude",
            "label": "base_body",
            "sketch": "sk_base",
            "depth": 20.0,
            "mode": "add",
        },
        {
            "op": "sketch",
            "label": "sk_base_hole",
            "plane": xy_plane,
            "entities": [{"type": "circle", "name": "c1", "center": [20.0, 0.0], "radius": 8.0}],
        },
        {
            "op": "extrude",
            "label": "base_hole",
            "sketch": "sk_base_hole",
            "depth": 20.0,
            "mode": "cut",
        },
    ]
    err, res = await _exec_plan(
        client,
        operations=base_ops,
        model_name="d8_base_block",
        model_type="part",
        replace_if_exists=True,
    )
    if err:
        raise RuntimeError(f"Failed to build d8_base_block: {res}")
    base_id = res["model_id"]

    # d8_slider_pin: x[-20,20], y[-15,15], z[0,15], hole R=8 at (0,0), boss R=10 on top z[15,30].
    slider_ops = [
        {
            "op": "sketch",
            "label": "sk_slider",
            "plane": xy_plane,
            "entities": _rect_sketch(-20.0, -15.0, 20.0, 15.0),
        },
        {
            "op": "extrude",
            "label": "slider_body",
            "sketch": "sk_slider",
            "depth": 15.0,
            "mode": "add",
        },
        {
            "op": "sketch",
            "label": "sk_slider_boss",
            "plane": {
                "origin": [0.0, 0.0, 15.0],
                "u_axis": [1.0, 0.0, 0.0],
                "v_axis": [0.0, 1.0, 0.0],
            },
            "entities": [{"type": "circle", "name": "c1", "center": [0.0, 0.0], "radius": 10.0}],
        },
        {
            "op": "extrude",
            "label": "slider_boss",
            "sketch": "sk_slider_boss",
            "depth": 15.0,
            "mode": "add",
        },
        {
            "op": "sketch",
            "label": "sk_slider_hole",
            "plane": xy_plane,
            "entities": [{"type": "circle", "name": "c1", "center": [0.0, 0.0], "radius": 8.0}],
        },
        {
            "op": "extrude",
            "label": "slider_hole",
            "sketch": "sk_slider_hole",
            "depth": 35.0,
            "mode": "cut",
        },
    ]
    err, res = await _exec_plan(
        client,
        operations=slider_ops,
        model_name="d8_slider_pin",
        model_type="part",
        replace_if_exists=True,
    )
    if err:
        raise RuntimeError(f"Failed to build d8_slider_pin: {res}")
    slider_id = res["model_id"]
    print(f"Built calibration parts: base={base_id}, slider={slider_id}", flush=True)
    return base_id, slider_id


def _plane_sel(pt: list[float], axis: list[float], tol: float = 0.5) -> dict[str, Any]:
    return {
        "kind": "geometry_selector",
        "target": "surface",
        "points_mm": [pt],
        "axis": axis,
        "tolerance_mm": tol,
    }


def _cyl_sel(
    center: list[float], axis: list[float], radius_mm: float, tol: float = 0.5
) -> dict[str, Any]:
    return {
        "kind": "geometry_selector",
        "target": "surface",
        "center_mm": center,
        "axis": axis,
        "radius_mm": radius_mm,
        "coaxial": "any",
        "tolerance_mm": tol,
    }


async def _measure_slider(
    client: CreoSerialClient,
    asm_id: str,
    slider_label: str = "slider",
    comp_index: int = 1,
) -> dict[str, Any]:
    _err, comp_insp = await client.call_tool(
        "creo_inspect_model",
        {"model_id": asm_id, "detail": "full", "section": "components", "limit": 50},
    )
    poses = extract_creo_assembly_poses(comp_insp)
    raw_comps = ((comp_insp.get("data") or {}).get("components")) or []
    row = None
    for idx, rc in enumerate(raw_comps):
        if rc.get("label") == slider_label and idx < len(poses):
            row = poses[idx]
            break
    if row is None and comp_index < len(poses):
        row = poses[comp_index]
    if row is None or row.get("missing"):
        raise RuntimeError(
            f"Component {slider_label!r} (idx={comp_index}) not found in poses: {poses}"
        )
    r = row["rotation_matrix_col_vec"]
    t = row["translation_mm"]
    # Key local points of slider: bottom center (0,0,0), top block face (0,0,15), boss center (0,0,22.5), +X face (20,0,7.5)
    return {
        "rotation_matrix": r,
        "translation_mm": t,
        "packaged": row.get("packaged"),
        "underconstrained": row.get("underconstrained"),
        "origin_world_mm": _xf_pt(r, t, [0.0, 0.0, 0.0]),
        "top_face_pt_world_mm": _xf_pt(r, t, [0.0, 0.0, 15.0]),
        "boss_mid_world_mm": _xf_pt(r, t, [0.0, 0.0, 22.5]),
        "plus_x_pt_world_mm": _xf_pt(r, t, [20.0, 0.0, 7.5]),
        "plus_x_normal_world": _matvec(r, [1.0, 0.0, 0.0]),
        "plus_y_normal_world": _matvec(r, [0.0, 1.0, 0.0]),
        "plus_z_normal_world": _matvec(r, [0.0, 0.0, 1.0]),
        "minus_z_normal_world": _matvec(r, [0.0, 0.0, -1.0]),
    }


async def _run_case(
    client: CreoSerialClient,
    *,
    name: str,
    group: str,
    base_id: str,
    slider_id: str,
    constraints: list[dict[str, Any]],
    init_translation: list[float],
    init_rotation: list[float] | None = None,
    preserve_fixed_pose: bool = False,
) -> dict[str, Any]:
    asm_name = f"d8_{name}"[:28]
    assemble_ops: list[dict[str, Any]] = [
        {
            "op": "assemble_component",
            "label": "base",
            "source_model_id": base_id,
            "placement": "fixed",
            "translation": [0.0, 0.0, 0.0],
        },
        {
            "op": "assemble_component",
            "label": "slider",
            "source_model_id": slider_id,
            "placement": "fixed",
            "translation": init_translation,
            **({"rotation": init_rotation} if init_rotation is not None else {}),
        },
    ]
    err, asm_res = await _exec_plan(
        client,
        operations=assemble_ops,
        model_name=asm_name,
        model_type="assembly",
        replace_if_exists=True,
        verify_mode="final_reload",
    )
    if err:
        return {"case": name, "group": group, "ok": False, "stage": "assemble", "error": asm_res}
    asm_id = asm_res["model_id"]
    rev = int(asm_res.get("revision") or 1)
    before = await _measure_slider(client, asm_id, "slider")

    op: dict[str, Any] = {
        "op": "component_constraints",
        "component": "slider",
        "constraints": constraints,
    }
    if preserve_fixed_pose:
        op["preserve_fixed_pose"] = True

    cerr, cres = await _exec_plan(
        client,
        operations=[op],
        model_id=asm_id,
        expected_revision=rev,
        verify_mode="final_reload",
    )
    if cerr:
        err_msg = (
            cres.get("error") or cres.get("message") or (cres.get("errors") or [None])[0] or cres
        )
        print(f"  [FAIL] {name}: {str(err_msg)[:220]}", flush=True)
        return {
            "case": name,
            "group": group,
            "ok": False,
            "stage": "constraints",
            "constraints": constraints,
            "error": err_msg,
        }

    after = await _measure_slider(client, asm_id, "slider")
    reloaded = bool(
        cres.get("saved_file_reloaded_and_verified")
        or (cres.get("result") or {}).get("saved_file_reloaded_and_verified")
    )
    op_results = (
        (cres.get("result") or {}).get("operation_results") or cres.get("operation_results") or []
    )
    print(
        f"  [PASS] {name}: z0={after['origin_world_mm'][2]:.3f} "
        f"zTop={after['top_face_pt_world_mm'][2]:.3f} "
        f"xy=({after['origin_world_mm'][0]:.3f},{after['origin_world_mm'][1]:.3f}) "
        f"nz={after['plus_z_normal_world'][2]:.3f} nx={after['plus_x_normal_world'][0]:.3f} "
        f"reloaded={reloaded}",
        flush=True,
    )
    return {
        "case": name,
        "group": group,
        "ok": True,
        "asm_model_id": asm_id,
        "saved_file_reloaded_and_verified": reloaded,
        "constraints": constraints,
        "before": before,
        "after": after,
        "operation_results": op_results,
    }


async def _run_case_lock_3part(
    client: CreoSerialClient, base_id: str, slider_id: str
) -> list[dict[str, Any]]:
    results = []
    for mode_name, constr_list in [
        ("lock_only", [{"type": "lock"}]),
        ("fixed_only", [{"type": "fixed"}]),
        (
            "lock_with_mate",
            [
                {"type": "lock"},
                {
                    "type": "mate",
                    "assembly_component": "base",
                    "assembly_reference": _plane_sel([0.0, 0.0, 20.0], [0.0, 0.0, 1.0]),
                    "component_reference": _plane_sel([0.0, 0.0, 0.0], [0.0, 0.0, -1.0]),
                    "assembly_side": "yellow",
                    "component_side": "yellow",
                },
            ],
        ),
    ]:
        asm_ops = [
            {
                "op": "assemble_component",
                "label": "base",
                "source_model_id": base_id,
                "placement": "fixed",
                "translation": [0.0, 0.0, 0.0],
            },
            {
                "op": "assemble_component",
                "label": "comp_a",
                "source_model_id": slider_id,
                "placement": "fixed",
                "translation": [20.0, 0.0, 20.0],
            },
            {
                "op": "assemble_component",
                "label": "comp_b",
                "source_model_id": slider_id,
                "placement": "fixed",
                "translation": [-18.5, 12.25, 35.0],
                "rotation": [0.0, 0.0, 25.0],
            },
        ]
        err, asm_res = await _exec_plan(
            client,
            operations=asm_ops,
            model_name=f"d8_e_{mode_name}"[:28],
            model_type="assembly",
            replace_if_exists=True,
            verify_mode="final_reload",
        )
        if err:
            results.append({"case": mode_name, "group": "E_lock", "ok": False, "error": asm_res})
            continue
        asm_id = asm_res["model_id"]
        rev = int(asm_res.get("revision") or 1)
        before = await _measure_slider(client, asm_id, "comp_b", comp_index=2)
        cerr, cres = await _exec_plan(
            client,
            operations=[
                {
                    "op": "component_constraints",
                    "component": "comp_b",
                    "constraints": constr_list,
                }
            ],
            model_id=asm_id,
            expected_revision=rev,
            verify_mode="final_reload",
        )
        if cerr:
            results.append({"case": mode_name, "group": "E_lock", "ok": False, "error": cres})
            continue
        after = await _measure_slider(client, asm_id, "comp_b", comp_index=2)
        _cerr, comp_insp = await client.call_tool(
            "creo_inspect_model",
            {"model_id": asm_id, "detail": "full", "section": "components", "limit": 50},
        )
        reloaded = bool(
            cres.get("saved_file_reloaded_and_verified")
            or (cres.get("result") or {}).get("saved_file_reloaded_and_verified")
        )
        drift_mm = math.dist(before["origin_world_mm"], after["origin_world_mm"])
        op_results = (
            (cres.get("result") or {}).get("operation_results")
            or cres.get("operation_results")
            or []
        )
        print(
            f"  [PASS] E_{mode_name}: drift={drift_mm:.2e}mm reloaded={reloaded} op_res={op_results}",
            flush=True,
        )
        results.append(
            {
                "case": mode_name,
                "group": "E_lock",
                "ok": True,
                "asm_model_id": asm_id,
                "saved_file_reloaded_and_verified": reloaded,
                "origin_drift_mm": drift_mm,
                "before_origin_mm": before["origin_world_mm"],
                "after_origin_mm": after["origin_world_mm"],
                "operation_results": op_results,
                "comp_b_constraints_readback": [
                    c
                    for c in ((comp_insp.get("data") or {}).get("components") or [])
                    if c.get("label") == "comp_b" or c.get("name") == "comp_b"
                ],
            }
        )
    return results


async def main() -> None:
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    async with CreoSerialClient(REPO_ROOT) as client:
        base_id, slider_id = await _build_parts(client)

        base_top = _plane_sel([0.0, 0.0, 20.0], [0.0, 0.0, 1.0])
        base_px = _plane_sel([40.0, 0.0, 10.0], [1.0, 0.0, 0.0])
        base_hole = _cyl_sel([20.0, 0.0, 10.0], [0.0, 0.0, 1.0], 8.0)

        slider_bot = _plane_sel([0.0, 0.0, 0.0], [0.0, 0.0, -1.0])
        slider_top = _plane_sel([0.0, 0.0, 15.0], [0.0, 0.0, 1.0])
        slider_px = _plane_sel([20.0, 0.0, 7.5], [1.0, 0.0, 0.0])
        slider_py = _plane_sel([0.0, 15.0, 7.5], [0.0, 1.0, 0.0])
        slider_hole = _cyl_sel([0.0, 0.0, 7.5], [0.0, 0.0, 1.0], 8.0)
        slider_boss = _cyl_sel([0.0, 0.0, 22.5], [0.0, 0.0, 1.0], 10.0)

        datum_xy = {"kind": "datum_plane", "axis": "z"}

        cases: list[dict[str, Any]] = []
        print("Running D8 Case A (coincident)...", flush=True)
        for name, c, it, ir in [
            (
                "a_mate_solid_yy",
                [
                    {
                        "type": "mate",
                        "assembly_component": "base",
                        "assembly_reference": base_top,
                        "component_reference": slider_bot,
                        "assembly_side": "yellow",
                        "component_side": "yellow",
                    }
                ],
                [0.0, 0.0, 35.0],
                None,
            ),
            (
                "a_align_solid_yy",
                [
                    {
                        "type": "align",
                        "assembly_component": "base",
                        "assembly_reference": base_top,
                        "component_reference": slider_top,
                        "assembly_side": "yellow",
                        "component_side": "yellow",
                    }
                ],
                [0.0, 0.0, 35.0],
                None,
            ),
            (
                "a_mate_datum_yy",
                [
                    {
                        "type": "mate",
                        "assembly_component": "base",
                        "assembly_reference": datum_xy,
                        "component_reference": slider_bot,
                        "assembly_side": "yellow",
                        "component_side": "yellow",
                    }
                ],
                [0.0, 0.0, 35.0],
                None,
            ),
            (
                "a_mate_datum_ry",
                [
                    {
                        "type": "mate",
                        "assembly_component": "base",
                        "assembly_reference": datum_xy,
                        "component_reference": slider_bot,
                        "assembly_side": "red",
                        "component_side": "yellow",
                    }
                ],
                [0.0, 0.0, 35.0],
                [180.0, 0.0, 0.0],
            ),
            (
                "a_align_datum_yy",
                [
                    {
                        "type": "align",
                        "assembly_component": "base",
                        "assembly_reference": datum_xy,
                        "component_reference": slider_top,
                        "assembly_side": "yellow",
                        "component_side": "yellow",
                    }
                ],
                [0.0, 0.0, 35.0],
                None,
            ),
        ]:
            cases.append(
                await _run_case(
                    client,
                    name=name,
                    group="A_coincident",
                    base_id=base_id,
                    slider_id=slider_id,
                    constraints=c,
                    init_translation=it,
                    init_rotation=ir,
                )
            )

        print("Running D8 Case B (distance offsets & datum red)...", flush=True)
        for name, c, it, ir in [
            (
                "b_mate_off_pos10",
                [
                    {
                        "type": "mate_offset",
                        "assembly_component": "base",
                        "assembly_reference": base_top,
                        "component_reference": slider_bot,
                        "assembly_side": "yellow",
                        "component_side": "yellow",
                        "offset": 10.0,
                    }
                ],
                [0.0, 0.0, 32.0],
                None,
            ),
            (
                "b_mate_off_neg10",
                [
                    {
                        "type": "mate_offset",
                        "assembly_component": "base",
                        "assembly_reference": base_top,
                        "component_reference": slider_bot,
                        "assembly_side": "yellow",
                        "component_side": "yellow",
                        "offset": -10.0,
                    }
                ],
                [0.0, 0.0, 12.0],
                None,
            ),
            (
                "b_align_off_pos10",
                [
                    {
                        "type": "align_offset",
                        "assembly_component": "base",
                        "assembly_reference": base_top,
                        "component_reference": slider_top,
                        "assembly_side": "yellow",
                        "component_side": "yellow",
                        "offset": 10.0,
                    }
                ],
                [0.0, 0.0, 15.0],
                None,
            ),
            (
                "b_align_off_neg10",
                [
                    {
                        "type": "align_offset",
                        "assembly_component": "base",
                        "assembly_reference": base_top,
                        "component_reference": slider_top,
                        "assembly_side": "yellow",
                        "component_side": "yellow",
                        "offset": -10.0,
                    }
                ],
                [0.0, 0.0, -5.0],
                None,
            ),
            (
                "b_datum_y_align_off_p10",
                [
                    {
                        "type": "align_offset",
                        "assembly_component": "base",
                        "assembly_reference": datum_xy,
                        "component_reference": slider_top,
                        "assembly_side": "yellow",
                        "component_side": "yellow",
                        "offset": 10.0,
                    }
                ],
                [0.0, 0.0, -5.0],
                None,
            ),
            (
                "b_datum_r_align_off_p10",
                [
                    {
                        "type": "align_offset",
                        "assembly_component": "base",
                        "assembly_reference": datum_xy,
                        "component_reference": slider_top,
                        "assembly_side": "red",
                        "component_side": "yellow",
                        "offset": 10.0,
                    }
                ],
                [0.0, 0.0, 10.0],
                [180.0, 0.0, 0.0],
            ),
            (
                "b_datum_r_align_off_n10",
                [
                    {
                        "type": "align_offset",
                        "assembly_component": "base",
                        "assembly_reference": datum_xy,
                        "component_reference": slider_top,
                        "assembly_side": "red",
                        "component_side": "yellow",
                        "offset": -10.0,
                    }
                ],
                [0.0, 0.0, -10.0],
                [180.0, 0.0, 0.0],
            ),
        ]:
            cases.append(
                await _run_case(
                    client,
                    name=name,
                    group="B_distance",
                    base_id=base_id,
                    slider_id=slider_id,
                    constraints=c,
                    init_translation=it,
                    init_rotation=ir,
                )
            )

        print("Running D8 Case C (concentric / insert)...", flush=True)
        for name, c, it, ir in [
            (
                "c_insert_yy",
                [
                    {
                        "type": "insert",
                        "assembly_component": "base",
                        "assembly_reference": base_hole,
                        "component_reference": slider_hole,
                        "assembly_side": "yellow",
                        "component_side": "yellow",
                    }
                ],
                [25.0, 5.0, 20.0],
                None,
            ),
            (
                "c_insert_yr",
                [
                    {
                        "type": "insert",
                        "assembly_component": "base",
                        "assembly_reference": base_hole,
                        "component_reference": slider_hole,
                        "assembly_side": "yellow",
                        "component_side": "red",
                    }
                ],
                [25.0, 5.0, 20.0],
                None,
            ),
            (
                "c_insert_flipped_yy",
                [
                    {
                        "type": "insert",
                        "assembly_component": "base",
                        "assembly_reference": base_hole,
                        "component_reference": slider_hole,
                        "assembly_side": "yellow",
                        "component_side": "yellow",
                    }
                ],
                [25.0, 5.0, 35.0],
                [180.0, 0.0, 0.0],
            ),
        ]:
            cases.append(
                await _run_case(
                    client,
                    name=name,
                    group="C_concentric",
                    base_id=base_id,
                    slider_id=slider_id,
                    constraints=c,
                    init_translation=it,
                    init_rotation=ir,
                )
            )

        print("Running D8 Case D (parallel/angle/perpendicular/tangent)...", flush=True)
        for name, c, it, ir in [
            (
                "d_angle_0",
                [
                    {
                        "type": "mate",
                        "assembly_component": "base",
                        "assembly_reference": base_top,
                        "component_reference": slider_bot,
                        "assembly_side": "yellow",
                        "component_side": "yellow",
                    },
                    {
                        "type": "angle",
                        "assembly_component": "base",
                        "assembly_reference": base_px,
                        "component_reference": slider_px,
                        "assembly_side": "yellow",
                        "component_side": "yellow",
                        "offset": 0.0,
                    },
                ],
                [0.0, 0.0, 20.0],
                [0.0, 0.0, 12.0],
            ),
            (
                "d_angle_180",
                [
                    {
                        "type": "mate",
                        "assembly_component": "base",
                        "assembly_reference": base_top,
                        "component_reference": slider_bot,
                        "assembly_side": "yellow",
                        "component_side": "yellow",
                    },
                    {
                        "type": "angle",
                        "assembly_component": "base",
                        "assembly_reference": base_px,
                        "component_reference": slider_px,
                        "assembly_side": "yellow",
                        "component_side": "yellow",
                        "offset": 180.0,
                    },
                ],
                [0.0, 0.0, 20.0],
                [0.0, 0.0, 170.0],
            ),
            (
                "d_angle_45",
                [
                    {
                        "type": "mate",
                        "assembly_component": "base",
                        "assembly_reference": base_top,
                        "component_reference": slider_bot,
                        "assembly_side": "yellow",
                        "component_side": "yellow",
                    },
                    {
                        "type": "angle",
                        "assembly_component": "base",
                        "assembly_reference": base_px,
                        "component_reference": slider_px,
                        "assembly_side": "yellow",
                        "component_side": "yellow",
                        "offset": 45.0,
                    },
                ],
                [0.0, 0.0, 20.0],
                [0.0, 0.0, 40.0],
            ),
            (
                "d_perpendicular",
                [
                    {
                        "type": "mate",
                        "assembly_component": "base",
                        "assembly_reference": base_top,
                        "component_reference": slider_bot,
                        "assembly_side": "yellow",
                        "component_side": "yellow",
                    },
                    {
                        "type": "perpendicular",
                        "assembly_component": "base",
                        "assembly_reference": base_px,
                        "component_reference": slider_py,
                        "assembly_side": "yellow",
                        "component_side": "yellow",
                    },
                ],
                [0.0, 0.0, 20.0],
                [0.0, 0.0, 10.0],
            ),
            (
                "d_tangent_plane_cyl",
                [
                    {
                        "type": "mate",
                        "assembly_component": "base",
                        "assembly_reference": base_top,
                        "component_reference": slider_bot,
                        "assembly_side": "yellow",
                        "component_side": "yellow",
                    },
                    {
                        "type": "tangent",
                        "assembly_component": "base",
                        "assembly_reference": base_px,
                        "component_reference": slider_boss,
                        "assembly_side": "yellow",
                        "component_side": "yellow",
                    },
                ],
                [52.0, 0.0, 20.0],
                None,
            ),
        ]:
            cases.append(
                await _run_case(
                    client,
                    name=name,
                    group="D_ext",
                    base_id=base_id,
                    slider_id=slider_id,
                    constraints=c,
                    init_translation=it,
                    init_rotation=ir,
                )
            )

        print("Running D8 Case E (FEAT-225 lock / fixed in 3-part asm)...", flush=True)
        cases.extend(await _run_case_lock_3part(client, base_id, slider_id))

        report = {
            "report_schema": "crosscad-d8-calibration/1",
            "timestamp_utc": datetime.now(timezone.utc).isoformat(),
            "creo_version": "Creo 10.0.0.0",
            "calibration_parts": {
                "d8_base_block": base_id,
                "d8_slider_pin": slider_id,
            },
            "summary": {
                "total": len(cases),
                "passed": sum(1 for c in cases if c.get("ok")),
                "failed": sum(1 for c in cases if not c.get("ok")),
            },
            "cases": cases,
        }
        REPORT_PATH.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"\nSaved D8 calibration report to {REPORT_PATH}", flush=True)
        print(
            f"Summary: {report['summary']['passed']}/{report['summary']['total']} passed",
            flush=True,
        )


if __name__ == "__main__":
    asyncio.run(main())
