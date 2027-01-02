"""Job read/projection views extracted from ``bridge.py`` (DEV-119).

Storage, clock and collaborator lookups resolve through ``runtime.module`` on
every call, so ``patch.object(bridge, name)`` still reaches the executing code.
"""

from __future__ import annotations

import os
import re
import time
from datetime import datetime, timezone
from pathlib import Path

from creo_mechdog.bridge_runtime import BridgeRuntime
from creo_mechdog.compact_sections import resolve_sections
from creo_mechdog.recovery import job_evidence

#: FEAT-007: a job is final in these states; a long poll returns immediately.
TERMINAL_JOB_STATUSES = ("succeeded", "failed", "cancelled", "aborted", "unknown_outcome")
MAX_JOB_WAIT_SECONDS = 300
JOB_WAIT_POLL_SECONDS = 0.25

UTILITY_WORKER_MIN_SECONDS = 30
UTILITY_WORKER_MAX_SECONDS = 3600
UTILITY_WORKER_DEFAULT_SECONDS = 300


def _validate_wait_seconds(runtime: BridgeRuntime, value: object) -> int:
    """FEAT-007: wait_seconds is an explicit integer in 0..300 (no floats/bools)."""
    limit = runtime.module.MAX_JOB_WAIT_SECONDS
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"wait_seconds must be an integer between 0 and {limit}")
    if not 0 <= value <= limit:
        raise ValueError(f"wait_seconds must be an integer between 0 and {limit}")
    return value


def _manifest_status(runtime: BridgeRuntime, job_id: str) -> str | None:
    """Read only the persisted job status for the long-poll loop (FEAT-007)."""
    path = runtime.module.job_path(job_id) / "job.json"
    if not path.exists():
        return None
    return runtime.module.read_json(path).get("status")


def get_job(
    runtime: BridgeRuntime,
    job_id: str,
    detail: str = "full",
    section: str | None = None,
    limit: int = 50,
    cursor: str | None = None,
    sections: list[str] | None = None,
    wait_seconds: int = 0,
    *,
    clock=time.monotonic,
    sleep=time.sleep,
) -> dict:
    """Read one job, optionally waiting for a terminal state (FEAT-007).

    ``wait_seconds`` long-polls only the persisted job record: it never creates
    a job, holds the Toolkit channel lock, changes a timeout or resubmits.
    Terminal statuses return immediately; expiry returns the current status
    with ``wait_expired=true``, never a completion claim. An interruption only
    ends the wait and cannot cancel the job.
    """
    wait_seconds = _validate_wait_seconds(runtime, wait_seconds)
    started = clock()
    view = _read_job(runtime, job_id, detail, section, limit, cursor, sections)
    waited = 0.0
    expired = False
    if wait_seconds and view.get("status") not in runtime.module.TERMINAL_JOB_STATUSES:
        deadline = started + wait_seconds
        while True:
            remaining = deadline - clock()
            if remaining <= 0:
                expired = True
                break
            sleep(min(runtime.module.JOB_WAIT_POLL_SECONDS, remaining))
            status = _manifest_status(runtime, job_id)
            if status is None or status in runtime.module.TERMINAL_JOB_STATUSES:
                break
        waited = max(waited, clock() - started)
        view = _read_job(runtime, job_id, detail, section, limit, cursor, sections)
    terminal = view.get("status") in runtime.module.TERMINAL_JOB_STATUSES
    view["wait_seconds"] = wait_seconds
    view["waited_seconds"] = round(waited, 3)
    view["wait_expired"] = bool(
        wait_seconds and not terminal and (expired or waited >= wait_seconds)
    )
    return view


