"""Creo 10 live verification for v0.109.0 Phase 1 (BUG-165, FEAT-234, FEAT-235, Profile 1.1.0)."""

from __future__ import annotations

import asyncio
import json
import math
import subprocess
import sys
import tempfile
import time
import tracemalloc
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from creo_mechdog import server  # noqa: E402
from creo_mechdog.crosscad.assembly_map import compile_assembly_fixed  # noqa: E402
from creo_mechdog.crosscad.compiler import compile_sw_graph  # noqa: E402
from creo_mechdog.crosscad.exporter import normalize_creo_ir_source  # noqa: E402
from creo_mechdog.crosscad.mate_map import compile_assembly_mates  # noqa: E402
from creo_mechdog.crosscad.profile import validate_profile  # noqa: E402


def _xtop_working_set_mb() -> float | None:
    try:
        out = subprocess.check_output(
            [
                "powershell",
                "-NoProfile",
                "-Command",
                "(Get-Process -Name xtop -ErrorAction SilentlyContinue | "
                "Measure-Object -Property WorkingSet64 -Sum).Sum",
            ],
            text=True,
            timeout=5,
        ).strip()
        if out:
            return round(float(out) / (1024.0 * 1024.0), 2)
    except Exception:
        pass
    return None


async def _wait_job(sub: dict, name: str, *, detail: str = "summary", timeout: int = 180) -> dict:
    if not isinstance(sub, dict):
        raise AssertionError(f"{name} rejected: {sub}")
    job_id = sub.get("job_id")
    if sub.get("status") == "running" and job_id:
        final = await server.creo_get_job(job_id=job_id, detail=detail, wait_seconds=timeout)
    else:
        final = sub
    assert final.get("status") == "succeeded", (
        f"{name} failed: {json.dumps(final, ensure_ascii=False)[:800]}"
    )
    return final


async def _run_plan(
    name: str,
    ops: list[dict],
    *,
    model_name: str | None = None,
    model_id: str | None = None,
    detail: str = "summary",
    verify_mode: str = "final_reload",
) -> dict:
    with tempfile.TemporaryDirectory() as td:
        pf = Path(td) / f"{model_name or 'plan'}.json"
        pf.write_text(json.dumps(ops, ensure_ascii=False), encoding="utf-8")
        kwargs: dict = {
            "plan_file": str(pf),
            "verify_mode": verify_mode,
            "response_detail": detail,
            "wait_seconds": 25,
        }
        if model_id is not None:
            kwargs["model_id"] = model_id
            insp = await server.creo_inspect_model(model_id=model_id, include_summary=True)
            if isinstance(insp, dict) and insp.get("revision") is not None:
                kwargs["expected_revision"] = insp["revision"]
        else:
            kwargs["model_name"] = model_name
            kwargs["replace_if_exists"] = True
        sub = await server.creo_execute_plan(**kwargs)
    final = await _wait_job(sub, name, detail=detail)
    res = final.get("result") or {}
    if verify_mode == "final_reload":
        assert res.get("saved_file_reloaded_and_verified") is True, f"{name} not reloaded/verified"
    vol = res.get("volume_mm3")
    vol_s = f"{vol:.2f}" if isinstance(vol, (int, float)) else "N/A"
    print(
        f"[PASS] {name}: job_id={final['job_id']} model_id={final.get('model_id')} "
        f"V={vol_s} mm3 reloaded={res.get('saved_file_reloaded_and_verified')}"
    )
    return final


