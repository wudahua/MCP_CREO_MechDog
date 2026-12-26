"""Job, adoption, session and registry tools.

DEV-119: moved verbatim out of ``creo_mechdog.server``; registration order
lives in ``server_parts.registry`` and names patched through the server
facade are resolved at call time.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import Field

import creo_mechdog.server as _facade
from creo_mechdog import bridge
from creo_mechdog import generic_bridge as general
from creo_mechdog.adoption import adopt
from creo_mechdog.assembly_replay import plan_assembly_rebuild
from creo_mechdog.file_adoption import adopt_file
from creo_mechdog.open_file import open_file as submit_open_file
from creo_mechdog.reconciliation import reconcile
from creo_mechdog.registry_ops import health as registry_health
from creo_mechdog.registry_ops import migrate as registry_migrate
from creo_mechdog.server_parts.base import CREATE, READ, Hole
from creo_mechdog.session_assembly import inspect_session_assembly
from creo_mechdog.session_erase import erase_session_models
from creo_mechdog.session_models import list_session_models


async def creo_create_plate(
    length: float,
    width: float,
    thickness: float,
    corner_radius: float = 0,
    holes: list[Hole] | None = None,
    model_name: str | None = None,
) -> dict[str, Any]:
    """Create a NEW native Creo part in mm. Origin is plate XY center at bottom Z=0.

    A dimensioned rectangular sketch drives extrusion to thickness. corner_radius rounds
    the four vertical corners. holes specifies independent native through-hole features.
    Return a job_id immediately; poll creo_get_job for the saved PRT and verification.
    Does not overwrite existing parts. Omit model_name to generate a unique name.
    Example: 80x60x20, R5; holes (±30,±20) diameter 8 and (0,0) diameter 10.
    """
    spec = await _facade.invoke(
        bridge.validate_spec,
        length,
        width,
        thickness,
        corner_radius,
        [h.model_dump() for h in holes or []],
        model_name,
    )
    return await _facade.invoke(bridge.create_job, spec)


async def creo_get_job(
    job_id: str,
    detail: Annotated[
        Literal["compact", "poll", "summary", "full"] | None,
        Field(
            description=(
                'Response detail level: "full" (default) supports section/limit/cursor pagination; '
                '"compact" stays within 32 KiB and supports sections block filtering; "poll" is '
                "the explicit lightweight polling view: compact without runner_identity, "
                "budgets.watch_files, full_detail_hint and omitted_sections (revision, failure, "
                "recovery, rollback and saved-reload evidence stay; the timeout and stall "
                "budgets stay without watch_files); "
                '"summary" is the smallest view: status/revision, volume, surface area, '
                "bounding box, topology counts, save/reload and rollback/recovery evidence "
                "(no operations, no aliases, no sections). "
                "Also accepts response_detail as a compatibility alias (BUG-280)."
            )
        ),
    ] = None,
    section: Annotated[
        str | None,
        Field(
            description=(
                'Full-detail pagination section ("operations_input", "operations_result", '
                '"result_entries", "status", "operations_result_entries", '
                '"operations_input_entries", or single-op subtree "operations_result[i]" / '
                '"operations_input[i]" when one operation exceeds the 32 KiB page budget). '
                'Requires detail="full" (rejected for compact/poll).'
            )
        ),
    ] = None,
    limit: int = Field(default=50, ge=1, le=200),
    cursor: Annotated[
        str | None,
        Field(
            description=(
                "Opaque pagination cursor from a previous full-detail page. "
                'Requires detail="full" (rejected for compact/poll).'
            )
        ),
    ] = None,
    sections: Annotated[
        list[str] | None,
        Field(
            description=(
                "Compact/poll-only list of result block names to retain (e.g. "
                '["operations", "inspection_summary", "preview"]). '
                'sections=["component_bounds"] or ["component_cylindrical_axes"] reads the '
                "per-component audit from the verified full-inspection sidecar inside the "
                "compact budget. Recommended for concise "
                'polling: detail="poll", sections=["inspection_summary"] (keeps status, '
                "revision, volume, area, CG, bounding_box and saved_file_reloaded_and_verified "
                "without large operation dumps). An empty array [] omits "
                'inspection_summary as well; include "inspection_summary" explicitly when you '
                "need volume/bounding_box. "
                'Requires detail="compact" or detail="poll" (rejected when detail="full").'
            )
        ),
    ] = None,
    wait_seconds: Annotated[
        int,
        Field(
            ge=0,
            le=300,
            strict=True,
            description=(
                "FEAT-007 long poll: 0 returns immediately; 1-300 waits at most that many seconds "
                "for a terminal status (MCP clients commonly enforce a ~180 s tool-call timeout, so "
                "prefer wait_seconds=60..90 in a polling loop). The wait reads only the job record, "
                "holds no Toolkit channel lock, creates no job, changes no timeout and resubmits "
                "nothing. On expiry the current status returns with wait_expired=true; large rebuilds "
                "(>=200 features) can exceed 300 s, so simply poll the same job_id again; an "
                "interruption ends only the wait."
            ),
        ),
    ] = 0,
    response_detail: Annotated[
        Literal["compact", "poll", "summary", "full"] | None,
        Field(
            description=(
                "BUG-280 compatibility alias for detail (matching creo_execute_plan's "
                "response_detail parameter name). Do not pass conflicting values for detail and "
                "response_detail."
            )
        ),
    ] = None,
) -> dict[str, Any]:
    """Read modeling progress/result. Use detail=summary for the smallest poll (status/revision/volume/area/bounding box/counts/save-reload only, no operations), detail=compact for polling: status/revision/files/hash/volume/counts/operation outcomes held to a 32 KiB response budget (bounded samples keep total/truncated markers; failure reasons, revision, rollback and save/reload evidence are never cut); full includes complete geometry, aliases and validation. detail=poll is the explicit lightweight polling view: the same compact projection without runner_identity, budgets.watch_files, full_detail_hint and omitted_sections, while revision, failure coordinates, recovery, rollback and saved-reload evidence stay and budgets keep the timeout/stall values. For status polling, creo_session_status, creo_callback_status and creo_startup_status also accept detail='compact'. For multi-view renders pass format='jpeg' and jpeg_options={'view': 'top'|'right'|'back'|'iso'|...} to creo_export_model. Each operation result carries a zero-based index plus execution_status and effect_status, which separate whether the operation ran from whether the plan committed. Compact keeps the measured surface-chain criteria (surface_trim area_before/area_after with their status and kept_side_basis, surface_offset source_area/measured_offset_distance/direction/offset_method, project_curve length/endpoints/curve/helper/route and the solidify closure) but omits raw log text; full_detail_hint names the paginated full read (detail="full", section="operations_result", limit, cursor). Full remains the compatibility default: small jobs return the whole view inline, large jobs return one page of section records (operations_input/operations_result/result_entries) with complete and next_cursor - repeat with the same section, limit and cursor to fetch remaining pages; a terminal job's pages stay retrievable. section/cursor require detail=full. Recovery failures may include reason, failure_phase and recovery_pending_released; success normally omits failure_phase, so use status and the public server version to interpret absent fields. detail=compact accepts an optional sections array naming result blocks (operations, preview, inspection, recolor, geometry_deviation, feature_errors and per-operation blocks such as extrude_depth, profile, parameters); only named blocks remain, outcome/revision/rollback/save-reload evidence and operation identity always stay, and the response reports sections_applied plus omitted_sections. detail=poll accepts the same sections but omits omitted_sections. An empty array keeps only that evidence. sections require detail=compact or detail=poll; an unknown block name is rejected with isError listing every known name, without reading or changing the job. wait_seconds (0-300, default 0) long-polls the persisted job record only: terminal statuses return immediately, expiry returns the current status with wait_seconds/waited_seconds/wait_expired, and the wait never creates a job, holds the Toolkit channel lock, changes a timeout, resubmits or cancels the job when interrupted."""
    if detail is not None and response_detail is not None and detail != response_detail:
        raise ValueError(
            f"Conflicting values for detail={detail!r} and response_detail={response_detail!r}; "
            "pass only one of them"
        )
    effective_detail = detail if detail is not None else (response_detail or "full")
    return await _facade.invoke(
        bridge.get_job, job_id, effective_detail, section, limit, cursor, sections, wait_seconds
    )