def utility_worker_timeout_seconds(
    runtime: BridgeRuntime,
    *,
    file_size_bytes: int | None = None,
    feature_count: int | None = None,
    timeout_seconds: int | None = None,
    default_seconds: int = UTILITY_WORKER_DEFAULT_SECONDS,
) -> int:
    """Configurable and model-adaptive worker timeout for adopt/open/session tools (BUG-200)."""
    if timeout_seconds is not None:
        if isinstance(timeout_seconds, bool) or not isinstance(timeout_seconds, int):
            raise ValueError(
                f"timeout_seconds must be an integer from {UTILITY_WORKER_MIN_SECONDS} "
                f"to {UTILITY_WORKER_MAX_SECONDS}"
            )
        if not UTILITY_WORKER_MIN_SECONDS <= timeout_seconds <= UTILITY_WORKER_MAX_SECONDS:
            raise ValueError(
                f"timeout_seconds must be between {UTILITY_WORKER_MIN_SECONDS} "
                f"and {UTILITY_WORKER_MAX_SECONDS}"
            )
        return timeout_seconds
    try:
        raw_base = runtime.module.config().get("utility_worker_timeout_seconds", default_seconds)
        base = int(raw_base) if not isinstance(raw_base, bool) else default_seconds
    except (OSError, TypeError, ValueError):
        base = default_seconds
    size_floor = (
        120 + file_size_bytes // (64 * 1024)
        if isinstance(file_size_bytes, int)
        and not isinstance(file_size_bytes, bool)
        and file_size_bytes > 0
        else 0
    )
    feature_floor = (
        120 + feature_count // 2
        if isinstance(feature_count, int)
        and not isinstance(feature_count, bool)
        and feature_count > 0
        else 0
    )
    return min(
        UTILITY_WORKER_MAX_SECONDS,
        max(UTILITY_WORKER_MIN_SECONDS, base, size_floor, feature_floor),
    )


def expected_lifetime_seconds(runtime: BridgeRuntime, manifest: dict) -> float:
    """How long a queued/running job may live before the watchdog calls it unknown.

    FEAT-033: a job that accepted its own budget must be judged against that
    budget, not the server default, or a legitimately long native run is
    declared unknown while the executor is still working.
    """
    if manifest.get("kind") in ("adoption_file", "adoption_file_inspect"):
        from creo_mechdog.file_adoption import lifetime_seconds

        per_item = manifest.get("timeout_seconds")
        return lifetime_seconds(
            manifest["item_count"],
            per_item_worker_seconds=per_item if isinstance(per_item, int) else None,
        )
    if manifest.get("kind") in ("generic", "reconciliation", "adoption", "open_file"):
        budget = manifest.get("timeout_seconds")
        if isinstance(budget, bool) or not isinstance(budget, int) or budget <= 0:
            budget = runtime.module.config().get("generic_timeout_seconds", 600)
    else:
        budget = runtime.module.config()["native_timeout_seconds"]
    return 120 + 180 + budget + 30


def _identity_stopped(runtime: BridgeRuntime, recorded: object) -> bool | None:
    """True when recorded {pid, created} is provably gone, False when alive, None if unknown."""
    if not isinstance(recorded, dict):
        return None
    pid = recorded.get("pid")
    created = recorded.get("created")
    if (
        isinstance(pid, bool)
        or not isinstance(pid, int)
        or pid <= 0
        or not isinstance(created, int)
    ):
        return None
    if os.name != "nt":
        return not runtime.module._pid_alive(pid)
    try:
        current = runtime.module.process_identity(pid)
    except OSError:
        return None
    if not current or current.get("created") != created:
        return True
    return False


def _owner_liveness(runtime: BridgeRuntime, directory: Path, manifest: dict) -> dict | None:
    """Read-only owner liveness summary for active queued/running jobs (BUG-199)."""
    runner_id = manifest.get("runner_identity")
    runner_stopped = runtime.module._identity_stopped(runner_id)
    if runner_stopped is None:
        return None
    worker_stopped: bool | None = None
    owner_file = directory / "native_owner.json"
    if owner_file.is_file():
        try:
            owner_data = runtime.module.read_json(owner_file)
        except (OSError, ValueError):
            owner_data = None
        worker_stopped = runtime.module._identity_stopped(owner_data)
    all_dead = runner_stopped and (worker_stopped is None or worker_stopped)
    payload: dict[str, object] = {
        "runner_alive": not runner_stopped,
        "worker_alive": None if worker_stopped is None else not worker_stopped,
        "all_recorded_owners_dead": all_dead,
    }
    if all_dead:
        payload["next_step"] = (
            "Recorded runner/worker process is no longer running. Call creo_cancel_job("
            f"job_id={manifest.get('job_id')!r}) to move this job to a terminal status "
            "(or creo_reconcile_model if a panel guard or pending reservation remains)."
        )
    return payload


