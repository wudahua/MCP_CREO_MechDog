"""Frozen in-process snapshot pagination for creo_capabilities (FEAT-023).

The default response is a compact summary page. detail=full splits the payload
into bounded per-section pages; each page carries pagination metadata, never
silently truncates, and oversized single entries are reported as oversize
markers instead of being cut. Snapshots are process-local, expire after
SNAPSHOT_SECONDS and are invalidated by any payload change, so cursors from a
previous process or an expired snapshot are rejected with a clear message.
"""

from __future__ import annotations

import json
import os
import threading
import time
import uuid
from pathlib import Path

from creo_mechdog.model_queries import decode_cursor, encode_cursor, fingerprint

SNAPSHOT_SECONDS = 600
PAGE_BYTES = 32 * 1024
ENTRY_BUDGET = PAGE_BYTES - 2048
# DEV-121: the references section carries the whole reference-syntax catalog
# (~11 entries of several KiB each); 32 KiB pages forced three round trips for
# a catalog a client reads as one unit. References pages get a 4x budget; every
# other section keeps the default page budget and cursor contract.
SECTION_PAGE_BYTES = {"references": 4 * PAGE_BYTES}


def _page_bytes(section: str) -> int:
    return SECTION_PAGE_BYTES.get(section, PAGE_BYTES)


SECTIONS = (
    "overview",
    "tools",
    "families",
    "references",
    "seeds",
    "evidence",
    "runtime",
    "known_limitations",
    "plan_examples",
)
_CURSOR_KIND = "capabilities"
# DEV-081/F05: compact clients otherwise cannot see a family's limits before
# choosing a modeling route. Keep this to the families that need it so the
# single compact page stays well inside PAGE_BYTES.
COMPACT_LIMITS = ("surface_loft", "loft", "loft_seed")
COMPACT_LIMITS_CHARS = 160

_LOCK = threading.Lock()
_SESSION_VERIFIED_OPS: set[str] = set()
_SESSION_STARTED_AT: float = time.time()
_SESSION_VERIFIED_FILENAME = "session_verified_ops.json"

#: BUG-255: map recorded operation names to capability family names whose
#: manifest entries do not carry an explicit ``operations`` list.
_FAMILY_OPERATION_ALIASES: dict[str, tuple[str, ...]] = {
    "sketch_dimensioning": ("sketch",),
    "sketch_geometry_edit": ("update_sketch_geometry",),
    "surface_solid": (
        "extrude",
        "revolve",
        "hole",
        "round",
        "chamfer",
        "shell",
        "linear_pattern",
        "axis_pattern",
        "dimension_pattern",
        "surface_fill",
        "thicken",
        "solidify",
    ),
    "surface_chain": ("surface_trim", "quilt_merge"),
    "spatial_curves": ("project_curve", "curve_from_points", "curve_two_projections"),
    "datums": ("datum_plane", "datum_axis", "datum_csys", "datum_points"),
    "feature_lifecycle": ("feature_state", "group_features", "reorder_features"),
    "placement": (
        "assemble_component",
        "component_placement",
        "component_constraints",
        "remove_component",
    ),
    "sheetmetal": (
        "sheetmetal_wall",
        "sheetmetal_planar_wall",
        "sheetmetal_attached_wall",
        "sheetmetal_base_flange",
        "sheetmetal_flange",
        "sheetmetal_unbend",
        "sheetmetal_flat_pattern",
        "sheetmetal_bend_back",
        "resize_sheetmetal_planar_wall",
    ),
    "drawing": (
        "drawing_view",
        "drawing_projection",
        "drawing_note",
        "drawing_table",
        "drawing_dimension",
        "drawing_import",
        "drawing_dimension_tolerance",
        "drawing_gtol",
        "drawing_roughness",
        "drawing_sheet",
        "drawing_view_update",
        "drawing_note_update",
        "drawing_table_cell",
        "drawing_delete",
    ),
    "airfoil": ("airfoil_sketch", "airfoil_blade"),
    "assembly_appearance": ("recolor_assembly", "recolor_part"),
}