async def creo_cancel_job(
    job_id: str = Field(
        description="The job_id returned by a modeling tool or creo_execute_plan.",
    ),
    auto_recover: bool = Field(
        default=False,
        description=(
            "FEAT-021: when true, after terminating the worker/daemon and confirming toolkit.lock "
            "is free, safely retire the model reservation for brand-new unsaved models "
            "(revision==0 -> abandon_new) or jobs with no native artifacts (ack_no_mutation). "
            "Existing models with native activity remain fail-closed in unknown_outcome."
        ),
    ),
    reason: str | None = Field(
        default=None,
        description="Optional caller cancellation reason recorded in job cancellation metadata.",
    ),
) -> dict[str, Any]:
    """Cancel a queued or running job and free the channel reservation (FEAT-021). Cancellation is not a rollback: a job cancelled after its native worker started returns status=unknown_outcome with geometry_may_have_changed=true and keeps the model reservation, so finish with creo_session_status and creo_reconcile_model (or pass auto_recover=true to retire brand-new unsaved models automatically once toolkit.lock is confirmed free). A job cancelled before any worker started returns status=cancelled and leaves the model reusable (ready, or failed for a new model that never saved). A read-only job is the exception: an inspection-only plan can change no geometry, revision or saved file, so it never leaves the model needing recovery - its reservation is retired on this call (readonly_release.released=true, geometry_may_have_changed=false), including when the job already reached a terminal status, which is the state a client that exited mid-query used to leave behind; a recorded runner or worker that is still alive keeps the reservation (readonly_release.reason=runner_or_worker_still_alive) and the call can be retried. An already terminal mutating job is reported unchanged with cancelled=false; a runner that could not be terminated leaves the job running with cancel_requested_at recorded. Poll creo_get_job after cancelling; this tool never retries, never restarts Creo and never deletes user files."""
    kwargs: dict[str, Any] = {}
    if auto_recover:
        kwargs["auto_recover"] = True
    if reason is not None:
        kwargs["reason"] = reason
    return await _facade.invoke(general.cancel_job, job_id, **kwargs)


