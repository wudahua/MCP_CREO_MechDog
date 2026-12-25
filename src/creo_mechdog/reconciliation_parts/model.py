"""Recovery identity, digest and baseline validation models.

Moved verbatim out of :mod:`creo_mechdog.reconciliation` (DEV-118)."""

from __future__ import annotations

import hashlib
import json
import re
import time
from pathlib import Path

import creo_mechdog.reconciliation as _facade
from creo_mechdog import bridge, inspection_refs
from creo_mechdog import generic_bridge as general

ACTIONS = (
    "restore_baseline",
    "accept_saved",
    "accept_live",
    "abandon_new",
    "discard_new",
    "ack_no_mutation",
    "ack_failure",
    "confirm_panel_closed",
    "abandon_stalled_recovery",
    "abandon_unknown_recovery",
)


# BUG-110: actions that touch a saved model or its component ownership stay
# limited to parts, sheetmetal and (BUG-157) assemblies; drawings are refused
# because their component ownership cannot be reconciled here. The two
# acknowledgements are metadata-only.
# BUG-131 adds one exception: abandon_new is also valid for a new assembly with
# no saved file and revision 0, because it owns nothing yet.
COMPONENT_ACTIONS = ("restore_baseline", "accept_saved", "accept_live", "abandon_new")


TERMINAL_FAILURE_STATUSES = ("failed", "unknown_outcome")


TOKEN_SECONDS = 600


WORKER_SECONDS = 300


# BUG-157: the native recovery phase budget. restore_baseline defaults to the
# faster identity verification; the phase itself is clamped here and again by
# the executor, so a bad config value can neither disarm nor explode the budget.
RECOVERY_PHASE_SECONDS = 300


RECOVERY_PHASE_MIN_SECONDS = 30


RECOVERY_PHASE_MAX_SECONDS = 1800


RECOVERY_PHASE_MARGIN_SECONDS = 30


RUNNER_CHANNEL_WAIT_SECONDS = 120


HASH_SECONDS = 8


# BUG-146: how long a persisted recovery intent may sit before its absent
# launcher/runner counts as proof that nothing ever started. The runner writes
# runner_identity as its first durable action, before it waits for the channel,
# so this window covers process creation and the first JSON write only.
STALLED_INTENT_SECONDS = 120


SNAPSHOT_SECONDS = 12


MAX_FILE_BYTES = 1024**3


class RecoveryRefused(ValueError):
    """A recovery evidence check failed at a known execution boundary."""

    def __init__(self, reason: str, message: str):
        super().__init__(message)
        self.reason = reason


def digest(value: object) -> str:
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def recovery_phase_seconds(model: dict | None = None, budget_seconds: int | None = None) -> int:
    """BUG-157/BUG-166: native recovery phase budget, clamped to 30-900 s.

    Uses explicit per-call ``budget_seconds`` when supplied; otherwise starts
    from ``config.json['recovery_phase_seconds']`` (default 300 s) and raises
    the floor for high-edge models (e.g. >2,700 edges -> up to 900 s) so a
    large model's recovery is never clipped by a fixed 90 s constant.
    """
    if budget_seconds is not None:
        if isinstance(budget_seconds, bool) or not isinstance(budget_seconds, int):
            raise ValueError(
                f"budget_seconds must be an integer from {RECOVERY_PHASE_MIN_SECONDS} "
                f"to {RECOVERY_PHASE_MAX_SECONDS}"
            )
        if not RECOVERY_PHASE_MIN_SECONDS <= budget_seconds <= RECOVERY_PHASE_MAX_SECONDS:
            raise ValueError(
                f"budget_seconds must be between {RECOVERY_PHASE_MIN_SECONDS} "
                f"and {RECOVERY_PHASE_MAX_SECONDS}"
            )
        return budget_seconds
    try:
        value = int(bridge.config().get("recovery_phase_seconds", RECOVERY_PHASE_SECONDS))
    except (TypeError, ValueError):
        value = RECOVERY_PHASE_SECONDS
    edges = 0
    features = 0
    surfaces = 0
    if isinstance(model, dict):
        summary = inspection_refs.summary_of(model)
        counts = summary.get("counts") if isinstance(summary, dict) else None
        if isinstance(counts, dict):
            if isinstance(counts.get("edges"), int):
                edges = counts["edges"]
            if isinstance(counts.get("features"), int):
                features = counts["features"]
            if isinstance(counts.get("surfaces"), int):
                surfaces = counts["surfaces"]
    edge_floor = 120 + edges // 15 if edges > 0 else 0
    feature_floor = 120 + features // 2 if features > 0 else 0
    surface_floor = 120 + surfaces // 4 if surfaces > 0 else 0
    adaptive_floor = min(RECOVERY_PHASE_MAX_SECONDS, max(edge_floor, feature_floor, surface_floor))
    return min(RECOVERY_PHASE_MAX_SECONDS, max(RECOVERY_PHASE_MIN_SECONDS, value, adaptive_floor))


