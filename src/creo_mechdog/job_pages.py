"""Bounded full-detail pages for job results (FEAT-008 / BUG-088, Q13).

``detail=full`` keeps the whole-manifest view whenever it fits the shared
32 KiB response budget, so existing small-job consumers see the same shape as
before. Larger jobs page through fixed sections with the project's standard
query cursor (``model_queries.encode_cursor``/``decode_cursor``), so the
request input echo is never returned unbounded and a missing page can be
fetched later: terminal job manifests are immutable, so their cursors stay
valid (BUG-300: the per-read view decorations ``native_progress`` and friends
are excluded from the snapshot identity) while a running job's manifest change
correctly invalidates them.

Sections in stream order:

- ``operations_input``: the accepted plan echo, one record per input. It is the
  normalized view written by ``generic_bridge.submit`` (defaults applied, extrude
  omissions marked in ``defaulted_fields``); ``operations_view="normalized"``
  labels it, it is never the caller's raw request.
- ``operations_result``: the terminal operation result records.
- ``result_entries``: every remaining manifest/result value as
  ``{"path", "value"}`` leaf records (lists indexed), so oversized receipts
  such as per-component readbacks stay retrievable page by page. A single
  leaf above the entry budget is returned as an oversize marker instead of
  being cut, and an empty container is kept as one value record.
"""

from __future__ import annotations

import re
from typing import Any

from creo_mechdog.model_queries import (
    RESPONSE_BUDGET,
    decode_cursor,
    encode_cursor,
    fingerprint,
    serialized_size,
)

SECTIONS = ("operations_input", "operations_result", "result_entries")
SECTION_DESCRIPTIONS = {
    "operations_input": "requested input operations (the plan echo), one raw record per input",
    "operations_result": "terminal operation result records, one raw record per input",
    "result_entries": "remaining manifest/result values as {path, value} leaf records",
}
_CURSOR_KIND = "job"
PAGE_LIMIT_MAX = 200
ENTRY_BUDGET = RESPONSE_BUDGET - 2048
_INDEXED_OP_SECTION = re.compile(r"^(operations_result|operations_input)\[(\d+)\]$")
_ENTRIES_SECTIONS = ("operations_result_entries", "operations_input_entries")

#: BUG-300: read-time view decorations that ``bridge.get_job`` synthesizes on
#: every call from external state (log bytes, wall clock, process liveness and
#: the recovery scan). They are not part of the persisted job record: a cursor
#: snapshot must not be invalidated by their drift. Without this exclusion each
#: read of a failed or unknown-outcome job carries a fresh
#: ``native_progress.log_age_seconds``/``idle_seconds``, so the page-2 cursor of
#: a large job could never validate and the rest of the result was unreachable.
VIEW_DECORATION_KEYS = (
    "native_progress",
    "native_log_tail",
    "owner_liveness",
    "recovery",
    "model_evidence_error",
)


def snapshot_fingerprint(manifest: dict[str, Any]) -> str:
    """The paging snapshot identity: the persisted job record only (BUG-300)."""
    return fingerprint(
        {key: value for key, value in manifest.items() if key not in VIEW_DECORATION_KEYS}
    )


#: Outcome scalars carried on every page so a page alone still identifies the
#: job terminal state (failure reason and revision included).
_SUMMARY_KEYS = (
    "job_id",
    "kind",
    "model_id",
    "status",
    "stage",
    "revision",
    "readonly",
    "created_at",
    "started_at",
    "finished_at",
    "message",
    "reason",
    "reason_details",
    "failure_phase",
    "recovery_required",
    "stall_watchdog",
    "owner_liveness",
    "runner_detached_from_job",
    "runner_lifecycle_note",
    # R04/0.14.0: ``operations_input`` pages read the persisted manifest plan,
    # which is the normalized view. Carry the marker so a page cannot pass it
    # off as the caller's raw request (legacy jobs simply omit it).
    "operations_view",
)


