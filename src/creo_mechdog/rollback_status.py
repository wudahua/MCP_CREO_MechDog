"""BUG-096 tail note: explicit rollback outcome for failed terminal jobs.

Failed jobs used to carry only ``rollback_succeeded`` (a boolean).
``false`` covered "never attempted" and "attempted and failed" alike, so a
new model without a checkpoint read exactly like a restore that failed
(BUG-012). This module adds one explicit terminal field and never derives
success from anything but native evidence::

    rollback_status = "not_attempted" | "succeeded" | "failed" | "unconfirmed"

Rules:

- Only failed and unknown-outcome jobs get the field; succeeded, running and
  queued jobs are never touched.
- ``succeeded`` requires ``rollback_succeeded`` to be exactly ``True`` (the
  native tail sets it only after the restored file was regenerated and
  verified against its saved baseline).
- ``failed`` requires a native rollback error (``rollback_code`` or
  ``rollback_message``). The load/verify failure is real evidence, so it is
  not downgraded to "unconfirmed".
- ``not_attempted`` is reported when native recorded no restore at all: the
  job never mutated a checkpointed model, so there was nothing to roll back.
- Everything else - including an unrecognized vocabulary value - is
  ``unconfirmed``. An unreadable outcome is never upgraded to success.

``rollback_succeeded`` keeps its old meaning and is never rewritten here
(BUG-012 stays closed; this module only adds a field), and the field is not
derived from ``failed_model_cleanup``: checkpoint restore and failed-new-model
cleanup are separate domains.
"""

from __future__ import annotations

from typing import Any

ROLLBACK_NOT_ATTEMPTED = "not_attempted"
ROLLBACK_SUCCEEDED = "succeeded"
ROLLBACK_FAILED = "failed"
ROLLBACK_UNCONFIRMED = "unconfirmed"

ROLLBACK_STATUSES = (
    ROLLBACK_NOT_ATTEMPTED,
    ROLLBACK_SUCCEEDED,
    ROLLBACK_FAILED,
    ROLLBACK_UNCONFIRMED,
)

TERMINAL_STATUSES = ("failed", "unknown_outcome")

#: BUG-240: what the delivered native result actually states. ``failed`` means
#: the executor reported a definite failure (non-zero Toolkit code, a named
#: failed stage or ``success=false``); ``unknown`` means no such statement
#: arrived, so the outcome itself is still open. The protective model status is
#: unchanged by this field - it only separates "the operation failed" from "we
#: do not know what happened" (2026-12-04 feedback, section 5.4).
NATIVE_OUTCOME_FAILED = "failed"
NATIVE_OUTCOME_UNKNOWN = "unknown"
NATIVE_OUTCOMES = (NATIVE_OUTCOME_FAILED, NATIVE_OUTCOME_UNKNOWN)

#: The recovery route a terminal job with an unverified model state needs. The
#: wording names the tools and the arguments because the previous message only
#: said "inspect before recovery", which left the caller to guess that the
#: baseline is restored through an evidence token rather than by replaying the
#: failed job.
RECOVERY_GUIDANCE = (
    "Do not replay this job. Read the recovery evidence with "
    'creo_reconcile_model(mode="inspect", live=true) to confirm the saved baseline identity and '
    "obtain evidence_token, then apply "
    'creo_reconcile_model(mode="apply", action="restore_baseline", expected_revision=..., '
    "expected_pending_job_id=..., idempotency_key=...) to return the model to its last saved "
    "checkpoint. The model stays protected until that succeeds; a read-only query is not gated "
    "by the protection."
)


def native_outcome(result: Any) -> str:
    """Whether the delivered native result states a definite failure."""
    if not isinstance(result, dict):
        return NATIVE_OUTCOME_UNKNOWN
    if result.get("success") is True:
        # A success claim on a terminal job is never a definite statement: the
        # finalization or the delivery was not confirmed.
        return NATIVE_OUTCOME_UNKNOWN
    if result.get("success") is False:
        return NATIVE_OUTCOME_FAILED
    stage = result.get("failed_stage")
    if isinstance(stage, str) and stage:
        return NATIVE_OUTCOME_FAILED
    code = result.get("toolkit_code")
    if type(code) is int and code != 0:
        return NATIVE_OUTCOME_FAILED
    return NATIVE_OUTCOME_UNKNOWN


