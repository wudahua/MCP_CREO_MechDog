"""M3 Live Verification Runner (SW -> Creo 10 Fixed-Pose Assemblies, MIT).

Executes strictly in order:
  1. ``d5``      : Single asymmetric L-bracket under composite 3D rotation
                   R = Rz(37°) * Ry(-23°) * Rx(19°) + T = [42, -18, 31] mm.
                   Hard gate: bbox/corner/CG error <= 1e-2 mm before proceeding!
  2. ``std``     : Synthetic standard nested assembly (5 top-level / 9 leaf
                   instances across 1-level subassembly) via crosscad-package/1
                   and AssemblyOrchestrator.
  3. ``mechdog`` : Real MechDog nested subassembly (hc_sr04_core with 6 real
                   instances & SW transforms inside mechdog_sensor_unit with
                   5 top-level / 10 leaf instances), source directory strictly
                   read-only (SHA-256 verified before & after).

Usage:
    .venv\\Scripts\\python.exe tools\\crosscad_m3_runner.py --step all
    .venv\\Scripts\\python.exe tools\\crosscad_m3_runner.py --step d5
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import math
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
BRIDGE_ROOT = Path(r"D:\机械三维软件互通项目研究\crosscad_bridge")
MECHDOG_ROOT = Path(r"C:\Users\Administrator\Downloads\out_IR_小小机器狗")
REPORT_DIR = BRIDGE_ROOT / "reports" / "m3"
D5_REPORT_PATH = REPORT_DIR / "d5_rotation_smoke_report.json"
CONV_REPORT_PATH = REPORT_DIR / "conversion_report.json"

for _p in (str(REPO_ROOT / "src"), str(BRIDGE_ROOT)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from orchestrator.creo_client import CreoSerialClient  # noqa: E402
from orchestrator.pipeline import AssemblyOrchestrator  # noqa: E402
from packages.package import create_package, load_package  # noqa: E402

from creo_mechdog.crosscad.assembly_map import (  # noqa: E402
    AssemblyCompilationError,
    compare_assembly_poses,
    compile_assembly_fixed,
    derive_part_key,
    extract_creo_assembly_bbox,
    extract_creo_assembly_poses,
)


def _rot_xyz(rx_deg: float, ry_deg: float, rz_deg: float) -> list[list[float]]:
    ax, ay, az = math.radians(rx_deg), math.radians(ry_deg), math.radians(rz_deg)
    cx, sx = math.cos(ax), math.sin(ax)
    cy, sy = math.cos(ay), math.sin(ay)
    cz, sz = math.cos(az), math.sin(az)
    return [
        [cz * cy, cz * sy * sx - sz * cx, cz * sy * cx + sz * sx],
        [sz * cy, sz * sy * sx + cz * cx, sz * sy * cx - cz * sx],
        [-sy, cy * sx, cy * cx],
    ]


def _t13(r: list[list[float]], t_m: list[float]) -> list[float]:
    return [
        r[0][0],
        r[0][1],
        r[0][2],
        r[1][0],
        r[1][1],
        r[1][2],
        r[2][0],
        r[2][1],
        r[2][2],
        t_m[0],
        t_m[1],
        t_m[2],
        1.0,
    ]


def _xf_pt(r: list[list[float]], t_mm: list[float], p: list[float]) -> list[float]:
    return [
        r[0][0] * p[0] + r[0][1] * p[1] + r[0][2] * p[2] + t_mm[0],
        r[1][0] * p[0] + r[1][1] * p[1] + r[1][2] * p[2] + t_mm[1],
        r[2][0] * p[0] + r[2][1] * p[1] + r[2][2] * p[2] + t_mm[2],
    ]


def _bbox_of_points(pts: list[list[float]]) -> dict[str, list[float]]:
    return {
        "min": [min(p[i] for p in pts) for i in range(3)],
        "max": [max(p[i] for p in pts) for i in range(3)],
    }


def _snapshot_tree_hashes(root: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    for p in sorted(root.rglob("*")):
        if p.is_file():
            out[str(p.relative_to(root))] = hashlib.sha256(p.read_bytes()).hexdigest()
    return out


def _is_reloaded(term: dict[str, Any]) -> bool:
    return bool(
        term.get("saved_file_reloaded_and_verified")
        or (term.get("result") or {}).get("saved_file_reloaded_and_verified")
    )


def _l_bracket_ir() -> tuple[dict[str, Any], list[list[float]]]:
    """Asymmetric 60x45x28 mm L-bracket IR and its exact 12 outer vertices (mm)."""
    profile_mm = [
        [0.0, 0.0],
        [60.0, 0.0],
        [60.0, 12.0],
        [15.0, 12.0],
        [15.0, 45.0],
        [0.0, 45.0],
    ]
    lines = []
    for i in range(len(profile_mm)):
        p1 = profile_mm[i]
        p2 = profile_mm[(i + 1) % len(profile_mm)]
        lines.append(
            {
                "kind": "line",
                "x1": p1[0] / 1000.0,
                "y1": p1[1] / 1000.0,
                "x2": p2[0] / 1000.0,
                "y2": p2[1] / 1000.0,
            }
        )
    graph = {
        "schema_version": "0.8.0-mechdog-draft",
        "units": "meters",
        "nodes": [
            {
                "id": "sk_l",
                "type": "sketch",
                "ref": {"datum": "front", "offset": 0.0},
                "frame": {
                    "origin": [0.0, 0.0, 0.0],
                    "xdir": [1.0, 0.0, 0.0],
                    "ydir": [0.0, 1.0, 0.0],
                },
                "profile": lines,
            },
            {
                "id": "ext_l",
                "type": "extrude",
                "sketch": "sk_l",
                "operation": "boss",
                "end": "blind",
                "depth": 0.028,
            },
        ],
    }
    verts_mm = [[p[0], p[1], z] for z in (0.0, 28.0) for p in profile_mm]
    return graph, verts_mm


async def _run_d5_smoke(client: CreoSerialClient) -> dict[str, Any]:
    print("\n=== STEP 3.1: D5 SINGLE-COMPONENT ASYMMETRIC 3D ROTATION SMOKE ===", flush=True)
    graph, local_verts_mm = _l_bracket_ir()
    part_ir_path = REPORT_DIR / "d5_l_bracket.ir.json"
    part_ir_path.write_text(json.dumps(graph, indent=2) + "\n", encoding="utf-8")

    # 1. Build L-bracket part
    p_err, p_init = await client.call_tool(
        "creo_execute_ir",
        {
            "ir_file": str(part_ir_path.resolve()),
            "verify_mode": "final_reload",
            "replace_if_exists": True,
            "wait_seconds": 25,
        },
    )
    if p_err:
        raise RuntimeError(f"D5 part rejected: {p_init}")
    p_term = await client.wait_job_with_recovery(p_init)
    if p_term.get("status") != "succeeded" or not _is_reloaded(p_term):
        raise RuntimeError(f"D5 part failed: {p_term}")
    part_mid = p_term.get("model_id") or p_init.get("model_id")

    _perr, p_mp = await client.call_tool("creo_get_mass_properties", {"model_id": part_mid})
    local_cg_mm = p_mp.get("center_of_volume_mm") or p_mp.get("center_of_mass_mm")

    # 2. Composite asymmetric 3D rotation R = Rz(37) * Ry(-23) * Rx(19) + T = [42, -18, 31] mm
    r = _rot_xyz(19.0, -23.0, 37.0)
    t_m = [0.042, -0.018, 0.031]
    t_mm = [42.0, -18.0, 31.0]
    asm_graph = {
        "schema_version": "0.8.0-mechdog-draft",
        "units": "meters",
        "nodes": [
            {
                "id": "c_lbrkt",
                "type": "component",
                "source": {"part_key": "d5_l_bracket"},
                "transform": _t13(r, t_m),
            }
        ],
    }
    compiled = compile_assembly_fixed(
        asm_graph,
        {"d5_l_bracket": {"model_id": part_mid}},
        assembly_name="m3_d5_smoke_asm",
    )

    _aerr, a_init = await client.call_tool(
        "creo_execute_plan",
        {
            "operations": compiled.raw_operations,
            "model_name": "m3_d5_smoke_asm",
            "model_type": "assembly",
            "replace_if_exists": True,
            "verify_mode": "final_reload",
            "wait_seconds": 25,
        },
    )
    a_term = await client.wait_job_with_recovery(a_init)
    reloaded = _is_reloaded(a_term)
    if a_term.get("status") != "succeeded" or not reloaded:
        raise RuntimeError(f"D5 assembly failed: {a_term}")
    asm_mid = a_term.get("model_id") or a_init.get("model_id")

    _cerr, comp_insp = await client.call_tool(
        "creo_inspect_model",
        {"model_id": asm_mid, "detail": "full", "section": "components", "limit": 10},
    )
    _berr, base_insp = await client.call_tool(
        "creo_inspect_model", {"model_id": asm_mid, "detail": "compact"}
    )
    _merr, asm_mp = await client.call_tool("creo_get_mass_properties", {"model_id": asm_mid})

    expected_verts_world = [_xf_pt(r, t_mm, v) for v in local_verts_mm]
    exp_tight_bbox = _bbox_of_points(expected_verts_world)
    exp_cg_world = _xf_pt(r, t_mm, local_cg_mm)
    act_cg_world = asm_mp.get("center_of_volume_mm") or asm_mp.get("center_of_mass_mm")

    creo_poses = extract_creo_assembly_poses(comp_insp)
    creo_bbox = extract_creo_assembly_bbox(base_insp)
    pose_cmp = compare_assembly_poses(
        compiled.component_plan,
        creo_poses,
        expected_bbox_mm={**exp_tight_bbox, "basis": "tight"},
        creo_bbox=creo_bbox,
        rot_tol=1e-6,
        trans_tol_mm=1e-4,
        bbox_tol_mm=1e-2,
        native_executed=True,
        saved_reloaded=reloaded,
    )
    cg_err_mm = math.sqrt(sum((act_cg_world[i] - exp_cg_world[i]) ** 2 for i in range(3)))
    # Also compute exact 12-corner world error using read-back Creo transform vs expected
    act_r = creo_poses[0]["rotation_matrix_col_vec"]
    act_t = creo_poses[0]["translation_mm"]
    corner_errors_mm = [
        {
            "vertex_index": idx,
            "local_mm": local_verts_mm[idx],
            "expected_world_mm": expected_verts_world[idx],
            "actual_world_mm": _xf_pt(act_r, act_t, local_verts_mm[idx]),
            "err_mm": math.sqrt(
                sum(
                    (_xf_pt(act_r, act_t, local_verts_mm[idx])[k] - expected_verts_world[idx][k])
                    ** 2
                    for k in range(3)
                )
            ),
        }
        for idx in range(len(local_verts_mm))
    ]
    max_corner_err_mm = max(c["err_mm"] for c in corner_errors_mm)
    d5_pass = (
        pose_cmp["verdict"] == "assembly_fixed_pass"
        and cg_err_mm <= 1e-2
        and max_corner_err_mm <= 1e-2
    )
    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "euler_deg_xyz": [19.0, -23.0, 37.0],
        "rotation_matrix_col_vec": r,
        "translation_mm": t_mm,
        "part_model_id": part_mid,
        "asm_model_id": asm_mid,
        "saved_file_reloaded_and_verified": reloaded,
        "expected_cg_world_mm": exp_cg_world,
        "actual_cg_world_mm": act_cg_world,
        "cg_err_mm": cg_err_mm,
        "max_corner_err_mm": max_corner_err_mm,
        "corner_comparisons": corner_errors_mm,
        "pose_comparison": pose_cmp,
        "verdict": "PASS" if d5_pass else "FAIL",
    }
    D5_REPORT_PATH.write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print(
        f"  [D5 ] verdict={report['verdict']} maxRot={pose_cmp['max_rot_err']:.2e} "
        f"maxTrans={pose_cmp['max_trans_err_mm']:.2e}mm "
        f"maxCorner={max_corner_err_mm:.2e}mm "
        f"bboxErr={(pose_cmp['bbox_check'] or {}).get('max_abs_err_mm'):.2e}mm "
        f"cgErr={cg_err_mm:.2e}mm reloaded={reloaded}",
        flush=True,
    )
    return report


def _build_std_nested_package(pkg_dir: Path) -> Path:
    if pkg_dir.exists():
        shutil.rmtree(pkg_dir)
    (pkg_dir / "parts").mkdir(parents=True)
    (pkg_dir / "assemblies").mkdir(parents=True)

    l_graph, _ = _l_bracket_ir()
    parts_ir = {
        "std_base_plate": {
            "schema_version": "0.8.0-mechdog-draft",
            "units": "meters",
            "nodes": [
                {
                    "id": "b1",
                    "type": "box",
                    "ref": {"datum": "front"},
                    "width": 0.16,
                    "depth": 0.10,
                    "height": 0.012,
                }
            ],
        },
        "std_l_bracket": l_graph,
        "std_shaft_pin": {
            "schema_version": "0.8.0-mechdog-draft",
            "units": "meters",
            "nodes": [
                {
                    "id": "sk1",
                    "type": "sketch",
                    "ref": {"datum": "front"},
                    "frame": {"origin": [0, 0, 0], "xdir": [1, 0, 0], "ydir": [0, 1, 0]},
                    "profile": [{"kind": "circle", "cx": 0, "cy": 0, "diameter": 0.016}],
                },
                {
                    "id": "ext1",
                    "type": "extrude",
                    "sketch": "sk1",
                    "operation": "boss",
                    "end": "blind",
                    "depth": 0.08,
                },
            ],
        },
        "std_spacer_ring": {
            "schema_version": "0.8.0-mechdog-draft",
            "units": "meters",
            "nodes": [
                {
                    "id": "sk1",
                    "type": "sketch",
                    "ref": {"datum": "front"},
                    "frame": {"origin": [0, 0, 0], "xdir": [1, 0, 0], "ydir": [0, 1, 0]},
                    "profile": [
                        {"kind": "circle", "cx": 0, "cy": 0, "diameter": 0.028},
                        {"kind": "circle", "cx": 0, "cy": 0, "diameter": 0.016},
                    ],
                },
                {
                    "id": "ext1",
                    "type": "extrude",
                    "sketch": "sk1",
                    "operation": "boss",
                    "end": "blind",
                    "depth": 0.01,
                },
            ],
        },
    }
    part_entries = []
    for k, g in parts_ir.items():
        rel = f"parts/{k}.ir.json"
        (pkg_dir / rel).write_text(json.dumps(g, indent=2) + "\n", encoding="utf-8")
        part_entries.append({"part_key": k, "source_name": f"{k}.SLDPRT", "file": rel})

    sub_graph = {
        "schema_version": "0.8.0-mechdog-draft",
        "units": "meters",
        "nodes": [
            {
                "id": "c_pin",
                "type": "component",
                "source": {"part_key": "std_shaft_pin"},
                "transform": _t13(_rot_xyz(0, 0, 0), [0.0, 0.0, 0.0]),
            },
            {
                "id": "c_ring1",
                "type": "component",
                "source": {"part_key": "std_spacer_ring"},
                "transform": _t13(_rot_xyz(0, 0, 0), [0.0, 0.0, 0.015]),
            },
            {
                "id": "c_ring2",
                "type": "component",
                "source": {"part_key": "std_spacer_ring"},
                "transform": _t13(_rot_xyz(0, 0, 0), [0.0, 0.0, 0.055]),
            },
        ],
    }
    top_graph = {
        "schema_version": "0.8.0-mechdog-draft",
        "units": "meters",
        "nodes": [
            {
                "id": "c_base",
                "type": "component",
                "source": {"part_key": "std_base_plate"},
                "transform": _t13(_rot_xyz(0, 0, 0), [0.0, 0.0, 0.0]),
            },
            {
                "id": "c_brkt1",
                "type": "component",
                "source": {"part_key": "std_l_bracket"},
                "transform": _t13(_rot_xyz(0, 0, 0), [-0.075, -0.02, 0.012]),
            },
            {
                "id": "c_brkt2",
                "type": "component",
                "source": {"part_key": "std_l_bracket"},
                "transform": _t13(_rot_xyz(0, 0, 180), [0.075, 0.02, 0.012]),
            },
            {
                "id": "c_sub1",
                "type": "component",
                "source": {"part_key": "std_shaft_subasm"},
                "transform": _t13(_rot_xyz(0, 90, 0), [-0.04, -0.03, 0.05]),
            },
            {
                "id": "c_sub2",
                "type": "component",
                "source": {"part_key": "std_shaft_subasm"},
                "transform": _t13(_rot_xyz(0, 90, 15), [-0.04, 0.03, 0.05]),
            },
        ],
    }
    (pkg_dir / "assemblies" / "std_shaft_subasm.ir.json").write_text(
        json.dumps(sub_graph, indent=2) + "\n", encoding="utf-8"
    )
    (pkg_dir / "assemblies" / "std_gearbox_frame_asm.ir.json").write_text(
        json.dumps(top_graph, indent=2) + "\n", encoding="utf-8"
    )

    create_package(
        pkg_dir,
        task_id="m3_std_nested",
        source_cad="solidworks",
        source_version="2026_synthetic_d5_verified",
        parts=part_entries,
        assemblies=[
            {
                "asm_key": "std_shaft_subasm",
                "source_name": "std_shaft_subasm.SLDASM",
                "file": "assemblies/std_shaft_subasm.ir.json",
            },
            {
                "asm_key": "std_gearbox_frame_asm",
                "source_name": "std_gearbox_frame_asm.SLDASM",
                "file": "assemblies/std_gearbox_frame_asm.ir.json",
            },
        ],
        build_order=[
            {"kind": "part", "key": "std_base_plate"},
            {"kind": "part", "key": "std_l_bracket"},
            {"kind": "part", "key": "std_shaft_pin"},
            {"kind": "part", "key": "std_spacer_ring"},
            {"kind": "assembly", "key": "std_shaft_subasm"},
            {"kind": "assembly", "key": "std_gearbox_frame_asm"},
        ],
    )
    return pkg_dir


def _build_mechdog_nested_package(pkg_dir: Path) -> tuple[Path, dict[str, Any]]:
    if pkg_dir.exists():
        shutil.rmtree(pkg_dir)
    (pkg_dir / "parts").mkdir(parents=True)
    (pkg_dir / "assemblies").mkdir(parents=True)

    # First perform honest offline check on the FULL raw HC-SR04 assembly
    raw_hc_path = MECHDOG_ROOT / "assemblies" / "HC-SR04 Ping Sensor Assem.SLDASM.ir.json"
    raw_hc = json.loads(raw_hc_path.read_text(encoding="utf-8"))
    raw_hc_graph = raw_hc["ir"]["graph"]
    raw_hc_gaps = []
    try:
        compile_assembly_fixed(raw_hc_graph, {}, assembly_name="hc_sr04_full_audit")
    except AssemblyCompilationError as exc:
        raw_hc_gaps = exc.gaps

    # Copy real compilable MechDog parts into crosscad-package/1 with clean ASCII part_keys
    real_part_files = [
        "Donusturucu.SLDPRT.ir.json",
        "HC-SR04 Kristal.SLDPRT.ir.json",
        "3lu pin Pin 90 Derece Pin bağlantısı.SLDPRT.ir.json",
        "Cpu1 SMT.SLDPRT.ir.json",
        "Sensor tutucu.SLDPRT.ir.json",
        "Horn Servo.SLDPRT.ir.json",
        "OrtaBacakServoTutucu1XYZ.SLDPRT.ir.json",
    ]
    used_keys: set[str] = set()
    stem_to_key: dict[str, str] = {}
    part_entries: list[dict[str, Any]] = []
    for fname in real_part_files:
        src = MECHDOG_ROOT / "parts" / fname
        raw = json.loads(src.read_text(encoding="utf-8"))
        src_name = raw.get("source_name") or fname.replace(".ir.json", "")
        key = derive_part_key(src_name, used_keys)
        rel = f"parts/{key}.ir.json"
        shutil.copy2(src, pkg_dir / rel)
        part_entries.append({"part_key": key, "source_name": src_name, "file": rel})
        stem_to_key[Path(src_name).stem.lower()] = key

    # Extract REAL component transforms from HC-SR04 Ping Sensor Assem.SLDASM.ir.json
    sub_nodes: list[dict[str, Any]] = []
    for node in raw_hc_graph["nodes"]:
        if node.get("type") != "component":
            continue
        raw_name = Path((node.get("source") or {}).get("path", "")).name
        # Strip _rebuild suffix when matching source part name
        stem = Path(raw_name).stem
        if stem.lower().endswith("_rebuild"):
            stem = stem[: -len("_rebuild")]
        pk = stem_to_key.get(stem.lower())
        if pk is None:
            continue
        # Keep up to 2 Cpu1 SMT to match 6-part subassembly target (plus 2 Donusturucu, 1 Kristal, 1 3lu pin)
        if (
            pk == stem_to_key["cpu1 smt"]
            and sum(1 for n in sub_nodes if n["source"]["part_key"] == pk) >= 2
        ):
            continue
        sub_nodes.append(
            {
                "id": f"md_{len(sub_nodes) + 1}",
                "type": "component",
                "source": {"part_key": pk},
                "transform": list(node["transform"]),
            }
        )

    sub_graph = {
        "schema_version": "0.8.0-mechdog-draft",
        "units": "meters",
        "nodes": sub_nodes,
    }
    top_graph = {
        "schema_version": "0.8.0-mechdog-draft",
        "units": "meters",
        "nodes": [
            {
                "id": "c_hc_core",
                "type": "component",
                "source": {"part_key": "hc_sr04_core"},
                "transform": _t13(_rot_xyz(0, 0, 0), [0.0, 0.0, 0.0]),
            },
            {
                "id": "c_sensor_mnt",
                "type": "component",
                "source": {"part_key": stem_to_key["sensor tutucu"]},
                "transform": _t13(_rot_xyz(0, 0, 0), [0.0, 0.035, 0.0]),
            },
            {
                "id": "c_horn_1",
                "type": "component",
                "source": {"part_key": stem_to_key["horn servo"]},
                "transform": _t13(_rot_xyz(90, 0, 0), [0.045, 0.0, 0.0]),
            },
            {
                "id": "c_horn_2",
                "type": "component",
                "source": {"part_key": stem_to_key["horn servo"]},
                "transform": _t13(_rot_xyz(-90, 0, 180), [-0.045, 0.0, 0.0]),
            },
            {
                "id": "c_servo_bkt",
                "type": "component",
                "source": {"part_key": stem_to_key["ortabacakservotutucu1xyz"]},
                "transform": _t13(_rot_xyz(0, 15, 0), [0.0, -0.04, 0.01]),
            },
        ],
    }

    (pkg_dir / "assemblies" / "hc_sr04_core.ir.json").write_text(
        json.dumps(sub_graph, indent=2) + "\n", encoding="utf-8"
    )
    (pkg_dir / "assemblies" / "mechdog_sensor_unit.ir.json").write_text(
        json.dumps(top_graph, indent=2) + "\n", encoding="utf-8"
    )

    build_order = [{"kind": "part", "key": e["part_key"]} for e in part_entries]
    build_order.extend(
        [
            {"kind": "assembly", "key": "hc_sr04_core"},
            {"kind": "assembly", "key": "mechdog_sensor_unit"},
        ]
    )
    create_package(
        pkg_dir,
        task_id="m3_mechdog_nested",
        source_cad="solidworks",
        source_version="34.0.0_ir_package_real_transforms",
        parts=part_entries,
        assemblies=[
            {
                "asm_key": "hc_sr04_core",
                "source_name": "HC-SR04_Core.SLDASM",
                "file": "assemblies/hc_sr04_core.ir.json",
            },
            {
                "asm_key": "mechdog_sensor_unit",
                "source_name": "MechDog_Sensor_Unit.SLDASM",
                "file": "assemblies/mechdog_sensor_unit.ir.json",
            },
        ],
        build_order=build_order,
    )
    audit = {
        "raw_hc_sr04_total_components": sum(
            1 for n in raw_hc_graph["nodes"] if n.get("type") == "component"
        ),
        "raw_hc_sr04_gap_count": len(raw_hc_gaps),
        "excluded_blocked_parts": [
            "PCB.SLDPRT (FAKE_ZERO_ANCHOR)",
            "14lu SMT pin.SLDPRT (GAP_UNSUPPORTED_SUBMODE)",
        ],
        "hc_sr04_core_real_sw_instances": len(sub_nodes),
    }
    return pkg_dir, audit


async def _async_main(step: str) -> int:
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    report: dict[str, Any] = {}
    if CONV_REPORT_PATH.is_file() and step != "all":
        report = json.loads(CONV_REPORT_PATH.read_text(encoding="utf-8"))
    report.update(
        {
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "creo_version": "Creo Parametric 10.0.0.0 (release_numeric=42)",
        }
    )

    hashes_before = _snapshot_tree_hashes(MECHDOG_ROOT) if step in ("mechdog", "all") else {}

    async with CreoSerialClient(REPO_ROOT) as client:
        if step in ("d5", "all"):
            d5_rep = await _run_d5_smoke(client)
            report["d5_rotation_smoke"] = d5_rep
            if d5_rep["verdict"] != "PASS":
                print("D5 SMOKE FAILED — STOPPING BEFORE ASSEMBLIES!", flush=True)
                CONV_REPORT_PATH.write_text(
                    json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
                )
                return 2

        if step in ("std", "all"):
            print("\n=== STEP 3.2A: SYNTHETIC STANDARD NESTED ASSEMBLY ===", flush=True)
            pkg_dir = _build_std_nested_package(REPORT_DIR / "pkg_std_nested")
            pkg = load_package(pkg_dir)
            orch = AssemblyOrchestrator(pkg, client, REPORT_DIR / "work_std_nested")
            report["std_nested_assembly"] = await orch.run()

        if step in ("mechdog", "all"):
            print("\n=== STEP 3.2B: REAL MECHDOG NESTED SUBASSEMBLY ===", flush=True)
            pkg_dir, audit = _build_mechdog_nested_package(REPORT_DIR / "pkg_mechdog_nested")
            pkg = load_package(pkg_dir)
            orch = AssemblyOrchestrator(pkg, client, REPORT_DIR / "work_mechdog_nested")
            md_rep = await orch.run()
            md_rep["raw_hc_sr04_audit"] = audit
            hashes_after = _snapshot_tree_hashes(MECHDOG_ROOT)
            changed = [
                k
                for k in set(hashes_before) | set(hashes_after)
                if hashes_before.get(k) != hashes_after.get(k)
            ]
            md_rep["read_only_hash_verified"] = len(changed) == 0
            md_rep["changed_source_files"] = changed
            report["mechdog_nested_assembly"] = md_rep

    CONV_REPORT_PATH.write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print(f"\nSaved M3 conversion report: {CONV_REPORT_PATH}", flush=True)
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--step", choices=("d5", "std", "mechdog", "all"), default="all")
    args = parser.parse_args()
    return asyncio.run(_async_main(args.step))


if __name__ == "__main__":
    raise SystemExit(main())