def _session_verified_path(state_file: Path | None = None) -> Path | None:
    if state_file is not None:
        return Path(state_file)
    try:
        from creo_mechdog import bridge

        return Path(bridge.ROOT) / "build" / _SESSION_VERIFIED_FILENAME
    except Exception:
        return None


def _read_persisted_verified_ops(path: Path | None, since: float) -> set[str]:
    if path is None or not path.is_file():
        return set()
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return set()
    entries = raw.get("ops") if isinstance(raw, dict) else None
    if not isinstance(entries, dict):
        return set()
    result: set[str] = set()
    for op, recorded in entries.items():
        if not isinstance(op, str) or not op:
            continue
        if isinstance(recorded, (int, float)) and recorded >= since:
            result.add(op)
    return result


def _persist_verified_ops(ops: list[str], path: Path | None, recorded_at: float) -> None:
    if path is None or not ops:
        return
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        existing: dict[str, float] = {}
        if path.is_file():
            try:
                raw = json.loads(path.read_text(encoding="utf-8"))
                raw_ops = raw.get("ops") if isinstance(raw, dict) else None
                if isinstance(raw_ops, dict):
                    for k, v in raw_ops.items():
                        if isinstance(k, str) and k and isinstance(v, (int, float)):
                            existing[k] = float(v)
            except (OSError, ValueError):
                existing = {}
        for op in ops:
            prev = existing.get(op, 0.0)
            if recorded_at > prev:
                existing[op] = recorded_at
        payload = {"schema_version": 1, "ops": existing}
        tmp = path.with_name(f"{path.name}.{os.getpid()}.{uuid.uuid4().hex[:8]}.tmp")
        tmp.write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")
        os.replace(tmp, path)
    except OSError:
        pass


def record_session_verified_ops(
    ops: list[str] | set[str],
    *,
    persist: bool = False,
    state_file: Path | None = None,
    recorded_at: float | None = None,
) -> None:
    """BUG-246 (MCP-9): record operation names that succeeded in the live session.

    When ``persist=True`` (used by detached job runners) or ``state_file`` is
    explicitly given, records are atomically merged into
    ``build/session_verified_ops.json`` with a wall-clock timestamp so the
    long-lived MCP server process observes operations verified by separate
    runner subprocesses during the current server session.
    """
    cleaned = [op for op in ops if isinstance(op, str) and op]
    if not cleaned:
        return
    with _LOCK:
        for op in cleaned:
            _SESSION_VERIFIED_OPS.add(op)
        if persist or state_file is not None:
            ts = time.time() if recorded_at is None else float(recorded_at)
            _persist_verified_ops(cleaned, _session_verified_path(state_file), ts)


def session_verified_ops(
    *,
    since: float | None = None,
    state_file: Path | None = None,
) -> list[str]:
    threshold = _SESSION_STARTED_AT if since is None else float(since)
    with _LOCK:
        ops = set(_SESSION_VERIFIED_OPS)
    ops.update(_read_persisted_verified_ops(_session_verified_path(state_file), threshold))
    return sorted(ops)


_SECTION_BY_KEY = {
    "families": "families",
    "references": "references",
    "seed_library": "seeds",
    "verified_evidence": "evidence",
    "runtime": "runtime",
    "tools": "tools",
    "known_limitations": "known_limitations",
    "plan_examples": "plan_examples",
}
_SECTION_DESCRIPTIONS = {
    "overview": "top-level contract fields (units, scheduling, workflow, support status, operations)",
    "tools": "registered tool names and descriptions",
    "families": "capability families with scope, native tests and limits",
    "references": "per-tool reference syntax and container shapes",
    "seeds": "bundled seed library listing",
    "evidence": "validation evidence summaries",
    "runtime": "runtime identity and source fingerprints",
    "known_limitations": "structured limitation entries with condition, release, evidence and configurability",
    "plan_examples": "small validated operation lists for common plans",
}

