"""C3 Spike orchestrator: build 8 test .prt parts, compile probe, run read-only Spike 1-4 (MIT).

Strict single-channel discipline:
  - Phase A builds all 8 fresh .prt parts via live Creo 10 MCP and closes MCP cleanly.
  - Phase B compiles standalone build/c3_spike_probe.exe (zero edits to native/*.cpp),
    records SHA-256 before/after every .prt, and executes read-only probes serially.
  - Phase C compares extracted geometry/parameters/anchors vs analytical ground truth
    and saves raw evidence to crosscad_bridge/reports/spike/c3_spike_raw.json.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import math
import os
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
BRIDGE_ROOT = Path(r"D:\机械三维软件互通项目研究\crosscad_bridge")
PARTS_DIR = REPO_ROOT / "build" / "spike_parts"
PROBE_OUT_DIR = REPO_ROOT / "build" / "spike_out"
PROBE_EXE = REPO_ROOT / "build" / "c3_spike_probe.exe"
PROBE_SRC = REPO_ROOT / "tools" / "spike" / "c3_spike_probe.cpp"
RAW_JSON_PATH = BRIDGE_ROOT / "reports" / "spike" / "c3_spike_raw.json"

for _p in (str(REPO_ROOT / "src"), str(BRIDGE_ROOT)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from orchestrator.creo_client import CreoSerialClient  # noqa: E402


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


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


def _matvec(r: list[list[float]], v: list[float]) -> list[float]:
    return [
        r[0][0] * v[0] + r[0][1] * v[1] + r[0][2] * v[2],
        r[1][0] * v[0] + r[1][1] * v[1] + r[1][2] * v[2],
        r[2][0] * v[0] + r[2][1] * v[1] + r[2][2] * v[2],
    ]


def _vec_dist(a: list[float], b: list[float]) -> float:
    return math.sqrt(sum((float(a[i]) - float(b[i])) ** 2 for i in range(len(a))))


def _rect_entities(x0: float, y0: float, x1: float, y1: float) -> list[dict[str, Any]]:
    return [
        {"type": "line", "name": "e1", "start": [x0, y0], "end": [x1, y0]},
        {"type": "line", "name": "e2", "start": [x1, y0], "end": [x1, y1]},
        {"type": "line", "name": "e3", "start": [x1, y1], "end": [x0, y1]},
        {"type": "line", "name": "e4", "start": [x0, y1], "end": [x0, y0]},
    ]


def _compile_probe() -> Path:
    cfg = json.loads((REPO_ROOT / "config.json").read_text(encoding="utf-8"))
    creo_root = Path(cfg["creo_root"])
    sdk = creo_root / "Common Files" / "protoolkit"
    inc = sdk / "includes"
    lib_dir = sdk / "x86e_win64" / "obj"
    vcvars = cfg["vcvars64_env"]

    env = dict(os.environ)
    env["INCLUDE"] = vcvars["INCLUDE"]
    env["LIB"] = vcvars["LIB"]
    env["PATH"] = vcvars["PATH"]

    build_dir = REPO_ROOT / "build"
    build_dir.mkdir(parents=True, exist_ok=True)
    obj = build_dir / "c3_spike_probe.obj"

    vc_bin = Path(vcvars["PATH"].split(";")[0])
    cl_exe = str(vc_bin / "cl.exe")
    link_exe = str(vc_bin / "link.exe")

    cl_cmd = [
        cl_exe,
        "/nologo",
        "/MD",
        "/EHsc",
        "/std:c++17",
        "/utf-8",
        "/bigobj",
        "/W3",
        "/DPRO_MACHINE=36",
        "/DPRO_OS=4",
        "/DPRO_USE_VAR_ARGS",
        f"/I{inc}",
        f"/I{REPO_ROOT / 'native'}",
        "/c",
        str(PROBE_SRC),
        f"/Fo{obj}",
    ]
    print("Compiling c3_spike_probe.cpp ...", flush=True)
    r1 = subprocess.run(cl_cmd, env=env, capture_output=True, text=True)
    if r1.returncode != 0:
        print(r1.stdout, flush=True)
        print(r1.stderr, flush=True)
        raise RuntimeError(f"cl failed (rc={r1.returncode})")

    libs = [
        str(lib_dir / n) for n in ("protkmd_NU.lib", "ptasyncmd.lib", "ucore.lib", "udata.lib")
    ] + [
        "kernel32.lib",
        "user32.lib",
        "wsock32.lib",
        "advapi32.lib",
        "mpr.lib",
        "winspool.lib",
        "netapi32.lib",
        "psapi.lib",
        "gdi32.lib",
        "shell32.lib",
        "comdlg32.lib",
        "ole32.lib",
        "ws2_32.lib",
    ]
    link_cmd = [link_exe, "/nologo", "/MACHINE:X64", f"/OUT:{PROBE_EXE}", str(obj), *libs]
    print("Linking c3_spike_probe.exe ...", flush=True)
    r2 = subprocess.run(link_cmd, env=env, capture_output=True, text=True)
    if r2.returncode != 0:
        print(r2.stdout, flush=True)
        print(r2.stderr, flush=True)
        raise RuntimeError(f"link failed (rc={r2.returncode})")
    print(f"Built {PROBE_EXE}", flush=True)
    return PROBE_EXE


def _spike_part_specs() -> dict[str, dict[str, Any]]:
    xy = {"origin": [0.0, 0.0, 0.0], "u_axis": [1.0, 0.0, 0.0], "v_axis": [0.0, 1.0, 0.0]}
    # Tilted plane: Ry(25) * Rz(35) at origin [15, -10, 20]
    rot = _rot_xyz(0.0, 25.0, 35.0)
    tilted_u = _matvec(rot, [1.0, 0.0, 0.0])
    tilted_v = _matvec(rot, [0.0, 1.0, 0.0])
    tilted_plane = {"origin": [15.0, -10.0, 20.0], "u_axis": tilted_u, "v_axis": tilted_v}

    # Mixed sketch with line + circle + arc + spline + construction line
    def _mixed_profile_entities() -> list[dict[str, Any]]:
        return [
            {"type": "line", "name": "l1", "start": [0.0, 0.0], "end": [40.0, 0.0]},
            {"type": "line", "name": "l2", "start": [40.0, 0.0], "end": [40.0, 20.0]},
            {
                "type": "arc",
                "name": "a1",
                "center": [30.0, 20.0],
                "radius": 10.0,
                "start_angle": 0.0,
                "end_angle": 90.0,
            },
            {
                "type": "spline",
                "name": "sp1",
                "points": [[30.0, 30.0], [18.0, 34.0], [8.0, 27.0], [0.0, 20.0]],
            },
            {"type": "line", "name": "l3", "start": [0.0, 20.0], "end": [0.0, 0.0]},
            {
                "type": "circle",
                "name": "c_hole",
                "center": [15.0, 12.0],
                "radius": 5.0,
            },
            {
                "type": "line",
                "name": "cl_ref",
                "start": [-5.0, 12.0],
                "end": [45.0, 12.0],
                "construction": True,
            },
        ]

    # Spike 2: extrude blind/symmetric/through_all + revolve 360 centerline + revolve 180 datum axis
    sp2_ops = [
        {
            "op": "sketch",
            "label": "sk_blind",
            "plane": xy,
            "entities": _rect_entities(-30.0, -20.0, 30.0, 20.0),
        },
        {
            "op": "extrude",
            "label": "ext_blind",
            "sketch": "sk_blind",
            "depth": 40.0,
            "mode": "add",
        },
        {
            "op": "sketch",
            "label": "sk_sym",
            "plane": {
                "origin": [0.0, 0.0, 20.0],
                "u_axis": [1.0, 0.0, 0.0],
                "v_axis": [0.0, 1.0, 0.0],
            },
            "entities": _rect_entities(-15.0, -10.0, 15.0, 10.0),
        },
        {
            "op": "extrude",
            "label": "ext_sym",
            "sketch": "sk_sym",
            "depth": 24.0,
            "direction": "symmetric",
            "mode": "add",
        },
        {
            "op": "sketch",
            "label": "sk_cut",
            "plane": xy,
            "entities": [{"type": "circle", "name": "c1", "center": [0.0, 0.0], "radius": 6.0}],
        },
        {
            "op": "extrude",
            "label": "ext_cut_all",
            "sketch": "sk_cut",
            "depth": 80.0,
            "depth_type": "through_all",
            "direction": "positive",
            "mode": "cut",
        },
        {
            "op": "sketch",
            "label": "sk_rev360",
            "plane": {
                "origin": [60.0, 0.0, 0.0],
                "u_axis": [1.0, 0.0, 0.0],
                "v_axis": [0.0, 0.0, 1.0],
            },
            "entities": [
                {"type": "centerline", "name": "ax0", "start": [0.0, -5.0], "end": [0.0, 25.0]},
                {"type": "line", "name": "r1", "start": [5.0, 0.0], "end": [12.0, 0.0]},
                {"type": "line", "name": "r2", "start": [12.0, 0.0], "end": [12.0, 20.0]},
                {"type": "line", "name": "r3", "start": [12.0, 20.0], "end": [5.0, 20.0]},
                {"type": "line", "name": "r4", "start": [5.0, 20.0], "end": [5.0, 0.0]},
            ],
        },
        {
            "op": "revolve",
            "label": "rev_360",
            "sketch": "sk_rev360",
            "angle": 360.0,
            "mode": "add",
        },
        {
            "op": "datum_axis",
            "label": "rev_ext_axis",
            "references": [
                {"kind": "datum_plane", "axis": "y"},
                {"kind": "datum_plane", "axis": "z"},
            ],
        },
        {
            "op": "sketch",
            "label": "sk_rev180",
            "plane": {
                "origin": [0.0, 0.0, 0.0],
                "u_axis": [1.0, 0.0, 0.0],
                "v_axis": [0.0, 1.0, 0.0],
            },
            "entities": _rect_entities(90.0, 4.0, 102.0, 14.0),
        },
        {
            "op": "revolve",
            "label": "rev_180",
            "sketch": "sk_rev180",
            "axis": {"kind": "datum_axis_feature", "label": "rev_ext_axis"},
            "angle": 180.0,
            "mode": "add",
        },
    ]

    # Spike 3: 5 cases
    box_60_40_30 = [
        {
            "op": "sketch",
            "label": "sk_b",
            "plane": xy,
            "entities": _rect_entities(-30.0, -20.0, 30.0, 20.0),
        },
        {"op": "extrude", "label": "box_b", "sketch": "sk_b", "depth": 30.0, "mode": "add"},
    ]

    # Rounded-corner plate for tangent chain
    r_chain_ops = [
        {
            "op": "sketch",
            "label": "sk_p",
            "plane": xy,
            "entities": _rect_entities(-30.0, -20.0, 30.0, 20.0),
        },
        {"op": "extrude", "label": "plate_p", "sketch": "sk_p", "depth": 20.0, "mode": "add"},
        {
            "op": "round",
            "label": "rnd_corners",
            "size": 8.0,
            "propagate": "single",
            "references": [
                {
                    "edge": {
                        "kind": "geometry_selector",
                        "target": "edge",
                        "endpoints_mm": [[30.0, 20.0, 0.0], [30.0, 20.0, 20.0]],
                        "tolerance_mm": 0.5,
                    }
                },
                {
                    "edge": {
                        "kind": "geometry_selector",
                        "target": "edge",
                        "endpoints_mm": [[-30.0, 20.0, 0.0], [-30.0, 20.0, 20.0]],
                        "tolerance_mm": 0.5,
                    }
                },
                {
                    "edge": {
                        "kind": "geometry_selector",
                        "target": "edge",
                        "endpoints_mm": [[-30.0, -20.0, 0.0], [-30.0, -20.0, 20.0]],
                        "tolerance_mm": 0.5,
                    }
                },
                {
                    "edge": {
                        "kind": "geometry_selector",
                        "target": "edge",
                        "endpoints_mm": [[30.0, -20.0, 0.0], [30.0, -20.0, 20.0]],
                        "tolerance_mm": 0.5,
                    }
                },
            ],
        },
        {
            "op": "round",
            "label": "rnd_top_chain",
            "size": 3.0,
            "propagate": "chain",
            "references": [
                {
                    "edge": {
                        "kind": "geometry_selector",
                        "target": "edge",
                        "point_mm": [0.0, 20.0, 20.0],
                        "tolerance_mm": 0.5,
                    }
                },
            ],
        },
    ]

    return {
        "c3_sp1_base_sketch": {
            "mode": "spike14",
            "meta": {
                "expected_frame": {
                    "origin": [0.0, 0.0, 0.0],
                    "xdir": [1.0, 0.0, 0.0],
                    "ydir": [0.0, 1.0, 0.0],
                }
            },
            "ops": [
                {
                    "op": "sketch",
                    "label": "sk_mix",
                    "plane": xy,
                    "entities": _mixed_profile_entities(),
                },
                {
                    "op": "extrude",
                    "label": "ext_mix",
                    "sketch": "sk_mix",
                    "depth": 25.0,
                    "mode": "add",
                },
            ],
        },
        "c3_sp1_tilted_sketch": {
            "mode": "spike14",
            "meta": {
                "expected_frame": {
                    "origin": [15.0, -10.0, 20.0],
                    "xdir": tilted_u,
                    "ydir": tilted_v,
                }
            },
            "ops": [
                {
                    "op": "sketch",
                    "label": "sk_tilt",
                    "plane": tilted_plane,
                    "entities": _mixed_profile_entities(),
                },
                {
                    "op": "extrude",
                    "label": "ext_tilt",
                    "sketch": "sk_tilt",
                    "depth": 12.0,
                    "mode": "add",
                },
            ],
        },
        "c3_sp2_extrude_revolve": {
            "mode": "spike2",
            "meta": {
                "expected_depths": {"ext_blind": 40.0, "ext_sym": 24.0},
                "expected_angles": {"rev_360": 360.0, "rev_180": 180.0},
            },
            "ops": sp2_ops,
        },
        "c3_sp3_1_straight_round": {
            "mode": "spike3",
            "meta": {
                "kind": "line",
                "near_mm": [30.0, 0.0, 30.0],
                "dir": [0.0, 1.0, 0.0],
                "length_mm": 40.0,
                "size_mm": 5.0,
            },
            "ops": [
                *box_60_40_30,
                {
                    "op": "round",
                    "label": "rnd_straight",
                    "size": 5.0,
                    "propagate": "single",
                    "references": [
                        {
                            "edge": {
                                "kind": "geometry_selector",
                                "target": "edge",
                                "endpoints_mm": [[30.0, -20.0, 30.0], [30.0, 20.0, 30.0]],
                                "tolerance_mm": 0.5,
                            }
                        }
                    ],
                },
            ],
        },
        "c3_sp3_2_arc_round": {
            "mode": "spike3",
            "meta": {
                "kind": "circle",
                "center_mm": [0.0, 0.0, 30.0],
                "axis": [0.0, 0.0, 1.0],
                "radius_mm": 25.0,
                "length_mm": 2.0 * math.pi * 25.0,
                "size_mm": 4.0,
            },
            "ops": [
                {
                    "op": "sketch",
                    "label": "sk_cyl",
                    "plane": xy,
                    "entities": [
                        {"type": "circle", "name": "c1", "center": [0.0, 0.0], "radius": 25.0}
                    ],
                },
                {
                    "op": "extrude",
                    "label": "cyl_body",
                    "sketch": "sk_cyl",
                    "depth": 30.0,
                    "mode": "add",
                },
                {
                    "op": "round",
                    "label": "rnd_arc",
                    "size": 4.0,
                    "propagate": "chain",
                    "references": [
                        {
                            "edge": {
                                "kind": "geometry_selector",
                                "target": "edge",
                                "center_mm": [0.0, 0.0, 30.0],
                                "radius_mm": 25.0,
                                "axis": [0.0, 0.0, 1.0],
                                "full_circle": True,
                                "tolerance_mm": 0.5,
                            }
                        }
                    ],
                },
            ],
        },
        "c3_sp3_3_tangent_chain": {
            "mode": "spike3",
            "meta": {
                "kind": "tangent_chain",
                "size_mm": 3.0,
                "expected_perimeter_mm": 2 * (60 - 16) + 2 * (40 - 16) + 2 * math.pi * 8,
            },
            "ops": r_chain_ops,
        },
        "c3_sp3_4_equal_chamfer": {
            "mode": "spike3",
            "meta": {
                "kind": "line",
                "near_mm": [30.0, 0.0, 30.0],
                "dir": [0.0, 1.0, 0.0],
                "length_mm": 40.0,
                "size_mm": 4.0,
            },
            "ops": [
                *box_60_40_30,
                {
                    "op": "chamfer",
                    "label": "chm_eq",
                    "size": 4.0,
                    "propagate": "single",
                    "references": [
                        {
                            "edge": {
                                "kind": "geometry_selector",
                                "target": "edge",
                                "endpoints_mm": [[30.0, -20.0, 30.0], [30.0, 20.0, 30.0]],
                                "tolerance_mm": 0.5,
                            }
                        }
                    ],
                },
            ],
        },
        "c3_sp3_5_hole_then_round": {
            "mode": "spike3",
            "meta": {
                "kind": "circle",
                "center_mm": [18.0, 0.0, 30.0],
                "axis": [0.0, 0.0, 1.0],
                "radius_mm": 10.0,
                "length_mm": 2.0 * math.pi * 10.0,
                "size_mm": 3.0,
            },
            "ops": [
                *box_60_40_30,
                {
                    "op": "sketch",
                    "label": "sk_hole",
                    "plane": xy,
                    "entities": [
                        {"type": "circle", "name": "c_h", "center": [18.0, 0.0], "radius": 10.0}
                    ],
                },
                {
                    "op": "extrude",
                    "label": "cut_hole",
                    "sketch": "sk_hole",
                    "depth": 35.0,
                    "mode": "cut",
                },
                {
                    "op": "round",
                    "label": "rnd_hole_rim",
                    "size": 3.0,
                    "propagate": "chain",
                    "references": [
                        {
                            "edge": {
                                "kind": "geometry_selector",
                                "target": "edge",
                                "center_mm": [18.0, 0.0, 30.0],
                                "radius_mm": 10.0,
                                "axis": [0.0, 0.0, 1.0],
                                "full_circle": True,
                                "tolerance_mm": 0.5,
                            }
                        }
                    ],
                },
            ],
        },
    }


async def _phase_a_build_parts(specs: dict[str, dict[str, Any]]) -> dict[str, str]:
    PARTS_DIR.mkdir(parents=True, exist_ok=True)
    built_paths: dict[str, str] = {}
    async with CreoSerialClient(REPO_ROOT) as client:
        for name, spec in specs.items():
            print(f"[BUILD] {name} ...", flush=True)
            is_err, init = await client.call_tool(
                "creo_execute_plan",
                {
                    "model_name": name,
                    "model_type": "part",
                    "replace_if_exists": True,
                    "verify_mode": "final_reload",
                    "operations": spec["ops"],
                    "wait_seconds": 30,
                },
            )
            if is_err:
                raise RuntimeError(f"Rejected building {name}: {init}")
            term = await client.wait_job_with_recovery(init, timeout_s=180.0)
            if term.get("status") != "succeeded":
                raise RuntimeError(f"Failed building {name}: {term}")
            part_file = (term.get("result") or {}).get("part_file")
            if not part_file:
                mid = term.get("model_id") or init.get("model_id")
                _, insp = await client.call_tool(
                    "creo_inspect_model", {"model_id": mid, "detail": "compact"}
                )
                part_file = insp.get("part_file")
            src = Path(part_file)
            dst = PARTS_DIR / f"{name}.prt"
            shutil.copy2(src, dst)
            built_paths[name] = str(dst)
            print(f"[BUILD] {name} OK -> {dst} (sha={_sha256_file(dst)[:12]})", flush=True)
    return built_paths


def _run_probe_batch(jobs: list[dict[str, str]]) -> None:
    cfg = json.loads((REPO_ROOT / "config.json").read_text(encoding="utf-8"))
    common = Path(cfg["creo_root"]) / "Common Files"
    env = dict(os.environ)
    env["PRO_COMM_MSG_EXE"] = str(common / "x86e_win64" / "obj" / "pro_comm_msg.exe")
    creo_dirs = [str(common / p) for p in ("x86e_win64/lib", "x86e_win64/obj", "libs/dfor/lib")]
    env["PATH"] = ";".join(creo_dirs + [env.get("PATH", "")])
    manifest_path = PROBE_OUT_DIR / "batch_manifest.json"
    manifest_path.write_text(json.dumps({"jobs": jobs}, indent=2), encoding="utf-8")
    cmd = [str(PROBE_EXE), "batch", str(manifest_path)]
    res = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=300)
    print(res.stdout, flush=True)
    if res.stderr:
        print(res.stderr, flush=True)
    if res.returncode != 0:
        print(f"WARNING: batch probe exited rc={res.returncode}", flush=True)


def _eval_spike1(spec: dict[str, Any], probe: dict[str, Any]) -> dict[str, Any]:
    exp = spec["meta"]["expected_frame"]
    sections = probe.get("sections") or []
    if not sections:
        return {"ok": False, "error": "no_sections_extracted"}
    # Prefer the first section with non-empty entities.
    chosen = next(
        (s for s in sections if (s.get("section") or {}).get("entities")),
        sections[0],
    )
    sec = chosen.get("section") or {}
    fr = sec.get("frame") or {}
    o_err = _vec_dist(fr["origin_mm"], exp["origin"]) if fr else 999.0
    x_err = _vec_dist(fr["xdir"], exp["xdir"]) if fr else 999.0
    y_err = _vec_dist(fr["ydir"], exp["ydir"]) if fr else 999.0
    kinds: dict[str, int] = {}
    constr_count = 0
    for e in sec.get("entities") or []:
        k = str(e.get("kind"))
        kinds[k] = kinds.get(k, 0) + 1
        if e.get("is_construction"):
            constr_count += 1
    return {
        "ok": max(o_err, x_err, y_err) < 1e-4 and bool(kinds),
        "sections_found": len(sections),
        "chosen_feat_id": chosen.get("feat_id"),
        "chosen_feat_type": chosen.get("feat_type_name"),
        "extraction_method": chosen.get("extraction_method"),
        "origin_err_mm": o_err,
        "xdir_err": x_err,
        "ydir_err": y_err,
        "entity_counts": kinds,
        "construction_count": constr_count,
        "constraint_count": len(sec.get("constraints") or []),
        "secdim_count": len(sec.get("secdims") or []),
        "constraint_types": sorted({c.get("type_name") for c in (sec.get("constraints") or [])}),
        "secdim_types": sorted({d.get("type_name") for d in (sec.get("secdims") or [])}),
    }


def _phase_bc_probe(specs: dict[str, dict[str, Any]]) -> dict[str, Any]:
    PROBE_OUT_DIR.mkdir(parents=True, exist_ok=True)
    RAW_JSON_PATH.parent.mkdir(parents=True, exist_ok=True)

    sha_before_map: dict[str, str] = {}
    jobs: list[dict[str, str]] = []
    for name, spec in specs.items():
        prt = PARTS_DIR / f"{name}.prt"
        if not prt.is_file():
            raise FileNotFoundError(f"Missing spike part: {prt}")
        sha_before_map[name] = _sha256_file(prt)
        out_json = PROBE_OUT_DIR / f"{name}.json"
        if out_json.exists():
            out_json.unlink()
        jobs.append({"mode": spec["mode"], "prt_path": str(prt), "out_json": str(out_json)})

    print(f"Running single-session batch probe for {len(jobs)} parts ...", flush=True)
    _run_probe_batch(jobs)

    results: dict[str, Any] = {}
    sha_table: list[dict[str, Any]] = []
    for name, spec in specs.items():
        prt = PARTS_DIR / f"{name}.prt"
        out_json = PROBE_OUT_DIR / f"{name}.json"
        sha_before = sha_before_map[name]
        sha_after = _sha256_file(prt)
        unchanged = sha_before == sha_after
        sha_table.append(
            {
                "part": name,
                "sha256_before": sha_before,
                "sha256_after": sha_after,
                "unchanged": unchanged,
            }
        )
        payload = (
            json.loads(out_json.read_text(encoding="utf-8"))
            if out_json.is_file()
            else {"ok": False, "error": "missing_output_json"}
        )
        entry: dict[str, Any] = {
            "mode": spec["mode"],
            "meta": spec["meta"],
            "sha256_unchanged": unchanged,
            "raw": payload,
        }
        if spec["mode"] == "spike14":
            summ = _eval_spike1(spec, payload)
            entry["summary"] = summ
            print(
                f"  [SP1/4] {name}: ok={summ.get('ok')} "
                f"oErr={summ.get('origin_err_mm')} xErr={summ.get('xdir_err')} "
                f"ents={summ.get('entity_counts')} constrs={summ.get('constraint_count')} "
                f"dims={summ.get('secdim_count')} sha_ok={unchanged}",
                flush=True,
            )
        elif spec["mode"] == "spike2":
            feats = payload.get("features") or []
            print(
                f"  [SP2  ] {name}: ok={payload.get('ok')} features={len(feats)} sha_ok={unchanged}",
                flush=True,
            )
        elif spec["mode"] == "spike3":
            feats = payload.get("features") or []
            for rf in feats:
                s1 = rf.get("strategy1_virtual_sharp_edge") or {}
                s2 = rf.get("strategy2_memcopy_insert_mode") or {}
                print(
                    f"  [SP3  ] {name} feat={rf.get('feat_name')}: "
                    f"S1(surfs={s1.get('round_surface_count')}, edges={len(s1.get('reconstructed_edges') or [])}, {s1.get('elapsed_ms', 0):.1f}ms) | "
                    f"S2(copy={s2.get('copy_error')}, act={s2.get('insert_mode_activate_error')}, "
                    f"direct={len(s2.get('direct_id_samples') or [])}, regen={s2.get('collection_regen_count')}, {s2.get('elapsed_ms', 0):.1f}ms) "
                    f"sha_ok={unchanged}",
                    flush=True,
                )
        results[name] = entry

    final = {
        "report_schema": "crosscad-c3-spike-raw/1",
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "creo_version": "Creo 10.0.0.0",
        "all_sha256_unchanged": all(row["unchanged"] for row in sha_table),
        "sha256_table": sha_table,
        "results": results,
    }
    RAW_JSON_PATH.write_text(json.dumps(final, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\nSaved raw C3 Spike evidence to {RAW_JSON_PATH}", flush=True)
    print(f"ALL SHA-256 UNCHANGED: {final['all_sha256_unchanged']}", flush=True)
    return final


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--step", choices=("all", "build", "compile", "probe"), default="all")
    args = parser.parse_args()
    specs = _spike_part_specs()
    if args.step in ("all", "build"):
        asyncio.run(_phase_a_build_parts(specs))
    if args.step in ("all", "compile"):
        _compile_probe()
    if args.step in ("all", "probe"):
        _phase_bc_probe(specs)


if __name__ == "__main__":
    main()