def _summary(manifest: dict[str, Any]) -> dict[str, Any]:
    summary = {key: manifest[key] for key in _SUMMARY_KEYS if key in manifest}
    summary["operation_count"] = len(manifest.get("operations", []))
    result = manifest.get("result")
    operations = result.get("operations") if isinstance(result, dict) else None
    summary["operation_result_count"] = len(operations) if isinstance(operations, list) else 0
    inspection = result.get("inspection_summary") if isinstance(result, dict) else None
    if isinstance(inspection, dict):
        subset = {
            key: inspection[key]
            for key in (
                "volume_mm3",
                "total_surface_area_mm2",
                "bounding_box_mm",
                "counts",
                "body_counts",
            )
            if key in inspection
        }
        if subset and serialized_size(subset) <= 2048:
            summary["inspection_summary"] = subset
    # BUG-224: the server instructions name this boolean as the success
    # criterion of a mutation, so every full-detail page states it instead of
    # leaving it on the result_entries page that happens to hold it.
    if isinstance(result, dict) and "saved_file_reloaded_and_verified" in result:
        summary["saved_file_reloaded_and_verified"] = result["saved_file_reloaded_and_verified"]
    for key in (
        "design_intent_metrics",
        "design_intent_metrics_error",
        "ok",
        "degraded",
        "attempted_edges",
        "succeeded_edges",
        "skipped_edges",
        "edge_warning",
        "g1_prefilter",
        "baseline_verdict",
    ):
        if key in manifest:
            summary[key] = manifest[key]
    # Stage 3B / FEAT-257: keep unified baseline_verification on paginated full views too.
    if isinstance(manifest.get("baseline_verification"), dict):
        summary["baseline_verification"] = manifest["baseline_verification"]
    return summary


def _leaf_records(value: Any, path: str) -> list[dict[str, Any]]:
    """Flatten one container into ``{path, value}`` leaf records."""
    if isinstance(value, dict):
        if not value:
            return [{"path": path, "value": {}}]
        records: list[dict[str, Any]] = []
        for key, item in value.items():
            records.extend(_leaf_records(item, f"{path}.{key}" if path else str(key)))
        return records
    if isinstance(value, list):
        if not value:
            return [{"path": path, "value": []}]
        records = []
        for index, item in enumerate(value):
            records.extend(_leaf_records(item, f"{path}[{index}]"))
        return records
    return [{"path": path, "value": value}]


def section_records(manifest: dict[str, Any], section: str) -> list[Any] | None:
    """Return the raw records of one section, or ``None`` when unavailable."""
    if section not in SECTIONS:
        return None
    if section == "operations_input":
        operations = manifest.get("operations")
        return operations if isinstance(operations, list) else []
    result = manifest.get("result")
    result = result if isinstance(result, dict) else {}
    if section == "operations_result":
        operations = result.get("operations")
        return operations if isinstance(operations, list) else []
    records: list[dict[str, Any]] = []
    for key, value in manifest.items():
        if key in ("operations", "result"):
            continue
        records.extend(_leaf_records(value, key))
    for key, value in result.items():
        if key == "operations":
            continue
        records.extend(_leaf_records(value, f"result.{key}"))
    return records


def section_counts(manifest: dict[str, Any]) -> dict[str, int]:
    return {
        name: len(records)
        for name in SECTIONS
        for records in [section_records(manifest, name) or []]
    }


def _drill_down_section(section_name: str, op_index: int) -> str | None:
    if section_name in ("operations_result", "operations_input"):
        return f"{section_name}[{op_index}]"
    return None