def _outcome_fields(manifest: dict) -> dict:
    """Retain validation failures and partial edge counts across projection and paging."""
    result = manifest.get("result") or {}
    if not isinstance(result, dict):
        return {}
    fields = {}
    verification = manifest.get("baseline_verification") or {}
    verdict = (
        manifest.get("baseline_verdict")
        or result.get("baseline_verdict")
        or verification.get("verdict")
    )
    if (
        verification.get("status") == "failed"
        or str(verdict).upper() in ("FAILED", "FAIL", "UNKNOWN")
        or verification.get("status") == "built_unverified"
    ):
        fields.update(
            ok=False,
            baseline_verdict="FAIL"
            if verification.get("status") == "failed" or str(verdict).upper() in ("FAILED", "FAIL")
            else "UNKNOWN",
        )
    succeeded = skipped = 0
    for op in result.get("operations") or []:
        if not isinstance(op, dict) or op.get("op") not in ("round", "chamfer"):
            continue
        prefilter = op.get("g1_prefilter")
        if isinstance(prefilter, dict) and prefilter:
            fields.setdefault("g1_prefilter", []).append(
                {
                    "code": "ROUND_G1_PREFILTER",
                    "severity": "info",
                    "label": op.get("label"),
                    **prefilter,
                }
            )
        detail = op.get("round_degradation") or op
        statuses = [
            item.get("status") for item in detail.get("per_edge") or [] if isinstance(item, dict)
        ]
        missed = max(
            detail.get("skipped_reference_count") or 0,
            statuses.count("failed") + statuses.count("skipped"),
        )
        if missed or op.get("degraded") or detail.get("degraded_to_per_edge"):
            skipped += missed
            succeeded += (
                detail.get("created_reference_count")
                or statuses.count("succeeded")
                or detail.get("applied_feature_count")
                or 0
            )
            fields["degraded"] = True
    if fields.get("degraded"):
        fields.update(
            ok=False,
            attempted_edges=succeeded + skipped,
            succeeded_edges=succeeded,
            skipped_edges=skipped,
            edge_warning={
                "severity": "high",
                "code": "PARTIAL_EDGE_APPLICATION",
                "message": f"Degraded round/chamfer operations skipped {skipped} of {succeeded + skipped} edge references. Verify geometry before reuse.",
            },
        )
    return fields