def ensure_native_outcome(manifest: dict) -> None:
    """Stamp ``native_outcome`` and, when needed, ``recovery_guidance``.

    Only failed and unknown-outcome jobs are touched. The guidance is added when
    the native result states a definite failure while the rollback did not
    restore the checkpoint, because that is exactly the case where the model
    state is unverified and the caller needs the reconciliation route spelled
    out.
    """
    if manifest.get("status") not in TERMINAL_STATUSES:
        return
    result = manifest.get("result")
    outcome = native_outcome(result)
    manifest["native_outcome"] = outcome
    if not isinstance(result, dict):
        return
    result["native_outcome"] = outcome
    cleanup = result.get("failed_model_cleanup")
    cleanup_erased = isinstance(cleanup, dict) and cleanup.get("status") == "erased"
    term = result.get("terminal_effect")
    managed_model = term.get("managed_model") if isinstance(term, dict) else None
    managed_clean = (
        isinstance(managed_model, dict)
        and managed_model.get("reason") == "new_model_cleanup_confirmed"
    )
    readonly_or_no_effect = result.get("readonly") is True or (
        isinstance(managed_model, dict) and managed_model.get("effect") == "no_effect"
    )
    if (
        outcome == NATIVE_OUTCOME_FAILED
        and result.get("rollback_status") != ROLLBACK_SUCCEEDED
        and not cleanup_erased
        and not managed_clean
    ):
        if readonly_or_no_effect:
            # BUG-340: a failed read-only dry-run (e.g. chamfer/round dry_run=true
            # missing expected_count) never mutates or protects the model. Do not
            # misreport it as a locked model requiring creo_reconcile_model.
            guidance = (
                "This read-only dry-run or no-effect operation failed without modifying the "
                "model; the model is unchanged and is NOT protected. Adjust the filter or "
                "parameters and retry directly without calling creo_reconcile_model."
            )
        elif "Saved feature/body count changed" in str(result.get("rollback_message") or ""):
            # BUG-361: a prior verify_mode='memory' revision leaves the in-session
            # feature count ahead of the older saved part_file, so rollback refuses
            # to confirm baseline equivalence.
            guidance = (
                "The native executor reported a definite failure and rollback was refused because "
                "the in-session feature/body count differs from the last saved part_file (common "
                "after an earlier verify_mode='memory' edit). On compact profile where "
                "creo_reconcile_model is hidden, recreate cleanly with replace_if_exists=true "
                "and use verify_mode='final_reload' for checkpointed edits; on full profile, "
                f"{RECOVERY_GUIDANCE}"
            )
        else:
            guidance = (
                "The native executor reported a definite failure, so this job's outcome is not "
                "unknown; the model is still protected because the rollback to the last saved "
                f"checkpoint did not complete. {RECOVERY_GUIDANCE}"
            )
        manifest["recovery_guidance"] = guidance
        result["recovery_guidance"] = guidance


def derive_rollback_status(result: Any) -> str:
    """Map the native rollback evidence onto the explicit vocabulary."""
    if not isinstance(result, dict):
        return ROLLBACK_UNCONFIRMED
    if result.get("rollback_succeeded") is True:
        return ROLLBACK_SUCCEEDED
    if result.get("rollback_code") is not None or result.get("rollback_message"):
        return ROLLBACK_FAILED
    if result.get("rollback_succeeded") is False:
        return ROLLBACK_NOT_ATTEMPTED
    return ROLLBACK_UNCONFIRMED


def ensure_rollback_status(manifest: dict) -> None:
    """Stamp ``rollback_status`` on a failed or unknown-outcome job result.

    A delivered value is kept when it is in the documented vocabulary and
    replaced with ``unconfirmed`` otherwise, so a malformed receipt can never
    read as a successful restore. Jobs without a result are left alone: there
    is no failure tail to describe.
    """
    if manifest.get("status") not in TERMINAL_STATUSES:
        return
    result = manifest.get("result")
    if not isinstance(result, dict):
        return
    delivered = result.get("rollback_status")
    if delivered in ROLLBACK_STATUSES:
        return
    result["rollback_status"] = (
        derive_rollback_status(result) if delivered is None else ROLLBACK_UNCONFIRMED
    )