async def creo_reconcile_model(
    model_id: str,
    mode: Literal["inspect", "apply"] = "inspect",
    live: bool = False,
    action: Literal[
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
    ]
    | None = None,
    expected_revision: int | None = Field(
        default=None, description="Apply only: the revision returned by this inspect."
    ),
    expected_pending_job_id: str | None = Field(
        default=None,
        description=(
            "Apply only: the pending_job value returned by this inspect. Send JSON null "
            "(or omit the parameter) when inspect returned pending_job=null. "
            "An empty string produced by a client is treated as null."
        ),
    ),
    evidence_token: str | None = Field(
        default=None, description="Apply only: the evidence_token returned by this inspect."
    ),
    idempotency_key: str | None = Field(
        default=None,
        description="Apply only: unique 8-80 letters, digits, underscores or hyphens.",
    ),
    confirm_zero_mutation: bool = Field(
        default=False,
        description=(
            "Apply only, action=ack_no_mutation: set true after confirming the failed job "
            "changed nothing. Only a failed model with a verified checkpoint, no pending or "
            "recovery job, and no failed rollback qualifies."
        ),
    ),
    confirm_failure_ack: bool = Field(
        default=False,
        description=(
            "Apply only, action=ack_failure: set true after accepting the failure. Returns the "
            "model to ready as a metadata transaction; revision, model file and component "
            "bindings are left untouched. Requires a terminal failed/unknown_outcome job, no "
            "pending or recovery job, and no failed rollback. Available for assemblies too."
        ),
    ),
    confirm_panel_closed: bool = Field(
        default=False,
        description=(
            "Apply only, action=confirm_panel_closed: set true after checking in Creo that no "
            "resident panel or dialog from this model's panel job is still open. It retires the "
            "session-wide panel guard that refuses every native job for every model; it never "
            "changes this model's status, revision or pending job, and a dead pid or a cancelled "
            "job is not that confirmation."
        ),
    ),
    confirm_stalled_recovery: bool = Field(
        default=False,
        description=(
            "Apply only, action=abandon_stalled_recovery: set true to close one recovery intent "
            "that provably never started a runner or worker (no runner identity, "
            "worker_started=false, no native owner/checkpoint/result file, and the process that "
            "persisted the intent is gone by PID and creation time). It records the intent as "
            "failed and releases recovery_pending only; the model's pending job, revision, saved "
            "file and session protection are left untouched. Pre-0.35.5 intents without a "
            "recorded launcher stay protected."
        ),
    ),
    confirm_unknown_recovery: Annotated[
        bool,
        Field(
            description=(
                "Apply only, action=abandon_unknown_recovery (BUG-166): set true to release a "
                "recovery_pending reservation left by a terminal failed/unknown_outcome/aborted/"
                "cancelled recovery job once all recorded owners are proven stopped and any saved "
                "baseline hash matches. Metadata-only: clears recovery_pending, returns the model "
                "to ready when pending_job is null, never advances revision or modifies disk files, "
                "and records disk_state_verified=false and session_state_verified=false."
            ),
        ),
    ] = False,
    budget_seconds: Annotated[
        int | None,
        Field(
            description=(
                "Optional native recovery phase budget in seconds (30-1800, BUG-166/BUG-171). "
                "Defaults to config.json recovery_phase_seconds (300 s) with an automatic floor "
                "scaled by the model's recorded feature, surface and edge counts."
            ),
        ),
    ] = None,
    verify_mode: Annotated[
        Literal["identity", "full"] | None,
        Field(
            description=(
                "Apply only, action=restore_baseline: 'identity' (default, fast name/type/units/"
                "feature_count/volume verification without enumerating thousands of edges) or 'full' "
                "(deep geometry comparison)."
            ),
        ),
    ] = None,
) -> dict[str, Any]:
    """Inspect uncertain owned models without requiring Creo. live=true performs a bounded read-only session preflight. Apply an explicitly selected available action with the returned token, revision, pending_job (null when absent) and a unique 8–80 character idempotency_key. Poll its independent recovery job; never replay the original plan. Execution failures expose reason and failure_phase: before_native refusals release only their own recovery reservation under the channel lock; native_worker_started means dispatch may have begun and unknown_outcome protection remains. restore_baseline keeps revision (default verify_mode='identity'; cross-session safe after Creo restart); accept_saved/live increments once; abandon_new preserves files and archives the model (cross-session safe when inspect used live=false); discard_new is the one-step alias offered when a new, uncommitted model has no safer exit: it runs the same erase+release path as abandon_new, records requested_action=discard_new and needs no intermediate inspect if the evidence token is already current. If the inspect shows any safer restore/accept/acknowledge path, discard_new is unavailable. ack_no_mutation (confirm_zero_mutation=true) records that a failed job changed nothing and returns the model to ready as a metadata transaction: no worker, no Toolkit connection, no file writes, revision unchanged, an audit block under reconciliation and no need to edit model.json by hand. It qualifies for parts, sheetmetal, assemblies and drawings when status=failed, nothing is pending, the checkpoint identity still matches and the failed job's rollback did not fail; it never re-scopes component ownership. ack_failure (confirm_failure_ack=true) is the exit for a terminal failure whose disk or component state cannot be proven: it accepts the failure and returns the model to ready without a worker, without Toolkit, without touching revision, model files or component bindings, and records prior_job_status plus outcome_uncertain (true when the last job ended as unknown_outcome) and disk_state_verified=false under reconciliation. abandon_unknown_recovery (confirm_unknown_recovery=true) releases recovery_pending left by a terminal failed/unknown_outcome recovery job once all owners are proven stopped and any saved baseline hash matches, returning to ready when pending_job is null without advancing revision or rewriting files (disk_state_verified=false). accept_live requires live preflight. For restore_baseline and accept_live, a confirmed absent local session returns failure_phase=before_native before creating a recovery job. Unsupported/unproven ownership is rejected; no Creo restart or user file deletion. confirm_panel_closed (confirm_panel_closed=true) is the exit for a resident panel that refuses every native job for every model: it retires that session-wide guard only after a human confirms the panel is closed, takes no Toolkit call, and leaves this model's status, revision and pending job exactly as they were. A pending job that is read-only is reported separately under readonly_pending: an inspection-only plan cannot change the model, so the exit is creo_cancel_job with that job_id (metadata only, no native work), not one of the actions here."""
    return await _facade.invoke(
        reconcile,
        model_id,
        mode,
        live,
        action,
        expected_revision,
        None if expected_pending_job_id == "" else expected_pending_job_id,
        evidence_token,
        idempotency_key,
        confirm_zero_mutation,
        confirm_failure_ack,
        confirm_panel_closed,
        confirm_stalled_recovery,
        confirm_unknown_recovery,
        budget_seconds,
        verify_mode,
    )


