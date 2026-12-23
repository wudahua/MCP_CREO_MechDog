"""M4 Live Verification Runner (Staged Mates, Conflict Rollback, B4 Bounded Repair, MIT).

Executes 3 live scenarios against Creo 10.0.0.0:
  1. ``std_mates`` : Nested assembly (std_gearbox_frame_asm, 5 top-level / 9 leaf
                     instances across 1-level subassembly std_shaft_subasm) enriched
                     with Core 4 mates (concentric, coincident, distance, parallel)
                     + perpendicular + lock + width + gear.
  2. ``conflict``  : Deliberately injects a conflicting distance mate (50 mm vs
                     flush 0 mm coincident) on top of the verified fixed baseline
                     and proves automatic rollback to pure M3 fixed baseline without
                     corrupting the saved assembly.
  3. ``b4_repair`` : Starts from a package with a wrong ``flip=true`` distance mate
                     (Round 0 fails & rolls back), emits diagnostic_bundle.json,
                     applies a Round-1 whitelisted patch into a brand-new revision
                     dir (source package SHA-256 unchanged!), re-runs Creo 10, and
                     proves Round 1 PASSES with saved_file_reloaded_and_verified=True.

Archives reports under:
  D:\\机械三维软件互通项目研究\\crosscad_bridge\\reports\\m4\\
"""

from __future__ import annotations

import argparse
import asyncio
import json
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
BRIDGE_ROOT = Path(r"D:\机械三维软件互通项目研究\crosscad_bridge")
REPORT_DIR = BRIDGE_ROOT / "reports" / "m4"

