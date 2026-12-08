"""Plate job submission extracted from ``bridge.py`` (DEV-119).

``create_job``/``run_job`` keep their public names on the bridge facade; the
channel admission, detached launch and manifest writes resolve through
``runtime.module`` so existing patches keep working.
"""

from __future__ import annotations

import hashlib
import os
import subprocess
import sys
import uuid
from pathlib import Path

from creo_mechdog.bridge_runtime import BridgeRuntime


def create_job(runtime: BridgeRuntime, spec: dict) -> dict:
    with runtime.module.toolkit_lock(operation="submit_plate"):
        # BUG-100: same admission rule as execute_plan — an accepted-but-
        # unfinished job rejects this submission instead of queueing it.
        holder = runtime.module.admission_holder()
        if holder:
            raise runtime.module.ToolkitBusy(holder=holder)
        runtime.jobs.mkdir(exist_ok=True)
        job_id = uuid.uuid4().hex
        directory = runtime.module.job_path(job_id)
        directory.mkdir()
        output = directory / "output"
        output.mkdir()
        if len(str(output)) >= 230:
            raise ValueError("Project path is too long for this Creo Toolkit build")
        spec = dict(spec)
        spec["model_name"] = spec["model_name"] or f"ai_plate_{job_id[:12]}"
        manifest = {
            "job_id": job_id,
            "status": "queued",
            "created_at": runtime.module.now(),
            "spec": spec,
            "job_directory": str(directory),
            "output_directory": str(output),
            "message": "Call creo_get_job until succeeded, failed or unknown_outcome. Do not repeat create_plate to poll.",
        }
        runtime.module.write_json(directory / "job.json", manifest)
        try:
            with (directory / "runner.log").open("ab") as log:
                proc, detached_from_job = runtime.module.spawn_detached_runner(
                    [sys.executable, str(runtime.root / "bridge.py"), "run-job", job_id],
                    cwd=runtime.root,
                    log_file=log,
                )
        except Exception as exc:
            manifest.update(status="failed", message=str(exc), finished_at=runtime.module.now())
            runtime.module.write_json(directory / "job.json", manifest)
            raise
        manifest["runner_detached_from_job"] = detached_from_job
        if proc is not None and isinstance(getattr(proc, "pid", None), int):
            manifest["runner_pid"] = proc.pid
        runtime.module.write_json(directory / "job.json", manifest)
        runtime.module.write_channel_claim(
            job_id,
            operation="create_plate",
            runner_pid=getattr(proc, "pid", None),
        )
        return manifest


def run_job(runtime: BridgeRuntime, job_id: str) -> None:
    try:
        runtime.module._run_job_dispatch(job_id)
    except BaseException as exc:
        # Ensure an unexpected pre-dispatch or uncaught runner exception never
        # leaves job.json stuck in queued/running with no terminal outcome.
        try:
            directory = runtime.module.job_path(job_id)
            manifest_file = directory / "job.json"
            if manifest_file.is_file():
                latest = runtime.module.read_json(manifest_file)
                if isinstance(latest, dict) and latest.get("status") == "queued":
                    latest.update(
                        status="failed",
                        failure_phase="before_native",
                        finished_at=runtime.module.now(),
                        message=f"Runner exited unexpectedly ({type(exc).__name__}): {exc}",
                    )
                    runtime.module.write_json(manifest_file, latest, durable=True)
        except (OSError, ValueError):
            pass
        raise
    finally:
        # The channel reservation outlives the submit lock (BUG-100); the
        # runner owns its release whatever terminal state it records.
        runtime.module.clear_channel_claim(job_id)


