"""Checkpointed bottom-up staged assembly builder & resume runner (Stage 4C).

Runs full-tree preflight before creating the first model, persists atomic
checkpoint records (``payload_sha256``, ``job_id``, ``model_id``, ``revision``),
halts parent assemblies on any child failure/disconnect/revision drift, and
resumes in-flight jobs without duplicating models or binding stale revisions.
"""

from __future__ import annotations

import json
import os
import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

from creo_mechdog.crosscad.analysis_doc import plan_creo_analysis_assembly_build
from creo_mechdog.crosscad.assembly_map import compile_assembly_fixed

CHECKPOINT_SCHEMA_VERSION = "creo-asm-checkpoint/1"


def _write_json_atomic(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    fd, tmp_name = tempfile.mkstemp(prefix=".tmp_ckpt_", suffix=".json", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
        os.replace(tmp_name, path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def _load_checkpoint(path: Path) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError(f"Checkpoint at {path} is not a JSON object.")
    return raw


def run_staged_assembly_build(
    doc: dict[str, Any],
    checkpoint_path: Path | str,
    *,
    submit_part_fn: Callable[[dict[str, Any], dict[str, Any]], dict[str, Any]],
    submit_assembly_fn: Callable[[dict[str, Any], list[dict[str, Any]]], dict[str, Any]],
    poll_job_fn: Callable[[str], dict[str, Any]],
    verify_model_fn: Callable[[str, int], bool] | None = None,
    stop_after_doc_key: str | None = None,
) -> dict[str, Any]:
    """Execute or resume a bottom-up staged assembly build from ``creo-analysis/1``.

    Callbacks:
      - ``submit_part_fn(step, doc_entry) -> submit_receipt`` (must include ``job_id`` or terminal ``status``)
      - ``submit_assembly_fn(step, compiled_ops) -> submit_receipt``
      - ``poll_job_fn(job_id) -> terminal_or_current_job_receipt``
      - ``verify_model_fn(model_id, expected_revision) -> bool`` (optional drift check on resume)
    """
    ckpt_file = Path(checkpoint_path)

    # Step 0: full-tree preflight BEFORE creating any model or touching checkpoint.
    plan = plan_creo_analysis_assembly_build(doc, allow_placeholder_ids=True)
    if not plan.get("ok"):
        return {
            "ok": False,
            "status": "rejected",
            "error_code": plan.get("error_code") or "PREFLIGHT_REJECTED",
            "errors": plan.get("errors") or [],
            "gaps": plan.get("gaps") or [],
            "warnings": plan.get("warnings") or [],
            "native_called": False,
        }

    payload_sha256 = str(plan["payload_sha256"])
    root_key = str(plan["root"])
    build_order = list(plan["build_order"])
    steps_by_key = {s["doc_key"]: s for s in plan["steps"]}
    docs = (doc.get("payload") or {}).get("documents") or {}

    ckpt = _load_checkpoint(ckpt_file)
    if ckpt is not None:
        if ckpt.get("schema_version") != CHECKPOINT_SCHEMA_VERSION:
            return {
                "ok": False,
                "status": "failed",
                "error_code": "INVALID_CHECKPOINT_SCHEMA",
                "message": f"Unsupported checkpoint schema: {ckpt.get('schema_version')!r}",
                "native_called": False,
            }
        if ckpt.get("payload_sha256") != payload_sha256:
            return {
                "ok": False,
                "status": "failed",
                "error_code": "CHECKPOINT_INPUT_MISMATCH",
                "message": (
                    f"Checkpoint payload_sha256 ({ckpt.get('payload_sha256')}) does not match "
                    f"input ({payload_sha256}); refusing to mix builds."
                ),
                "native_called": False,
            }
    else:
        ckpt = {
            "schema_version": CHECKPOINT_SCHEMA_VERSION,
            "payload_sha256": payload_sha256,
            "root": root_key,
            "build_order": build_order,
            "steps": {
                dk: {
                    "doc_key": dk,
                    "kind": steps_by_key[dk]["kind"],
                    "status": "pending",
                    "job_id": None,
                    "model_id": None,
                    "model_name": None,
                    "revision": None,
                    "saved_file_reloaded_and_verified": False,
                    "error": None,
                }
                for dk in build_order
            },
            "completed_registry": {},
        }
        _write_json_atomic(ckpt_file, ckpt)

    def _finalize_job_receipt(
        dk: str, st: dict[str, Any], receipt: dict[str, Any]
    ) -> dict[str, Any] | None:
        status = str(receipt.get("status") or "").lower()
        if status in ("queued", "running") and receipt.get("job_id"):
            st["status"] = "submitted"
            st["job_id"] = receipt["job_id"]
            if receipt.get("model_id"):
                st["model_id"] = receipt["model_id"]
            _write_json_atomic(ckpt_file, ckpt)
            terminal = poll_job_fn(str(receipt["job_id"]))
        else:
            terminal = receipt
        t_status = str(terminal.get("status") or "").lower()
        t_inner = terminal.get("result") if isinstance(terminal.get("result"), dict) else terminal
        saved_ok = t_inner.get("saved_file_reloaded_and_verified") is True
        if t_status != "succeeded":
            st["status"] = "failed"
            st["error"] = (
                f"JOB_{t_status.upper() or 'UNKNOWN'}: {terminal.get('message') or ''}".strip()
            )
            st["job_id"] = terminal.get("job_id") or st.get("job_id")
            _write_json_atomic(ckpt_file, ckpt)
            return {
                "ok": False,
                "status": "halted",
                "error_code": "CHILD_BUILD_FAILED",
                "failed_doc_key": dk,
                "job_id": st["job_id"],
                "message": st["error"],
                "checkpoint_path": str(ckpt_file),
                "completed_registry": dict(ckpt["completed_registry"]),
            }
        if not saved_ok:
            st["status"] = "unverified"
            st["error"] = "SAVED_RELOAD_NOT_VERIFIED"
            st["job_id"] = terminal.get("job_id") or st.get("job_id")
            _write_json_atomic(ckpt_file, ckpt)
            return {
                "ok": False,
                "status": "halted",
                "error_code": "CHILD_RELOAD_UNVERIFIED",
                "failed_doc_key": dk,
                "job_id": st["job_id"],
                "message": f"Child '{dk}' succeeded without saved_file_reloaded_and_verified=true.",
                "checkpoint_path": str(ckpt_file),
                "completed_registry": dict(ckpt["completed_registry"]),
            }
        mid = str(terminal.get("model_id") or st.get("model_id") or "")
        rev = terminal.get("revision")
        if not mid or rev is None:
            st["status"] = "failed"
            st["error"] = "MISSING_MODEL_IDENTITY"
            _write_json_atomic(ckpt_file, ckpt)
            return {
                "ok": False,
                "status": "halted",
                "error_code": "MISSING_MODEL_IDENTITY",
                "failed_doc_key": dk,
                "message": f"Terminal receipt for '{dk}' lacked model_id or revision.",
                "checkpoint_path": str(ckpt_file),
                "completed_registry": dict(ckpt["completed_registry"]),
            }
        mname = terminal.get("model_name") or t_inner.get("model_name")
        st["status"] = "completed"
        st["job_id"] = terminal.get("job_id") or st.get("job_id")
        st["model_id"] = mid
        st["model_name"] = mname
        st["revision"] = int(rev)
        st["saved_file_reloaded_and_verified"] = True
        st["error"] = None
        reg_entry: dict[str, Any] = {"model_id": mid, "revision": int(rev)}
        if mname:
            reg_entry["model_name"] = str(mname)
        ckpt["completed_registry"][dk] = reg_entry
        _write_json_atomic(ckpt_file, ckpt)
        return None

    for dk in build_order:
        step = steps_by_key[dk]
        st = ckpt["steps"][dk]
        cur_status = st.get("status")

        if cur_status == "completed":
            if verify_model_fn is not None:
                mid = str(st.get("model_id") or "")
                rev = int(st.get("revision") or 0)
                if not verify_model_fn(mid, rev):
                    st["error"] = "CHECKPOINT_REVISION_DRIFT"
                    _write_json_atomic(ckpt_file, ckpt)
                    return {
                        "ok": False,
                        "status": "halted",
                        "error_code": "CHECKPOINT_REVISION_DRIFT",
                        "failed_doc_key": dk,
                        "model_id": mid,
                        "expected_revision": rev,
                        "message": f"Already-built model '{dk}' ({mid}@{rev}) drifted or is missing.",
                        "checkpoint_path": str(ckpt_file),
                        "completed_registry": dict(ckpt["completed_registry"]),
                    }
            if stop_after_doc_key == dk:
                return {
                    "ok": True,
                    "status": "paused",
                    "paused_after_doc_key": dk,
                    "checkpoint_path": str(ckpt_file),
                    "completed_registry": dict(ckpt["completed_registry"]),
                }
            continue

        if cur_status == "submitted" and st.get("job_id"):
            # Resume in-flight job by polling original job_id (NEVER duplicate submit!)
            polled = poll_job_fn(str(st["job_id"]))
            halt = _finalize_job_receipt(dk, st, polled)
            if halt is not None:
                return halt
            if stop_after_doc_key == dk:
                return {
                    "ok": True,
                    "status": "paused",
                    "paused_after_doc_key": dk,
                    "checkpoint_path": str(ckpt_file),
                    "completed_registry": dict(ckpt["completed_registry"]),
                }
            continue

        # Ensure every dependency is completed before building parent
        for dep_key in step.get("dependencies") or []:
            if dep_key not in ckpt["completed_registry"]:
                return {
                    "ok": False,
                    "status": "halted",
                    "error_code": "DEPENDENCY_NOT_COMPLETED",
                    "failed_doc_key": dk,
                    "missing_dependency": dep_key,
                    "checkpoint_path": str(ckpt_file),
                    "completed_registry": dict(ckpt["completed_registry"]),
                }

        if step["kind"] == "assembly":
            asm_graph = (docs[dk].get("ir") or {}).get("graph") or {}
            sub_reg = {
                dep_k: dict(ckpt["completed_registry"][dep_k])
                for dep_k in (step.get("dependencies") or [])
            }
            compiled_asm = compile_assembly_fixed(asm_graph, sub_reg)
            receipt = submit_assembly_fn(step, compiled_asm.operations)
        else:
            receipt = submit_part_fn(step, docs[dk])

        halt = _finalize_job_receipt(dk, st, receipt)
        if halt is not None:
            return halt

        if stop_after_doc_key == dk:
            return {
                "ok": True,
                "status": "paused",
                "paused_after_doc_key": dk,
                "checkpoint_path": str(ckpt_file),
                "completed_registry": dict(ckpt["completed_registry"]),
            }

    return {
        "ok": True,
        "status": "completed",
        "root": root_key,
        "payload_sha256": payload_sha256,
        "build_order": build_order,
        "checkpoint_path": str(ckpt_file),
        "completed_registry": dict(ckpt["completed_registry"]),
        "steps": dict(ckpt["steps"]),
    }