def _oversize_record(
    path: Any,
    encoded: int,
    *,
    section_name: str | None = None,
    op_index: int | None = None,
) -> dict[str, Any]:
    drill = (
        _drill_down_section(section_name, op_index)
        if section_name is not None and op_index is not None
        else None
    )
    marker: dict[str, Any] = {
        "path": path,
        "oversize": True,
        "size_hint_bytes": encoded,
    }
    if drill is not None:
        marker["drill_down"] = {"detail": "full", "section": drill}
        marker["hint"] = (
            f"this single record exceeds the page budget; page through its fields with "
            f"creo_get_job(detail='full', section={drill!r})"
        )
    else:
        marker["hint"] = (
            "this single record exceeds the page budget; its source stays in the "
            "job directory (job.json / native_result.json) instead of the page"
        )
    return marker


def _summarize_oversize_operation(
    section_name: str, record: Any, op_index: int, encoded: int
) -> dict[str, Any]:
    """Keep scalar fields of an oversize operation record and replace bulky subtrees with drill-down markers."""
    drill = _drill_down_section(section_name, op_index)
    if not isinstance(record, dict) or drill is None:
        return _oversize_record(
            _record_path(record, op_index),
            encoded,
            section_name=section_name,
            op_index=op_index,
        )
    summary: dict[str, Any] = {}
    oversize_fields: list[str] = []
    for key, val in record.items():
        if isinstance(val, (dict, list)):
            val_size = serialized_size(val)
            if val_size > 512:
                oversize_fields.append(str(key))
                summary[key] = {
                    "oversize": True,
                    "type": "list" if isinstance(val, list) else "dict",
                    "length": len(val),
                    "size_hint_bytes": val_size,
                    "drill_down": {"detail": "full", "section": drill},
                }
                continue
        elif isinstance(val, str) and len(val) > 512:
            oversize_fields.append(str(key))
            summary[key] = {
                "oversize": True,
                "type": "str",
                "length": len(val),
                "size_hint_bytes": serialized_size(val),
                "drill_down": {"detail": "full", "section": drill},
            }
            continue
        summary[key] = val
    summary["oversize"] = True
    summary["size_hint_bytes"] = encoded
    summary["oversize_fields"] = oversize_fields
    summary["drill_down"] = {"detail": "full", "section": drill}
    summary["hint"] = (
        f"Record exceeded page budget ({encoded} bytes); scalar fields preserved. "
        f"Fetch full fields page-by-page with creo_get_job(detail='full', section={drill!r})."
    )
    return summary


def _parse_subtree_section(
    manifest: dict[str, Any], section: str
) -> tuple[str, list[dict[str, Any]]] | None:
    """Resolve ``operations_result_entries``, ``operations_input_entries``, or ``operations_*[i]``."""
    if section in _ENTRIES_SECTIONS:
        base = "operations_result" if section == "operations_result_entries" else "operations_input"
        ops = section_records(manifest, base) or []
        records: list[dict[str, Any]] = []
        for idx, op in enumerate(ops):
            records.extend(_leaf_records(op, f"{base}[{idx}]"))
        return section, records
    match = _INDEXED_OP_SECTION.fullmatch(section)
    if match:
        base, idx_str = match.group(1), match.group(2)
        idx = int(idx_str)
        ops = section_records(manifest, base) or []
        if idx < 0 or idx >= len(ops):
            raise ValueError(f"Operation index {idx} out of range for {base} (count={len(ops)})")
        return section, _leaf_records(ops[idx], f"{base}[{idx}]")
    return None