def _run_job_dispatch(runtime: BridgeRuntime, job_id: str) -> None:
    directory = runtime.module.job_path(job_id)
    manifest = runtime.module.read_json(directory / "job.json")
    runner_pid = os.getpid()
    manifest.update(
        runner_pid=runner_pid,
        runner_identity=runtime.module.process_identity(runner_pid),
        worker_started=bool(manifest.get("worker_started"))
        if manifest.get("worker_started") is not None
        else False,
        stage="waiting_for_channel",
    )
    runtime.module.write_json(directory / "job.json", manifest)
    claim = runtime.module.channel_claim()
    if claim.get("job_id") == job_id and claim.get("runner_pid") != runner_pid:
        runtime.module.write_channel_claim(
            job_id,
            model_id=claim.get("model_id"),
            operation=claim.get("operation") or "execute_plan",
            runner_pid=runner_pid,
        )
    if manifest.get("kind") == "reconciliation":
        from creo_mechdog.reconciliation import run

        run(job_id, manifest)
        return
    if manifest.get("kind") == "adoption_file":
        from creo_mechdog.file_adoption import run

        run(job_id, manifest)
        return
    if manifest.get("kind") == "adoption":
        from creo_mechdog.adoption import run

        run(job_id, manifest)
        return
    if manifest.get("kind") == "open_file":
        from creo_mechdog.open_file import run

        run(job_id, manifest)
        return
    if manifest.get("kind") == "session_erase":
        from creo_mechdog.session_erase import run

        run(job_id, manifest)
        return
    if manifest.get("kind") == "generic":
        from creo_mechdog.generic_bridge import run_generic_job

        run_generic_job(job_id, manifest)
        return
    worker_started = False
    try:
        with runtime.module.toolkit_lock(wait_seconds=120, operation="create_plate", job_id=job_id):
            manifest.update(
                status="running",
                stage="building_worker",
                started_at=runtime.module.now(),
                runner_pid=os.getpid(),
            )
            runtime.module.write_json(directory / "job.json", manifest)
            exe = runtime.module.build_native()
            spec = runtime.module.validate_spec(
                **{
                    k: manifest["spec"][k]
                    for k in ("length", "width", "thickness", "radius", "holes", "model_name")
                }
            )
            common = Path(runtime.module.config()["creo_root"]) / "Common Files"
            lines = [
                spec["model_name"],
                manifest["output_directory"],
                str(common / "templates/mmns_part_solid_abs.prt"),
                " ".join(
                    format(spec[k], ".17g") for k in ("length", "width", "thickness", "radius")
                ),
                str(len(spec["holes"])),
            ]
            lines.extend(
                " ".join(format(h[k], ".17g") for k in ("x", "y", "diameter"))
                for h in spec["holes"]
            )
            (directory / "native_spec.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
            manifest.update(stage="creating_native_features")
            runtime.module.write_json(directory / "job.json", manifest)
            with (directory / "worker.log").open("wb") as log:
                worker_started = True
                proc = subprocess.run(
                    [str(exe), "create", str(directory)],
                    cwd=directory,
                    env=runtime.module.native_environment(),
                    stdout=log,
                    stderr=subprocess.STDOUT,
                    timeout=runtime.module.config()["native_timeout_seconds"],
                    creationflags=runtime.hidden_flags,
                )
            result_path = directory / "native_result.json"
            if not result_path.exists():
                manifest.update(
                    status="unknown_outcome",
                    message=f"Worker exited {proc.returncode} without a result; inspect Creo and native.log before retrying",
                )
            else:
                result = runtime.module.read_json(result_path)
                manifest["result"] = result
                if (
                    result.get("disconnect_code") not in (None, 0)
                    or result.get("delivery_complete") is False
                ):
                    manifest.update(
                        status="unknown_outcome",
                        message="Native finalization was not confirmed; preserve saved files and inspect the checkpoint",
                    )
                elif (
                    proc.returncode == 0
                    and result.get("success")
                    and result.get("saved_file_reloaded_and_verified")
                ):
                    part = Path(result["part_file"])
                    if (
                        part.parent.resolve() != (directory / "output").resolve()
                        or not part.is_file()
                    ):
                        raise RuntimeError(
                            "Native result references a missing or unexpected part file"
                        )
                    result["sha256"] = hashlib.sha256(part.read_bytes()).hexdigest()
                    # Same preview projection as the generic plan path (T07).
                    # A capture failure is reported beside the verified save and
                    # never changes this job's succeeded status.
                    from creo_mechdog import preview

                    preview.apply_preview_projection(result, directory=directory)
                    manifest.update(
                        status="succeeded",
                        stage="verified",
                        message="Native PRT saved, reloaded and verified; sketch/extrude/round/hole features are editable",
                    )
                    from creo_mechdog.capability_pages import record_session_verified_ops

                    record_session_verified_ops(["plate"], persist=True)
                else:
                    manifest.update(
                        status="failed",
                        message=f"Toolkit code {result['toolkit_code']}; inspect native.log. Partial new model may remain in Creo. Do not blindly retry.",
                    )
    except subprocess.TimeoutExpired:
        # BUG-109: name the last sub-stage and how long it has been silent instead
        # of only reporting that the budget expired. The budget itself, the
        # unknown_outcome protection and the absence of retries are unchanged.
        progress = {}
        if worker_started:
            from creo_mechdog.native_stage import stall_report

            progress = stall_report(directory)
        manifest.update(
            status="unknown_outcome" if worker_started else "failed",
            message=runtime.module.timeout_message(progress)
            if worker_started
            else "Native build exceeded its subprocess budget; inspect build logs. No native modeling worker started.",
        )
        if progress:
            manifest["native_progress"] = progress
    except Exception as exc:
        manifest.update(status="unknown_outcome" if worker_started else "failed", message=str(exc))
    runtime.module.apply_terminal_stage(manifest)
    runtime.module.note_native_outcome(manifest)
    runtime.module.record_host_release(manifest)
    manifest["finished_at"] = runtime.module.now()
    runtime.module.write_json(directory / "job.json", manifest)


def timeout_message(progress: dict | None) -> str:
    """Name the last native sub-stage when the worker budget expired (BUG-109).

    ``progress`` is the bounded projection from ``creo_mechdog.native_stage``;
    an empty or partial report keeps today's wording rather than inventing a
    stage. The budget, the unknown_outcome protection and the absence of
    retries are unchanged.
    """
    base = (
        "Native helper timed out and was stopped; inspect native checkpoint and Creo "
        "before retrying."
    )
    sub_stage = (progress or {}).get("sub_stage")
    if not isinstance(sub_stage, str) or not sub_stage:
        return base
    message = f"{base} Last sub-stage: {sub_stage}"
    idle = (progress or {}).get("idle_seconds")
    if isinstance(idle, (int, float)) and not isinstance(idle, bool):
        message += f" (idle {float(idle):.1f} s)"
    return message + "."