async def creo_adopt_current_model(
    mode: Literal["inspect", "prepare", "apply"] = "inspect",
    model_id: str | None = Field(
        default=None,
        description="Apply: pending model_id. Inspect with model_id renews prepared-snapshot evidence without copying.",
    ),
    evidence_token: str | None = Field(
        default=None, description="Apply only: the evidence_token returned by inspect."
    ),
    model_name: str | None = Field(
        default=None,
        description=(
            "Prepare or file-source apply: managed copy name (1-31 chars of lowercase letters/digits/underscores, "
            "letter or digit first; uppercase input is normalized to lowercase); defaults to the "
            "inspect default_model_name and must not exist in the Creo session."
        ),
    ),
    idempotency_key: str | None = Field(
        default=None,
        description="Prepare/apply: unique 8-80 letters, digits, underscores or hyphens; use different keys for the two steps.",
    ),
    timeout_seconds: Annotated[
        int | None,
        Field(
            ge=30,
            le=3600,
            description=(
                "Optional native worker timeout in seconds (30-3600). Defaults to "
                "config.json utility_worker_timeout_seconds (300 s) scaled adaptively by "
                "model file size and feature count."
            ),
        ),
    ] = None,
) -> dict[str, Any]:
    """Explicitly adopt the current window model as a managed copy; the original is never saved, erased or renamed. File sources use read-only inspect then evidence-bound apply. A never-saved model requires prepare with an idempotency_key: poll its job and review result.adoption, then apply that model_id/evidence_token with a new key. prepare freezes a copy at native execution time without switching the current window; status stays adopt_pending/revision=0. Confirmation adopts that frozen snapshot at revision=1, displays the managed copy and excludes later edits to the original. inspect(model_id=...) renews ten-minute snapshot evidence without copying. Same-key replay never repeats native execution. Supported: healthy independent part/sheetmetal, millimeters, no external dependencies. Poll accepted jobs only; uncertain outcomes keep protection and resolve through reconcile abandon_new. Upgrade source code then restart the MCP connector and verify runtime identity/tool list before using new modes."""
    return await _facade.invoke(
        adopt, mode, model_id, evidence_token, model_name, idempotency_key, timeout_seconds
    )


