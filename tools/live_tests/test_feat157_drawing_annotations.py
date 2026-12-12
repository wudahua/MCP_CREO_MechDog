"""Creo 10 live acceptance for FEAT-157 (DRW import, tolerances, GD&T, Ra roughness, mm & regression).

Usage:
    .venv/Scripts/python.exe tools/live_tests/test_feat157_drawing_annotations.py --live [--part a|b|all]
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import sys
import time
import uuid
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_FLANGE_DRW = Path(
    r"D:\Program Files\PTC\Creo 10.0.0.0\Common Files\protoolkit\protk_appls\pt_userguide\models\flange.drw"
)


def _extract_payload(result) -> dict:
    sc = getattr(result, "structured_content", None)
    if sc is not None:
        return sc
    text = result.content[0].text
    try:
        return json.loads(text)
    except Exception:
        return {"raw": text}


async def run_suite(part_mode: str, flange_path: Path) -> dict:
    evidence: dict = {
        "work_item": "FEAT-157",
        "part_mode": part_mode,
        "flange_source": str(flange_path),
        "inch_flange": {},
        "mm_regression": {},
    }
    server_params = StdioServerParameters(
        command=sys.executable,
        args=[str(ROOT / "server.py")],
        cwd=str(ROOT),
        env={**os.environ, "PYTHONUTF8": "1"},
    )
    async with stdio_client(server_params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()

            async def call(tool: str, params: dict) -> dict:
                res = await session.call_tool(tool, params)
                data = _extract_payload(res)
                if getattr(res, "is_error", False) or getattr(res, "isError", False):
                    raise RuntimeError(
                        f"{tool} returned MCP error: {json.dumps(data, ensure_ascii=False)}"
                    )
                return data

            async def submit_and_wait(tool: str, params: dict, *, allow_fail: bool = False) -> dict:
                t0 = time.monotonic()
                receipt = await call(tool, params)
                job_id = receipt["job_id"]
                status = receipt.get("status")
                job = receipt
                if status not in {"succeeded", "failed", "unknown_outcome"}:
                    deadline = time.monotonic() + 180
                    while time.monotonic() < deadline:
                        job = await call("creo_get_job", {"job_id": job_id, "detail": "compact"})
                        status = job["status"]
                        if status in {"succeeded", "failed", "unknown_outcome"}:
                            break
                        await asyncio.sleep(0.6)
                    else:
                        raise TimeoutError(f"{tool} timed out waiting for {job_id}")
                elapsed = round(time.monotonic() - t0, 2)
                result = job.get("result") or {}
                summary = {
                    "tool": tool,
                    "job_id": job_id,
                    "status": status,
                    "elapsed_s": elapsed,
                    "inline_completed": receipt.get("inline_completed", False),
                    "model_id": job.get("model_id"),
                    "revision": job.get("revision"),
                    "saved": result.get("saved_file_reloaded_and_verified"),
                    "rollback": result.get("rollback_succeeded"),
                    "message": job.get("message"),
                    "operations": result.get("operations"),
                }
                print(json.dumps(summary, ensure_ascii=False), flush=True)
                if status == "succeeded":
                    if not summary["saved"] and tool != "creo_export_model":
                        raise AssertionError(
                            f"{tool} succeeded without reload verification: {summary}"
                        )
                elif not allow_fail:
                    raise RuntimeError(
                        f"{tool} failed unexpectedly: {json.dumps(job, ensure_ascii=False)}"
                    )
                return summary

            # Wait for Creo startup ready (cold start can take ~35-50s)
            retried = False
            for _ in range(90):
                st = await call("creo_startup_status", {})
                if st.get("state") == "ready":
                    break
                if st.get("retry_allowed") and not retried:
                    retried = True
                    await call("creo_startup_status", {"retry": True})
                    await asyncio.sleep(1.0)
                    continue
                if st.get("state") not in {
                    "checking",
                    "connecting",
                    "building_worker",
                    "waiting_for_channel",
                    "starting",
                    "waiting_for_connection",
                }:
                    raise RuntimeError(f"Creo startup not ready: {st}")
                await asyncio.sleep(1.0)

            async def inspect_section(model_id: str, section_name: str):
                res = await call(
                    "creo_inspect_model",
                    {"model_id": model_id, "detail": "full", "section": section_name},
                )
                return res.get("data", {}).get(section_name, [])

            suffix = uuid.uuid4().hex[:6]

            if part_mode in {"a", "all"}:
                originals = {
                    p: hashlib.sha256(p.read_bytes()).hexdigest()
                    for p in (flange_path, flange_path.with_suffix(".prt"))
                    if p.is_file()
                }
                jobs_a = []
                imp = await submit_and_wait(
                    "creo_import_drawing",
                    {"source_path": str(flange_path), "model_name": f"f157_flg_{suffix}"},
                )
                jobs_a.append(imp)
                model_id, rev = imp["model_id"], imp["revision"]

                views = await inspect_section(model_id, "views")
                assert views, "Imported flange drawing has no views"
                view0 = views[0]["id"]
                edge = {"view": view0, "edge_id": 3, "parameter": 0.5}

                # 1. Create drawing-owned dimension with plus_minus tolerance & label
                dim_create = await submit_and_wait(
                    "creo_drawing_dimension_tolerance",
                    {
                        "model_id": model_id,
                        "expected_revision": rev,
                        "label": "flange_edge_tol",
                        "mode": "plus_minus",
                        "upper": 0.12,
                        "lower": -0.07,
                        "decimals": 2,
                        "attachment": edge,
                        "position": [190, 150],
                        "sheet": 1,
                    },
                )
                jobs_a.append(dim_create)
                rev = dim_create["revision"]
                dims_after = [
                    d
                    for d in await inspect_section(model_id, "drawing_dimensions")
                    if not d["reference"]
                ]
                assert dims_after, "No drawing-owned dimension after creation"
                dim_id = dims_after[-1]["id"]

                # 2. Modify existing drawing-owned dimension (symmetric -> limits in one plan)
                dim_mod = await submit_and_wait(
                    "creo_execute_plan",
                    {
                        "model_id": model_id,
                        "expected_revision": rev,
                        "operations": [
                            {
                                "op": "drawing_dimension_tolerance",
                                "dimension_id": dim_id,
                                "mode": "symmetric",
                                "upper": 0.1,
                                "lower": -0.1,
                            },
                            {
                                "op": "drawing_dimension_tolerance",
                                "dimension_id": dim_id,
                                "mode": "limits",
                                "upper": 0.13,
                                "lower": -0.06,
                            },
                        ],
                    },
                )
                jobs_a.append(dim_mod)
                rev = dim_mod["revision"]

                # 3. GD&T perpendicularity with edge leader
                gtol1 = await submit_and_wait(
                    "creo_drawing_gtol",
                    {
                        "model_id": model_id,
                        "expected_revision": rev,
                        "label": "perp_tol",
                        "characteristic": "perpendicularity",
                        "tolerance": 0.04,
                        "datums": ["A"],
                        "position": [195, 200],
                        "attachment": edge,
                    },
                )
                jobs_a.append(gtol1)
                rev = gtol1["revision"]

                # 4. GD&T position with diameter & 2 datums (free)
                gtol2 = await submit_and_wait(
                    "creo_drawing_gtol",
                    {
                        "model_id": model_id,
                        "expected_revision": rev,
                        "label": "position_dia",
                        "characteristic": "position",
                        "tolerance": 0.08,
                        "diameter": True,
                        "datums": ["A", "B"],
                        "position": [205, 270],
                    },
                )
                jobs_a.append(gtol2)
                rev = gtol2["revision"]

                # 5. Three roughness processes (prohibited w/ leader, required free, unspecified free)
                ra1 = await submit_and_wait(
                    "creo_drawing_roughness",
                    {
                        "model_id": model_id,
                        "expected_revision": rev,
                        "label": "ra_prohibited",
                        "ra_um": 3.2,
                        "process": "material_removal_prohibited",
                        "position": [200, 240],
                        "attachment": edge,
                    },
                )
                jobs_a.append(ra1)
                rev = ra1["revision"]

                ra2 = await submit_and_wait(
                    "creo_drawing_roughness",
                    {
                        "model_id": model_id,
                        "expected_revision": rev,
                        "label": "ra_machined",
                        "ra_um": 1.6,
                        "process": "material_removal_required",
                        "position": [220, 240],
                    },
                )
                jobs_a.append(ra2)
                rev = ra2["revision"]

                ra3 = await submit_and_wait(
                    "creo_drawing_roughness",
                    {
                        "model_id": model_id,
                        "expected_revision": rev,
                        "label": "ra_unspec",
                        "ra_um": 6.3,
                        "process": "unspecified",
                        "position": [240, 240],
                    },
                )
                jobs_a.append(ra3)
                rev = ra3["revision"]

                # 6. Delete gtol & roughness (R4)
                del_gtol = await submit_and_wait(
                    "creo_drawing_delete",
                    {
                        "model_id": model_id,
                        "expected_revision": rev,
                        "kind": "gtol",
                        "target": "position_dia",
                    },
                )
                jobs_a.append(del_gtol)
                rev = del_gtol["revision"]

                del_ra = await submit_and_wait(
                    "creo_drawing_delete",
                    {
                        "model_id": model_id,
                        "expected_revision": rev,
                        "kind": "roughness",
                        "target": "ra_machined",
                    },
                )
                jobs_a.append(del_ra)
                rev = del_ra["revision"]

                # 7. Negative test: invalid edge -> fail & rollback
                bad = await submit_and_wait(
                    "creo_drawing_roughness",
                    {
                        "model_id": model_id,
                        "expected_revision": rev,
                        "label": "bad_edge",
                        "ra_um": 1.6,
                        "position": [200, 240],
                        "attachment": {"view": view0, "edge_id": 2000000000},
                    },
                    allow_fail=True,
                )
                jobs_a.append(bad)
                assert bad["status"] == "failed", f"Expected failed: {bad}"
                assert bad["rollback"] is True, f"Expected rollback_succeeded=True: {bad}"

                # Verify readback sections
                final_dims = await inspect_section(model_id, "drawing_dimensions")
                final_gtols = await inspect_section(model_id, "geometric_tolerances")
                final_ra = await inspect_section(model_id, "surface_roughness")
                assert (
                    len(final_gtols) == 1 and final_gtols[0]["characteristic"] == "perpendicularity"
                ), final_gtols
                assert len(final_ra) == 2, final_ra

                # Verify source SHA256 unchanged
                for p, h in originals.items():
                    cur = hashlib.sha256(p.read_bytes()).hexdigest()
                    assert cur == h, f"Source file modified: {p}"

                evidence["inch_flange"] = {
                    "model_id": model_id,
                    "final_revision": rev,
                    "originals_sha256_unchanged": len(originals),
                    "drawing_dimensions": final_dims,
                    "geometric_tolerances": final_gtols,
                    "surface_roughness": final_ra,
                    "jobs": jobs_a,
                    "passed": True,
                }

            if part_mode in {"b", "all"}:
                jobs_b = []
                # Create a 60x40x12 mm part
                part_job = await submit_and_wait(
                    "creo_execute_plan",
                    {
                        "model_name": f"f157_blk_{suffix}",
                        "operations": [
                            {
                                "op": "sketch",
                                "label": "sk_base",
                                "plane": "XY",
                                "entities": [
                                    {"type": "line", "name": "l1", "start": [0, 0], "end": [60, 0]},
                                    {
                                        "type": "line",
                                        "name": "l2",
                                        "start": [60, 0],
                                        "end": [60, 40],
                                    },
                                    {
                                        "type": "line",
                                        "name": "l3",
                                        "start": [60, 40],
                                        "end": [0, 40],
                                    },
                                    {"type": "line", "name": "l4", "start": [0, 40], "end": [0, 0]},
                                ],
                            },
                            {
                                "op": "extrude",
                                "label": "ext_base",
                                "sketch": "sk_base",
                                "depth": 12,
                            },
                        ],
                    },
                )
                jobs_b.append(part_job)
                part_id = part_job["model_id"]
                part_edges = await inspect_section(part_id, "edges")
                assert part_edges, "Created mm part has no edges"
                edge_id = part_edges[0]["id"]

                # Create mm drawing + existing drawing operations regression
                drw_job = await submit_and_wait(
                    "creo_new_drawing",
                    {
                        "model_name": f"f157_mm_{suffix}",
                        "source_model_id": part_id,
                    },
                )
                jobs_b.append(drw_job)
                drw_id, rev = drw_job["model_id"], drw_job["revision"]

                reg_plan = await submit_and_wait(
                    "creo_execute_plan",
                    {
                        "model_id": drw_id,
                        "expected_revision": rev,
                        "operations": [
                            {
                                "op": "drawing_view",
                                "label": "v_front",
                                "model": "model",
                                "sheet": 1,
                                "position": [90, 120],
                                "orientation": "front",
                                "scale": 1.0,
                            },
                            {
                                "op": "drawing_projection",
                                "label": "v_top",
                                "parent": "v_front",
                                "position": [90, 180],
                            },
                            {
                                "op": "drawing_note",
                                "label": "n_title",
                                "sheet": 1,
                                "position": [20, 25],
                                "lines": ["FEAT-157 MM TEST"],
                            },
                            {
                                "op": "drawing_table",
                                "label": "t_rev",
                                "sheet": 1,
                                "position": [180, 50],
                                "columns": [30, 40],
                                "row_height": 8,
                                "cells": [["REV", "NOTE"], ["A", "INIT"]],
                            },
                            {
                                "op": "drawing_table_cell",
                                "table": "t_rev",
                                "row": 2,
                                "column": 2,
                                "text": "UPDATED",
                            },
                            {
                                "op": "drawing_note_update",
                                "note": "n_title",
                                "lines": ["FEAT-157 MM VERIFIED"],
                            },
                        ],
                    },
                )
                jobs_b.append(reg_plan)
                rev = reg_plan["revision"]

                # Add annotations on mm drawing
                mm_edge = {"view": "v_front", "edge_id": edge_id, "parameter": 0.5}
                mm_anno = await submit_and_wait(
                    "creo_execute_plan",
                    {
                        "model_id": drw_id,
                        "expected_revision": rev,
                        "operations": [
                            {
                                "op": "drawing_dimension_tolerance",
                                "label": "mm_edge_tol",
                                "mode": "symmetric",
                                "upper": 0.05,
                                "lower": -0.05,
                                "decimals": 2,
                                "attachment": mm_edge,
                                "position": [90, 85],
                                "sheet": 1,
                            },
                            {
                                "op": "drawing_gtol",
                                "label": "mm_flat",
                                "characteristic": "flatness",
                                "tolerance": 0.02,
                                "position": [165, 130],
                                "sheet": 1,
                            },
                            {
                                "op": "drawing_roughness",
                                "label": "mm_ra",
                                "ra_um": 0.8,
                                "process": "material_removal_required",
                                "position": [165, 110],
                                "sheet": 1,
                                "attachment": mm_edge,
                            },
                        ],
                    },
                )
                jobs_b.append(mm_anno)
                rev = mm_anno["revision"]

                # Export PDF regression
                pdf_job = await submit_and_wait(
                    "creo_export_model",
                    {"model_id": drw_id, "format": "pdf"},
                )
                jobs_b.append(pdf_job)

                evidence["mm_regression"] = {
                    "part_id": part_id,
                    "drawing_id": drw_id,
                    "final_revision": rev,
                    "edge_id": edge_id,
                    "drawing_dimensions": await inspect_section(drw_id, "drawing_dimensions"),
                    "geometric_tolerances": await inspect_section(drw_id, "geometric_tolerances"),
                    "surface_roughness": await inspect_section(drw_id, "surface_roughness"),
                    "jobs": jobs_b,
                    "passed": True,
                }

    out_path = ROOT / "build" / "feat157_live_evidence.json"
    out_path.write_text(json.dumps(evidence, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({"evidence_file": str(out_path), "all_passed": True}), flush=True)
    return evidence


if __name__ == "__main__":
    if "--live" not in sys.argv:
        raise SystemExit(__doc__)
    mode = "all"
    if "--part" in sys.argv:
        idx = sys.argv.index("--part")
        mode = sys.argv[idx + 1].lower()
    asyncio.run(run_suite(mode, DEFAULT_FLANGE_DRW))