async def _verify_bug165() -> dict:
    """BUG-165: multi-entity closed B-spline + periodic B-spline multi-body part."""
    ops = [
        {
            "op": "sketch",
            "label": "sk_bs_multi",
            "plane": "XY",
            "entities": [
                {
                    "type": "b_spline",
                    "name": "bs_top",
                    "degree": 3,
                    "control_points": [[0.0, 0.0], [10.0, 9.0], [20.0, 9.0], [30.0, 0.0]],
                },
                {
                    "type": "b_spline",
                    "name": "bs_bot",
                    "degree": 3,
                    "control_points": [
                        [30.0003, -0.0002],
                        [20.0, -9.0],
                        [10.0, -9.0],
                        [-0.0002, 0.0003],
                    ],
                },
            ],
        },
        {
            "op": "extrude",
            "label": "ext_bs_1",
            "sketch": "sk_bs_multi",
            "mode": "add",
            "depth": 8.0,
        },
        {
            "op": "sketch",
            "label": "sk_bs_periodic",
            "plane": "XY",
            "geometry_tolerance_mm": 0.01,
            "entities": [
                {
                    "type": "b_spline",
                    "name": "bs_per",
                    "degree": 3,
                    "periodic": True,
                    "control_points": [
                        [55.0, 0.0],
                        [45.0, 8.0],
                        [35.0, 0.0],
                        [45.0, -8.0],
                    ],
                }
            ],
        },
        {
            "op": "extrude",
            "label": "ext_bs_2",
            "sketch": "sk_bs_periodic",
            "mode": "add",
            "depth": 6.0,
            "new_body": True,
        },
    ]
    final = await _run_plan("BUG-165 multi-body B-spline", ops, model_name="p1_bug165_bspline")
    res = final["result"]
    assert res["volume_mm3"] > 2000.0
    assert (res.get("counts") or {}).get("bodies") == 2
    return {
        "job_id": final["job_id"],
        "model_id": final["model_id"],
        "volume_mm3": res["volume_mm3"],
        "bodies": (res.get("counts") or {}).get("bodies"),
        "saved_file_reloaded_and_verified": res["saved_file_reloaded_and_verified"],
    }


async def _verify_feat235() -> dict:
    """FEAT-235: Creo->export_ir_source->normalize(design_intent)->recompile->Creo round-trip."""
    ops_src = [
        {
            "op": "sketch",
            "label": "sk_intent",
            "plane": "XY",
            "entities": [
                {"type": "line", "name": "l1", "start": [0.0, 0.0], "end": [40.0, 0.0]},
                {"type": "line", "name": "l2", "start": [40.0, 0.0], "end": [40.0, 20.0]},
                {"type": "line", "name": "l3", "start": [40.0, 20.0], "end": [0.0, 20.0]},
                {"type": "line", "name": "l4", "start": [0.0, 20.0], "end": [0.0, 0.0]},
            ],
            "constraints": [
                {"type": "horizontal", "refs": [{"entity": "l1"}]},
                {"type": "vertical", "refs": [{"entity": "l2"}]},
                {"type": "horizontal", "refs": [{"entity": "l3"}]},
                {"type": "vertical", "refs": [{"entity": "l4"}]},
                {
                    "type": "coincident",
                    "refs": [
                        {"entity": "l1", "point": "end"},
                        {"entity": "l2", "point": "start"},
                    ],
                },
            ],
            "dimensions": [
                {
                    "name": "d_w",
                    "type": "length",
                    "refs": [{"entity": "l1"}],
                    "value": 40.0,
                    "position": [20.0, -5.0],
                },
                {
                    "name": "d_h",
                    "type": "length",
                    "refs": [{"entity": "l2"}],
                    "value": 20.0,
                    "position": [45.0, 10.0],
                },
            ],
        },
        {
            "op": "extrude",
            "label": "ext_intent",
            "sketch": "sk_intent",
            "mode": "add",
            "depth": 10.0,
        },
    ]
    src_job = await _run_plan("FEAT-235 source part", ops_src, model_name="p1_feat235_src")
    src_mid = src_job["model_id"]
    src_vol = src_job["result"]["volume_mm3"]

    exp_job = await _run_plan(
        "FEAT-235 export_ir_source",
        [{"op": "export_ir_source", "include_constraints": True}],
        model_id=src_mid,
        detail="summary",
        verify_mode="memory",
    )
    native_res = json.loads(
        (ROOT / "jobs" / exp_job["job_id"] / "native_result.json").read_text(encoding="utf-8")
    )
    ir_source = native_res["operations"][0]["ir_source"]
    exported = normalize_creo_ir_source(ir_source, sketch_mode="design_intent")
    assert exported.ok, f"FEAT-235 normalize gaps: {exported.gaps}"
    sk_node = exported.graph["nodes"][0]
    assert sk_node["type"] == "sketch"
    assert sk_node.get("sketch_mode") == "design_intent"
    assert len(sk_node.get("constraints") or []) >= 2, f"Missing constraints: {sk_node}"
    assert len(sk_node.get("dimensions") or []) >= 2, f"Missing dimensions: {sk_node}"
    drift_warns = [w for w in exported.warnings if "DRIFT" in str(w.get("code", ""))]
    assert not drift_warns, f"Unexpected drift warnings: {drift_warns}"
    rep = validate_profile(exported.graph)
    assert rep.ok, f"Profile validation errors: {rep.errors}"

    compiled = compile_sw_graph(exported.graph)
    rt_job = await _run_plan(
        "FEAT-235 round-trip rebuild",
        compiled.raw_operations,
        model_name="p1_feat235_rt",
    )
    rt_vol = rt_job["result"]["volume_mm3"]
    rel_err = abs(rt_vol - src_vol) / src_vol
    assert rel_err <= 1e-4, f"FEAT-235 volume drift {rel_err:.6e} > 1e-4"
    print(
        f"[PASS] FEAT-235 design intent: constraints={len(sk_node['constraints'])} "
        f"dimensions={len(sk_node['dimensions'])} vol_rel_err={rel_err:.3e}"
    )
    return {
        "source_job_id": src_job["job_id"],
        "roundtrip_job_id": rt_job["job_id"],
        "constraints_exported": len(sk_node["constraints"]),
        "dimensions_exported": len(sk_node["dimensions"]),
        "source_volume_mm3": src_vol,
        "roundtrip_volume_mm3": rt_vol,
        "volume_rel_err": rel_err,
        "saved_file_reloaded_and_verified": rt_job["result"]["saved_file_reloaded_and_verified"],
    }