async def creo_adopt_file(
    file_path: str | list[str],
    mode: Literal["inspect", "apply"] = "inspect",
    evidence_token: str | None = None,
    idempotency_key: str | None = None,
    timeout_seconds: Annotated[
        int | None,
        Field(
            ge=30,
            le=3600,
            description=(
                "Optional per-item native worker timeout in seconds (30-3600) for apply mode. "
                "Defaults to config.json utility_worker_timeout_seconds (300 s) scaled adaptively "
                "by model file size."
            ),
        ),
    ] = None,
) -> dict[str, Any]:
    """Adopt 1?20 ordered disk paths without displaying or switching windows. Inspect selects an exact numeric version or highest version, reports source provenance and per-item findings, and returns a 600-second evidence token. Apply takes the same paths, token and an 8?80 character idempotency key, returning one parent job_id; poll only that job. Healthy millimeter independent parts/sheetmetal only. Existing unmodified exact-origin resident sources are explicitly labeled existing_resident: disk/resident content equality before inspection is unknown. Absent names are retrieved without display, with any added resident reported. Source files/models are never saved, erased or renamed. Each successful item saves/reloads a separate managed copy at revision 1. Duplicate origins are refused with duplicate_of; already managed origins give reuse guidance. Known refusals continue; unknown execution or commit stops remaining items and retains protection. Replay never executes native work; changed ordered paths, selected bytes or evidence under the key refuse."""
    return await _facade.invoke(
        adopt_file, file_path, mode, evidence_token, idempotency_key, timeout_seconds
    )


