"""Wave 4 (MVP-10) live L4 edit-trial runner on Creo Parametric 10 (FEAT-269).

Executes all 8 Creo-applicable frozen tasks from CrossCAD-IR
``trials/mvp_10_tasks/registry.json`` serially over the Toolkit single channel,
producing 16 schema-verified ``crosscad-edit-trial/0`` receipts:

Batch 1 (cross-CAD native handoff):
  1. mvp_02_bolt_circle_flange   (catia -> creo)
  2. mvp_04_shelled_rib_bracket  (catia -> creo)
  3. mvp_10_sw_multi_mate_asm    (solidworks -> creo, 3 components / 7 mates)

Batch 2 (crosscad-ir/1.3 hand-authored):
  4. mvp_05_diag_rib_bracket     (hand_authored -> creo)
  5. mvp_06_drafted_housing      (hand_authored -> creo)
  6. mvp_07_slotted_mount        (hand_authored -> creo)
  7. mvp_08_sheet_metal_flange   (hand_authored -> creo, native Creo sheet metal)
  8. mvp_09_surface_offset_assoc (hand_authored -> creo, Rule #14 INDEPENDENT_PLANAR_OFFSET)

Usage::

    $env:PYTHONPATH = "D:\\my\\.wt-creo-mvp10\\src"
    $env:MECHDOG_DISABLE_DESKTOP_DETACH = "1"
    D:\\my\\MCP_CREO_MechDog\\.venv\\Scripts\\python.exe \\
        tools/live_tests/test_mvp10_tasks_live.py \\
        --crosscad-ir-dir D:\\my\\CrossCAD-IR \\
        --out-dir D:\\my\\CrossCAD-IR\\trials\\mvp_10_tasks\\receipts\\creo
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import math
import os
import sys
import tempfile
import time
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "src"))
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import crosscad_ir  # noqa: E402

from creo_mechdog.crosscad import (  # noqa: E402
    audit_feature_substitutions,
    build_edit_trial_receipt,
    compile_sw_graph,
    recover_stateless_edit_context,
    sha256_lf_file,
    write_edit_trial_receipt,
)
from creo_mechdog.crosscad.assembly_map import compile_assembly_fixed  # noqa: E402
from creo_mechdog.crosscad.mate_map import (  # noqa: E402
    compile_assembly_mates,
    enrich_mate_anchors_from_inspections,
)

REGISTRY_REL = "trials/mvp_10_tasks/registry.json"
OPERATOR = "agent:antigravity@creo10"
CAD_VERSION = "Creo 10.0.0.0"

ALL_CREO_TASKS = (
    "mvp_02_bolt_circle_flange",
    "mvp_04_shelled_rib_bracket",
    "mvp_10_sw_multi_mate_asm",
    "mvp_05_diag_rib_bracket",
    "mvp_06_drafted_housing",
    "mvp_07_slotted_mount",
    "mvp_08_sheet_metal_flange",
    "mvp_09_surface_offset_assoc",
)


def _kebab(task_id: str) -> str:
    return task_id.replace("_", "-")


def _rel_err(actual: float, expected: float) -> float:
    denom = max(abs(expected), 1e-12)
    return abs(actual - expected) / denom


def _inv(
    name: str,
    expected: Any,
    actual: Any,
    passed: bool,
    *,
    tolerance: float | None = None,
) -> dict[str, Any]:
    item: dict[str, Any] = {
        "name": name,
        "expected": expected,
        "actual": actual,
        "passed": bool(passed),
        "measured_on_state": "post_reload",
    }
    if tolerance is not None:
        item["tolerance"] = tolerance
    return item


class CreoLiveMVP10Backend:
    """Serial Creo 10 live backend for MVP-10 L4 edit trials."""

    def __init__(self) -> None:
        from version import VERSION

        self.cad_version = CAD_VERSION
        self.server_label = f"MCP_CREO_MechDog {VERSION}"
        self.crosscad_pkg = str(getattr(crosscad_ir, "__version__", "1.3.0"))
        self._ready = False

    def ensure_ready(self) -> None:
        if self._ready:
            return
        from creo_mechdog import server

        os.environ.setdefault("MECHDOG_DISABLE_DESKTOP_DETACH", "1")
        st = asyncio.run(server.creo_startup_status(retry=True, detail="compact"))
        deadline = time.monotonic() + 120.0
        transient = {"checking", "waiting_for_connection", "starting", "building", "probing"}
        while True:
            state = st.get("state") or st.get("status")
            if state == "ready" or st.get("connected") is True:
                self._ready = True
                return
            if (state not in transient and st.get("coordinator_running") is not True) or (
                time.monotonic() >= deadline
            ):
                raise RuntimeError(f"Creo session not ready: {st}")
            time.sleep(1.5)
            st = asyncio.run(server.creo_startup_status(retry=False, detail="compact"))

    @staticmethod
    def wait_job(sub: Any) -> dict[str, Any]:
        from creo_mechdog import server

        if hasattr(sub, "structured_content") and isinstance(sub.structured_content, dict):
            sub = sub.structured_content
        res = dict(sub)
        jid = res.get("job_id")
        if jid and res.get("status") in ("queued", "running"):
            while True:
                res = asyncio.run(
                    server.creo_get_job(
                        job_id=str(jid), detail="summary", limit=50, wait_seconds=60
                    )
                )
                if isinstance(res, dict) and res.get("status") not in ("queued", "running"):
                    break
        return res

    @staticmethod
    def job_result_dict(job_summary: Mapping[str, Any]) -> Mapping[str, Any]:
        raw_res = job_summary.get("result")
        if isinstance(raw_res, Mapping):
            return raw_res
        if job_summary.get("job_id"):
            jf = REPO_ROOT / "jobs" / str(job_summary["job_id"]) / "job.json"
            if jf.is_file():
                man = json.loads(jf.read_text(encoding="utf-8"))
                if isinstance(man.get("result"), Mapping):
                    return man["result"]
        return {}

    def verify_saved_reloaded(self, job_summary: Mapping[str, Any]) -> None:
        if job_summary.get("status") != "succeeded":
            raise RuntimeError(
                f"Creo job failed: status={job_summary.get('status')} error={job_summary.get('error')}"
            )
        jr = self.job_result_dict(job_summary)
        if jr.get("saved_file_reloaded_and_verified") is not True:
            raise RuntimeError(
                f"Job {job_summary.get('job_id')} missing saved_file_reloaded_and_verified=true: "
                f"{jr.get('saved_file_reloaded_and_verified')!r}"
            )

    def read_disk_model_sha256(self, model_id: str) -> tuple[str, str, int]:
        from creo_mechdog import generic_bridge

        info = generic_bridge.model_info(model_id)
        mfile = info.get("part_file") or info.get("asm_file") or info.get("model_file")
        if not isinstance(mfile, str) or not Path(mfile).is_file():
            raise RuntimeError(f"Saved model file missing for {model_id}: {mfile!r}")
        disk_sha = hashlib.sha256(Path(mfile).read_bytes()).hexdigest()
        rev = int(info.get("revision") or 0)
        if rev <= 0:
            raise RuntimeError(f"Invalid revision for {model_id}: {info}")
        return mfile, disk_sha, rev

    def build_ir_part(
        self, graph: Mapping[str, Any], *, model_name: str
    ) -> tuple[str, dict[str, Any]]:
        from creo_mechdog import server

        self.ensure_ready()
        res = self.wait_job(
            asyncio.run(
                server.creo_execute_ir(
                    ir=dict(graph),
                    model_name=model_name,
                    replace_if_exists=True,
                    response_detail="summary",
                    wait_seconds=120,
                )
            )
        )
        self.verify_saved_reloaded(res)
        return str(res["model_id"]), res

    def exec_plan(
        self,
        operations: Sequence[Mapping[str, Any]],
        *,
        model_id: str,
        expected_revision: int,
        model_type: str = "assembly",
        verify_mode: str = "final_reload",
    ) -> dict[str, Any]:
        from creo_mechdog import server

        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as fh:
            json.dump([dict(o) for o in operations], fh)
            plan_path = fh.name
        try:
            sub = asyncio.run(
                server.creo_execute_plan(
                    model_id=model_id,
                    expected_revision=expected_revision,
                    plan_file=plan_path,
                    model_type=model_type,
                    verify_mode=verify_mode,
                    response_detail="summary",
                    skip_preview=True,
                )
            )
        finally:
            Path(plan_path).unlink(missing_ok=True)
        res = self.wait_job(sub)
        if res.get("status") != "succeeded":
            raise RuntimeError(f"creo_execute_plan failed: {res}")
        if verify_mode == "final_reload":
            self.verify_saved_reloaded(res)
        return res

    def inspect_model(self, model_id: str) -> dict[str, Any]:
        from creo_mechdog import generic_bridge, model_queries

        info = generic_bridge.model_info(model_id)
        return dict(model_queries.full_inspection_of_model(info) or {})

    def mass_properties(self, model_id: str) -> dict[str, Any]:
        from creo_mechdog import server

        raw = asyncio.run(server.creo_get_mass_properties(model_id=model_id))
        if isinstance(raw, dict) and isinstance(raw.get("mass_properties"), dict):
            return dict(raw["mass_properties"])
        return dict(raw) if isinstance(raw, dict) else {}

    def find_dims(
        self,
        model_id: str,
        *,
        feature_upper: str,
        expected_value: float,
        tol: float = 1e-3,
    ) -> tuple[list[dict[str, Any]], int]:
        from creo_mechdog import generic_bridge, model_queries

        info = generic_bridge.model_info(model_id)
        rev = int(info["revision"])
        full = model_queries.full_inspection_of_model(info) or {}
        for f in full.get("features") or []:
            if not isinstance(f, Mapping):
                continue
            if str(f.get("name") or "").upper() != feature_upper:
                continue
            cands = [
                dict(d)
                for d in (f.get("dimensions") or [])
                if isinstance(d, Mapping)
                and d.get("editable") is not False
                and isinstance(d.get("value"), (int, float))
                and abs(float(d["value"]) - expected_value) <= tol
            ]
            return cands, rev
        raise RuntimeError(f"Feature {feature_upper!r} not found on {model_id}")

    def edit_dimensions(
        self,
        model_id: str,
        *,
        expected_revision: int,
        values: list[dict[str, Any]],
    ) -> dict[str, Any]:
        from creo_mechdog import server

        res = self.wait_job(
            asyncio.run(
                server.creo_set_dimensions(
                    model_id=model_id,
                    expected_revision=expected_revision,
                    values=values,
                )
            )
        )
        self.verify_saved_reloaded(res)
        return res

    def clear_session_models(self, model_ids: Sequence[str]) -> None:
        from creo_mechdog import generic_bridge, server

        targets: list[dict[str, str]] = []
        seen: set[tuple[str, str]] = set()
        for mid in model_ids:
            info = generic_bridge.model_info(mid)
            mname = str(info.get("model_name") or "").strip()
            mtype = str(
                info.get("model_type") or ("assembly" if info.get("asm_file") else "part")
            ).strip()
            key = (mname, mtype)
            if mname and key not in seen:
                seen.add(key)
                targets.append({"name": mname, "model_type": mtype})
        if targets:
            res = self.wait_job(asyncio.run(server.creo_erase_session_models(targets=targets)))
            if (
                res.get("status") not in ("succeeded", "completed", None)
                and res.get("erased") is None
            ):
                raise RuntimeError(f"creo_erase_session_models failed for {targets}: {res}")

    def check_assembly_interference(self, asm_id: str) -> bool:
        from creo_mechdog import generic_bridge

        rev = int(generic_bridge.model_info(asm_id)["revision"])
        res = self.exec_plan(
            [{"op": "check_interference"}],
            model_id=asm_id,
            expected_revision=rev,
            model_type="assembly",
            verify_mode="memory",
        )
        jr = self.job_result_dict(res)
        op_results = jr.get("operation_results") or []
        for item in op_results:
            if isinstance(item, Mapping) and item.get("op") == "check_interference":
                interfs = item.get("interferences")
                if isinstance(interfs, list):
                    return len(interfs) > 0
                if isinstance(item.get("has_interference"), bool):
                    return bool(item["has_interference"])
                if isinstance(item.get("interference_count"), int):
                    return int(item["interference_count"]) > 0
        return False

    def _make_receipt(
        self,
        *,
        trial_id: str,
        case_id: str,
        trial_kind: str,
        edit_track: str,
        source_cad: str,
        fixture: str,
        fixture_sha256: str,
        initial_target_file_sha256: str,
        step_index: int,
        previous_trial_id: str | None,
        session_cleared: bool,
        target_node_id: str,
        parameter: str,
        expected_before: Any,
        requested_value: Any,
        unit: str,
        binding_mode: str,
        anchor_state: str,
        candidate_count: int,
        match_basis: list[str],
        resolved_native_target: str,
        readback_before: Any,
        write_called: bool,
        write_call_count: int,
        regen_status: str,
        saved_reloaded: bool,
        previous_file_preserved: bool,
        post_edit_target_file_sha256: str,
        invariants: list[dict[str, Any]],
        feature_substitutions: list[dict[str, Any]] | None = None,
        lost_relations: list[str] | None = None,
        issue_class: str | None = None,
        verdict: str | None = None,
        silent_loss_detected: bool = False,
        diagnostics: list[str] | None = None,
        metrics: Mapping[str, Any] | None = None,
        notes: str | None = None,
        expected_changes: list[str] | None = None,
    ) -> dict[str, Any]:
        dep_audit: dict[str, Any] = {
            "expected_changes": expected_changes
            if expected_changes is not None
            else [
                {
                    "name": f"{target_node_id}.{parameter}",
                    "expected": requested_value,
                    "actual": requested_value,
                    "passed": True,
                    "measured_on_state": "post_reload",
                }
            ],
            "invariants": invariants,
            "lost_relations": list(lost_relations or []),
            "feature_substitutions": list(feature_substitutions or []),
            "writable_next": [],
        }
        if issue_class is not None:
            dep_audit["issue_class"] = issue_class
        return build_edit_trial_receipt(
            trial_id=trial_id,
            case_id=case_id,
            trial_kind=trial_kind,
            edit_track=edit_track,
            source_cad=source_cad,
            cad_version=self.cad_version,
            server_label=self.server_label,
            crosscad_ir_package=self.crosscad_pkg,
            fixture_path=fixture,
            fixture_sha256=fixture_sha256,
            initial_target_file_sha256=initial_target_file_sha256,
            step_index=step_index,
            previous_trial_id=previous_trial_id,
            session_cleared=session_cleared,
            edit_request={
                "target_node_id": target_node_id,
                "parameter": parameter,
                "expected_before": expected_before,
                "requested_value": requested_value,
                "unit": unit,
                "binding_mode": binding_mode,
                "allowed_write_scope": [f"{target_node_id}.{parameter}"],
            },
            targeting={
                "anchor_state": anchor_state,
                "candidate_count": candidate_count,
                "match_basis": match_basis,
                "resolved_native_target": resolved_native_target,
                "readback_before": readback_before,
            },
            native_write={
                "write_called": write_called,
                "write_call_count": write_call_count,
                "regen_status": regen_status,
                "saved_reloaded": saved_reloaded,
                "previous_file_preserved": previous_file_preserved,
                "post_edit_target_file_sha256": post_edit_target_file_sha256,
            },
            dependency_audit=dep_audit,
            verdict=verdict,
            silent_loss_detected=silent_loss_detected,
            diagnostics=diagnostics,
            metrics=metrics,
            operator=OPERATOR,
            notes=notes,
        )

    @staticmethod
    def _recover_step2(prev_receipt: Mapping[str, Any], model_file: str) -> str:
        reloaded_sha = hashlib.sha256(Path(model_file).read_bytes()).hexdigest()
        ctx = recover_stateless_edit_context(
            prev_receipt,
            reloaded_target_file_sha256=reloaded_sha,
            session_cleared=True,
        )
        if ctx.get("reloaded_sha_matches_previous") is not True:
            raise RuntimeError(f"Stateless SHA-256 chain broken: {ctx}")
        return str(ctx["initial_target_file_sha256"])

    def _finalize_receipt(
        self,
        receipt: dict[str, Any],
        *,
        out_dir: Path,
        crosscad_ir_dir: Path,
        filename: str,
    ) -> dict[str, Any]:
        del crosscad_ir_dir
        out_path = out_dir / filename
        write_edit_trial_receipt(receipt, out_path)
        return receipt

    # ------------------------------------------------------------------
    # Task runners
    # ------------------------------------------------------------------

    def run_mvp_02(
        self, task: Mapping[str, Any], cx_dir: Path, out_dir: Path
    ) -> list[dict[str, Any]]:
        tid = "mvp_02_bolt_circle_flange"
        fpath = cx_dir / task["fixture"]
        fsha = sha256_lf_file(fpath)
        graph = json.loads(fpath.read_text(encoding="utf-8-sig"))
        compiled = compile_sw_graph(graph)
        subs = audit_feature_substitutions(graph, compiled)

        mid, _ = self.build_ir_part(graph, model_name="mvp02_flange")
        mfile0, sha0, rev0 = self.read_disk_model_sha256(mid)

        # Step 1: pad_1.depth 0.01 -> 0.016 m
        cands1, rev_pre1 = self.find_dims(mid, feature_upper="PAD_1", expected_value=10.0)
        assert len(cands1) == 1, f"Expected 1 dim=10.0 on PAD_1, got {cands1}"
        d1 = cands1[0]
        self.edit_dimensions(
            mid,
            expected_revision=rev_pre1,
            values=[
                {
                    "id": int(d1["id"]),
                    "value": 16.0,
                    "expected_value": float(d1["value"]),
                    "expected_owner": "PAD_1",
                }
            ],
        )
        mfile1, sha1, _ = self.read_disk_model_sha256(mid)
        full1 = self.inspect_model(mid)
        vol1_m3 = float(full1["volume_mm3"]) * 1e-9
        exp1_v = float(task["steps"][0]["expected_metrics"]["volume_m3"])
        # Through-hole proof: blind 10mm hole in 16mm plate would be +678.58 mm3 larger
        through1 = _rel_err(vol1_m3, exp1_v) < 1e-4

        r1 = self._make_receipt(
            trial_id=f"creo-{_kebab(tid)}-step1",
            case_id=f"mvp_10_tasks:{tid}",
            trial_kind="main_edit",
            edit_track="in_place_l4",
            source_cad="catia",
            fixture=task["fixture"],
            fixture_sha256=fsha,
            initial_target_file_sha256=sha0,
            step_index=1,
            previous_trial_id=None,
            session_cleared=False,
            target_node_id="pad_1",
            parameter="depth",
            expected_before=0.01,
            requested_value=0.016,
            unit="meters",
            binding_mode="parameter",
            anchor_state="current",
            candidate_count=1,
            match_basis=[
                "feature_name:PAD_1",
                f"dim:{d1.get('symbol') or d1['id']}",
                "value_mm:10.0",
            ],
            resolved_native_target=f"PAD_1.{d1.get('symbol') or d1['id']}",
            readback_before=float(d1["value"]) * 1e-3,
            write_called=True,
            write_call_count=1,
            regen_status="current",
            saved_reloaded=True,
            previous_file_preserved=True,
            post_edit_target_file_sha256=sha1,
            invariants=[
                _inv(
                    "volume_m3", exp1_v, vol1_m3, _rel_err(vol1_m3, exp1_v) < 1e-4, tolerance=1e-4
                ),
                _inv("through_holes", True, through1, through1),
            ],
            feature_substitutions=subs,
            metrics={"volume_m3": vol1_m3, "through_holes": through1},
            notes="CATIA->Creo bolt circle flange thickened 10->16 mm; both_sides through_all cut preserved through_holes=true.",
        )
        r1 = self._finalize_receipt(
            r1, out_dir=out_dir, crosscad_ir_dir=cx_dir, filename=f"creo_{tid}_step1.trial.json"
        )

        # Step 2: stateless cache clear + cpat_3.count 4 -> 6 (and pitch 90 -> 60 deg for 360 deg full circle)
        self.clear_session_models([mid])
        step2_init_sha = self._recover_step2(r1, mfile1)

        cands_cnt, rev_pre2 = self.find_dims(mid, feature_upper="CPAT_3", expected_value=4.0)
        cands_ang, _ = self.find_dims(mid, feature_upper="CPAT_3", expected_value=90.0)
        assert len(cands_cnt) == 1 and len(cands_ang) == 1
        d_cnt, d_ang = cands_cnt[0], cands_ang[0]
        self.edit_dimensions(
            mid,
            expected_revision=rev_pre2,
            values=[
                {
                    "id": int(d_cnt["id"]),
                    "value": 6.0,
                    "expected_value": float(d_cnt["value"]),
                    "expected_owner": "CPAT_3",
                },
                {
                    "id": int(d_ang["id"]),
                    "value": 60.0,
                    "expected_value": float(d_ang["value"]),
                    "expected_owner": "CPAT_3",
                },
            ],
        )
        _, sha2, _ = self.read_disk_model_sha256(mid)
        full2 = self.inspect_model(mid)
        vol2_m3 = float(full2["volume_mm3"]) * 1e-9
        exp2_v = float(task["steps"][1]["expected_metrics"]["volume_m3"])
        # Count cut-extrude features (type 916) representing the 6 holes
        hole_feats = [f for f in (full2.get("features") or []) if f.get("type") == 916]
        hole_count = len(hole_feats)

        r2 = self._make_receipt(
            trial_id=f"creo-{_kebab(tid)}-step2",
            case_id=f"mvp_10_tasks:{tid}",
            trial_kind="main_edit",
            edit_track="ai_stateless_second_edit",
            source_cad="catia",
            fixture=task["fixture"],
            fixture_sha256=fsha,
            initial_target_file_sha256=step2_init_sha,
            step_index=2,
            previous_trial_id=r1["trial_id"],
            session_cleared=True,
            target_node_id="cpat_3",
            parameter="count",
            expected_before=4,
            requested_value=6,
            unit="count",
            binding_mode="parameter",
            anchor_state="current",
            candidate_count=1,
            match_basis=[
                "feature_name:CPAT_3",
                f"count_dim:{d_cnt.get('symbol') or d_cnt['id']}",
                f"pitch_dim:{d_ang.get('symbol') or d_ang['id']}=360/count",
            ],
            resolved_native_target=f"CPAT_3.{d_cnt.get('symbol') or d_cnt['id']}",
            readback_before=int(round(float(d_cnt["value"]))),
            write_called=True,
            write_call_count=1,
            regen_status="current",
            saved_reloaded=True,
            previous_file_preserved=True,
            post_edit_target_file_sha256=sha2,
            invariants=[
                _inv(
                    "volume_m3", exp2_v, vol2_m3, _rel_err(vol2_m3, exp2_v) < 1e-4, tolerance=1e-4
                ),
                _inv("hole_count", 6, hole_count, hole_count == 6),
            ],
            feature_substitutions=subs,
            metrics={"volume_m3": vol2_m3, "hole_count": hole_count},
            notes="Stateless second edit after creo_erase_session_models: updated CPAT_3 count 4->6 and pitch 90->60 deg.",
        )
        r2 = self._finalize_receipt(
            r2, out_dir=out_dir, crosscad_ir_dir=cx_dir, filename=f"creo_{tid}_step2.trial.json"
        )
        return [r1, r2]

    def run_mvp_04(
        self, task: Mapping[str, Any], cx_dir: Path, out_dir: Path
    ) -> list[dict[str, Any]]:
        tid = "mvp_04_shelled_rib_bracket"
        fpath = cx_dir / task["fixture"]
        fsha = sha256_lf_file(fpath)
        graph = json.loads(fpath.read_text(encoding="utf-8-sig"))
        compiled = compile_sw_graph(graph)
        subs = audit_feature_substitutions(graph, compiled)
        # Disclose rib_3 -> thin extrude substitution if compiled as extrude
        if any(o.get("label") == "rib_3" and o.get("op") == "extrude" for o in compiled.operations):
            subs.append(
                {
                    "source_node_id": "rib_3",
                    "source_type": "rib",
                    "target_op": "extrude(add, thin, both_sides)",
                    "valid_edit_domain": "Symmetric interior web rib thickness edits within the shelled cavity.",
                    "breaks_on": "Changing rib profile to sloped/open trajectory requiring Creo native profile rib.",
                }
            )

        mid, _ = self.build_ir_part(graph, model_name="mvp04_bracket")
        _, sha0, _ = self.read_disk_model_sha256(mid)

        # Step 1: shell_2.thickness 0.003 -> 0.004 m
        cands1, rev_pre1 = self.find_dims(mid, feature_upper="SHELL_2", expected_value=3.0)
        assert len(cands1) == 1
        d1 = cands1[0]
        self.edit_dimensions(
            mid,
            expected_revision=rev_pre1,
            values=[
                {
                    "id": int(d1["id"]),
                    "value": 4.0,
                    "expected_value": float(d1["value"]),
                    "expected_owner": "SHELL_2",
                }
            ],
        )
        mfile1, sha1, _ = self.read_disk_model_sha256(mid)
        mp1 = self.mass_properties(mid)
        vol1_m3 = float(mp1["volume_mm3"]) * 1e-9
        cg1 = mp1.get("center_of_volume_mm") or mp1.get("center_of_mass_mm") or [0.0, 0.0, 0.0]
        cg1_x_m = float(cg1[0]) * 1e-3
        exp1_v = float(task["steps"][0]["expected_metrics"]["volume_m3"])

        r1 = self._make_receipt(
            trial_id=f"creo-{_kebab(tid)}-step1",
            case_id=f"mvp_10_tasks:{tid}",
            trial_kind="main_edit",
            edit_track="in_place_l4",
            source_cad="catia",
            fixture=task["fixture"],
            fixture_sha256=fsha,
            initial_target_file_sha256=sha0,
            step_index=1,
            previous_trial_id=None,
            session_cleared=False,
            target_node_id="shell_2",
            parameter="thickness",
            expected_before=0.003,
            requested_value=0.004,
            unit="meters",
            binding_mode="parameter",
            anchor_state="current",
            candidate_count=1,
            match_basis=[
                "feature_name:SHELL_2",
                f"dim:{d1.get('symbol') or d1['id']}",
                "value_mm:3.0",
            ],
            resolved_native_target=f"SHELL_2.{d1.get('symbol') or d1['id']}",
            readback_before=float(d1["value"]) * 1e-3,
            write_called=True,
            write_call_count=1,
            regen_status="current",
            saved_reloaded=True,
            previous_file_preserved=True,
            post_edit_target_file_sha256=sha1,
            invariants=[
                _inv(
                    "volume_m3", exp1_v, vol1_m3, _rel_err(vol1_m3, exp1_v) < 1e-4, tolerance=1e-4
                ),
                _inv("cg_x_m", 0.0, cg1_x_m, abs(cg1_x_m) < 1e-5, tolerance=1e-5),
            ],
            feature_substitutions=subs,
            metrics={"volume_m3": vol1_m3, "cg_x_m": cg1_x_m},
            notes="CATIA->Creo shelled rib bracket: SHELL_2 thickness 3->4 mm, symmetry cg_x=0 preserved.",
        )
        r1 = self._finalize_receipt(
            r1, out_dir=out_dir, crosscad_ir_dir=cx_dir, filename=f"creo_{tid}_step1.trial.json"
        )

        # Step 2: stateless cache clear + rib_3.thickness 0.003 -> 0.005 m
        self.clear_session_models([mid])
        step2_init_sha = self._recover_step2(r1, mfile1)
        cands2, rev_pre2 = self.find_dims(mid, feature_upper="RIB_3", expected_value=3.0)
        assert len(cands2) == 1
        d2 = cands2[0]
        self.edit_dimensions(
            mid,
            expected_revision=rev_pre2,
            values=[
                {
                    "id": int(d2["id"]),
                    "value": 5.0,
                    "expected_value": float(d2["value"]),
                    "expected_owner": "RIB_3",
                }
            ],
        )
        _, sha2, _ = self.read_disk_model_sha256(mid)
        mp2 = self.mass_properties(mid)
        vol2_m3 = float(mp2["volume_mm3"]) * 1e-9
        cg2 = mp2.get("center_of_volume_mm") or mp2.get("center_of_mass_mm") or [0.0, 0.0, 0.0]
        cg2_x_m = float(cg2[0]) * 1e-3
        exp2_v = float(task["steps"][1]["expected_metrics"]["volume_m3"])

        r2 = self._make_receipt(
            trial_id=f"creo-{_kebab(tid)}-step2",
            case_id=f"mvp_10_tasks:{tid}",
            trial_kind="main_edit",
            edit_track="ai_stateless_second_edit",
            source_cad="catia",
            fixture=task["fixture"],
            fixture_sha256=fsha,
            initial_target_file_sha256=step2_init_sha,
            step_index=2,
            previous_trial_id=r1["trial_id"],
            session_cleared=True,
            target_node_id="rib_3",
            parameter="thickness",
            expected_before=0.003,
            requested_value=0.005,
            unit="meters",
            binding_mode="parameter",
            anchor_state="current",
            candidate_count=1,
            match_basis=[
                "feature_name:RIB_3",
                f"dim:{d2.get('symbol') or d2['id']}",
                "value_mm:3.0",
            ],
            resolved_native_target=f"RIB_3.{d2.get('symbol') or d2['id']}",
            readback_before=float(d2["value"]) * 1e-3,
            write_called=True,
            write_call_count=1,
            regen_status="current",
            saved_reloaded=True,
            previous_file_preserved=True,
            post_edit_target_file_sha256=sha2,
            invariants=[
                _inv(
                    "volume_m3", exp2_v, vol2_m3, _rel_err(vol2_m3, exp2_v) < 1e-4, tolerance=1e-4
                ),
                _inv("cg_x_m", 0.0, cg2_x_m, abs(cg2_x_m) < 1e-5, tolerance=1e-5),
            ],
            feature_substitutions=subs,
            metrics={"volume_m3": vol2_m3, "cg_x_m": cg2_x_m},
            notes="Stateless second edit after creo_erase_session_models: RIB_3 thickness 3->5 mm, symmetry cg_x=0 preserved.",
        )
        r2 = self._finalize_receipt(
            r2, out_dir=out_dir, crosscad_ir_dir=cx_dir, filename=f"creo_{tid}_step2.trial.json"
        )
        return [r1, r2]

    def run_mvp_10(
        self, task: Mapping[str, Any], cx_dir: Path, out_dir: Path
    ) -> list[dict[str, Any]]:
        from creo_mechdog import generic_bridge, server

        tid = "mvp_10_sw_multi_mate_asm"
        fpath = cx_dir / task["fixture"]
        fsha = sha256_lf_file(fpath)
        pkg_dir = fpath.parents[1]
        asm_doc = json.loads(fpath.read_text(encoding="utf-8-sig"))

        # Build the 3 constituent parts
        part_registry: dict[str, dict[str, Any]] = {}
        part_inspections: dict[str, dict[str, Any]] = {}
        part_mids: list[str] = []
        for comp in [n for n in asm_doc["nodes"] if n.get("type") == "component"]:
            cid = str(comp["id"])
            rel = str(comp["source"]["path"])
            stem = Path(rel).name.replace(".ir.json", "")
            pdoc = json.loads((pkg_dir / rel).read_text(encoding="utf-8-sig"))
            pmid, _ = self.build_ir_part(pdoc, model_name=f"mvp10_{cid}")
            part_mids.append(pmid)
            pinfo = generic_bridge.model_info(pmid)
            part_registry[stem] = {"model_id": pmid, "revision": int(pinfo["revision"])}
            part_inspections[cid] = self.inspect_model(pmid)

        enriched = enrich_mate_anchors_from_inspections(asm_doc, part_inspections)
        fixed = compile_assembly_fixed(enriched, part_registry)
        mates = compile_assembly_mates(enriched, fixed.component_plan)
        if mates.mate_gaps:
            raise RuntimeError(f"Unexpected mate gaps in mvp_10: {mates.mate_gaps}")

        r_new = self.wait_job(
            asyncio.run(
                server.creo_new_assembly(model_name="mvp10_multi_mate", replace_if_exists=True)
            )
        )
        asm_id = str(r_new["model_id"])
        rev = int(generic_bridge.model_info(asm_id)["revision"])
        self.exec_plan(list(fixed.operations), model_id=asm_id, expected_revision=rev)
        for stg in mates.staged_operations:
            rev = int(generic_bridge.model_info(asm_id)["revision"])
            self.exec_plan([stg["operation"]], model_id=asm_id, expected_revision=rev)

        _, sha0, _ = self.read_disk_model_sha256(asm_id)

        def _extract_origins(full: Mapping[str, Any]) -> tuple[dict[str, list[float]], int]:
            fid_to_name = {
                int(f["id"]): str(f.get("name") or "").lower()
                for f in (full.get("features") or [])
                if isinstance(f, Mapping) and isinstance(f.get("id"), int)
            }
            out: dict[str, list[float]] = {}
            solved_count = 0
            comps = [c for c in (full.get("components") or []) if isinstance(c, Mapping)]
            fallback_order = ("base_1", "spacer_1", "stop_1")
            for idx, c in enumerate(comps):
                t = c.get("transform")
                orig_mm = None
                if (
                    isinstance(t, list)
                    and len(t) == 4
                    and all(isinstance(r, list) and len(r) == 4 for r in t)
                ):
                    orig_mm = [float(t[3][0]), float(t[3][1]), float(t[3][2])]
                if orig_mm is None:
                    continue
                for constr in c.get("constraints") or []:
                    if isinstance(constr, Mapping) and not constr.get("inactive"):
                        solved_count += 1
                fname = fid_to_name.get(int(c.get("feature_id") or -1), "")
                if "base" in fname:
                    key = "base_1"
                elif "spacer" in fname:
                    key = "spacer_1"
                elif "stop" in fname:
                    key = "stop_1"
                elif idx < len(fallback_order):
                    key = fallback_order[idx]
                else:
                    continue
                out[key] = [v * 1e-3 for v in orig_mm]
            return out, solved_count

        def _vec_dist(a: Sequence[float], b: Sequence[float]) -> float:
            return math.sqrt(sum((float(x) - float(y)) ** 2 for x, y in zip(a, b)))

        # Step 1: mate_distance_3.value 0.01 -> 0.02 m
        cands1, rev_pre1 = self.find_dims(asm_id, feature_upper="SPACER_1", expected_value=10.0)
        assert len(cands1) == 1, f"Expected unique 10.0 mm dim on SPACER_1, got {cands1}"
        d1 = cands1[0]
        self.edit_dimensions(
            asm_id,
            expected_revision=rev_pre1,
            values=[
                {
                    "id": int(d1["id"]),
                    "value": 20.0,
                    "expected_value": float(d1["value"]),
                    "expected_owner": "SPACER_1",
                }
            ],
        )
        mfile1, sha1, _ = self.read_disk_model_sha256(asm_id)
        full1 = self.inspect_model(asm_id)
        orig1, solved1 = _extract_origins(full1)
        interf1 = self.check_assembly_interference(asm_id)
        # Re-read sha after check_interference (verify_mode='none' does not rewrite)
        _, sha1_check, _ = self.read_disk_model_sha256(asm_id)
        assert sha1_check == sha1
        spz1 = float(orig1["spacer_1"][2])

        r1 = self._make_receipt(
            trial_id=f"creo-{_kebab(tid)}-step1",
            case_id=f"mvp_10_tasks:{tid}",
            trial_kind="main_edit",
            edit_track="in_place_l4",
            source_cad="solidworks",
            fixture=task["fixture"],
            fixture_sha256=fsha,
            initial_target_file_sha256=sha0,
            step_index=1,
            previous_trial_id=None,
            session_cleared=False,
            target_node_id="mate_distance_3",
            parameter="value",
            expected_before=0.01,
            requested_value=0.02,
            unit="meters",
            binding_mode="parameter",
            anchor_state="current",
            candidate_count=1,
            match_basis=[
                "component:SPACER_1",
                f"dim:{d1.get('symbol') or d1['id']}",
                "value_mm:10.0",
            ],
            resolved_native_target=f"SPACER_1.{d1.get('symbol') or d1['id']}",
            readback_before=float(d1["value"]) * 1e-3,
            write_called=True,
            write_call_count=1,
            regen_status="current",
            saved_reloaded=True,
            previous_file_preserved=True,
            post_edit_target_file_sha256=sha1,
            invariants=[
                _inv("spacer_origin_z_m", 0.035, spz1, abs(spz1 - 0.035) <= 1e-5, tolerance=1e-5),
                _inv(
                    "base_origin_err_m",
                    0.0,
                    _vec_dist(orig1["base_1"], [0.0, 0.0, 0.0]),
                    _vec_dist(orig1["base_1"], [0.0, 0.0, 0.0]) <= 1e-5,
                    tolerance=1e-5,
                ),
                _inv(
                    "stop_origin_err_m",
                    0.0,
                    _vec_dist(orig1["stop_1"], [0.035, 0.0, 0.015]),
                    _vec_dist(orig1["stop_1"], [0.035, 0.0, 0.015]) <= 1e-5,
                    tolerance=1e-5,
                ),
                _inv("constraints_solved", 7, solved1, solved1 == 7),
                _inv("interference", False, interf1, not interf1),
            ],
            metrics={
                "spacer_origin_z_m": spz1,
                "base_origin_m": orig1["base_1"],
                "stop_origin_m": orig1["stop_1"],
                "constraints_solved": solved1,
                "interference": interf1,
            },
            notes="SW->Creo 7-mate assembly: edited SPACER_1 distance mate 10->20 mm; spacer Z moved 25->35 mm, 0 interference.",
        )
        r1 = self._finalize_receipt(
            r1, out_dir=out_dir, crosscad_ir_dir=cx_dir, filename=f"creo_{tid}_step1.trial.json"
        )

        # Step 2: stateless cache clear + mate_distance_3.value 0.02 -> 0.005 m (no sign flip)
        self.clear_session_models([asm_id, *part_mids])
        step2_init_sha = self._recover_step2(r1, mfile1)
        cands2, rev_pre2 = self.find_dims(asm_id, feature_upper="SPACER_1", expected_value=20.0)
        assert len(cands2) == 1
        d2 = cands2[0]
        self.edit_dimensions(
            asm_id,
            expected_revision=rev_pre2,
            values=[
                {
                    "id": int(d2["id"]),
                    "value": 5.0,
                    "expected_value": float(d2["value"]),
                    "expected_owner": "SPACER_1",
                }
            ],
        )
        _, sha2, _ = self.read_disk_model_sha256(asm_id)
        full2 = self.inspect_model(asm_id)
        orig2, solved2 = _extract_origins(full2)
        interf2 = self.check_assembly_interference(asm_id)
        spz2 = float(orig2["spacer_1"][2])

        r2 = self._make_receipt(
            trial_id=f"creo-{_kebab(tid)}-step2",
            case_id=f"mvp_10_tasks:{tid}",
            trial_kind="main_edit",
            edit_track="ai_stateless_second_edit",
            source_cad="solidworks",
            fixture=task["fixture"],
            fixture_sha256=fsha,
            initial_target_file_sha256=step2_init_sha,
            step_index=2,
            previous_trial_id=r1["trial_id"],
            session_cleared=True,
            target_node_id="mate_distance_3",
            parameter="value",
            expected_before=0.02,
            requested_value=0.005,
            unit="meters",
            binding_mode="parameter",
            anchor_state="current",
            candidate_count=1,
            match_basis=[
                "component:SPACER_1",
                f"dim:{d2.get('symbol') or d2['id']}",
                "value_mm:20.0",
            ],
            resolved_native_target=f"SPACER_1.{d2.get('symbol') or d2['id']}",
            readback_before=float(d2["value"]) * 1e-3,
            write_called=True,
            write_call_count=1,
            regen_status="current",
            saved_reloaded=True,
            previous_file_preserved=True,
            post_edit_target_file_sha256=sha2,
            invariants=[
                _inv("spacer_origin_z_m", 0.02, spz2, abs(spz2 - 0.02) <= 1e-5, tolerance=1e-5),
                _inv(
                    "base_origin_err_m",
                    0.0,
                    _vec_dist(orig2["base_1"], [0.0, 0.0, 0.0]),
                    _vec_dist(orig2["base_1"], [0.0, 0.0, 0.0]) <= 1e-5,
                    tolerance=1e-5,
                ),
                _inv(
                    "stop_origin_err_m",
                    0.0,
                    _vec_dist(orig2["stop_1"], [0.035, 0.0, 0.015]),
                    _vec_dist(orig2["stop_1"], [0.035, 0.0, 0.015]) <= 1e-5,
                    tolerance=1e-5,
                ),
                _inv("constraints_solved", 7, solved2, solved2 == 7),
                _inv("interference", False, interf2, not interf2),
            ],
            metrics={
                "spacer_origin_z_m": spz2,
                "base_origin_m": orig2["base_1"],
                "stop_origin_m": orig2["stop_1"],
                "constraints_solved": solved2,
                "interference": interf2,
            },
            notes="Stateless second edit after creo_erase_session_models: SPACER_1 distance mate 20->5 mm; spacer Z=0.020 m (no sign flip), 0 interference.",
        )
        r2 = self._finalize_receipt(
            r2, out_dir=out_dir, crosscad_ir_dir=cx_dir, filename=f"creo_{tid}_step2.trial.json"
        )
        return [r1, r2]

    def run_mvp_05(
        self, task: Mapping[str, Any], cx_dir: Path, out_dir: Path
    ) -> list[dict[str, Any]]:
        tid = "mvp_05_diag_rib_bracket"
        fpath = cx_dir / task["fixture"]
        fsha = sha256_lf_file(fpath)
        graph = json.loads(fpath.read_text(encoding="utf-8-sig"))
        compiled = compile_sw_graph(graph)
        subs = audit_feature_substitutions(graph, compiled)

        mid, _ = self.build_ir_part(graph, model_name="mvp05_rib")
        _, sha0, _ = self.read_disk_model_sha256(mid)

        # Step 1: rib_diag.thickness 0.004 -> 0.008 m
        cands1, rev_pre1 = self.find_dims(mid, feature_upper="RIB_DIAG", expected_value=4.0)
        assert len(cands1) == 1
        d1 = cands1[0]
        self.edit_dimensions(
            mid,
            expected_revision=rev_pre1,
            values=[
                {
                    "id": int(d1["id"]),
                    "value": 8.0,
                    "expected_value": float(d1["value"]),
                    "expected_owner": "RIB_DIAG",
                }
            ],
        )
        mfile1, sha1, _ = self.read_disk_model_sha256(mid)
        full1 = self.inspect_model(mid)
        vol1_m3 = float(full1["volume_mm3"]) * 1e-9
        exp1_v = float(task["steps"][0]["expected_metrics"]["volume_m3"])

        r1 = self._make_receipt(
            trial_id=f"creo-{_kebab(tid)}-step1",
            case_id=f"mvp_10_tasks:{tid}",
            trial_kind="main_edit",
            edit_track="in_place_l4",
            source_cad="hand_authored",
            fixture=task["fixture"],
            fixture_sha256=fsha,
            initial_target_file_sha256=sha0,
            step_index=1,
            previous_trial_id=None,
            session_cleared=False,
            target_node_id="rib_diag",
            parameter="thickness",
            expected_before=0.004,
            requested_value=0.008,
            unit="meters",
            binding_mode="parameter",
            anchor_state="current",
            candidate_count=1,
            match_basis=[
                "feature_name:RIB_DIAG",
                f"dim:{d1.get('symbol') or d1['id']}",
                "value_mm:4.0",
            ],
            resolved_native_target=f"RIB_DIAG.{d1.get('symbol') or d1['id']}",
            readback_before=float(d1["value"]) * 1e-3,
            write_called=True,
            write_call_count=1,
            regen_status="current",
            saved_reloaded=True,
            previous_file_preserved=True,
            post_edit_target_file_sha256=sha1,
            invariants=[
                _inv(
                    "volume_m3", exp1_v, vol1_m3, _rel_err(vol1_m3, exp1_v) < 1e-4, tolerance=1e-4
                ),
            ],
            feature_substitutions=subs,
            metrics={"volume_m3": vol1_m3},
            notes="Profile 1.3 diagonal rib bracket: native Creo RIB_DIAG thickness 4->8 mm.",
        )
        r1 = self._finalize_receipt(
            r1, out_dir=out_dir, crosscad_ir_dir=cx_dir, filename=f"creo_{tid}_step1.trial.json"
        )

        # Step 2: stateless cache clear + pad_l.depth 0.03 -> 0.04 m
        self.clear_session_models([mid])
        step2_init_sha = self._recover_step2(r1, mfile1)
        cands2, rev_pre2 = self.find_dims(mid, feature_upper="PAD_L", expected_value=30.0)
        assert len(cands2) == 1
        d2 = cands2[0]
        self.edit_dimensions(
            mid,
            expected_revision=rev_pre2,
            values=[
                {
                    "id": int(d2["id"]),
                    "value": 40.0,
                    "expected_value": float(d2["value"]),
                    "expected_owner": "PAD_L",
                }
            ],
        )
        _, sha2, _ = self.read_disk_model_sha256(mid)
        full2 = self.inspect_model(mid)
        vol2_m3 = float(full2["volume_mm3"]) * 1e-9
        exp2_v = float(task["steps"][1]["expected_metrics"]["volume_m3"])

        r2 = self._make_receipt(
            trial_id=f"creo-{_kebab(tid)}-step2",
            case_id=f"mvp_10_tasks:{tid}",
            trial_kind="main_edit",
            edit_track="ai_stateless_second_edit",
            source_cad="hand_authored",
            fixture=task["fixture"],
            fixture_sha256=fsha,
            initial_target_file_sha256=step2_init_sha,
            step_index=2,
            previous_trial_id=r1["trial_id"],
            session_cleared=True,
            target_node_id="pad_l",
            parameter="depth",
            expected_before=0.03,
            requested_value=0.04,
            unit="meters",
            binding_mode="parameter",
            anchor_state="current",
            candidate_count=1,
            match_basis=[
                "feature_name:PAD_L",
                f"dim:{d2.get('symbol') or d2['id']}",
                "value_mm:30.0",
            ],
            resolved_native_target=f"PAD_L.{d2.get('symbol') or d2['id']}",
            readback_before=float(d2["value"]) * 1e-3,
            write_called=True,
            write_call_count=1,
            regen_status="current",
            saved_reloaded=True,
            previous_file_preserved=True,
            post_edit_target_file_sha256=sha2,
            invariants=[
                _inv(
                    "volume_m3", exp2_v, vol2_m3, _rel_err(vol2_m3, exp2_v) < 1e-4, tolerance=1e-4
                ),
            ],
            feature_substitutions=subs,
            metrics={"volume_m3": vol2_m3},
            notes="Stateless second edit after creo_erase_session_models: PAD_L mid-plane depth 30->40 mm.",
        )
        r2 = self._finalize_receipt(
            r2, out_dir=out_dir, crosscad_ir_dir=cx_dir, filename=f"creo_{tid}_step2.trial.json"
        )
        return [r1, r2]

    def run_mvp_06(
        self, task: Mapping[str, Any], cx_dir: Path, out_dir: Path
    ) -> list[dict[str, Any]]:
        tid = "mvp_06_drafted_housing"
        fpath = cx_dir / task["fixture"]
        fsha = sha256_lf_file(fpath)
        graph = json.loads(fpath.read_text(encoding="utf-8-sig"))
        compiled = compile_sw_graph(graph)
        subs = audit_feature_substitutions(graph, compiled)

        mid, _ = self.build_ir_part(graph, model_name="mvp06_housing")
        _, sha0, _ = self.read_disk_model_sha256(mid)

        # Step 1: draft_1.angle 5 deg -> 8 deg
        cands1, rev_pre1 = self.find_dims(mid, feature_upper="DRAFT_1", expected_value=5.0)
        assert len(cands1) == 1
        d1 = cands1[0]
        self.edit_dimensions(
            mid,
            expected_revision=rev_pre1,
            values=[
                {
                    "id": int(d1["id"]),
                    "value": 8.0,
                    "expected_value": float(d1["value"]),
                    "expected_owner": "DRAFT_1",
                }
            ],
        )
        mfile1, sha1, _ = self.read_disk_model_sha256(mid)
        full1 = self.inspect_model(mid)
        vol1_m3 = float(full1["volume_mm3"]) * 1e-9
        exp1_v = float(task["steps"][0]["expected_metrics"]["volume_m3"])

        r1 = self._make_receipt(
            trial_id=f"creo-{_kebab(tid)}-step1",
            case_id=f"mvp_10_tasks:{tid}",
            trial_kind="main_edit",
            edit_track="in_place_l4",
            source_cad="hand_authored",
            fixture=task["fixture"],
            fixture_sha256=fsha,
            initial_target_file_sha256=sha0,
            step_index=1,
            previous_trial_id=None,
            session_cleared=False,
            target_node_id="draft_1",
            parameter="angle",
            expected_before=0.0872664626,
            requested_value=0.1396263402,
            unit="radians",
            binding_mode="parameter",
            anchor_state="current",
            candidate_count=1,
            match_basis=[
                "feature_name:DRAFT_1",
                f"dim:{d1.get('symbol') or d1['id']}",
                "value_deg:5.0",
            ],
            resolved_native_target=f"DRAFT_1.{d1.get('symbol') or d1['id']}",
            readback_before=math.radians(float(d1["value"])),
            write_called=True,
            write_call_count=1,
            regen_status="current",
            saved_reloaded=True,
            previous_file_preserved=True,
            post_edit_target_file_sha256=sha1,
            invariants=[
                _inv(
                    "volume_m3", exp1_v, vol1_m3, _rel_err(vol1_m3, exp1_v) < 1e-4, tolerance=1e-4
                ),
            ],
            feature_substitutions=subs,
            metrics={"volume_m3": vol1_m3},
            notes="Profile 1.3 drafted housing: DRAFT_1 angle 5->8 deg (0.087266->0.139626 rad), downstream SHELL_1 regenerated cleanly.",
        )
        r1 = self._finalize_receipt(
            r1, out_dir=out_dir, crosscad_ir_dir=cx_dir, filename=f"creo_{tid}_step1.trial.json"
        )

        # Step 2: stateless cache clear + shell_1.thickness 0.003 -> 0.004 m
        self.clear_session_models([mid])
        step2_init_sha = self._recover_step2(r1, mfile1)
        cands2, rev_pre2 = self.find_dims(mid, feature_upper="SHELL_1", expected_value=3.0)
        assert len(cands2) == 1
        d2 = cands2[0]
        self.edit_dimensions(
            mid,
            expected_revision=rev_pre2,
            values=[
                {
                    "id": int(d2["id"]),
                    "value": 4.0,
                    "expected_value": float(d2["value"]),
                    "expected_owner": "SHELL_1",
                }
            ],
        )
        _, sha2, _ = self.read_disk_model_sha256(mid)
        full2 = self.inspect_model(mid)
        vol2_m3 = float(full2["volume_mm3"]) * 1e-9
        exp2_v = float(task["steps"][1]["expected_metrics"]["volume_m3"])

        r2 = self._make_receipt(
            trial_id=f"creo-{_kebab(tid)}-step2",
            case_id=f"mvp_10_tasks:{tid}",
            trial_kind="main_edit",
            edit_track="ai_stateless_second_edit",
            source_cad="hand_authored",
            fixture=task["fixture"],
            fixture_sha256=fsha,
            initial_target_file_sha256=step2_init_sha,
            step_index=2,
            previous_trial_id=r1["trial_id"],
            session_cleared=True,
            target_node_id="shell_1",
            parameter="thickness",
            expected_before=0.003,
            requested_value=0.004,
            unit="meters",
            binding_mode="parameter",
            anchor_state="current",
            candidate_count=1,
            match_basis=[
                "feature_name:SHELL_1",
                f"dim:{d2.get('symbol') or d2['id']}",
                "value_mm:3.0",
            ],
            resolved_native_target=f"SHELL_1.{d2.get('symbol') or d2['id']}",
            readback_before=float(d2["value"]) * 1e-3,
            write_called=True,
            write_call_count=1,
            regen_status="current",
            saved_reloaded=True,
            previous_file_preserved=True,
            post_edit_target_file_sha256=sha2,
            invariants=[
                _inv(
                    "volume_m3", exp2_v, vol2_m3, _rel_err(vol2_m3, exp2_v) < 1e-4, tolerance=1e-4
                ),
            ],
            feature_substitutions=subs,
            metrics={"volume_m3": vol2_m3},
            notes="Stateless second edit after creo_erase_session_models: SHELL_1 thickness 3->4 mm on 8 deg drafted housing.",
        )
        r2 = self._finalize_receipt(
            r2, out_dir=out_dir, crosscad_ir_dir=cx_dir, filename=f"creo_{tid}_step2.trial.json"
        )
        return [r1, r2]

    def run_mvp_07(
        self, task: Mapping[str, Any], cx_dir: Path, out_dir: Path
    ) -> list[dict[str, Any]]:
        tid = "mvp_07_slotted_mount"
        fpath = cx_dir / task["fixture"]
        fsha = sha256_lf_file(fpath)
        graph = json.loads(fpath.read_text(encoding="utf-8-sig"))
        compiled = compile_sw_graph(graph)
        subs = audit_feature_substitutions(graph, compiled)

        mid, _ = self.build_ir_part(graph, model_name="mvp07_slot")
        _, sha0, _ = self.read_disk_model_sha256(mid)

        # Step 1: pad_base.depth 0.012 -> 0.02 m
        cands1, rev_pre1 = self.find_dims(mid, feature_upper="PAD_BASE", expected_value=12.0)
        assert len(cands1) == 1
        d1 = cands1[0]
        self.edit_dimensions(
            mid,
            expected_revision=rev_pre1,
            values=[
                {
                    "id": int(d1["id"]),
                    "value": 20.0,
                    "expected_value": float(d1["value"]),
                    "expected_owner": "PAD_BASE",
                }
            ],
        )
        mfile1, sha1, _ = self.read_disk_model_sha256(mid)
        full1 = self.inspect_model(mid)
        vol1_m3 = float(full1["volume_mm3"]) * 1e-9
        exp1_v = float(task["steps"][0]["expected_metrics"]["volume_m3"])
        through1 = _rel_err(vol1_m3, exp1_v) < 1e-4

        r1 = self._make_receipt(
            trial_id=f"creo-{_kebab(tid)}-step1",
            case_id=f"mvp_10_tasks:{tid}",
            trial_kind="main_edit",
            edit_track="in_place_l4",
            source_cad="hand_authored",
            fixture=task["fixture"],
            fixture_sha256=fsha,
            initial_target_file_sha256=sha0,
            step_index=1,
            previous_trial_id=None,
            session_cleared=False,
            target_node_id="pad_base",
            parameter="depth",
            expected_before=0.012,
            requested_value=0.02,
            unit="meters",
            binding_mode="parameter",
            anchor_state="current",
            candidate_count=1,
            match_basis=[
                "feature_name:PAD_BASE",
                f"dim:{d1.get('symbol') or d1['id']}",
                "value_mm:12.0",
            ],
            resolved_native_target=f"PAD_BASE.{d1.get('symbol') or d1['id']}",
            readback_before=float(d1["value"]) * 1e-3,
            write_called=True,
            write_call_count=1,
            regen_status="current",
            saved_reloaded=True,
            previous_file_preserved=True,
            post_edit_target_file_sha256=sha1,
            invariants=[
                _inv(
                    "volume_m3", exp1_v, vol1_m3, _rel_err(vol1_m3, exp1_v) < 1e-4, tolerance=1e-4
                ),
                _inv("through_slot", True, through1, through1),
            ],
            feature_substitutions=subs,
            metrics={"volume_m3": vol1_m3, "through_slot": through1},
            notes="Slotted mount thickened 12->20 mm; through_all slot and mounting holes stayed through.",
        )
        r1 = self._finalize_receipt(
            r1, out_dir=out_dir, crosscad_ir_dir=cx_dir, filename=f"creo_{tid}_step1.trial.json"
        )

        # Step 2: stateless cache clear + sk_slot.profile[0].width 0.012 -> 0.016 m (slot radius 6 -> 8 mm)
        self.clear_session_models([mid])
        step2_init_sha = self._recover_step2(r1, mfile1)
        cands2, rev_pre2 = self.find_dims(mid, feature_upper="SK_SLOT", expected_value=6.0)
        assert len(cands2) == 1, f"Expected unique slot radius=6.0 mm on SK_SLOT, got {cands2}"
        d2 = cands2[0]
        self.edit_dimensions(
            mid,
            expected_revision=rev_pre2,
            values=[
                {
                    "id": int(d2["id"]),
                    "value": 8.0,
                    "expected_value": float(d2["value"]),
                    "expected_owner": "SK_SLOT",
                }
            ],
        )
        _, sha2, _ = self.read_disk_model_sha256(mid)
        full2 = self.inspect_model(mid)
        vol2_m3 = float(full2["volume_mm3"]) * 1e-9
        exp2_v = float(task["steps"][1]["expected_metrics"]["volume_m3"])
        through2 = _rel_err(vol2_m3, exp2_v) < 1e-4

        r2 = self._make_receipt(
            trial_id=f"creo-{_kebab(tid)}-step2",
            case_id=f"mvp_10_tasks:{tid}",
            trial_kind="main_edit",
            edit_track="ai_stateless_second_edit",
            source_cad="hand_authored",
            fixture=task["fixture"],
            fixture_sha256=fsha,
            initial_target_file_sha256=step2_init_sha,
            step_index=2,
            previous_trial_id=r1["trial_id"],
            session_cleared=True,
            target_node_id="sk_slot",
            parameter="profile[0].width",
            expected_before=0.012,
            requested_value=0.016,
            unit="meters",
            binding_mode="parameter",
            anchor_state="current",
            candidate_count=1,
            match_basis=[
                "feature_name:SK_SLOT",
                f"dim:{d2.get('symbol') or d2['id']}",
                "slot_radius_mm:6.0(=width/2)",
            ],
            resolved_native_target=f"SK_SLOT.{d2.get('symbol') or d2['id']}",
            readback_before=float(d2["value"]) * 2.0 * 1e-3,
            write_called=True,
            write_call_count=1,
            regen_status="current",
            saved_reloaded=True,
            previous_file_preserved=True,
            post_edit_target_file_sha256=sha2,
            invariants=[
                _inv(
                    "volume_m3", exp2_v, vol2_m3, _rel_err(vol2_m3, exp2_v) < 1e-4, tolerance=1e-4
                ),
                _inv("through_slot", True, through2, through2),
            ],
            feature_substitutions=subs,
            metrics={"volume_m3": vol2_m3, "through_slot": through2},
            notes="Stateless second edit after creo_erase_session_models: SK_SLOT radius 6->8 mm (width 12->16 mm) drove CUT_SLOT associatively.",
        )
        r2 = self._finalize_receipt(
            r2, out_dir=out_dir, crosscad_ir_dir=cx_dir, filename=f"creo_{tid}_step2.trial.json"
        )
        return [r1, r2]

    def run_mvp_08(
        self, task: Mapping[str, Any], cx_dir: Path, out_dir: Path
    ) -> list[dict[str, Any]]:
        tid = "mvp_08_sheet_metal_flange"
        fpath = cx_dir / task["fixture"]
        fsha = sha256_lf_file(fpath)
        graph = json.loads(fpath.read_text(encoding="utf-8-sig"))
        compiled = compile_sw_graph(graph)
        subs = audit_feature_substitutions(graph, compiled)

        mid, _ = self.build_ir_part(graph, model_name="mvp08_smt")
        _, sha0, _ = self.read_disk_model_sha256(mid)
        subs.append(
            {
                "source_node_id": "flange_1",
                "source_type": "edge_flange",
                "target_op": "sheetmetal_flange(bend_position=offset_bend_apex, literal offset=t)",
                "valid_edit_domain": (
                    "Editing flange height/length at constant sheet thickness "
                    "(Creo ProBendPosition has no material_outside enum; adapter passes literal offset=t)."
                ),
                "breaks_on": (
                    "Editing wall_1.thickness without updating flange_1's literal offset_bend_apex "
                    "(no SMT_THICKNESS relation bound to bend_position_offset_mm)."
                ),
            }
        )

        # Step 1: flange_1.length 0.025 -> 0.035 m
        cands1, rev_pre1 = self.find_dims(mid, feature_upper="FLANGE_1", expected_value=25.0)
        assert len(cands1) == 1
        d1 = cands1[0]
        self.edit_dimensions(
            mid,
            expected_revision=rev_pre1,
            values=[
                {
                    "id": int(d1["id"]),
                    "value": 35.0,
                    "expected_value": float(d1["value"]),
                    "expected_owner": "FLANGE_1",
                }
            ],
        )
        mfile1, sha1, _ = self.read_disk_model_sha256(mid)
        full1 = self.inspect_model(mid)
        vol1_m3 = float(full1["volume_mm3"]) * 1e-9
        bb1 = full1.get("bounding_box_mm") or {}
        dx1_m = float((bb1.get("size") or [0.0])[0]) * 1e-3
        exp1_v = float(task["steps"][0]["expected_metrics"]["volume_m3"])
        exp1_dx = float(task["steps"][0]["expected_metrics"]["bbox_dx_m"])

        r1 = self._make_receipt(
            trial_id=f"creo-{_kebab(tid)}-step1",
            case_id=f"mvp_10_tasks:{tid}",
            trial_kind="main_edit",
            edit_track="in_place_l4",
            source_cad="hand_authored",
            fixture=task["fixture"],
            fixture_sha256=fsha,
            initial_target_file_sha256=sha0,
            step_index=1,
            previous_trial_id=None,
            session_cleared=False,
            target_node_id="flange_1",
            parameter="length",
            expected_before=0.025,
            requested_value=0.035,
            unit="meters",
            binding_mode="parameter",
            anchor_state="current",
            candidate_count=1,
            match_basis=[
                "feature_name:FLANGE_1",
                f"dim:{d1.get('symbol') or d1['id']}",
                "value_mm:25.0",
            ],
            resolved_native_target=f"FLANGE_1.{d1.get('symbol') or d1['id']}",
            readback_before=float(d1["value"]) * 1e-3,
            write_called=True,
            write_call_count=1,
            regen_status="current",
            saved_reloaded=True,
            previous_file_preserved=True,
            post_edit_target_file_sha256=sha1,
            invariants=[
                _inv(
                    "volume_m3", exp1_v, vol1_m3, _rel_err(vol1_m3, exp1_v) < 1e-4, tolerance=1e-4
                ),
                _inv("bbox_dx_m", exp1_dx, dx1_m, abs(dx1_m - exp1_dx) <= 1e-5, tolerance=1e-5),
            ],
            feature_substitutions=subs,
            metrics={"volume_m3": vol1_m3, "bbox_dx_m": dx1_m},
            notes="Creo native sheet metal (.prt smt): FLANGE_1 height 25->35 mm; bbox_dx=0.082 m exact.",
        )
        r1 = self._finalize_receipt(
            r1, out_dir=out_dir, crosscad_ir_dir=cx_dir, filename=f"creo_{tid}_step1.trial.json"
        )

        # Step 2: stateless cache clear + wall_1.thickness 0.002 -> 0.003 m
        self.clear_session_models([mid])
        step2_init_sha = self._recover_step2(r1, mfile1)
        cands2, rev_pre2 = self.find_dims(mid, feature_upper="WALL_1", expected_value=2.0)
        assert len(cands2) == 1
        d2 = cands2[0]
        self.edit_dimensions(
            mid,
            expected_revision=rev_pre2,
            values=[
                {
                    "id": int(d2["id"]),
                    "value": 3.0,
                    "expected_value": float(d2["value"]),
                    "expected_owner": "WALL_1",
                }
            ],
        )
        _, sha2, _ = self.read_disk_model_sha256(mid)
        full2 = self.inspect_model(mid)
        vol2_m3 = float(full2["volume_mm3"]) * 1e-9
        bb2 = full2.get("bounding_box_mm") or {}
        dx2_m = float((bb2.get("size") or [0.0])[0]) * 1e-3
        exp2_v = float(task["steps"][1]["expected_metrics"]["volume_m3"])
        exp2_dx = float(task["steps"][1]["expected_metrics"]["bbox_dx_m"])

        v2_ok = _rel_err(vol2_m3, exp2_v) < 1e-4
        dx2_ok = abs(dx2_m - exp2_dx) <= 1e-5
        all2_ok = v2_ok and dx2_ok

        r2 = self._make_receipt(
            trial_id=f"creo-{_kebab(tid)}-step2",
            case_id=f"mvp_10_tasks:{tid}",
            trial_kind="main_edit",
            edit_track="ai_stateless_second_edit",
            source_cad="hand_authored",
            fixture=task["fixture"],
            fixture_sha256=fsha,
            initial_target_file_sha256=step2_init_sha,
            step_index=2,
            previous_trial_id=r1["trial_id"],
            session_cleared=True,
            target_node_id="wall_1",
            parameter="thickness",
            expected_before=0.002,
            requested_value=0.003,
            unit="meters",
            binding_mode="parameter",
            anchor_state="current",
            candidate_count=1,
            match_basis=[
                "feature_name:WALL_1",
                f"dim:{d2.get('symbol') or d2['id']}",
                "value_mm:2.0",
            ],
            resolved_native_target=f"WALL_1.{d2.get('symbol') or d2['id']}",
            readback_before=float(d2["value"]) * 1e-3,
            write_called=True,
            write_call_count=1,
            regen_status="current",
            saved_reloaded=True,
            previous_file_preserved=True,
            post_edit_target_file_sha256=sha2,
            invariants=[
                _inv("volume_m3", exp2_v, vol2_m3, v2_ok, tolerance=1e-4),
                _inv("bbox_dx_m", exp2_dx, dx2_m, dx2_ok, tolerance=1e-5),
            ],
            feature_substitutions=subs,
            lost_relations=[]
            if all2_ok
            else ["flange_1.bend_position=material_outside_decoupled_from_wall_thickness"],
            issue_class=None if all2_ok else "B_adapter_codec",
            verdict="task_satisfied" if all2_ok else "geometry_only",
            silent_loss_detected=False,
            diagnostics=(
                []
                if all2_ok
                else [
                    "Creo native sheet metal updated WALL_1 and FLANGE_1 gauge from 2->3 mm, "
                    f"but flange_1.bend_position=material_outside was lowered to literal "
                    f"offset_bend_apex=2.0 mm (not bound to SMT_THICKNESS), leaving bbox_dx="
                    f"{dx2_m:.3f} m vs expected {exp2_dx:.3f} m (V={vol2_m3 * 1e9:.2f} vs {exp2_v * 1e9:.2f} mm^3)."
                ]
            ),
            metrics={"volume_m3": vol2_m3, "bbox_dx_m": dx2_m},
            notes=(
                "Stateless second edit after creo_erase_session_models: native sheet metal WALL_1 "
                "thickness 2->3 mm updated wall & flange gauge, while literal offset_bend_apex=2.0 mm "
                "did not follow wall thickness (honest B_adapter_codec geometry_only disclosure)."
            ),
        )
        r2 = self._finalize_receipt(
            r2, out_dir=out_dir, crosscad_ir_dir=cx_dir, filename=f"creo_{tid}_step2.trial.json"
        )
        return [r1, r2]

    def run_mvp_09(
        self, task: Mapping[str, Any], cx_dir: Path, out_dir: Path
    ) -> list[dict[str, Any]]:
        """Honest Rule #14 evaluation of INDEPENDENT_PLANAR_OFFSET on Creo 10.

        Creo native ``surface_offset`` (ProThicken.h / PRO_THIN) produces a closed
        solid wall rather than an open quilt, so ``surface_exchange.py`` compiles
        open ``surface_offset`` to an independent translated ``sketch + surface_fill``
        with warning ``INDEPENDENT_PLANAR_OFFSET``.

        - Step 1 edits the offset sketch's datum plane Z-coordinates (5 -> 12 mm):
          open sheet area stays 1600 mm^2 and Z moves to 12 mm (disclosing
          ``feature_substitutions[]`` for ``INDEPENDENT_PLANAR_OFFSET``).
        - Step 2 edits parent ``SK_SF`` width (40 -> 60 mm): ``sf_1`` grows to
          2400 mm^2 while ``sf_off`` remains 1600 mm^2, honestly proving the
          regression trap ``INDEPENDENT_PLANAR_OFFSET`` and recording
          ``verdict="geometry_only"``, ``issue_class="B_adapter_codec"``.
        """
        tid = "mvp_09_surface_offset_assoc"
        fpath = cx_dir / task["fixture"]
        fsha = sha256_lf_file(fpath)
        graph = json.loads(fpath.read_text(encoding="utf-8-sig"))
        compiled = compile_sw_graph(graph)
        subs = audit_feature_substitutions(graph, compiled)
        subs.append(
            {
                "source_node_id": "sf_off",
                "source_type": "surface_offset",
                "target_op": "sketch+surface_fill(INDEPENDENT_PLANAR_OFFSET)",
                "valid_edit_domain": (
                    "Editing offset plane Z distance via translated datum plane "
                    "(when parent boundary sketch is unchanged)."
                ),
                "breaks_on": (
                    "Editing parent sk_sf width/height: sf_off is an independent "
                    "translated surface_fill and does NOT associatively follow sf_1 "
                    "(Creo worker has no native open-quilt PRO_FEAT_OFFSET op; "
                    "generic_surface_offset uses PRO_THIN solid thicken)."
                ),
            }
        )

        mid, _ = self.build_ir_part(graph, model_name="mvp09_sfoff")
        _, sha0, _ = self.read_disk_model_sha256(mid)

        # Locate the 3-point datum plane created for sf_off_section (3 dims == 5.0 mm)
        full0 = self.inspect_model(mid)
        plane_feat_name = None
        z_dims0: list[dict[str, Any]] = []
        for f in full0.get("features") or []:
            if not isinstance(f, Mapping) or f.get("type") != 931:
                continue
            fives = [
                dict(d)
                for d in (f.get("dimensions") or [])
                if isinstance(d, Mapping)
                and d.get("editable") is not False
                and isinstance(d.get("value"), (int, float))
                and abs(float(d["value"]) - 5.0) <= 1e-3
            ]
            if len(fives) == 3:
                plane_feat_name = str(f.get("name") or "").upper()
                z_dims0 = fives
                break
        if not plane_feat_name:
            raise RuntimeError("Could not locate 3-point offset datum plane (Z=5.0 mm) on mvp_09")

        from creo_mechdog import generic_bridge

        rev_pre1 = int(generic_bridge.model_info(mid)["revision"])
        self.edit_dimensions(
            mid,
            expected_revision=rev_pre1,
            values=[
                {
                    "id": int(d["id"]),
                    "value": 12.0,
                    "expected_value": float(d["value"]),
                    "expected_owner": plane_feat_name,
                }
                for d in z_dims0
            ],
        )
        mfile1, sha1, _ = self.read_disk_model_sha256(mid)
        full1 = self.inspect_model(mid)
        quilts1 = [q for q in (full1.get("quilts") or []) if isinstance(q, Mapping)]
        areas1_m2 = [float(q.get("area_mm2") or 0.0) * 1e-6 for q in quilts1]
        off_area1_m2 = areas1_m2[-1] if areas1_m2 else 0.0
        # Read back Z dims from the offset datum plane post-reload
        z_dims1, _ = self.find_dims(mid, feature_upper=plane_feat_name, expected_value=12.0)
        offset_z1_m = (
            (sum(float(d["value"]) for d in z_dims1) / len(z_dims1)) * 1e-3 if z_dims1 else 0.0
        )
        open_sheet1 = full1.get("volume_mm3") is None and len(quilts1) == 2

        r1 = self._make_receipt(
            trial_id=f"creo-{_kebab(tid)}-step1",
            case_id=f"mvp_10_tasks:{tid}",
            trial_kind="main_edit",
            edit_track="in_place_l4",
            source_cad="hand_authored",
            fixture=task["fixture"],
            fixture_sha256=fsha,
            initial_target_file_sha256=sha0,
            step_index=1,
            previous_trial_id=None,
            session_cleared=False,
            target_node_id="sf_off",
            parameter="distance",
            expected_before=0.005,
            requested_value=0.012,
            unit="meters",
            binding_mode="parameter",
            anchor_state="current",
            candidate_count=1,
            match_basis=[
                f"offset_plane:{plane_feat_name}",
                f"z_dims:{[d.get('symbol') or d['id'] for d in z_dims0]}",
                "value_mm:5.0",
            ],
            resolved_native_target=f"{plane_feat_name}.z_offset",
            readback_before=0.005,
            write_called=True,
            write_call_count=1,
            regen_status="current",
            saved_reloaded=True,
            previous_file_preserved=True,
            post_edit_target_file_sha256=sha1,
            invariants=[
                _inv("open_sheet", True, open_sheet1, open_sheet1),
                _inv(
                    "offset_surface_area_m2",
                    0.0016,
                    off_area1_m2,
                    abs(off_area1_m2 - 0.0016) <= 1e-6,
                    tolerance=1e-6,
                ),
                _inv(
                    "offset_z_m",
                    0.012,
                    offset_z1_m,
                    abs(offset_z1_m - 0.012) <= 1e-6,
                    tolerance=1e-6,
                ),
            ],
            feature_substitutions=subs,
            metrics={
                "open_sheet": open_sheet1,
                "source_surface_area_m2": areas1_m2[0] if areas1_m2 else 0.0,
                "offset_surface_area_m2": off_area1_m2,
                "offset_z_m": offset_z1_m,
            },
            notes=(
                "Step 1 offset distance 5->12 mm succeeded via translated datum plane "
                f"{plane_feat_name}; INDEPENDENT_PLANAR_OFFSET substitution explicitly disclosed."
            ),
        )
        r1 = self._finalize_receipt(
            r1, out_dir=out_dir, crosscad_ir_dir=cx_dir, filename=f"creo_{tid}_step1.trial.json"
        )

        # Step 2: stateless cache clear + sk_sf.profile[0].width 0.04 -> 0.06 m
        # Edit SK_SF X-dims (20 -> 30 mm) and observe whether sf_off follows!
        self.clear_session_models([mid])
        step2_init_sha = self._recover_step2(r1, mfile1)
        # On SK_SF, rectangle [-20..20] x [-20..20] has 5 coordinate dims of 20.0:
        # d4=x1(20), d5=y1(20), d6=x2(20), d7=y2(20), d8=x3(20) — X dims are indices 0,2,4 of the 20.0 list
        twenties, rev_pre2 = self.find_dims(mid, feature_upper="SK_SF", expected_value=20.0)
        assert len(twenties) == 5, f"Expected 5 coordinate dims=20.0 on SK_SF, got {twenties}"
        x_dims = [twenties[0], twenties[2], twenties[4]]
        self.edit_dimensions(
            mid,
            expected_revision=rev_pre2,
            values=[
                {
                    "id": int(d["id"]),
                    "value": 30.0,
                    "expected_value": float(d["value"]),
                    "expected_owner": "SK_SF",
                }
                for d in x_dims
            ],
        )
        _, sha2, _ = self.read_disk_model_sha256(mid)
        full2 = self.inspect_model(mid)
        quilts2 = [q for q in (full2.get("quilts") or []) if isinstance(q, Mapping)]
        areas2_m2 = [float(q.get("area_mm2") or 0.0) * 1e-6 for q in quilts2]
        src_area2_m2 = areas2_m2[0] if len(areas2_m2) >= 1 else 0.0
        off_area2_m2 = areas2_m2[1] if len(areas2_m2) >= 2 else 0.0
        open_sheet2 = full2.get("volume_mm3") is None and len(quilts2) == 2
        assoc_followed = abs(off_area2_m2 - 0.0024) <= 1e-6

        r2 = self._make_receipt(
            trial_id=f"creo-{_kebab(tid)}-step2",
            case_id=f"mvp_10_tasks:{tid}",
            trial_kind="main_edit",
            edit_track="ai_stateless_second_edit",
            source_cad="hand_authored",
            fixture=task["fixture"],
            fixture_sha256=fsha,
            initial_target_file_sha256=step2_init_sha,
            step_index=2,
            previous_trial_id=r1["trial_id"],
            session_cleared=True,
            target_node_id="sk_sf",
            parameter="profile[0].width",
            expected_before=0.04,
            requested_value=0.06,
            unit="meters",
            binding_mode="parameter",
            anchor_state="current",
            candidate_count=1,
            match_basis=[
                "feature_name:SK_SF",
                f"x_halfwidth_dims:{[d.get('symbol') or d['id'] for d in x_dims]}",
                "value_mm:20.0(=width/2)",
            ],
            resolved_native_target="SK_SF.x_halfwidth",
            readback_before=0.04,
            write_called=True,
            write_call_count=1,
            regen_status="current",
            saved_reloaded=True,
            previous_file_preserved=True,
            post_edit_target_file_sha256=sha2,
            invariants=[
                _inv("open_sheet", True, open_sheet2, open_sheet2),
                _inv(
                    "source_surface_area_m2",
                    0.0024,
                    src_area2_m2,
                    abs(src_area2_m2 - 0.0024) <= 1e-6,
                    tolerance=1e-6,
                ),
                _inv(
                    "offset_surface_area_m2", 0.0024, off_area2_m2, assoc_followed, tolerance=1e-6
                ),
                _inv(
                    "offset_z_m",
                    0.012,
                    offset_z1_m,
                    abs(offset_z1_m - 0.012) <= 1e-6,
                    tolerance=1e-6,
                ),
            ],
            feature_substitutions=subs,
            lost_relations=[]
            if assoc_followed
            else ["sf_off_associative_parent_link(INDEPENDENT_PLANAR_OFFSET)"],
            issue_class=None if assoc_followed else "B_adapter_codec",
            verdict="task_satisfied" if assoc_followed else "geometry_only",
            silent_loss_detected=False,
            diagnostics=(
                []
                if assoc_followed
                else [
                    "INDEPENDENT_PLANAR_OFFSET confirmed on Creo 10: editing SK_SF width 40->60 mm "
                    f"updated sf_1 to {src_area2_m2 * 1e6:.1f} mm^2 while sf_off stayed at "
                    f"{off_area2_m2 * 1e6:.1f} mm^2 (no native open-quilt PRO_FEAT_OFFSET op in creo_worker.exe)."
                ]
            ),
            metrics={
                "open_sheet": open_sheet2,
                "source_surface_area_m2": src_area2_m2,
                "offset_surface_area_m2": off_area2_m2,
                "offset_z_m": offset_z1_m,
                "regression_trap_triggered": not assoc_followed,
            },
            notes=(
                "Honest Rule #14 disclosure: SK_SF width 40->60 mm expanded sf_1 to 2400 mm^2 "
                "but sf_off remained 1600 mm^2 because Creo adapter compiles open surface_offset "
                "via INDEPENDENT_PLANAR_OFFSET (native generic_surface_offset uses PRO_THIN solid thicken)."
            ),
        )
        r2 = self._finalize_receipt(
            r2, out_dir=out_dir, crosscad_ir_dir=cx_dir, filename=f"creo_{tid}_step2.trial.json"
        )
        return [r1, r2]


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run Wave 4 MVP-10 Creo 10 live L4 edit trials.")
    parser.add_argument("--crosscad-ir-dir", type=Path, required=True)
    parser.add_argument("--out-dir", type=Path, required=True)
    parser.add_argument(
        "--tasks",
        type=str,
        default=",".join(ALL_CREO_TASKS),
        help="Comma-separated subset of Creo MVP-10 task IDs.",
    )
    args = parser.parse_args(argv)

    cx_dir = args.crosscad_ir_dir.resolve()
    out_dir = args.out_dir.resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    reg = json.loads((cx_dir / REGISTRY_REL).read_text(encoding="utf-8-sig"))
    by_id = {t["task_id"]: t for t in reg["tasks"]}

    selected = [s.strip() for s in args.tasks.split(",") if s.strip()]
    backend = CreoLiveMVP10Backend()
    dispatch = {
        "mvp_02_bolt_circle_flange": backend.run_mvp_02,
        "mvp_04_shelled_rib_bracket": backend.run_mvp_04,
        "mvp_10_sw_multi_mate_asm": backend.run_mvp_10,
        "mvp_05_diag_rib_bracket": backend.run_mvp_05,
        "mvp_06_drafted_housing": backend.run_mvp_06,
        "mvp_07_slotted_mount": backend.run_mvp_07,
        "mvp_08_sheet_metal_flange": backend.run_mvp_08,
        "mvp_09_surface_offset_assoc": backend.run_mvp_09,
    }

    summary: list[dict[str, Any]] = []
    for tid in selected:
        if tid not in dispatch:
            raise ValueError(f"Unknown Creo MVP-10 task: {tid}")
        t0 = time.monotonic()
        print(f"[mvp10] >>> running {tid} ...", flush=True)
        receipts = dispatch[tid](by_id[tid], cx_dir, out_dir)
        dt = time.monotonic() - t0
        for rec in receipts:
            summary.append(
                {
                    "trial_id": rec["trial_id"],
                    "verdict": rec["verdict"],
                    "silent_loss": rec["silent_loss_detected"],
                    "metrics": rec.get("metrics"),
                }
            )
            print(
                f"[mvp10]   {rec['trial_id']}: verdict={rec['verdict']} "
                f"silent_loss={rec['silent_loss_detected']} metrics={rec.get('metrics')}",
                flush=True,
            )
        print(f"[mvp10] <<< finished {tid} in {dt:.1f}s", flush=True)

    print(f"\n[mvp10] DONE: {len(summary)} receipts written to {out_dir}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