_lock = threading.Lock()
_snapshot: dict | None = None


def _get_snapshot(build_payload) -> dict:
    global _snapshot
    with _lock:
        if _snapshot is None or time.monotonic() - _snapshot["created"] > SNAPSHOT_SECONDS:
            payload = build_payload()
            _snapshot = {
                "created": time.monotonic(),
                "payload": payload,
                # The instance id makes cursors die with the snapshot that
                # issued them even when rebuilt content is byte-identical.
                "snapshot_id": uuid.uuid4().hex,
                "fingerprint": fingerprint(payload),
            }
        return _snapshot


def _snapshot_age(snapshot: dict) -> float:
    return max(0.0, SNAPSHOT_SECONDS - (time.monotonic() - snapshot["created"]))


def _section_entries(payload: dict, section: str) -> list[tuple[str, object]]:
    if section == "overview":
        return [
            (key, value)
            for key, value in payload.items()
            if key not in _SECTION_BY_KEY and not key.startswith("pagination_")
        ]
    key = next(k for k, v in _SECTION_BY_KEY.items() if v == section)
    value = payload.get(key)
    if isinstance(value, dict):
        return [(name, item) for name, item in value.items()]
    if isinstance(value, list):
        return [(str(index), item) for index, item in enumerate(value)]
    return [(key, value)]


def _runtime_status(family: object) -> str:
    """Say whether a family can be submitted now, not only whether it is registered."""
    if not isinstance(family, dict):
        return "unknown"
    if family.get("enabled") is False:
        return "disabled"
    ready = family.get("runtime_ready")
    if ready is True:
        return "callable"
    if ready is False:
        return "registered_but_unavailable_on_this_release"
    return "unverified" if family.get("enabled") is True else "unknown"


def _runtime_callable(family: object, status: str) -> bool | None:
    if status in ("callable", "unverified"):
        return True
    if status in ("disabled", "registered_but_unavailable_on_this_release"):
        return False
    return None


def _section_summary(payload: dict) -> dict:
    families = payload.get("families", {})
    summary = {}
    for name, family in families.items():
        status = _runtime_status(family)
        summary[name] = {
            "enabled": family.get("enabled") if isinstance(family, dict) else None,
            "runtime_callable": _runtime_callable(family, status),
            "runtime_status": status,
            **({"tool": family["tool"]} if isinstance(family, dict) and "tool" in family else {}),
        }
    for name in COMPACT_LIMITS:
        family = families.get(name)
        if name in summary and isinstance(family, dict) and isinstance(family.get("limits"), str):
            summary[name]["limits_note"] = family["limits"][:COMPACT_LIMITS_CHARS]
        if name in summary and isinstance(family, dict) and family.get("runtime_admission"):
            summary[name]["runtime_admission"] = family["runtime_admission"]
        if name in summary and isinstance(family, dict) and "runtime_ready" in family:
            summary[name]["runtime_ready"] = family["runtime_ready"]
    return summary


def _metadata(snapshot: dict, section: str | None = None) -> dict:
    return {
        "sections": dict(_SECTION_DESCRIPTIONS),
        "section_counts": {
            section: len(_section_entries(snapshot["payload"], section)) for section in SECTIONS
        },
        "snapshot_fingerprint": snapshot["fingerprint"],
        "snapshot_expires_in_seconds": int(_snapshot_age(snapshot)),
        "page_bytes": _page_bytes(section) if section else PAGE_BYTES,
    }