def job_page(
    manifest: dict[str, Any],
    *,
    section: str | None = None,
    limit: int = 50,
    cursor: str | None = None,
) -> dict[str, Any]:
    """Build one bounded ``detail=full`` view of a job manifest."""
    if not type(limit) is int or not 1 <= limit <= PAGE_LIMIT_MAX:
        raise ValueError(f"limit must be 1-{PAGE_LIMIT_MAX}")
    if section == "status":
        if cursor is not None:
            raise ValueError("section='status' does not accept a cursor")
        res = manifest.get("result") if isinstance(manifest.get("result"), dict) else {}
        insp = res.get("inspection") if isinstance(res.get("inspection"), dict) else {}
        return {
            **_summary(manifest),
            "detail": "full",
            "section": "status",
            "complete": True,
            "volume_mm3": res.get("volume_mm3", insp.get("volume_mm3")),
            "total_surface_area_mm2": insp.get("total_surface_area_mm2"),
            "bounding_box_mm": insp.get("bounding_box_mm"),
            "counts": insp.get("counts"),
        }
    subtree_section = _parse_subtree_section(manifest, section) if section is not None else None
    if section is not None and section not in SECTIONS and subtree_section is None:
        raise ValueError(
            f"Unknown section {section!r}; choose one of {list(SECTIONS)} "
            "(or 'status', 'operations_result_entries', 'operations_input_entries', "
            "'operations_result[i]', 'operations_input[i]')"
        )
    token = decode_cursor(cursor)
    identity = {
        "job_id": manifest.get("job_id"),
        "snapshot_hash": snapshot_fingerprint(manifest),
        "section": section,
    }
    if token is not None and any(token.get(key) != value for key, value in identity.items()):
        raise ValueError("Snapshot or query changed; restart the job query without cursor")
    if section is None and token is None:
        # Small jobs keep the whole inline view (existing semantics). The gate
        # is the response budget only: paging exists to bound large payloads,
        # not to reshape jobs that already fit.
        whole = {
            **manifest,
            "detail": "full",
            "complete": True,
            "next_cursor": None,
            "sections_available": list(SECTIONS),
            "section_counts": section_counts(manifest),
        }
        if serialized_size(whole) <= RESPONSE_BUDGET:
            return whole
    if subtree_section is not None:
        sec_key, sec_records = subtree_section
        # FEAT-162 (P2-1): if the caller requested a single op subtree
        # (operations_result[i] / operations_input[i]) without a cursor and the
        # whole op object fits in RESPONSE_BUDGET, return the full op inline in
        # one call instead of exploding it into dozens of {path, value} leaves.
        if token is None:
            op_match = _INDEXED_OP_SECTION.fullmatch(sec_key)
            if op_match:
                op_base, op_idx_str = op_match.group(1), op_match.group(2)
                op_list = section_records(manifest, op_base) or []
                op_obj = op_list[int(op_idx_str)]
                inline_resp = {
                    **_summary(manifest),
                    "detail": "full",
                    "section": section,
                    "sections_available": list(SECTIONS),
                    "section_counts": section_counts(manifest),
                    "data": {sec_key: [op_obj]},
                    "offset": 0,
                    "returned_count": 1,
                    "total": 1,
                    "complete": True,
                    "next_cursor": None,
                    "subtree_inline": True,
                    "response_budget_bytes": RESPONSE_BUDGET,
                }
                if serialized_size(inline_resp) <= RESPONSE_BUDGET:
                    return inline_resp
        names = [sec_key]
        records = [(sec_key, rec) for rec in sec_records]
        op_indices = [None] * len(records)
    else:
        names = [section] if section is not None else list(SECTIONS)
        records = []
        op_indices: list[int | None] = []
        for name in names:
            sec_recs = section_records(manifest, name) or []
            for local_idx, record in enumerate(sec_recs):
                records.append((name, record))
                op_indices.append(
                    local_idx if name in ("operations_result", "operations_input") else None
                )
    start = token["offset"] if token else 0
    if start > len(records):
        raise ValueError("Invalid query cursor offset")
    response = {
        **_summary(manifest),
        "detail": "full",
        "section": section,
        "sections_available": list(SECTIONS),
        "section_counts": section_counts(manifest),
        "data": {name: [] for name in names},
        "offset": start,
        "returned_count": 0,
        "total": len(records),
        "complete": False,
        "next_cursor": None,
        "response_budget_bytes": RESPONSE_BUDGET,
    }
    if start == 0 and section is None:
        ops_summary = _build_compact_operations_summary(manifest)
        if ops_summary and serialized_size(ops_summary) <= 4096:
            response["operations_summary"] = ops_summary
    end = start
    while end < len(records) and end - start < limit:
        name, record = records[end]
        local_op_idx = op_indices[end]
        encoded = serialized_size(record)
        if encoded > ENTRY_BUDGET:
            if local_op_idx is not None:
                candidate = _summarize_oversize_operation(name, record, local_op_idx, encoded)
            else:
                candidate = _oversize_record(_record_path(record, end), encoded)
            response["data"][name].append(candidate)
        else:
            response["data"][name].append(record)
        if serialized_size(response) > RESPONSE_BUDGET:
            response["data"][name].pop()
            if end == start:
                # BUG-279 (P1-3): a single record can be <= ENTRY_BUDGET yet still
                # overflow RESPONSE_BUDGET once page headers are included. Degrade
                # to a scalar summary with drill-down (or oversize marker) instead
                # of raising and forcing a disk bypass.
                fallback = (
                    _summarize_oversize_operation(name, record, local_op_idx, encoded)
                    if local_op_idx is not None
                    else _oversize_record(_record_path(record, end), encoded)
                )
                response["data"][name].append(fallback)
                if serialized_size(response) > RESPONSE_BUDGET:
                    response["data"][name].pop()
                    minimal = _oversize_record(
                        _record_path(record, end),
                        encoded,
                        section_name=name,
                        op_index=local_op_idx,
                    )
                    response["data"][name].append(minimal)
                    if serialized_size(response) > RESPONSE_BUDGET:
                        response["data"][name].pop()
                        raise ValueError(
                            f"Single {name} record exceeds the response budget; "
                            "request a narrower section"
                        )
            else:
                break
        end += 1
    while True:
        response["next_cursor"] = (
            encode_cursor({**identity, "offset": end}) if end < len(records) else None
        )
        response["complete"] = end == len(records)
        response["returned_count"] = end - start
        if serialized_size(response) <= RESPONSE_BUDGET:
            return response
        # FEAT-023: the cursor and the counters belong to the page, so when they
        # no longer fit beside the last record, that record moves to the next
        # page. Raising here used to hide the terminal status of a large job from
        # the only tool that can poll it.
        if end - start <= 0:
            raise ValueError(
                "Query metadata exceeds response budget even with an empty page; "
                "request a narrower section"
            )
        end -= 1
        response["data"][records[end][0]].pop()