async def _verify_profile110_nodes() -> dict:
    """Profile 1.1.0 C1 live verification for helix + curve_pattern."""
    xy_frame = {"origin": [0.0, 0.0, 0.0], "xdir": [1.0, 0.0, 0.0], "ydir": [0.0, 1.0, 0.0]}

    # 1. helix + sweep(circular_diameter) -> helical_sweep
    helix_graph = {
        "schema_version": "crosscad-ir/1.1",
        "units": "meters",
        "nodes": [
            {
                "id": "n1",
                "type": "sketch",
                "frame": xy_frame,
                "profile": [{"kind": "circle", "cx": 0.0, "cy": 0.0, "radius": 0.012}],
            },
            {
                "id": "n2",
                "type": "helix",
                "sketch": "n1",
                "defined_by": "pitch_revolutions",
                "pitch": 0.008,
                "revolutions": 2.0,
                "start_angle": 0.0,
                "clockwise": False,
            },
            {
                "id": "n3",
                "type": "sweep",
                "path": "n2",
                "circular_diameter": 0.003,
                "operation": "boss",
            },
        ],
    }
    c_helix = compile_sw_graph(helix_graph)
    helix_job = await _run_plan(
        "Profile 1.1.0 helix+sweep", c_helix.raw_operations, model_name="p1_ir_helix"
    )
    # Analytic helix spring volume: pi * r_wire^2 * L_helix
    l_helix = 2.0 * math.hypot(2.0 * math.pi * 12.0, 8.0)
    expected_helix_v = math.pi * (1.5**2) * l_helix
    helix_v = helix_job["result"]["volume_mm3"]
    helix_rel = abs(helix_v - expected_helix_v) / expected_helix_v
    assert helix_rel < 0.02, f"Helix volume mismatch: got {helix_v} vs expected {expected_helix_v}"

    # 2. curve_pattern -> curve_array_extrude
    cp_graph = {
        "schema_version": "crosscad-ir/1.1",
        "units": "meters",
        "nodes": [
            {
                "id": "n1",
                "type": "sketch",
                "frame": xy_frame,
                "profile": [{"kind": "rectangle", "width": 0.10, "height": 0.04}],
            },
            {
                "id": "n2",
                "type": "extrude",
                "sketch": "n1",
                "operation": "boss",
                "end_condition": "blind",
                "depth": 0.01,
            },
            {
                "id": "n3",
                "type": "sketch",
                "frame": {
                    "origin": [0.0, 0.0, 0.01],
                    "xdir": [1.0, 0.0, 0.0],
                    "ydir": [0.0, 1.0, 0.0],
                },
                "profile": [{"kind": "line", "x1": -0.03, "y1": 0.0, "x2": 0.03, "y2": 0.0}],
            },
            {
                "id": "n4",
                "type": "sketch",
                "frame": {
                    "origin": [0.0, 0.0, 0.01],
                    "xdir": [1.0, 0.0, 0.0],
                    "ydir": [0.0, 1.0, 0.0],
                },
                "profile": [{"kind": "circle", "cx": -0.03, "cy": 0.0, "radius": 0.003}],
            },
            {
                "id": "n5",
                "type": "extrude",
                "sketch": "n4",
                "operation": "boss",
                "end_condition": "blind",
                "depth": 0.006,
            },
            {
                "id": "n6",
                "type": "curve_pattern",
                "curve": "n3",
                "feature": "n5",
                "count": 4,
            },
        ],
    }
    c_cp = compile_sw_graph(cp_graph)
    cp_job = await _run_plan(
        "Profile 1.1.0 curve_pattern", c_cp.raw_operations, model_name="p1_ir_cpat"
    )
    expected_cp_v = 100.0 * 40.0 * 10.0 + 4.0 * math.pi * (3.0**2) * 6.0
    cp_v = cp_job["result"]["volume_mm3"]
    cp_rel = abs(cp_v - expected_cp_v) / expected_cp_v
    assert cp_rel < 1e-4, f"curve_pattern volume mismatch: {cp_v} vs {expected_cp_v}"
    return {
        "helix": {
            "job_id": helix_job["job_id"],
            "volume_mm3": helix_v,
            "analytic_volume_mm3": expected_helix_v,
            "rel_err": helix_rel,
            "saved_file_reloaded_and_verified": True,
        },
        "curve_pattern": {
            "job_id": cp_job["job_id"],
            "volume_mm3": cp_v,
            "analytic_volume_mm3": expected_cp_v,
            "rel_err": cp_rel,
            "saved_file_reloaded_and_verified": True,
        },
    }