def _compact(snapshot: dict) -> dict:
    overview = dict(_section_entries(snapshot["payload"], "overview"))
    limitations = snapshot["payload"].get("known_limitations")
    examples = snapshot["payload"].get("plan_examples")
    limitation_hint = (
        {
            "count": len(limitations),
            "section": "known_limitations",
            "hint": "detail=full with section=known_limitations pages the structured entries",
        }
        if isinstance(limitations, list)
        else None
    )
    example_hint = (
        {
            "count": len(examples),
            "section": "plan_examples",
            "hint": "detail=full with section=plan_examples pages validated examples",
        }
        if isinstance(examples, list)
        else None
    )
    families_summary = _section_summary(snapshot["payload"])
    blocked = [
        name for name, entry in families_summary.items() if entry.get("runtime_callable") is False
    ]
    # BUG-201 / 0.51.0 review P1-4: the compact receipt in
    # build/evidence_0490/phase_c_continue.json had 2 `callable`, 37
    # `unverified` and 2 `unknown` families, yet the top level claimed
    # `callable_family_count=39` and `status=ready`. `runtime_callable` is a
    # legacy client field that stays True for `unverified` (compatibility), so
    # counting it conflated "registered/enabled" with "confirmed callable".
    # The top-level numbers are now recomputed from `runtime_status` alone and
    # the coverage gaps are disclosed explicitly.
    status_counts: dict[str, int] = {}
    for entry in families_summary.values():
        label = entry.get("runtime_status", "unknown")
        status_counts[label] = status_counts.get(label, 0) + 1
    confirmed = status_counts.get("callable", 0)
    unverified = status_counts.get("unverified", 0)
    unknown = status_counts.get("unknown", 0)
    descriptive_only = sum(1 for entry in families_summary.values() if "tool" not in entry)
    if blocked:
        verdict = "partial"
    elif unverified or unknown or descriptive_only:
        verdict = "coverage_incomplete"
    else:
        verdict = "ready"
    verified_ops = set(session_verified_ops())
    raw_families = snapshot["payload"].get("families", {})
    if not isinstance(raw_families, dict):
        raw_families = {}
    verified_in_session = sorted(
        name
        for name in families_summary
        if (
            name in verified_ops
            or any(op in verified_ops for op in _FAMILY_OPERATION_ALIASES.get(name, ()))
            or (
                isinstance(raw_families.get(name), dict)
                and (
                    raw_families[name].get("op") in verified_ops
                    or any(
                        op in verified_ops for op in (raw_families[name].get("operations") or ())
                    )
                )
            )
        )
    )
    overview.update(
        {
            "detail": "compact",
            "families": families_summary,
            # BUG-201 / 0.49.0 feedback: enabled=true only means "registered".
            # This top-level verdict names the families a client cannot submit
            # on the current release/session, so the compact page cannot be read
            # as "everything enabled is callable".
            "runtime_callable_summary": {
                "status": verdict,
                "family_count": len(families_summary),
                # Only runtime_status == "callable" is a confirmed submission.
                "callable_family_count": confirmed,
                "verified_in_session_count": len(verified_in_session),
                "verified_in_session_families": verified_in_session,
                "verified_in_session_ops": sorted(verified_ops),
                "blocked_families": blocked,
                "enabled_but_not_callable": [
                    name for name in blocked if families_summary[name].get("enabled") is True
                ],
                "runtime_status_counts": dict(sorted(status_counts.items())),
                "verification_coverage": {
                    "confirmed_callable": confirmed,
                    "verified_in_session": len(verified_in_session),
                    "unverified": unverified,
                    "unknown": unknown,
                    "blocked": len(blocked),
                    "descriptive_only": descriptive_only,
                    "fully_verified": not (blocked or unverified or unknown),
                },
                "definitions": {
                    "callable": "runtime_ready=true; a job can be submitted on this session",
                    "blocked": "runtime_callable=false on this release/session",
                    "unverified": (
                        "enabled but no runtime_ready evidence; NOT counted as confirmed callable"
                    ),
                    "unknown": "no usable runtime evidence; an explicit coverage gap",
                    "descriptive_only": "family has no registered tool; documentation only",
                },
                "note": (
                    "callable_family_count counts only runtime_status=callable. "
                    "runtime_callable is kept for existing clients: false means registered "
                    "but not executable on this release/session, while true on an "
                    "unverified family means 'not proven blocked', NOT 'confirmed callable'. "
                    "Use runtime_status, runtime_status_counts and runtime_admission for "
                    "the reason and recovery. enabled only means the tool is registered."
                ),
            },
            **({"known_limitations": limitation_hint} if limitation_hint else {}),
            **({"plan_examples": example_hint} if example_hint else {}),
            "pagination": {
                "default": "this single compact summary page",
                "detail_sections": "call detail=full with section=<name> and follow next_cursor",
                "sections": dict(_SECTION_DESCRIPTIONS),
                "snapshot_expires_in_seconds": int(_snapshot_age(snapshot)),
            },
        }
    )
    return overview