for _p in (str(REPO_ROOT / "src"), str(BRIDGE_ROOT)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from orchestrator.creo_client import CreoSerialClient  # noqa: E402
from orchestrator.pipeline import AssemblyOrchestrator  # noqa: E402
from packages.package import compute_hashes, create_package, load_package  # noqa: E402
from repair import apply_bounded_patch, build_diagnostic_bundle  # noqa: E402

from tools.crosscad_m3_runner import _l_bracket_ir, _rot_xyz, _t13  # noqa: E402


def _parts_ir() -> dict[str, dict[str, Any]]:
    l_graph, _ = _l_bracket_ir()
    return {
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


def _std_subasm_graph() -> dict[str, Any]:
    return {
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
            # Stage 1: concentric (insert) + Stage 3: distance (align_offset)
            {
                "id": "m_r1_conc",
                "type": "mate",
                "mate_type": "concentric",
                "sides": [
                    {
                        "component": "c_pin",
                        "anchor": {
                            "kind": "cylinder",
                            "near": [0.0, 0.0, 0.04],
                            "dir": [0.0, 0.0, 1.0],
                            "radius": 0.008,
                        },
                    },
                    {
                        "component": "c_ring1",
                        "anchor": {
                            "kind": "cylinder",
                            "near": [0.0, 0.0, 0.005],
                            "dir": [0.0, 0.0, 1.0],
                            "radius": 0.008,
                        },
                    },
                ],
            },
            {
                "id": "m_r1_dist",
                "type": "mate",
                "mate_type": "distance",
                "alignment": "aligned",
                "flip": True,
                "value": 0.015,
                "sides": [
                    {
                        "component": "c_pin",
                        "anchor": {
                            "kind": "plane",
                            "near": [0.004, 0.0, 0.0],
                            "dir": [0.0, 0.0, -1.0],
                        },
                    },
                    {
                        "component": "c_ring1",
                        "anchor": {
                            "kind": "plane",
                            "near": [0.011, 0.0, 0.0],
                            "dir": [0.0, 0.0, -1.0],
                        },
                    },
                ],
            },
            {
                "id": "m_r2_conc",
                "type": "mate",
                "mate_type": "concentric",
                "sides": [
                    {
                        "component": "c_pin",
                        "anchor": {
                            "kind": "cylinder",
                            "near": [0.0, 0.0, 0.04],
                            "dir": [0.0, 0.0, 1.0],
                            "radius": 0.008,
                        },
                    },
                    {
                        "component": "c_ring2",
                        "anchor": {
                            "kind": "cylinder",
                            "near": [0.0, 0.0, 0.005],
                            "dir": [0.0, 0.0, 1.0],
                            "radius": 0.008,
                        },
                    },
                ],
            },
            {
                "id": "m_r2_dist",
                "type": "mate",
                "mate_type": "distance",
                "alignment": "aligned",
                "flip": True,
                "value": 0.055,
                "sides": [
                    {
                        "component": "c_pin",
                        "anchor": {
                            "kind": "plane",
                            "near": [0.004, 0.0, 0.0],
                            "dir": [0.0, 0.0, -1.0],
                        },
                    },
                    {
                        "component": "c_ring2",
                        "anchor": {
                            "kind": "plane",
                            "near": [0.011, 0.0, 0.0],
                            "dir": [0.0, 0.0, -1.0],
                        },
                    },
                ],
            },
        ],
    }


def _std_top_graph(*, inject_conflict: bool = False) -> dict[str, Any]:
    nodes: list[dict[str, Any]] = [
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
        # Core: coincident (c_brkt1 bottom flush on c_base top)
        {
            "id": "m_b1_coinc",
            "type": "mate",
            "mate_type": "coincident",
            "alignment": "anti_aligned",
            "sides": [
                {
                    "component": "c_base",
                    "anchor": {
                        "kind": "plane",
                        "near": [0.01, 0.01, 0.012],
                        "dir": [0.0, 0.0, 1.0],
                    },
                },
                {
                    "component": "c_brkt1",
                    "anchor": {
                        "kind": "plane",
                        "near": [0.03, 0.006, 0.0],
                        "dir": [0.0, 0.0, -1.0],
                    },
                },
            ],
        },
        # Core: parallel (D8-verified align_offset with baseline gap)
        {
            "id": "m_b1_par",
            "type": "mate",
            "mate_type": "parallel",
            "alignment": "aligned",
            "sides": [
                {
                    "component": "c_base",
                    "anchor": {
                        "kind": "plane",
                        "near": [0.08, 0.0, 0.006],
                        "dir": [1.0, 0.0, 0.0],
                    },
                },
                {
                    "component": "c_brkt1",
                    "anchor": {
                        "kind": "plane",
                        "near": [0.06, 0.006, 0.014],
                        "dir": [1.0, 0.0, 0.0],
                    },
                },
            ],
        },
        # Core: perpendicular (baseline already orthogonal)
        {
            "id": "m_b1_perp",
            "type": "mate",
            "mate_type": "perpendicular",
            "sides": [
                {
                    "component": "c_base",
                    "anchor": {
                        "kind": "plane",
                        "near": [0.08, 0.0, 0.006],
                        "dir": [1.0, 0.0, 0.0],
                    },
                },
                {
                    "component": "c_brkt1",
                    "anchor": {
                        "kind": "plane",
                        "near": [0.03, 0.0, 0.014],
                        "dir": [0.0, -1.0, 0.0],
                    },
                },
            ],
        },
        # Core: distance (c_brkt2 top face at z=0.040 vs c_base top face at z=0.012 -> +28 mm)
        {
            "id": "m_b2_dist",
            "type": "mate",
            "mate_type": "distance",
            "alignment": "aligned",
            "flip": False,
            "value": 0.028,
            "sides": [
                {
                    "component": "c_base",
                    "anchor": {
                        "kind": "plane",
                        "near": [0.01, 0.01, 0.012],
                        "dir": [0.0, 0.0, 1.0],
                    },
                },
                {
                    "component": "c_brkt2",
                    "anchor": {
                        "kind": "plane",
                        "near": [0.03, 0.006, 0.028],
                        "dir": [0.0, 0.0, 1.0],
                    },
                },
            ],
        },
        # Expanded: width (explicitly annotated approximated_mate, never silently dropped)
        {
            "id": "m_b2_width",
            "type": "mate",
            "mate_type": "width",
            "sides": [{"component": "c_base"}, {"component": "c_brkt2"}],
        },
        # Expanded: lock (FEAT-225 semantic_lock_as_fixed)
        {
            "id": "m_sub1_lock",
            "type": "mate",
            "mate_type": "lock",
            "sides": [{"component": "c_base"}, {"component": "c_sub1"}],
        },
        # GAP-v1: gear (explicitly recorded, kept fixed)
        {
            "id": "m_sub_gear",
            "type": "mate",
            "mate_type": "gear",
            "sides": [{"component": "c_sub1"}, {"component": "c_sub2"}],
        },
    ]
    if inject_conflict:
        # Deliberate mathematical contradiction: 50 mm offset on the exact same flush faces!
        nodes.append(
            {
                "id": "m_b1_conflict",
                "type": "mate",
                "mate_type": "distance",
                "alignment": "anti_aligned",
                "flip": False,
                "value": 0.050,
                "sides": [
                    {
                        "component": "c_base",
                        "anchor": {
                            "kind": "plane",
                            "near": [0.01, 0.01, 0.012],
                            "dir": [0.0, 0.0, 1.0],
                        },
                    },
                    {
                        "component": "c_brkt1",
                        "anchor": {
                            "kind": "plane",
                            "near": [0.03, 0.006, 0.0],
                            "dir": [0.0, 0.0, -1.0],
                        },
                    },
                ],
            }
        )
    return {"schema_version": "0.8.0-mechdog-draft", "units": "meters", "nodes": nodes}


def _create_std_m4_package(pkg_dir: Path, *, task_id: str, inject_conflict: bool = False) -> Path:
    if pkg_dir.exists():
        shutil.rmtree(pkg_dir)
    (pkg_dir / "parts").mkdir(parents=True)
    (pkg_dir / "assemblies").mkdir(parents=True)

    parts_ir = _parts_ir()
    part_entries = []
    for k, g in parts_ir.items():
        rel = f"parts/{k}.ir.json"
        (pkg_dir / rel).write_text(json.dumps(g, indent=2) + "\n", encoding="utf-8")
        part_entries.append({"part_key": k, "source_name": f"{k}.SLDPRT", "file": rel})

    (pkg_dir / "assemblies" / "std_shaft_subasm.ir.json").write_text(
        json.dumps(_std_subasm_graph(), indent=2) + "\n", encoding="utf-8"
    )
    (pkg_dir / "assemblies" / "std_gearbox_frame_asm.ir.json").write_text(
        json.dumps(_std_top_graph(inject_conflict=inject_conflict), indent=2) + "\n",
        encoding="utf-8",
    )

    create_package(
        pkg_dir,
        task_id=task_id,
        source_cad="solidworks",
        source_version="2026_synthetic_d8_verified",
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


def _create_b4_demo_package(pkg_dir: Path, *, flip: bool = True) -> Path:
    if pkg_dir.exists():
        shutil.rmtree(pkg_dir)
    (pkg_dir / "parts").mkdir(parents=True)
    (pkg_dir / "assemblies").mkdir(parents=True)

    all_parts = _parts_ir()
    part_entries = []
    for k in ("std_base_plate", "std_l_bracket"):
        rel = f"parts/{k}.ir.json"
        (pkg_dir / rel).write_text(json.dumps(all_parts[k], indent=2) + "\n", encoding="utf-8")
        part_entries.append({"part_key": k, "source_name": f"{k}.SLDPRT", "file": rel})

    asm_graph = {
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
                "id": "c_brkt",
                "type": "component",
                "source": {"part_key": "std_l_bracket"},
                "transform": _t13(_rot_xyz(0, 0, 0), [-0.075, -0.02, 0.012]),
            },
            {
                "id": "m_b_dist",
                "type": "mate",
                "mate_type": "distance",
                "alignment": "aligned",
                "flip": flip,
                "value": 0.028,
                "sides": [
                    {
                        "component": "c_base",
                        "anchor": {
                            "kind": "plane",
                            "near": [0.01, 0.01, 0.012],
                            "dir": [0.0, 0.0, 1.0],
                        },
                    },
                    {
                        "component": "c_brkt",
                        "anchor": {
                            "kind": "plane",
                            "near": [0.03, 0.006, 0.028],
                            "dir": [0.0, 0.0, 1.0],
                        },
                    },
                ],
            },
        ],
    }
    (pkg_dir / "assemblies" / "b4_repair_asm.ir.json").write_text(
        json.dumps(asm_graph, indent=2) + "\n", encoding="utf-8"
    )
    create_package(
        pkg_dir,
        task_id="m4_b4_repair_demo",
        source_cad="solidworks",
        source_version="2026_synthetic_d8_verified",
        parts=part_entries,
        assemblies=[
            {
                "asm_key": "b4_repair_asm",
                "source_name": "b4_repair_asm.SLDASM",
                "file": "assemblies/b4_repair_asm.ir.json",
            }
        ],
        build_order=[
            {"kind": "part", "key": "std_base_plate"},
            {"kind": "part", "key": "std_l_bracket"},
            {"kind": "assembly", "key": "b4_repair_asm"},
        ],
    )
    return pkg_dir