async def creo_list_session_models(
    limit: int = Field(default=20, ge=1, le=50), cursor: str | None = None
) -> dict[str, Any]:
    """List models already in the connected Creo session without loading, saving, activating or adopting them. Returns names/types/current model, origin, has_saved_origin, modified and proven managed IDs; unknown fields are null with query codes. First page uses the single Toolkit channel (busy rejects immediately); cursor pages read the same frozen ten-minute snapshot. Integer session IDs are transient discovery hints, never adoption identities; they may legitimately be 0 or duplicated across model types, so locate models by name plus model_type. session_fingerprint identifies the connection/process session and does not change when session contents change. Partial type queries report complete=false. Switch to the desired model in Creo before adopting it."""
    return await _facade.invoke(list_session_models, limit, cursor)


async def creo_inspect_session_assembly(
    name: str,
    limit: int = Field(default=20, ge=1, le=50),
    cursor: str | None = None,
) -> dict[str, Any]:
    """Read-only inspection of a resident session assembly (FEAT-045). Select an already-loaded assembly by name from creo_list_session_models; the walk returns components in tree order with occurrence paths (component feature ids from the root), parent paths, name/type/origin/modified, resolved, suppressed and packaged flags, per-constraint snapshots (type, offset, orientation, assembly/component references with raw query codes) and full 4x4 transforms: transform_to_parent maps member coordinates into the owning assembly, transform_to_root into the inspected root; row-vector convention (p' = p * M), translation in the last row; transform_to_parent/transform_to_root are normalized full coordinate maps with millimeters on both sides, while transform_to_parent_raw/transform_to_root_raw keep the raw Creo matrices in the source/target model length units; per-node units (component/parent) and assembly length_unit carry real unit names, query codes and millimeter scales, null when unknown (normalized transforms are then null too, never guessed millimeters); when a parent transform or unit query fails, the unknown root transform propagates to descendants while confirmed local transforms stay available; missing components set subtree_not_visited and incomplete, a failed sub-assembly walk records subassembly_visit_code on the returned node, the depth limit (32) sets depth_limited, and a failed root visit reports root_visit_code instead of discarding the report; constraint offsets stay in the owning assembly's length unit. Missing, suppressed and failed nodes are marked per item instead of failing the report; unresolved components keep their occurrence path. Repeated instances are listed separately. First collection uses the single Toolkit channel (busy rejects immediately); cursor pages read the same frozen ten-minute snapshot within 32 KiB. Inspection never loads components, activates, regenerates, saves, adopts or creates managed revisions. Assembly editing/adoption is not part of this tool."""
    return await _facade.invoke(inspect_session_assembly, name, limit, cursor)