def _build_compact_operations_summary(manifest: dict[str, Any]) -> list[dict[str, Any]]:
    """FEAT-161 (P2-4): compact per-op summary pinned on page 1 of paginated detail='full'."""
    ops = section_records(manifest, "operations_result") or []
    summary: list[dict[str, Any]] = []
    for idx, rec in enumerate(ops):
        if not isinstance(rec, dict):
            continue
        item: dict[str, Any] = {"index": idx}
        for key in (
            "op",
            "label",
            "execution_status",
            "effect_status",
            "status",
            "material_delta_mm3",
            "material_removed_mm3",
            "degraded",
        ):
            if key in rec and rec[key] is not None:
                item[key] = rec[key]
        per_edge = rec.get("per_edge")
        if isinstance(per_edge, list) and per_edge:
            succeeded = sum(
                1 for e in per_edge if isinstance(e, dict) and e.get("status") == "succeeded"
            )
            failed = sum(1 for e in per_edge if isinstance(e, dict) and e.get("status") == "failed")
            skipped = sum(
                1 for e in per_edge if isinstance(e, dict) and e.get("status") == "skipped"
            )
            item["per_edge_counts"] = {
                "total": len(per_edge),
                "succeeded": succeeded,
                "failed": failed,
                "skipped": skipped,
            }
        summary.append(item)
    return summary


def _record_path(record: Any, index: int) -> Any:
    if isinstance(record, dict) and "path" in record:
        return record["path"]
    return index