def _read_job(
    runtime: BridgeRuntime,
    job_id: str,
    detail: str = "full",
    section: str | None = None,
    limit: int = 50,
    cursor: str | None = None,
    sections: list[str] | None = None,
) -> dict:
    if detail not in ("compact", "poll", "summary", "full"):
        raise ValueError("detail must be compact, poll, summary or full")
    if sections is not None:
        if detail not in ("compact", "poll"):
            raise ValueError("sections require detail=compact or detail=poll")
        # FEAT-023: reject unknown block names before reading the job directory,
        # so a rejected selection never touches the job (read-only query).
        sections = resolve_sections(sections)
    if detail != "full" and (section is not None or cursor is not None):
        raise ValueError(
            'section/cursor require detail=full (pass detail="full" alongside section/cursor, '
            'or use sections=[...] with detail="compact" or detail="poll")'
        )
    directory = runtime.module.job_path(job_id)
    if not (directory / "job.json").exists():
        raise ValueError("Unknown job_id")
    manifest = runtime.module.read_json(directory / "job.json")
    # DEV-071: older executors stored some receipts only in aliases. Resolve
    # this job's own verified sidecar, never today's model or raw logs, so
    # full/compact/pages expose the same historical evidence without writes.
    result = manifest.get("result")
    if isinstance(result, dict):
        from creo_mechdog.operation_results import alias_receipts_needed, annotate_alias_receipts

        if alias_receipts_needed(result):
            from creo_mechdog.model_registry import aliases_of

            annotate_alias_receipts(result, aliases_of(result))
    if manifest.get("kind") == "reconciliation":
        from creo_mechdog.reconciliation import resume_committed

        manifest = resume_committed(job_id) or manifest
    elif manifest.get("kind") == "adoption":
        from creo_mechdog.adoption import resume_committed

        manifest = resume_committed(job_id) or manifest
    elif manifest.get("kind") == "adoption_file":
        from creo_mechdog.file_adoption import resume_committed

        manifest = resume_committed(job_id) or manifest
    native_log = directory / "native.log"
    if native_log.exists():
        tail = native_log.read_bytes()[-8000:].decode("utf-8", errors="replace")
        stages = re.findall(r"PHASE=([^\r\n]+)", tail)
        if stages and manifest["status"] == "running":
            manifest["stage"] = stages[-1]
        if manifest["status"] in ("failed", "unknown_outcome"):
            manifest["native_log_tail"] = tail[-4000:]
        if manifest["status"] in ("queued", "running", "failed", "unknown_outcome"):
            # BUG-109: bounded read-only attribution of the last phase/sub-stage.
            # It never replaces `stage`, never touches the worker and never
            # infers a timing that the log does not contain.
            from creo_mechdog.native_stage import stall_report

            job_result = manifest.get("result")
            verify_stages = (
                job_result.get("verify_stages") if isinstance(job_result, dict) else None
            )
            manifest["native_progress"] = stall_report(directory, verify_stages=verify_stages)
    runtime.module.apply_terminal_stage(manifest)
    if manifest["status"] in ("queued", "running"):
        age = (
            datetime.now(timezone.utc) - datetime.fromisoformat(manifest["created_at"])
        ).total_seconds()
        if age > runtime.module.expected_lifetime_seconds(manifest):
            manifest.update(
                status="unknown_outcome",
                message="Job exceeded its expected lifetime; inspect runner.log and Creo before retrying",
            )
    if manifest["status"] in ("queued", "running"):
        liveness = runtime.module._owner_liveness(directory, manifest)
        if liveness is not None:
            manifest["owner_liveness"] = liveness
        # BUG-404: if a blocking dialog appeared after submission, surface it
        # on the original job receipt without creating/resubmitting any job.
        try:
            from creo_mechdog import creo_startup as _creo_startup

            _dialogs = _creo_startup.check_blocking_dialogs()
            if _dialogs.get("blocking") is True:
                manifest["blocking_dialogs"] = _dialogs
                manifest["ui_blocking_hint"] = (
                    "Blocking Creo dialog detected while this job is running; resolve it "
                    "manually in the Creo GUI and keep polling this job_id (do not resubmit)."
                )
        except Exception:  # noqa: BLE001 - best-effort read-only annotation
            pass
    if manifest["status"] == "unknown_outcome" or manifest.get("recovery_required"):
        model = None
        if manifest.get("model_id"):
            from creo_mechdog.generic_bridge import model_info

            try:
                model = model_info(manifest["model_id"])
            except (OSError, ValueError) as exc:
                manifest["model_evidence_error"] = (
                    f"Model registry could not be read ({type(exc).__name__}); preserve it for operator reconciliation"
                )
        manifest["recovery"] = job_evidence(directory, manifest, model)
        manifest.setdefault(
            "recovery_required",
            ("Outcome is unconfirmed; preserve reservation and inspect recovery evidence"),
        )
    # BUG-096: register an honest failed-model-cleanup receipt on terminal
    # generic jobs. A delivered native block is validated in place; a missing
    # one is synthesized as unknown (never as a success claim), so "the failed
    # new model was erased" only ever comes from real absence evidence.
    if manifest.get("kind") == "generic" and manifest["status"] in (
        "failed",
        "unknown_outcome",
    ):
        from creo_mechdog import failed_model_cleanup

        failed_model_cleanup.ensure_terminal_receipt(manifest)
    # BUG-096 tail note: name the rollback outcome explicitly. "not attempted"
    # (no checkpoint) and "attempted and failed" used to share
    # rollback_succeeded=false; the new field separates them without changing
    # the old field's meaning (BUG-012 stays closed).
    if manifest.get("kind") == "generic" and manifest["status"] in (
        "failed",
        "unknown_outcome",
    ):
        from creo_mechdog import rollback_status

        rollback_status.ensure_rollback_status(manifest)
        # BUG-240: separate "the native executor reported a definite failure"
        # from "the outcome is unknown", and name the reconciliation route when
        # the model state is still unverified. The protective status is kept.
        rollback_status.ensure_native_outcome(manifest)
    # BUG-305: a failed new-model job with no checkpoint leaves
    # rollback_succeeded=false (never attempted) beside an erased cleanup
    # receipt, which reads as "the rollback failed" = residue. Name the
    # residue outcome explicitly (cleanup_compensated + note) without
    # rewriting either legacy field.
    if manifest.get("kind") == "generic" and manifest["status"] == "failed":
        from creo_mechdog import failed_model_cleanup

        failed_model_cleanup.ensure_cleanup_compensation(manifest)
    # BUG-158: running/terminal job views expose the same two budgets the submit
    # receipt froze, so a caller never has to probe with timeout_seconds to learn
    # whether the stall watchdog moved. Read the frozen manifest fields; querying
    # config here would re-validate local paths for an already accepted job.
    if manifest.get("kind") == "generic":
        manifest["budgets"] = {
            "job_timeout_seconds": manifest.get("timeout_seconds"),
            "timeout_source": manifest.get("timeout_source"),
            "stall_watchdog_seconds": manifest.get("stall_watchdog_seconds"),
            "stall_watchdog_source": manifest.get("stall_watchdog_source"),
            "watch_files": manifest.get("watch_files"),
        }
    # BUG-190: surface structured failure coordinates and native_result.json path
    # at top level on failed / unknown_outcome jobs; keep successful jobs clean.
    if manifest.get("status") in ("failed", "unknown_outcome"):
        res = manifest.get("result") if isinstance(manifest.get("result"), dict) else {}
        failed_op = (
            res.get("failed_operation") if isinstance(res.get("failed_operation"), dict) else {}
        )
        f_idx = res.get("failed_operation_index")
        if f_idx is None:
            f_idx = failed_op.get("index")
        if f_idx is not None:
            manifest["failed_operation_index"] = f_idx
        f_stage = res.get("failed_stage") or failed_op.get("stage") or manifest.get("stage")
        if f_stage is not None:
            manifest["failed_stage"] = f_stage
        if not manifest.get("failure_phase") and f_stage is not None:
            manifest["failure_phase"] = f_stage
        # BUG-289 (N4): transient infrastructure failure during connect/ownership
        # persistence before any modeling op ran is safe to resubmit as-is.
        if (
            manifest.get("status") == "failed"
            and manifest.get("failure_phase") == "connect"
            and f_idx is None
            and res.get("model_unchanged") is not False
        ):
            manifest["retry_recommended"] = True
            manifest["retry_after_seconds"] = 2
            manifest["retry_reason"] = (
                "Transient failure during Toolkit connect or ownership evidence persistence "
                "before any model mutation; safe to resubmit the same plan."
            )
        native_result_file = directory / "native_result.json"
        if native_result_file.exists():
            manifest["native_result_path"] = str(native_result_file)
        ops_list = res.get("operations") if isinstance(res.get("operations"), list) else []
        rf = None
        if (
            isinstance(f_idx, int)
            and 0 <= f_idx < len(ops_list)
            and isinstance(ops_list[f_idx], dict)
        ):
            rf = ops_list[f_idx].get("round_failure")
        if isinstance(rf, dict):
            summary_rf: dict = {}
            if "failed_reference_index" in rf:
                summary_rf["failed_reference_index"] = rf["failed_reference_index"]
            for extra_key in (
                "failure_class",
                "limiting_geometry_mm",
                "max_feasible_size_mm",
                "guidance",
                "open_tangent_chain_detected",
                "missing_tangent_neighbor_ids",
            ):
                if rf.get(extra_key) is not None:
                    summary_rf[extra_key] = rf[extra_key]
            edge_diags = rf.get("edge_diagnostics")
            if isinstance(edge_diags, list):
                min_adj = []
                for ed in edge_diags[:5]:
                    if not isinstance(ed, dict):
                        continue
                    v_mins = []
                    for vkey in ("start_vertex", "end_vertex"):
                        v = ed.get(vkey)
                        if isinstance(v, dict) and v.get("min_adjacent_edge_mm") is not None:
                            v_mins.append(v["min_adjacent_edge_mm"])
                    min_adj.append(
                        {
                            "edge_id": ed.get("edge_id"),
                            "min_adjacent_edge_mm": v_mins,
                        }
                    )
                if min_adj:
                    summary_rf["edge_min_adjacent_mm"] = min_adj
            if summary_rf:
                manifest["round_failure_summary"] = summary_rf
        from creo_mechdog import flight_recorder

        timeline_info = flight_recorder.job_timeline_summary(directory)
        if timeline_info is not None:
            manifest["flight_timeline"] = timeline_info
    # Stage 3B: compute unified baseline_verification from persisted analysis_context.json
    # before compact/poll/summary/page projections so sync & async views agree.
    analysis_ctx_file = directory / "analysis_context.json"
    if analysis_ctx_file.is_file():
        try:
            ctx = runtime.module.read_json(analysis_ctx_file)
            if isinstance(ctx, dict) and ctx.get("source_format") == "creo_analysis_v1":
                from creo_mechdog.crosscad.analysis_doc import (
                    verify_embedded_baseline_from_job_result,
                )

                job_for_bv = manifest
                res_block = manifest.get("result")
                if (
                    isinstance(res_block, dict)
                    and not (
                        isinstance(res_block.get("inspection"), dict)
                        and isinstance(res_block["inspection"].get("surfaces"), list)
                    )
                    and res_block.get("inspection_ref")
                ):
                    try:
                        from creo_mechdog import inspection_refs

                        full_insp = inspection_refs.full_inspection(res_block)
                        if isinstance(full_insp, dict) and full_insp:
                            res_copy = dict(res_block)
                            res_copy["inspection"] = full_insp
                            job_for_bv = dict(manifest)
                            job_for_bv["result"] = res_copy
                    except (OSError, ValueError):
                        pass

                manifest["baseline_verification"] = verify_embedded_baseline_from_job_result(
                    ctx,
                    job_for_bv,
                    compact=(detail in ("compact", "poll", "summary")),
                    expected_model_id=ctx.get("expected_model_id") or manifest.get("model_id"),
                    expected_revision=ctx.get("expected_revision"),
                    expected_job_id=job_id
                    if ctx.get("expected_job_id", job_id) == job_id
                    else "CONTEXT_JOB_MISMATCH",
                )
        except (OSError, ValueError):
            pass
    intent_file = directory / "sketch_intent.json"
    intent = {}
    if intent_file.is_file() and manifest["status"] in ("succeeded", "failed"):
        from creo_mechdog.crosscad.sketch_map import job_intent_metrics

        try:
            intent["design_intent_metrics"] = job_intent_metrics(
                runtime.module.read_json(intent_file), manifest
            )
        except (OSError, ValueError, KeyError, TypeError):
            intent["design_intent_metrics_error"] = "INTENT_CONTEXT_UNAVAILABLE"
    manifest.update(intent)
    outcome = _outcome_fields(manifest)
    if detail == "compact":
        return {**runtime.module.compact_job(manifest, sections), **outcome}
    if detail == "poll":
        return {**runtime.module.poll_job(manifest, sections), **outcome}
    if detail == "summary":
        return {**runtime.module.summary_job(manifest), **outcome}
    # FEAT-008/BUG-088: detail=full keeps the whole manifest view when it fits
    # the response budget and pages the rest through the shared query cursor,
    # so a large plan echo is never returned unbounded.
    from creo_mechdog.job_pages import job_page

    manifest.update(outcome)
    return job_page(manifest, section=section, limit=limit, cursor=cursor)