async def creo_plan_assembly_rebuild(
    snapshot_id: str,
    component_mapping: list[dict[str, Any]],
    reference_mapping: list[dict[str, Any]],
) -> dict[str, Any]:
    """Plan an ordered insert-then-constrain rebuild from a frozen assembly snapshot (FEAT-049). Read-only: no component loading, adoption, save, revision, write job or Toolkit connection. snapshot_id is the snapshot_id returned by creo_inspect_session_assembly (schema_version 3, at most 600 s old, complete and single-level). component_mapping is one entry per snapshot occurrence: {occurrence: occurrence_label or occurrence_path, label: new target component label, source_model_id: managed part/sheetmetal model_id}; every occurrence must be mapped exactly once. reference_mapping maps each source constraint reference: {source: {component: sibling occurrence_label or null for the assembly root, item_type, item_id, side?}, target: execute_plan reference object, target_component?: sibling label for the assembly side, target_side?: yellow|red|none}; references are never inferred across models. The response operations insert every component first (fixed/default placement per the real snapshot semantics, or fixed before constraints) and then set mate/align/mate_offset/align_offset/insert/csys constraints; offsets are converted to millimeters; fixed/default placements stay single placement operations. Every assemble_component carries rebuild_binding (source model, revision, file sha256) that creo_execute_plan re-checks before queueing and the native executor re-checks before loading. Unknown types, missing mappings, unreplayable root references, expired/older snapshots, changed sources, nested occurrences and plans over the 200-operation limit are refused; no operation_results are produced."""
    return await _facade.invoke(
        plan_assembly_rebuild, snapshot_id, component_mapping, reference_mapping
    )


async def creo_open_file(
    file_path: str,
    idempotency_key: str,
    timeout_seconds: Annotated[
        int | None,
        Field(
            ge=30,
            le=3600,
            description=(
                "Optional native worker timeout in seconds (30-3600). Defaults to "
                "config.json utility_worker_timeout_seconds (300 s) scaled adaptively by "
                "file size."
            ),
        ),
    ] = None,
) -> dict[str, Any]:
    """Retrieve an existing on-disk .prt/.asm into the connected Creo session and display it, read-only. file_path is a Windows absolute path; append an explicit numeric version (e.g. .prt.3) to open exactly that file, otherwise the highest numeric version in the directory is selected and only the extension-only file is used when no numeric version exists. idempotency_key (8-80 letters/digits/underscores/hyphens) replays the same job for the same path and rejects a different path. Submission returns a job_id; poll creo_get_job. The file is never saved, erased, renamed or adopted: a successful open returns model_id=null/adopted=false and creates no managed revision. Same-name/same-type session models cause rejection, and assemblies additionally require a session without parts/assemblies; both checks and the retrieval share one Toolkit channel. An incomplete assembly fails with any residual session objects reported and missing components marked unknown; a display failure is reported separately from retrieval. Source-file identity is recorded at submit and after the job. Opened models are not MCP-managed: adopt with creo_adopt_current_model first if managed editing is needed."""
    return await _facade.invoke(submit_open_file, file_path, idempotency_key, timeout_seconds)