def _binding(snapshot: dict) -> str:
    # Windows can remove an exited process object after the last open handle
    # closes. Both observations prove the same recorded owner has stopped.
    stable = {
        # BUG-146: the stalled-intent diagnosis carries an age that changes on
        # every read; it is not an identity, so it never binds an evidence token.
        **{key: value for key, value in snapshot.items() if key != "stalled_recovery"},
        "owners": [
            {
                "job_id": owner["job_id"],
                "stopped": owner["stopped"],
                "runner": owner["runner"].get("recorded"),
                "worker": owner["worker"].get("recorded"),
                "stop_evidence": owner.get("stop_evidence"),
            }
            for owner in snapshot["owners"]
        ],
    }
    return digest(stable)


def identity(file: Path, deadline: float | None = None) -> dict:
    """Bounded streaming hash; a missing/unreadable/oversized file is never trusted."""
    deadline = min(deadline or float("inf"), time.monotonic() + HASH_SECONDS)
    if file.is_symlink() or any(p.is_symlink() or p.is_junction() for p in file.parents):
        raise ValueError("Recovery evidence cannot traverse links")
    before = file.stat()
    if before.st_size > _facade.MAX_FILE_BYTES:
        raise ValueError("Recovery evidence exceeds the 1 GiB hash budget")
    sha = hashlib.sha256()
    with file.open("rb") as stream:
        while chunk := stream.read(1024 * 1024):
            if time.monotonic() > deadline:
                raise ValueError("Recovery evidence hash budget exceeded; no action accepted")
            sha.update(chunk)
    after = file.stat()
    if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
        raise ValueError("Recovery evidence changed while hashing")
    return {"path": str(file.resolve()), "size_bytes": after.st_size, "sha256": sha.hexdigest()}


def owned_file(model: dict, value: str) -> Path:
    output = general.model_path(model["model_id"]) / "output"
    file = Path(value)
    if not file.is_absolute() or file.parent.resolve() != output.resolve():
        raise ValueError("Selected source is outside this model's managed output")
    extension = {"assembly": "asm", "drawing": "drw"}.get(model.get("model_type"), "prt")
    if not re.fullmatch(re.escape(model["model_name"]) + rf"\.{extension}\.\d+", file.name, re.I):
        raise ValueError("Selected source does not match the owned native model name")
    return file


READ_BUDGET_BYTES = 16 * 1024 * 1024


# File families this module reads under one budget (BUG-077): job manifests,
# request manifests, native results/checkpoints and recovery side records.
_READ_KINDS = {
    "job.json": "job_manifest",
    "request.json": "request_manifest",
    "native_result.json": "native_result",
    "native_checkpoint.json": "native_checkpoint",
    "native_owner.json": "native_owner",
}