def capabilities_response(
    build_payload,
    *,
    detail: str = "compact",
    section: str | None = None,
    limit: int = 50,
    cursor: str | None = None,
) -> dict:
    """Build the public capabilities response from a frozen payload snapshot."""
    if detail not in ("compact", "full"):
        raise ValueError("detail must be compact or full")
    if type(limit) is not int or not 1 <= limit <= 200:
        raise ValueError("limit must be 1-200")
    snapshot = _get_snapshot(build_payload)
    if detail == "compact":
        if section is not None or cursor is not None:
            raise ValueError(
                "compact returns a single summary page; use detail=full with section/cursor"
            )
        return _compact(snapshot)

    if section not in SECTIONS:
        raise ValueError(f"Unknown section {section!r}; choose one of {list(SECTIONS)}")
    page = decode_cursor(cursor)
    if page is None:
        offset = 0
    else:
        if (
            page.get("kind") != _CURSOR_KIND
            or page.get("section") != section
            or page.get("snapshot_id") != snapshot["snapshot_id"]
            or page.get("fingerprint") != snapshot["fingerprint"]
        ):
            raise ValueError(
                "Capabilities cursor is invalid or the snapshot changed/expired; "
                "query again without cursor"
            )
        offset = page["offset"]
    entries = _section_entries(snapshot["payload"], section)
    # DEV-121: the page budget follows the requested section so references can
    # return the whole catalog in one request; oversize semantics are unchanged.
    entry_budget = _page_bytes(section) - 2048
    if offset > len(entries):
        raise ValueError("Capabilities cursor offset is out of range; query again")
    selected: list[dict] = []
    size = 0
    index = offset
    while index < len(entries) and len(selected) < limit:
        key, value = entries[index]
        entry = {"key": key, "value": value}
        encoded = len(repr(entry).encode("utf-8", errors="replace"))
        if encoded > entry_budget:
            entry = {
                "key": key,
                "oversize": True,
                "size_hint_bytes": encoded,
                "hint": (
                    "this single entry exceeds the page budget; inspect it through its "
                    "own tool or evidence file instead of the capabilities page"
                ),
            }
            encoded = len(repr(entry).encode("utf-8", errors="replace"))
        if selected and size + encoded > entry_budget:
            break
        selected.append(entry)
        size += encoded
        index += 1
    response = {
        "detail": "full",
        "section": section,
        **_metadata(snapshot, section),
        "offset": offset,
        "returned": len(selected),
        "total": len(entries),
        "complete": index >= len(entries),
        "entries": selected,
    }
    if index < len(entries):
        response["next_cursor"] = encode_cursor(
            {
                "kind": _CURSOR_KIND,
                "section": section,
                "offset": index,
                "snapshot_id": snapshot["snapshot_id"],
                "fingerprint": snapshot["fingerprint"],
            }
        )
    return response


def reset_snapshot() -> None:
    """Drop the cached snapshot (tests and explicit invalidation)."""
    global _snapshot
    with _lock:
        _snapshot = None