def list_jobs(
    runtime: BridgeRuntime,
    limit: int = 10,
    detail: str = "compact",
    sections: list[str] | None = None,
) -> list[dict]:
    """List recent jobs without inlining each job's result.

    R04: ``detail=compact`` returns one bounded item per job
    (``job_projection.compact_job_list_item``): identity, status, times, stage,
    outcome classification and a bounded message. The result, revision,
    rollback and failure context are read with ``creo_get_job(job_id)``, so a
    list entry never trades detail for the detail entry. ``detail=full`` keeps
    the previous per-job view. ``sections`` is validated for compatibility but
    applies to ``creo_get_job`` polls, not to these fixed items.
    """
    if not 1 <= limit <= 50:
        raise ValueError("limit must be 1–50")
    if detail not in ("compact", "full"):
        raise ValueError("detail must be compact or full")
    if sections is not None:
        if detail != "compact":
            raise ValueError("sections require detail=compact")
        sections = resolve_sections(sections)
    from creo_mechdog import query_index

    if detail == "compact":
        allow_cache_read = getattr(runtime.module.get_job, "__wrapped__", None) is get_job
        return query_index.load_compact_jobs(
            runtime.jobs,
            limit=limit,
            get_job_fn=lambda jid: runtime.module.get_job(jid, detail="compact"),
            terminal_statuses=runtime.module.TERMINAL_JOB_STATUSES,
            allow_cache_read=allow_cache_read,
        )
    job_ids = query_index.scan_sorted_job_ids(runtime.jobs, limit)
    return [runtime.module.get_job(job_id, detail=detail) for job_id in job_ids]


def job_path(runtime: BridgeRuntime, job_id: str) -> Path:
    if not runtime.module.JOB_ID.fullmatch(job_id):
        raise ValueError(
            "job_id must be the 32 hexadecimal characters returned by an MCP modeling tool"
        )
    path = runtime.jobs / job_id
    if path.is_symlink() or path.is_junction():
        raise ValueError("Job directories cannot be links")
    return path


def apply_terminal_stage(manifest: dict) -> None:
    """Use the native failure stage when one was actually reported."""
    if manifest.get("status") == "failed":
        result = manifest.get("result")
        if (
            isinstance(result, dict)
            and isinstance(result.get("failed_stage"), str)
            and result["failed_stage"]
        ):
            manifest["stage"] = result["failed_stage"]