async def _run_std_mates(client: CreoSerialClient) -> dict[str, Any]:
    print("\n=== M4 SCENARIO 1: NESTED ASSEMBLY + CORE/EXPANDED/GAP MATES ===", flush=True)
    pkg_dir = _create_std_m4_package(
        REPORT_DIR / "pkg_std_m4", task_id="m4_std_nested", inject_conflict=False
    )
    pkg = load_package(pkg_dir, verify_integrity=True)
    orch = AssemblyOrchestrator(
        pkg,
        client,
        REPORT_DIR / "work_std_m4",
        apply_mates=True,
    )
    rep = await orch.run()
    # Copy top-level canonical reports directly into reports/m4/.
    (REPORT_DIR / "conversion_report.json").write_text(
        json.dumps(rep, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    gaps_src = REPORT_DIR / "work_std_m4" / "mate_gaps.json"
    if gaps_src.is_file():
        shutil.copy2(gaps_src, REPORT_DIR / "mate_gaps.json")
    return rep


async def _run_conflict_rollback(client: CreoSerialClient) -> dict[str, Any]:
    print("\n=== M4 SCENARIO 2: CONFLICTING MATE INJECTION & ROLLBACK PROOF ===", flush=True)
    pkg_dir = _create_std_m4_package(
        REPORT_DIR / "pkg_conflict_m4", task_id="m4_conflict_rollback", inject_conflict=True
    )
    pkg = load_package(pkg_dir, verify_integrity=True)
    orch = AssemblyOrchestrator(
        pkg,
        client,
        REPORT_DIR / "work_conflict_m4",
        apply_mates=True,
    )
    rep = await orch.run()
    (REPORT_DIR / "conflict_rollback_report.json").write_text(
        json.dumps(rep, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    return rep


async def _run_b4_repair_demo(client: CreoSerialClient) -> dict[str, Any]:
    print("\n=== M4 SCENARIO 3: LIVE B4 BOUNDED REPAIR ROUND-TRIP ===", flush=True)
    v0_dir = _create_b4_demo_package(REPORT_DIR / "pkg_b4_v0", flip=True)
    v0_hashes_before = compute_hashes(v0_dir)

    # Round 0: wrong flip=true causes pose drift & clean rollback to fixed
    pkg0 = load_package(v0_dir, verify_integrity=True)
    orch0 = AssemblyOrchestrator(
        pkg0,
        client,
        REPORT_DIR / "work_b4_r0",
        apply_mates=True,
    )
    rep0 = await orch0.run()

    # Build diagnostic bundle from Round 0 failure
    diag = build_diagnostic_bundle(v0_dir, rep0, round_index=0, max_rounds=3)

    # Apply Round-1 whitelisted patch into brand-new directory pkg_b4_rev1
    v1_dir = REPORT_DIR / "pkg_b4_rev1"
    patch_doc = {
        "round_index": 1,
        "source_hashes": diag["source_hashes"],
        "rationale": "Round 1 B4 repair: flip distance mate offset sign to match D8 truth table.",
        "patches": [
            {
                "target_file": "assemblies/b4_repair_asm.ir.json",
                "node_id": "m_b_dist",
                "field_path": ["flip"],
                "value": False,
                "reason": "distance offset moved component -28 mm instead of +28 mm",
            }
        ],
    }
    patch_res = apply_bounded_patch(v0_dir, patch_doc, v1_dir, max_rounds=3)
    v0_hashes_after = compute_hashes(v0_dir)

    # Round 1: execute patched package live on Creo 10
    pkg1 = load_package(v1_dir, verify_integrity=True)
    orch1 = AssemblyOrchestrator(
        pkg1,
        client,
        REPORT_DIR / "work_b4_r1",
        apply_mates=True,
    )
    rep1 = await orch1.run()

    demo_report = {
        "report_schema": "crosscad-b4-live-demo/1",
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "source_package_unchanged": v0_hashes_before == v0_hashes_after,
        "source_hashes": v0_hashes_before,
        "diagnostic_bundle": diag,
        "patch_result": {
            "status": patch_res["status"],
            "round_index": patch_res["round_index"],
            "source_unchanged_verified": patch_res["source_unchanged_verified"],
            "applied_diffs": patch_res["applied_diffs"],
        },
        "round_0_overall_status": rep0["overall_status"],
        "round_0_mate_verdict": ((rep0["assemblies"] or [{}])[0].get("mate_report") or {}).get(
            "verdict"
        ),
        "round_0_rollback_ok": ((rep0["assemblies"] or [{}])[0].get("mate_report") or {}).get(
            "rolled_back_to_fixed_baseline"
        ),
        "round_1_overall_status": rep1["overall_status"],
        "round_1_mate_verdict": ((rep1["assemblies"] or [{}])[0].get("mate_report") or {}).get(
            "verdict"
        ),
        "round_1_reloaded": (rep1["assemblies"] or [{}])[0].get("saved_file_reloaded_and_verified"),
        "round_1_report": rep1,
    }
    (REPORT_DIR / "b4_repair_demo_report.json").write_text(
        json.dumps(demo_report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print(
        f"  [B4 ] r0={demo_report['round_0_mate_verdict']} (rollback={demo_report['round_0_rollback_ok']}) "
        f"-> r1={demo_report['round_1_mate_verdict']} (reloaded={demo_report['round_1_reloaded']}) "
        f"src_unchanged={demo_report['source_package_unchanged']}",
        flush=True,
    )
    return demo_report


async def _async_main(step: str) -> None:
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    async with CreoSerialClient(REPO_ROOT) as client:
        if step in ("all", "std_mates"):
            await _run_std_mates(client)
        if step in ("all", "conflict"):
            await _run_conflict_rollback(client)
        if step in ("all", "b4_repair"):
            await _run_b4_repair_demo(client)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--step",
        choices=("all", "std_mates", "conflict", "b4_repair"),
        default="all",
    )
    args = parser.parse_args()
    asyncio.run(_async_main(args.step))


if __name__ == "__main__":
    main()
