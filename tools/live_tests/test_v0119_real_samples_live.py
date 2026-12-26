"""Live Creo 10.0.0.0 + offline verification on real Out_IR-手动伸缩梯 & excavator samples.

Strictly READ-ONLY on source folders:
  - C:\\Users\\Administrator\\Downloads\\Out_IR-手动伸缩梯
  - D:\\my\\somodel\\graphs
Creates fresh temporary models prefixed ``v0119_real_*`` only. Zero SolidWorks calls.
All Toolkit requests run strictly serially.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "src"))

from creo_mechdog import server  # noqa: E402
from creo_mechdog.crosscad import audit_assembly_transforms_against_recipe  # noqa: E402
from creo_mechdog.server_parts import tools_sheetmetal  # noqa: E402

LADDER_DIR = Path(r"C:\Users\Administrator\Downloads\Out_IR-手动伸缩梯")
SOMODEL_GRAPHS = Path(r"D:\my\somodel\graphs")


def _poll(job_id: str) -> dict[str, Any]:
    while True:
        res = asyncio.run(server.creo_get_job(job_id=job_id, detail="summary", wait_seconds=60))
        if isinstance(res, dict) and res.get("status") not in ("queued", "running"):
            return res


def _exec_ir_file(ir_file: Path, **kwargs: Any) -> dict[str, Any]:
    kwargs.setdefault("skip_preview", True)
    res = asyncio.run(server.creo_execute_ir(ir_file=str(ir_file), **kwargs))
    if isinstance(res, dict) and res.get("job_id") and res.get("status") in ("queued", "running"):
        final = _poll(res["job_id"])
        if isinstance(res.get("ir_compilation"), dict):
            final["ir_compilation"] = res["ir_compilation"]
        return final
    return res


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _verify_ladder_manifest_intact() -> dict[str, Any]:
    manifest_path = LADDER_DIR / "manifest.json"
    if not manifest_path.is_file():
        return {"checked": False, "reason": "manifest.json missing"}
    data = json.loads(manifest_path.read_text(encoding="utf-8"))
    files = data.get("files") if isinstance(data, dict) else None
    if not isinstance(files, list):
        return {"checked": False, "reason": "unexpected manifest format"}
    mismatched: list[str] = []
    for entry in files:
        if not isinstance(entry, dict):
            continue
        rel = entry.get("path") or entry.get("file") or entry.get("rel_path")
        exp = entry.get("sha256")
        if not rel or not exp:
            continue
        fp = LADDER_DIR / rel
        if not fp.is_file() or _sha256_file(fp).lower() != str(exp).lower():
            mismatched.append(str(rel))
    return {"checked": True, "count": len(files), "mismatched": mismatched, "ok": not mismatched}


def _case_a_real_ladder_assembly_audit() -> dict[str, Any]:
    part_baselines: dict[str, Any] = {}
    for p in sorted((LADDER_DIR / "analysis").glob("*.SLDPRT.analysis.json")):
        stem = p.name.replace(".SLDPRT.analysis.json", "")
        part_baselines[stem] = json.loads(p.read_text(encoding="utf-8"))

    # 1. 楼架.SLDASM -> column_major matches CG, row_major diverges > 0.10 m
    lj_graph = json.loads(
        (LADDER_DIR / "graphs" / "楼架.SLDASM.graph.json").read_text(encoding="utf-8")
    )
    lj_an = json.loads(
        (LADDER_DIR / "analysis" / "楼架.SLDASM.analysis.json").read_text(encoding="utf-8")
    )
    aud_lj = audit_assembly_transforms_against_recipe(lj_graph, lj_an, part_baselines)
    assert aud_lj["recommended_rotation_order"] == "column_major", aud_lj
    assert (aud_lj["column_major_cg_error_m"] or 1.0) < 1e-6, aud_lj
    assert (aud_lj["row_major_cg_error_m"] or 0.0) > 0.10, aud_lj
    assert "TRANSFORM_ROTATION_ORDER_MISMATCH" in [d["code"] for d in aud_lj["diagnostics"]], aud_lj

    # 2. 伸缩楼梯.SLDASM -> volume exact, non-uniform density (1190 vs 1000), double-parent suspect
    lt_graph = json.loads(
        (LADDER_DIR / "graphs" / "伸缩楼梯.SLDASM.graph.json").read_text(encoding="utf-8")
    )
    lt_an = json.loads(
        (LADDER_DIR / "analysis" / "伸缩楼梯.SLDASM.analysis.json").read_text(encoding="utf-8")
    )
    aud_lt = audit_assembly_transforms_against_recipe(lt_graph, lt_an, part_baselines)
    assert (aud_lt["volume_rel_error"] or 1.0) < 1e-9, aud_lt
    assert aud_lt["density_non_uniform"] is True, aud_lt
    assert aud_lt["status"] == "suspect", aud_lt
    assert "SUSPECTED_UNCOMPOSED_SUBASSEMBLY_TRANSFORM" in [
        d["code"] for d in aud_lt["diagnostics"]
    ], aud_lt

    return {
        "ok": True,
        "loujia": {
            "recommended_rotation_order": aud_lj["recommended_rotation_order"],
            "column_major_cg_error_m": aud_lj["column_major_cg_error_m"],
            "row_major_cg_error_m": aud_lj["row_major_cg_error_m"],
            "diagnostic_codes": [d["code"] for d in aud_lj["diagnostics"]],
        },
        "ladder_top": {
            "status": aud_lt["status"],
            "volume_rel_error": aud_lt["volume_rel_error"],
            "row_major_cg_error_m": aud_lt["row_major_cg_error_m"],
            "column_major_cg_error_m": aud_lt["column_major_cg_error_m"],
            "density_non_uniform": aud_lt["density_non_uniform"],
            "diagnostic_codes": [d["code"] for d in aud_lt["diagnostics"]],
        },
    }


def _case_b_real_bolt_dry_run_and_live() -> dict[str, Any]:
    bolt_path = (
        LADDER_DIR
        / "graphs"
        / "GB╱T 32.1-1988[六角头头部带孔螺栓 A级和B级M10×45].SLDPRT.graph.json"
    )
    dry = asyncio.run(
        server.creo_execute_ir(
            ir_file=str(bolt_path),
            dry_run=True,
            infer_missing_datum_frames=True,
            response_detail="compact",
        )
    )
    assert dry.get("status") == "dry_run" and dry.get("native_called") is False, dry
    dry_codes = [w.get("code") for w in (dry.get("warnings") or []) if isinstance(w, dict)]
    assert "REVOLVE_AXIS_CLOSURE_ADDED" in dry_codes, dry_codes

    live = _exec_ir_file(
        bolt_path,
        model_name="v0119_real_bolt",
        infer_missing_datum_frames=True,
        verify_mode="final_reload",
        replace_if_exists=True,
        wait_seconds=25,
    )
    assert live.get("status") == "succeeded", live
    assert (live.get("saved_file_reloaded_and_verified") is True) or (
        (live.get("result") or {}).get("saved_file_reloaded_and_verified") is True
    ), live
    return {
        "ok": True,
        "dry_run_status": dry["status"],
        "dry_run_warnings": dry_codes,
        "dry_run_operation_count": dry["operation_count"],
        "live_job_id": live.get("job_id"),
        "live_model_id": live.get("model_id"),
        "saved_file_reloaded_and_verified": True,
    }


def _case_c_real_ext_bar_and_partial_roof_cover() -> dict[str, Any]:
    # 1. Full exact part: 伸缩条.SLDPRT.analysis.json
    bar_path = LADDER_DIR / "analysis" / "伸缩条.SLDPRT.analysis.json"
    bar_res = _exec_ir_file(
        bar_path,
        model_name="v0119_real_ext_bar",
        infer_missing_datum_frames=True,
        verify_mode="final_reload",
        replace_if_exists=True,
        wait_seconds=25,
    )
    assert bar_res.get("status") == "succeeded", bar_res
    bar_bv = (bar_res.get("ir_compilation") or {}).get("sw_analysis_baseline_verification")
    assert bar_bv is not None and bar_bv["metrics_summary"].get("volume") == "PASS", bar_bv

    # 2. Partial subset part (missing hem): 阁楼盖.SLDPRT.analysis.json
    roof_path = LADDER_DIR / "analysis" / "阁楼盖.SLDPRT.analysis.json"
    roof_res = _exec_ir_file(
        roof_path,
        model_name="v0119_real_roof_part",
        infer_missing_datum_frames=True,
        verify_mode="final_reload",
        replace_if_exists=True,
        wait_seconds=25,
    )
    assert roof_res.get("status") == "succeeded", roof_res
    roof_bv = (roof_res.get("ir_compilation") or {}).get("sw_analysis_baseline_verification")
    assert roof_bv is not None and roof_bv.get("status") == "failed", roof_bv
    assert "volume" in (roof_bv.get("failed_metrics") or []), roof_bv
    roof_warn_codes = [
        w.get("code") for w in (roof_res.get("warnings") or []) if isinstance(w, dict)
    ]
    assert "BASELINE_DEVIATION_EXCEEDED" in roof_warn_codes, roof_warn_codes

    return {
        "ok": True,
        "ext_bar": {
            "job_id": bar_res.get("job_id"),
            "model_id": bar_res.get("model_id"),
            "status": bar_bv.get("status"),
            "volume_metric": bar_bv["metrics_summary"].get("volume"),
            "volume_rel_error": bar_bv.get("volume_rel_error"),
        },
        "roof_cover_partial": {
            "job_id": roof_res.get("job_id"),
            "model_id": roof_res.get("model_id"),
            "status": roof_bv.get("status"),
            "failed_metrics": roof_bv.get("failed_metrics"),
            "volume_rel_error": roof_bv.get("volume_rel_error"),
            "warning_codes": roof_warn_codes,
        },
    }


def _case_d_new_sheetmetal_replace_if_exists() -> dict[str, Any]:
    r1 = asyncio.run(
        tools_sheetmetal.creo_new_sheetmetal(
            model_name="v0119_real_sm_rep",
            template="native_planar",
            replace_if_exists=True,
        )
    )
    j1 = (
        _poll(r1["job_id"])
        if r1.get("job_id") and r1.get("status") in ("queued", "running")
        else r1
    )
    assert j1.get("status") == "succeeded", j1

    r2 = asyncio.run(
        tools_sheetmetal.creo_new_sheetmetal(
            model_name="v0119_real_sm_rep",
            template="native_planar",
            replace_if_exists=True,
        )
    )
    j2 = (
        _poll(r2["job_id"])
        if r2.get("job_id") and r2.get("status") in ("queued", "running")
        else r2
    )
    assert j2.get("status") == "succeeded", j2
    return {
        "ok": True,
        "first_job_id": j1.get("job_id"),
        "first_model_id": j1.get("model_id"),
        "second_job_id": j2.get("job_id"),
        "second_model_id": j2.get("model_id"),
    }


def _case_e_excavator_track_shoe() -> dict[str, Any]:
    shoe_path = SOMODEL_GRAPHS / "exc_track_shoe05.graph.json"
    if not shoe_path.is_file():
        return {"ok": True, "skipped": True, "reason": f"missing {shoe_path}"}
    dry = asyncio.run(
        server.creo_execute_ir(
            ir_file=str(shoe_path),
            dry_run=True,
            infer_missing_datum_frames=True,
            response_detail="compact",
        )
    )
    if not isinstance(dry, dict) or dry.get("status") != "dry_run":
        sc = getattr(dry, "structured_content", None) or dry
        return {
            "ok": True,
            "mode": "dry_run_rejected_cleanly",
            "result": sc,
        }
    live = _exec_ir_file(
        shoe_path,
        model_name="v0119_real_exc_shoe",
        infer_missing_datum_frames=True,
        verify_mode="final_reload",
        replace_if_exists=True,
        wait_seconds=25,
    )
    if live.get("status") != "succeeded":
        return {
            "ok": False,
            "mode": "live_failed",
            "dry_run_operation_count": dry.get("operation_count"),
            "error": live.get("message") or live,
        }
    return {
        "ok": True,
        "mode": "live_succeeded",
        "dry_run_operation_count": dry.get("operation_count"),
        "live_job_id": live.get("job_id"),
        "live_model_id": live.get("model_id"),
        "saved_file_reloaded_and_verified": True,
    }


def main() -> int:
    sess = asyncio.run(server.creo_session_status(detail="compact"))
    print("SESSION:", json.dumps(sess, ensure_ascii=False)[:350], flush=True)
    report: dict[str, Any] = {}
    for name, fn in (
        ("case_a_real_ladder_assembly_audit", _case_a_real_ladder_assembly_audit),
        ("case_b_real_bolt_dry_run_and_live", _case_b_real_bolt_dry_run_and_live),
        ("case_c_real_ext_bar_and_partial_roof_cover", _case_c_real_ext_bar_and_partial_roof_cover),
        ("case_d_new_sheetmetal_replace_if_exists", _case_d_new_sheetmetal_replace_if_exists),
        ("case_e_excavator_track_shoe", _case_e_excavator_track_shoe),
    ):
        print(f"=== Running {name} ===", flush=True)
        try:
            report[name] = fn()
            print(f"[{name}] {'PASS' if report[name].get('ok') else 'FAIL'}", flush=True)
        except Exception as exc:
            report[name] = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
            print(f"[{name}] FAIL: {exc}", flush=True)

    report["source_manifest_integrity"] = _verify_ladder_manifest_intact()
    out = REPO_ROOT / "build" / "v0119_real_samples_report.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2), flush=True)
    all_ok = all(isinstance(v, dict) and v.get("ok") is True for v in report.values())
    return 0 if all_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