async def creo_erase_session_models(
    mode: Literal["inspect", "apply"] = "inspect",
    targets: list[dict[str, Any]] | None = None,
    evidence_token: str | None = None,
    idempotency_key: str | None = None,
    allow_empty_managed: bool = False,
) -> dict[str, Any]:
    """Explicitly erase selected models from the connected Creo session (FEAT-046). Never saves models and never deletes disk files. targets is optional at schema level because mode='apply' omits it, but mode='inspect' REQUIRES targets=[{name, model_type}] (1-50 entries). inspect(targets=[{name, model_type}]) verifies a manifest and returns per-target identity, blocking reasons, the assembly-before-components erase order, the expected remaining session objects and a 600-second evidence_token; targets qualify only when saved (has origin), unmodified, not MCP-managed, not referenced by session models outside the manifest and free of manifest dependency cycles; incomplete session enumeration refuses. allow_empty_managed (inspect only) also qualifies an unmodified model under this service's managed output that has no geometry features (only datum/reference features), which is the leftover of a failed first wall that blocks recreating the same name; it is frozen into the token and apply refuses a different value. apply(evidence_token, idempotency_key) executes exactly the token's manifest under one Toolkit channel lock and returns a job_id; poll creo_get_job. Each item re-verifies identity, modification state, origin and the empty-managed proof before ProMdlErase, and absence is confirmed through two independent queries; a mid-manifest failure stops remaining items and reports erased, unconfirmed and remaining lists without resubmitting. The currently displayed model may be erased when it qualifies. Copy each chosen creo_list_session_models item’s erase_target into targets. Inspect determines eligibility. For a managed model with geometry, use creo_reconcile_model."""
    return await _facade.invoke(
        erase_session_models,
        mode,
        targets,
        evidence_token,
        idempotency_key,
        allow_empty_managed,
    )


async def creo_registry_health(limit: int = 20, cursor: str | None = None) -> dict[str, Any]:
    """Report registry health without Toolkit (FEAT-047): sizes, 16 MiB budget usage, revision/status, detail forms and ok/warning/over_budget/corrupt/legacy_inline states. Single-entry errors do not end the scan. Whole responses fit 32 KiB, including problem previews; complete counts are retained when previews are shortened. Use limit (1-50, default 20) and next_cursor to traverse all entries. A registry change invalidates its cursor: restart without cursor. Read-only; no files are changed or Creo connection made."""
    return await _facade.invoke(registry_health, limit, cursor)


async def creo_migrate_registry(
    mode: Literal["inspect", "apply"] = "inspect",
    targets: list[str] | None = None,
    idempotency_key: str | None = None,
    limit: int = 20,
    cursor: str | None = None,
) -> dict[str, Any]:
    """Split legacy registry details into controlled sidecars (BUG-077), without Toolkit. inspect is read-only; apply backs up original model/job bytes, writes details first, then atomically publishes controls and an idempotent result. targets contains existing 32-hex model_ids only (omit for all); linked paths and mismatched job/model identities are refused. apply holds the common channel lock and immediately returns busy on contention, queued/running jobs or unproven owners; pending/unknown protections are never cleared. apply requires an 8-80 character idempotency_key: same key and target set replay, changed targets refuse. Every response fits 32 KiB. Use limit (1-50, default 20) and next_cursor with the same mode/targets/key for subsequent pages; apply cursors only read an existing saved result, never start another migration. Registry changes invalidate inspect cursors. Interrupted migrations can resume; no files are deleted, raw native results stay unchanged, and identity/revision/history/read budgets remain intact."""
    return await _facade.invoke(registry_migrate, mode, targets, idempotency_key, limit, cursor)


TOOLS = (
    (creo_create_plate, CREATE),
    (creo_get_job, READ),
    (creo_cancel_job, CREATE),
    (creo_reconcile_model, CREATE),
    (creo_adopt_current_model, CREATE),
    (creo_adopt_file, CREATE),
    (creo_list_session_models, READ),
    (creo_inspect_session_assembly, READ),
    (creo_plan_assembly_rebuild, READ),
    (creo_open_file, CREATE),
    (creo_erase_session_models, CREATE),
    (creo_registry_health, READ),
    (creo_migrate_registry, CREATE),
)