async def _verify_feat234_stress() -> dict:
    """FEAT-234: 24-component MechDog full assembly stress test with staged mates & checkpoint."""
    t_start = time.perf_counter()
    tracemalloc.start()
    xtop_mb_start = _xtop_working_set_mb()

    # Build 6 distinct reusable MechDog part families (instantiated into 24 total components)
    part_specs = {
        "md_chassis": (160.0, 80.0, 12.0, 8.0),
        "md_hip": (28.0, 28.0, 16.0, 6.0),
        "md_upper_leg": (20.0, 70.0, 10.0, 6.0),
        "md_lower_leg": (16.0, 65.0, 10.0, 5.0),
        "md_foot": (22.0, 22.0, 12.0, 5.0),
        "md_servo_mod": (40.0, 22.0, 20.0, 4.0),
    }
    t_parts_0 = time.perf_counter()
    part_ids: dict[str, str] = {}
    for pname, (w, h, d, hole_r) in part_specs.items():
        ops = [
            {
                "op": "sketch",
                "label": "sk_body",
                "plane": "XY",
                "entities": [
                    {
                        "type": "rectangle",
                        "name": "r1",
                        "min": [-w / 2.0, -h / 2.0],
                        "max": [w / 2.0, h / 2.0],
                    },
                    {"type": "circle", "name": "c_pin", "center": [0.0, 0.0], "radius": hole_r},
                ],
            },
            {"op": "extrude", "label": "ext_body", "sketch": "sk_body", "mode": "add", "depth": d},
        ]
        pjob = await _run_plan(f"FEAT-234 part {pname}", ops, model_name=pname)
        part_ids[pname] = pjob["model_id"]
    parts_sec = time.perf_counter() - t_parts_0

    # Construct 24-component MechDog CrossCAD assembly graph (meters)
    # 1 chassis + 4 hips + 4 upper legs + 4 lower legs + 4 feet + 4 servos + 3 payload modules = 24
    nodes: list[dict] = []

    def _t13(tx_mm: float, ty_mm: float, tz_mm: float) -> list[float]:
        return [
            1.0,
            0.0,
            0.0,
            0.0,
            1.0,
            0.0,
            0.0,
            0.0,
            1.0,
            tx_mm * 1e-3,
            ty_mm * 1e-3,
            tz_mm * 1e-3,
            1.0,
        ]

    nodes.append(
        {
            "id": "chassis",
            "type": "component",
            "source": {"path": "parts/md_chassis.prt"},
            "transform": _t13(0.0, 0.0, 0.0),
        }
    )
    leg_corners = [
        ("fl", 60.0, 40.0),
        ("fr", 60.0, -40.0),
        ("rl", -60.0, 40.0),
        ("rr", -60.0, -40.0),
    ]
    for tag, lx, ly in leg_corners:
        nodes.append(
            {
                "id": f"hip_{tag}",
                "type": "component",
                "source": {"path": "parts/md_hip.prt"},
                "transform": _t13(lx, ly, 12.0),
            }
        )
        nodes.append(
            {
                "id": f"uleg_{tag}",
                "type": "component",
                "source": {"path": "parts/md_upper_leg.prt"},
                "transform": _t13(lx, ly, 28.0),
            }
        )
        nodes.append(
            {
                "id": f"lleg_{tag}",
                "type": "component",
                "source": {"path": "parts/md_lower_leg.prt"},
                "transform": _t13(lx, ly, 38.0),
            }
        )
        nodes.append(
            {
                "id": f"foot_{tag}",
                "type": "component",
                "source": {"path": "parts/md_foot.prt"},
                "transform": _t13(lx, ly, 48.0),
            }
        )
        nodes.append(
            {
                "id": f"servo_{tag}",
                "type": "component",
                "source": {"path": "parts/md_servo_mod.prt"},
                "transform": _t13(lx, ly, -20.0),
            }
        )
    for idx, px in enumerate((-40.0, 0.0, 40.0), start=1):
        nodes.append(
            {
                "id": f"mod_{idx}",
                "type": "component",
                "source": {"path": "parts/md_servo_mod.prt"},
                "transform": _t13(px, 0.0, 12.0),
            }
        )

    assert len(nodes) == 24

    # Add staged CrossCAD mates across stages 1..4 (concentric, coincident, distance, lock)
    mates: list[dict] = []
    for tag, lx, ly in leg_corners:
        # Stage 1: concentric (hip pin hole to upper leg pin hole)
        mates.append(
            {
                "id": f"m_conc_{tag}",
                "type": "mate",
                "mate_type": "concentric",
                "sides": [
                    {
                        "component": f"hip_{tag}",
                        "anchor": {
                            "kind": "cylinder",
                            "near": [0.0, 0.0, 0.008],
                            "dir": [0.0, 0.0, 1.0],
                            "radius": 0.006,
                        },
                    },
                    {
                        "component": f"uleg_{tag}",
                        "anchor": {
                            "kind": "cylinder",
                            "near": [0.0, 0.0, 0.005],
                            "dir": [0.0, 0.0, 1.0],
                            "radius": 0.006,
                        },
                    },
                ],
            }
        )
        # Stage 2: coincident (hip top plane z=16mm to upper leg bottom plane z=0)
        mates.append(
            {
                "id": f"m_coinc_{tag}",
                "type": "mate",
                "mate_type": "coincident",
                "alignment": "anti_aligned",
                "sides": [
                    {
                        "component": f"hip_{tag}",
                        "anchor": {
                            "kind": "plane",
                            "near": [0.008, 0.008, 0.016],
                            "dir": [0.0, 0.0, 1.0],
                        },
                    },
                    {
                        "component": f"uleg_{tag}",
                        "anchor": {
                            "kind": "plane",
                            "near": [0.007, 0.007, 0.0],
                            "dir": [0.0, 0.0, -1.0],
                        },
                    },
                ],
            }
        )
        # Stage 4: lock (servo to chassis)
        mates.append(
            {
                "id": f"m_lock_{tag}",
                "type": "mate",
                "mate_type": "lock",
                "sides": [
                    {
                        "component": "chassis",
                        "anchor": {"kind": "datum_plane", "datum": "front"},
                    },
                    {
                        "component": f"servo_{tag}",
                        "anchor": {"kind": "datum_plane", "datum": "front"},
                    },
                ],
            }
        )

    asm_graph = {
        "schema_version": "crosscad-ir/1.0",
        "units": "meters",
        "nodes": nodes + mates,
    }
    part_registry = {k: {"model_id": v} for k, v in part_ids.items()}
    source_to_key = {f"parts/{k}.prt": k for k in part_ids}

    # Stage 0: Compile & execute 24-component fixed-pose assembly
    t_fixed_0 = time.perf_counter()
    compiled_fixed = compile_assembly_fixed(
        asm_graph,
        part_registry,
        source_to_part_key=source_to_key,
        assembly_name="mechdog_24_stress",
    )
    assert len(compiled_fixed.component_plan) == 24
    new_asm = await server.creo_new_assembly(model_name="mechdog_24_stress", replace_if_exists=True)
    asm_id = new_asm["model_id"]
    fixed_job = await _run_plan(
        "FEAT-234 24-part fixed assembly",
        compiled_fixed.raw_operations,
        model_id=asm_id,
    )
    fixed_sec = time.perf_counter() - t_fixed_0

    # Save checkpoint component list after fixed assembly (baseline for rollback check)
    ckpt_comps = await server.creo_list_components(
        model_id=asm_id, limit=50, fields=["feature_id", "label", "model_name"]
    )
    assert ckpt_comps.get("total_count", len(ckpt_comps.get("components", []))) == 24

    # Stages 1..4: Compile staged mates and execute stage-by-stage with telemetry
    t_mates_0 = time.perf_counter()
    mate_res = compile_assembly_mates(
        asm_graph,
        compiled_fixed.component_plan,
        grounded_components={"chassis"},
    )
    assert not mate_res.mate_gaps, f"Unexpected mate gaps: {mate_res.mate_gaps}"

    stage_stats: dict[str, dict] = {}
    for stage_entry in mate_res.staged_operations:
        sname = stage_entry["stage_name"]
        st_ops = [stage_entry["operation"]]
        t_st = time.perf_counter()
        st_rec = stage_stats.setdefault(sname, {"attempted": 0, "passed": 0, "elapsed_s": 0.0})
        st_rec["attempted"] += 1
        try:
            await _run_plan(
                f"FEAT-234 mate {sname} comp={stage_entry['component']}",
                st_ops,
                model_id=asm_id,
                verify_mode="memory",
            )
            st_rec["passed"] += 1
        except Exception as exc:
            st_rec.setdefault("errors", []).append(str(exc)[:200])
        st_rec["elapsed_s"] = round(st_rec["elapsed_s"] + (time.perf_counter() - t_st), 3)
    mates_sec = time.perf_counter() - t_mates_0
    for sname, srec in stage_stats.items():
        assert srec["passed"] == srec["attempted"], f"FEAT-234 stage {sname} had failures: {srec}"

    # Save verified checkpoint after all 12 staged mates before rollback test
    ckpt_save = await _run_plan(
        "FEAT-234 checkpoint save after mates",
        [{"op": "regenerate"}],
        model_id=asm_id,
        verify_mode="final_reload",
    )
    assert ckpt_save["result"].get("saved_file_reloaded_and_verified") is True

    # Checkpoint rollback & recovery verification:
    # Intentionally submit an invalid constraint op (nonexistent component)
    # and confirm channel remains clean, assembly is intact, and final reload passes.
    rollback_verified = False
    bad_rejected = False
    with tempfile.TemporaryDirectory() as td:
        bad_pf = Path(td) / "bad_mate.json"
        bad_pf.write_text(
            json.dumps(
                [
                    {
                        "op": "component_constraints",
                        "component": "nonexistent_comp_999",
                        "constraints": [{"type": "fixed"}],
                    }
                ]
            ),
            encoding="utf-8",
        )
        insp_bad = await server.creo_inspect_model(model_id=asm_id, include_summary=True)
        try:
            bad_sub = await server.creo_execute_plan(
                model_id=asm_id,
                expected_revision=insp_bad["revision"],
                plan_file=str(bad_pf),
                verify_mode="memory",
                wait_seconds=25,
            )
            if isinstance(bad_sub, dict) and bad_sub.get("job_id"):
                if bad_sub.get("status") == "running":
                    bad_final = await server.creo_get_job(
                        job_id=bad_sub["job_id"], detail="summary", wait_seconds=60
                    )
                else:
                    bad_final = bad_sub
                bad_rejected = bad_final.get("status") != "succeeded"
            else:
                bad_rejected = True
        except Exception:
            bad_rejected = True
    assert bad_rejected, "Invalid constraint op unexpectedly succeeded"
    # Reconcile/restore from saved checkpoint if the failed mutation locked the model
    insp_post_bad = await server.creo_inspect_model(model_id=asm_id, include_summary=True)
    if isinstance(insp_post_bad, dict) and insp_post_bad.get("status") != "ready":
        from creo_mechdog.reconciliation import reconcile as bridge_reconcile

        rec_insp: dict = {}
        rec_action: str | None = None
        for _ in range(20):
            rec_insp = bridge_reconcile(asm_id, mode="inspect")
            actions_map = rec_insp.get("actions") or {}
            if (actions_map.get("ack_no_mutation") or {}).get("available"):
                rec_action = "ack_no_mutation"
                break
            if (actions_map.get("ack_failure") or {}).get("available"):
                rec_action = "ack_failure"
                break
            await asyncio.sleep(0.5)
        assert rec_action is not None, f"No reconcile action available: {rec_insp}"
        reconciled = bridge_reconcile(
            asm_id,
            mode="apply",
            action=rec_action,
            expected_revision=rec_insp["revision"],
            expected_pending_job_id=rec_insp.get("pending_job"),
            evidence_token=rec_insp["evidence_token"],
            idempotency_key=f"feat234_ckpt_{asm_id[:12]}",
            confirm_zero_mutation=(rec_action == "ack_no_mutation"),
            confirm_failure_ack=(rec_action == "ack_failure"),
        )
        assert isinstance(reconciled, dict), f"Reconcile failed: {reconciled}"
    # Verify assembly still has all 24 components and passes final_reload regeneration
    post_comps = await server.creo_list_components(
        model_id=asm_id, limit=50, fields=["feature_id", "label", "model_name"]
    )
    assert post_comps.get("total_count", len(post_comps.get("components", []))) == 24
    final_regen = await _run_plan(
        "FEAT-234 final reload verification",
        [{"op": "regenerate"}],
        model_id=asm_id,
        verify_mode="final_reload",
    )
    rollback_verified = final_regen["result"].get("saved_file_reloaded_and_verified") is True
    assert rollback_verified

    py_cur_b, py_peak_b = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    xtop_mb_end = _xtop_working_set_mb()
    total_sec = time.perf_counter() - t_start

    summary = {
        "assembly_name": "mechdog_24_stress",
        "model_id": asm_id,
        "component_count": 24,
        "unique_part_families": len(part_specs),
        "mate_count": len(mates),
        "timings_s": {
            "parts_build_s": round(parts_sec, 3),
            "fixed_assembly_s": round(fixed_sec, 3),
            "staged_mates_s": round(mates_sec, 3),
            "total_s": round(total_sec, 3),
        },
        "memory_mb": {
            "python_peak_traced_mb": round(py_peak_b / (1024.0 * 1024.0), 3),
            "xtop_start_mb": xtop_mb_start,
            "xtop_end_mb": xtop_mb_end,
            "xtop_delta_mb": (
                round(xtop_mb_end - xtop_mb_start, 2)
                if xtop_mb_start is not None and xtop_mb_end is not None
                else None
            ),
        },
        "stage_stats": stage_stats,
        "checkpoint_rollback_verified": rollback_verified,
        "fixed_job_id": fixed_job["job_id"],
        "final_reload_job_id": final_regen["job_id"],
        "saved_file_reloaded_and_verified": True,
    }
    out_path = ROOT / "build" / "feat234_stress_summary.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"[PASS] FEAT-234 24-part stress test: {json.dumps(summary, ensure_ascii=False)}")
    return summary


async def _main() -> None:
    st = await server.creo_startup_status(retry=True)
    for _ in range(30):
        if st.get("state") == "ready" or st.get("ready") is True:
            break
        await asyncio.sleep(1.0)
        st = await server.creo_startup_status()
    assert st.get("ready") is True or st.get("state") == "ready", (
        f"Creo not ready: {st.get('state')} {st.get('message')}"
    )

    r_bug165 = await _verify_bug165()
    r_feat235 = await _verify_feat235()
    r_prof110 = await _verify_profile110_nodes()
    r_feat234 = await _verify_feat234_stress()

    report = {
        "bug165": r_bug165,
        "feat235": r_feat235,
        "profile110": r_prof110,
        "feat234": r_feat234,
    }
    out_all = ROOT / "build" / "phase1_live_report.json"
    out_all.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print("ALL PHASE 1 CREO 10 LIVE TESTS PASSED!")


if __name__ == "__main__":
    asyncio.run(_main())