class RecoveryMetadataBudgetExceeded(ValueError):
    """A recovery metadata read exceeded its budget; the error text is JSON."""

    def __init__(
        self,
        *,
        file: Path,
        failed_stage: str,
        metadata_kind: str,
        job_id: str | None = None,
        model_id: str | None = None,
    ):
        actual = file.stat().st_size if file.is_file() else None
        try:
            shown = str(file.resolve().relative_to(bridge.ROOT))
        except (OSError, ValueError):
            shown = str(file)
        self.payload = {
            "reason_code": "RECOVERY_METADATA_BUDGET_EXCEEDED",
            "metadata_kind": metadata_kind,
            "path": shown,
            "actual_bytes": actual,
            "budget_bytes": READ_BUDGET_BYTES,
            "failed_stage": failed_stage,
            "job_id": job_id,
            "model_id": model_id,
            "recovery": (
                "Keep the oversized file unchanged for diagnosis; run "
                "creo_registry_health to list oversized or unmigrated entries, then "
                "creo_migrate_registry (inspect, then apply) to split legacy inline "
                "records into detail sidecars. Do not delete the file, edit it by "
                "hand, or raise the budget to hide the error"
            ),
        }
        super().__init__(json.dumps(self.payload, ensure_ascii=False))


def _read(
    file: Path,
    *,
    failed_stage: str = "recovery_metadata_read",
    job_id: str | None = None,
    model_id: str | None = None,
) -> dict | None:
    if file.is_file() and file.stat().st_size > READ_BUDGET_BYTES:
        raise RecoveryMetadataBudgetExceeded(
            file=file,
            failed_stage=failed_stage,
            metadata_kind=_READ_KINDS.get(file.name, "recovery_metadata"),
            job_id=job_id,
            model_id=model_id,
        )
    return bridge.read_json(file) if file.is_file() else None


def _directory(model_id: str) -> Path:
    directory = general.model_path(model_id) / "reconciliation"
    if directory.is_symlink() or directory.is_junction():
        raise ValueError("Reconciliation directory cannot be a link")
    directory.mkdir(exist_ok=True)
    return directory


def _baseline_hash(model: dict) -> str | None:
    """Use recorded successful output, never bless current file bytes as a baseline."""
    if model.get("part_sha256"):
        return model["part_sha256"]
    current = model
    seen = set()
    model_id = model.get("model_id")
    for _ in range(16):
        job_id = current.get("last_job")
        if not job_id or job_id in seen:
            break
        seen.add(job_id)
        directory = bridge.job_path(job_id)
        job = (
            _read(
                directory / "job.json",
                failed_stage="baseline_history_read",
                job_id=job_id,
                model_id=model_id,
            )
            or {}
        )
        result = job.get("result") or {}
        if job.get("status") == "succeeded" and result.get("part_file") == model.get("part_file"):
            return result.get("sha256")
        current = (
            _read(
                directory / "request.json",
                failed_stage="baseline_history_read",
                job_id=job_id,
                model_id=model_id,
            )
            or {}
        ).get("model", {})
    return None


def validate_baseline(model: dict) -> None:
    if not model.get("part_file"):
        raise ValueError(
            "model_reconciliation_required: no verified saved baseline; inspect creo_reconcile_model "
            "(or save with verify_mode='final_reload' / recreate with replace_if_exists=true when using compact profile)"
        )
    expected = _baseline_hash(model)
    if not expected or identity(owned_file(model, model["part_file"]))["sha256"] != expected:
        raise ValueError(
            "model_reconciliation_required: saved baseline identity is unverified or changed"
        )


#: BUG-240: native failures whose next action cannot be derived from the message
#: itself. The native wording stays untouched and the action is appended once.
ACTIONABLE_NATIVE_FAILURES = (
    (
        "needs a sheetmetal part",
        " Action: this model was created from the default conversion template, which cannot host "
        "the native unattached planar wall. Recreate it with "
        'creo_new_sheetmetal(template="native_planar") before sheetmetal_planar_wall, or build the '
        "first wall with sheetmetal_wall. A failed attempt can leave an empty model with the same "
        "name open in the Creo session; creo_erase_session_models only erases saved, unmodified, "
        "non-managed models, so use a new model name when the leftover cannot be erased.",
    ),
    (
        "New model name already exists in the Creo session",
        " Action: a model with this name is still open in the Creo session, usually an empty model "
        "left behind by a failed job. Use a new model name, or erase the leftover in Creo; "
        "creo_erase_session_models only erases saved, unmodified, non-managed models, and "
        "creo_reconcile_model is the route for an MCP-managed model.",
    ),
)
