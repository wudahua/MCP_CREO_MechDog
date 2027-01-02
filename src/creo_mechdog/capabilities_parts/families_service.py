"""Families Service capability families (DEV-119)."""

from __future__ import annotations


def service_families() -> dict:
    return {
        "product_rules": {
            "enabled": True,
            "tool": "creo_plan_product_variant",
            "read_only": True,
            "templates": ["box_frame"],
            "units": {"length": "mm", "angle": "deg"},
            "parameters": ["length_mm", "width_mm", "height_mm", "wall_mm"],
            "scope": "Offline fixed-template planning; no connection or job submission. executable means enabled static operations and schema admission only; expected_geometry contains analytic expectations, not native measurements.",
            "native": "not_run",
            "saved_reload": "not_run",
        },
        "mass_properties": {
            "enabled": True,
            "tool": "creo_get_mass_properties",
            "scope": "Read-only volume, surface area, mass, density and centres of a part, "
            "sheetmetal part or assembly",
            "density": "Model material density first; density_g_cm3 is an explicit what-if "
            "fallback; neither means null mass",
            "parts_only": False,
            "assembly": {
                "mass": "Creo's own assembly query, reported only when the read-only occurrence "
                "scan proves every active component has a material and resolved",
                "density": "total mass over total volume with "
                "density_is_effective_average=true; not a component material density",
                "suppressed_components": "skipped as Creo skips them",
                "unproven_tree": [
                    "component_material_missing",
                    "component_unavailable",
                    "component_scan_incomplete",
                    "no_components",
                ],
            },
            "mass_value_unit": "g",
            "native_mass_unit": "Model unit; also retained in the compatibility mass_unit field",
            "mass_source": ["native", "computed_from_density", "none"],
            "job_id": "Finished execution record; the synchronous query needs no polling",
            "batch": {
                "tool": "creo_get_mass_properties_batch",
                "scope": "Same reading per model, at most 16 models per call, read serially",
                "item": "Each item is succeeded with the single-model receipt fields, or failed "
                "with error_kind invalid_request/query_failed/toolkit_busy/timeout, or skipped "
                "with reason toolkit_busy/timeout/time_budget_exhausted",
                "limits": {
                    "model_ids": 16,
                    "time_budget_seconds": {"default": 180, "min": 10, "max": 600},
                },
                "partial": "A failed item never erases the readings already taken; all_succeeded "
                "is false while any item failed or was skipped",
                "concurrency": "No added concurrency: independent requests still get the declared "
                "busy error (BUG-009)",
            },
        },
        "edge_nearest": {
            "enabled": True,
            "tool": "creo_measure_edge_nearest",
            "scope": (
                "Read-only exact nearest point on edges for one mm point: golden-section and "
                "Newton refinement on the kernel curve, compared with ProEdgeParamEval; every "
                "local minimum listed"
            ),
            "snapshot_query": (
                "creo_inspect_model(near=...) stays a pure registry read of the stored 64-point "
                "polyline and never connects to Creo; this job is the explicit exact follow-up"
            ),
            "edge_selection": [
                "explicit {kind:'edge',id:N} list (max 64)",
                "all edges of the active bodies (native budget 1024)",
            ],
            "units": "point and all results in mm; unknown unit scale keeps every mm value null",
        },
        "probe_points": {
            "enabled": True,
            "tool": "creo_probe_points",
            "scope": (
                "Read-only point-in-solid and ray-material-interval probe using "
                "ProSolidRayIntersectionCompute against active solid body surfaces; "
                "three non-axis-aligned rays vote on inside_solid and on_boundary, and an "
                "optional direction reports signed material_intervals_mm (offset along unit "
                "direction from point_mm) plus material_intervals_world_mm and interval_origin_mm"
            ),
            "limits": (
                "active solid bodies only (datum planes and open quilts are excluded); "
                "up to 64 points per call"
            ),
        },
        "export_ir_source": {
            "enabled": True,
            "tool": "creo_execute_plan",
            "read_only": True,
            "scope": (
                "C3 read-only export of feature tree order, suppressed features, 2D sketch "
                "sections with 3D frames/constraints/secdims, extrude/revolve/hole/shell/"
                "round/chamfer/pattern element trees, history-sampled edge/face anchors via "
                "in-memory copy Insert Mode, and model baseline metrics"
            ),
            "guarantees": (
                "exempts expected_revision, acquires single-channel guard, never calls "
                "ProMdlSave, erases temporary history copy before returning"
            ),
        },
        "job_reporting": {
            "failed_stage": "Terminal failed jobs prefer the native failed_stage when reported; otherwise retain the last known stage",
            "busy": "Busy requests are rejected without a job; blocking owner fields are preserved",
            "retry_after_seconds": 5,
            "retry_interval": "Suggested interval only, not a completion estimate; inspect the owner and poll accepted jobs",
        },
        "callback_lifecycle": {
            "enabled": True,
            "tool": "creo_callback_status",
            "scope": "Stable resident Blend registration, deployment identity and bounded live readiness",
            "automatic_loading": False,
            "automatic_creo_restart": False,
        },
        "model_reconciliation": {
            "enabled": True,
            "tool": "creo_reconcile_model",
            "actions": [
                "restore_baseline",
                "accept_saved",
                "accept_live",
                "abandon_new",
                "ack_no_mutation",
                "ack_failure",
            ],
            "scope": (
                "Owned part/sheetmetal/assembly models for native recovery; drawings rejected "
                "there. Assembly restore_baseline requires a verified baseline whose recorded "
                "part_file still matches and verifies by identity (name/type/units/feature "
                "count/volume), while accept_live requires every dependency under the model "
                "output directory or the managed models root. ack_no_mutation "
                "(confirm_zero_mutation=true) is a registry-only "
                "transition from failed to ready when the failed job provably changed nothing "
                "(verified checkpoint, nothing pending, no failed rollback); ack_failure "
                "(confirm_failure_ack=true) is the metadata-only exit for a terminal "
                "failed/unknown_outcome job whose disk or component state cannot be proven, "
                "returning the model to ready without touching revision, model files or "
                "component bindings; both apply to assemblies and drawings too because they "
                "never touch component ownership"
            ),
            "original_plan_replay": False,
            "inspect_requires_creo": False,
        },
        "model_archive": {
            "enabled": True,
            "tool": "creo_set_model_archived",
            "list_filter": "creo_list_models hides archived models by default; status='archived' lists only them; include_archived=true mixes them into any status query",
            "scope": (
                "Owned part/sheetmetal/assembly models. The archived flag is separate from the "
                "runtime status and geometry revision: a saved healthy model keeps status, "
                "revision, part_file and part_sha256. Archive/restore are idempotent, serialized "
                "by the Toolkit lock, and refuse an active job, a pending recovery or an unknown "
                "runtime state. A stale expected_revision is refused. The stable model_id stays "
                "readable through inspect_model; existing assembly occurrences keep resolving."
            ),
            "new_reference": (
                "Adding an archived model as a new assembly component is refused with the "
                "restore entry point; a component already bound to the same source keeps "
                "reloading."
            ),
            "limits": (
                "Only a saved, ready model whose recorded part_file exists and part_sha256 "
                "matches the 64-hex digest may be archived; restore is always metadata-only. "
                "Physical deletion and disk renaming are not part of this feature."
            ),
        },
        "model_adoption": {
            "enabled": True,
            "tool": "creo_adopt_current_model",
            "actions": ["inspect", "prepare", "apply"],
            "never_saved_models": "Explicit prepare freezes a verified snapshot; apply confirms it. Later source edits are excluded.",
            "snapshot_evidence_renewal": "inspect(model_id=...) without copying; 600-second tokens",
            "scope": (
                "Explicit managed-copy adoption of the user's current window model; the source "
                "model and its file are never modified; identity from origin path, file sha256 "
                "and live inspection, never display names"
            ),
            "supported": "independent part/sheetmetal, millimeter units, no external dependencies, healthy features",
            "limits": (
                "assembly/drawing, non-millimeter units, dependent or unhealthy models are "
                "refused; each source file adopts at most once; failed adoption resolves via "
                "creo_reconcile_model abandon_new"
            ),
        },
        "file_adoption": {
            "enabled": True,
            "tool": "creo_adopt_file",
            "actions": ["inspect", "apply"],
            "maximum_paths": 20,
            "scope": "Healthy independent millimeter parts/sheetmetal; ordered independent commits; no display/window switching",
            "limits": "Duplicate origins refused; modified/ambiguous residents refused; existing_resident disk/content equality before inspection unknown; unknown stops remainder and preserves protection",
            "evidence_seconds": 600,
            "native_acceptance": "Creo 12.4 developer validation in 0.6.0; WorkBuddy was canceled and was not run",
        },
        "stl_inspection": {
            "enabled": True,
            "tool": "creo_inspect_stl",
            "scope": (
                "Local binary or single-solid ASCII STL, raw bounds and triangle pages. "
                "Optional diagnose_mesh for incidence and boundary diagnostics, no repair. "
                "Optional recognize_geometry for <=50000 facets: planes, round walls, "
                "bores and circular pattern candidates. Confirm length_unit for mm."
            ),
            "limits": "128 MiB, 2M facets, 64 triangles per page. Diagnostics only: 1M faces, 750k vertices, 1.6M edges. No import or session association.",
        },
        "session_models": {
            "enabled": True,
            "tool": "creo_list_session_models",
            "scope": "Read-only session inventory, frozen pagination, unknown fields are null",
            "limit": {"default": 20, "maximum": 50, "page_bytes": 32768},
            "automatic_activation": False,
            "automatic_adoption": False,
        },
        "session_assembly": {
            "enabled": True,
            "tool": "creo_inspect_session_assembly",
            "scope": (
                "Read-only inspection of a resident session assembly by name: "
                "tree-order components with occurrence paths, normalized "
                "millimeter coordinate transforms (row-vector 4x4, translation "
                "last row) with raw matrices and real per-node unit info "
                "(null when unknown), and constraint snapshots; frozen pagination"
            ),
            "limit": {"default": 20, "maximum": 50, "page_bytes": 32768},
            "supported": "resident assemblies selected by name; nested assemblies, repeated instances, suppressed and unresolved components",
            "limits": (
                "no writes: no loading, activation, regeneration, save, adoption "
                "or managed revision; assembly editing/adoption not included"
            ),
        },
        "assembly_replay": {
            "enabled": True,
            "tool": "creo_plan_assembly_rebuild",
            "snapshot_schema_version": 3,
            "supported_constraints": [
                "mate",
                "align",
                "mate_offset",
                "align_offset",
                "insert",
                "csys",
            ],
            "scope": (
                "Read-only planning of a single-level assembly rebuild from a frozen "
                "creo_inspect_session_assembly snapshot: explicit occurrence and "
                "source-reference mappings produce ordered assemble_component then "
                "component_constraints operations for creo_execute_plan"
            ),
            "placement_semantics": (
                "fixed and default placements are replayed as their real placement "
                "operations; a constrained component is inserted fixed and then its "
                "constraints are set; a component without recorded constraints is "
                "frozen at its observed pose and labelled packaged/unconstrained"
            ),
            "binding": (
                "each assemble_component carries the source model, revision and file "
                "sha256; creo_execute_plan and the native executor re-check the binding "
                "before the source is used. The 600-second snapshot window is planning "
                "evidence, not a long-lived write authorization"
            ),
            "limits": (
                "snapshot schema 3, complete single-level assemblies and managed "
                "part/sheetmetal sources only; unknown constraint types, missing, "
                "ambiguous or nested references, older/expired snapshots, changed "
                "sources and plans over the 200-operation limit are refused; no split "
                "transactions, no FEAT-050 comparison, no new constraint types"
            ),
        },
        "planar_constraint_verification": {
            "operations": ["assemble_component", "component_constraints"],
            "types": ["mate", "align", "mate_offset", "align_offset"],
            "scope": (
                "Resolved planar references are checked in the owning assembly frame "
                "after write, regeneration, and save/reload"
            ),
            "distance_tolerance_mm": 0.001,
            "angle_tolerance_deg": 0.01,
            "failure_effect": "Fails the job and uses managed checkpoint recovery",
        },
        "disk_open": {
            "enabled": True,
            "tool": "creo_open_file",
            "scope": (
                "Read-only retrieval and display of existing on-disk .prt/.asm models "
                "(explicit or highest numeric version); never saves, erases, renames "
                "or adopts; creates no managed model"
            ),
            "supported": (
                "part, sheetmetal and complete assemblies; retrieval requires no "
                "same-name/same-type session model; assemblies additionally require a "
                "session without parts/assemblies"
            ),
            "limits": (
                "no managed revision and no adoption (use creo_adopt_current_model "
                "afterwards); incomplete assemblies fail with residues reported and "
                "missing components marked unknown; display failures are reported "
                "separately from retrieval"
            ),
        },
        "session_erase": {
            "enabled": True,
            "tool": "creo_erase_session_models",
            "actions": ["inspect", "apply"],
            "scope": (
                "Explicit, evidence-bound erasure of selected session models; the "
                "manifest erases assembly-before-components; nothing is saved and no "
                "disk file is deleted; apply holds one channel lock per job"
            ),
            "supported": (
                "saved (has origin), unmodified, non-managed part/sheetmetal/assembly "
                "session models; targets not referenced outside the manifest and free "
                "of manifest dependency cycles; the current window model may qualify"
            ),
            "limits": (
                "incomplete session enumeration refuses; managed models stay with "
                "creo_reconcile_model; no global/recursive erase, no manifest "
                "widening, mid-manifest failures stop and report without resubmitting"
            ),
        },
        "generation_reclaim": {
            "enabled": True,
            "tool": "creo_reclaim_generations",
            "actions": ["inspect", "apply"],
            "evidence_seconds": 600,
            "scope": (
                "Explicit, evidence-bound reclamation of this project's own loader "
                "and payload generation directories; no Toolkit connection, no DLL "
                "load and no automatic cleanup on startup, upgrade or status queries"
            ),
            "supported": (
                "generation directories explicitly listed by "
                "creo_callback_status.generation_inventory that are provably "
                "unreferenced in every dimension: no current/registered/runtime "
                "reference, definitive local records, consistent deployment record "
                "and flat project-owned content"
            ),
            "limits": (
                "current, registered, runtime-referenced, rollback-retained and "
                "unprovable (missing/corrupt/conflicting records) generations are "
                "kept; paths outside build/blend_loader and build/blend_callback, "
                "links/reparse points, expired evidence, changed content or "
                "references, and occupied files are refused; apply uses the shared "
                "channel lock, is idempotent per key and reports per-item "
                "reclaimed/kept/failed/unknown because deletion is not rolled back"
            ),
        },
        "registry_maintenance": {
            "enabled": True,
            "tools": ["creo_registry_health", "creo_migrate_registry"],
            "scope": (
                "Read-only registry health report (entry sizes, budget usage, "
                "corruption and migration state; 80% warning threshold) plus the "
                "explicit migration that splits legacy inline registry records and "
                "job-evidence manifests into content-addressed detail sidecars"
            ),
            "guarantees": (
                "original bytes are backed up before any rewrite; details persist "
                "before the control record publishes atomically; reruns are "
                "idempotent and interrupted migrations resume; model identity, "
                "revision and history conclusions never change; apply holds the "
                "common nonblocking channel lock and refuses active or unproven owners; "
                "targets are validated owned model_ids, never arbitrary paths"
            ),
            "limits": (
                "the unified 16 MiB read budget is never raised; neither tool "
                "connects Toolkit; migration never deletes files and leaves "
                "oversized raw native results untouched on disk; health, migration "
                "inspect and apply/replay responses use limit/cursor under a whole-response "
                "32 KiB budget, with complete counts and bounded previews"
            ),
        },
    }
