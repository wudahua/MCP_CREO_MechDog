"""Feature error, save failure and rollback difference normalization.

Moved verbatim out of :mod:`creo_mechdog.operation_results` (DEV-118)."""

from __future__ import annotations

from typing import Any

from creo_mechdog.results.limits import (
    FEATURE_ERROR_SAMPLE_LIMIT,
    SAMPLE_LIMIT,
    SECTION_ERROR_SAMPLE_LIMIT,
    _bounded_count,
    _bounded_generic_block,
    _bounded_truncated,
    _finite_number,
    _text_or_none,
)


def normalize_feature_errors(block: Any) -> dict[str, Any]:
    """Normalize the structured CompleteFeature failure receipt (BUG-097 L2).

    The block carries the failing API, the raw Toolkit code, the failed stage,
    bounded ``element_errors`` (element/type/error triples from the
    ProErrorlist) and the original ``section_errors`` from the section solve.
    Values are only ever the executor's own reports: an uninterpretable block
    degrades to an explicit unavailable state instead of inventing entries, and
    a missing block stays missing (legacy jobs are never fabricated here).
    """
    if not isinstance(block, dict):
        return {
            "api": None,
            "code": None,
            "failed_stage": None,
            "element_errors": {"total": None, "truncated": None, "sample": []},
            "section_errors": {
                "available": False,
                "total": None,
                "truncated": None,
                "sample": [],
                "unavailable_reason": "the executor did not report a structured error block",
            },
        }
    element_sample: list[dict[str, Any]] = []
    raw_elements = block.get("element_errors")
    element_total: int | None = None
    element_truncated: bool | None = None
    if isinstance(raw_elements, dict):
        element_total = _bounded_count(raw_elements.get("total"))
        element_truncated = _bounded_truncated(raw_elements.get("truncated"))
        raw_sample = raw_elements.get("sample")
        if isinstance(raw_sample, list):
            for item in raw_sample:
                if not isinstance(item, dict):
                    element_truncated = True
                    continue
                error = item.get("error")
                entry = {
                    "element": _bounded_count(item.get("element")),
                    "type": _bounded_count(item.get("type")),
                    # A Toolkit error code may be negative; only its type matters.
                    "error": error if type(error) is int else None,
                }
                if len(element_sample) < FEATURE_ERROR_SAMPLE_LIMIT:
                    element_sample.append(entry)
                else:
                    element_truncated = True
    section_sample: list[str] = []
    section_total: int | None = None
    section_truncated: bool | None = None
    section_available = False
    unavailable_reason: str | None = None
    raw_section = block.get("section_errors")
    if isinstance(raw_section, dict):
        section_available = raw_section.get("available") is True
        section_total = _bounded_count(raw_section.get("total"))
        section_truncated = _bounded_truncated(raw_section.get("truncated"))
        raw_messages = raw_section.get("sample")
        if isinstance(raw_messages, list):
            for item in raw_messages:
                if not isinstance(item, str):
                    section_truncated = True
                    continue
                if len(section_sample) < SECTION_ERROR_SAMPLE_LIMIT:
                    section_sample.append(item)
                else:
                    section_truncated = True
        reason = raw_section.get("unavailable_reason")
        unavailable_reason = reason if isinstance(reason, str) else None
    if not section_available and unavailable_reason is None:
        unavailable_reason = "no section error capture accompanied this failure"
    api = block.get("api")
    failed_stage = block.get("failed_stage")
    code = block.get("code")
    return {
        "api": api if isinstance(api, str) and api else None,
        "code": code if type(code) is int else None,
        "failed_stage": failed_stage if isinstance(failed_stage, str) and failed_stage else None,
        "element_errors": {
            "total": element_total,
            "truncated": element_truncated,
            "sample": element_sample,
        },
        "section_errors": {
            "available": section_available,
            "total": section_total,
            "truncated": section_truncated,
            "sample": section_sample,
            "unavailable_reason": unavailable_reason,
        },
    }


#: A malformed block degrades to explicit nulls plus a reason; a missing block
#: stays missing (legacy executors never gain fabricated evidence).
ROLLBACK_DIFFERENCE_STATUSES = ("mismatch", "unavailable", "matched")


def normalize_save_failure(block: Any) -> dict[str, Any] | None:
    """Validate the executor's ``save_failure`` block (BUG-113).

    The raw Toolkit code and the failing call stay exactly as reported, so a
    failed ``ProMdlnameBackup`` is never confused with a later rollback
    verification failure. A block that cannot be read degrades to nulls instead
    of a fabricated code.
    """
    if not isinstance(block, dict):
        return None
    code = block.get("code")
    files = block.get("candidate_files")
    if isinstance(files, list):
        files = {"total": len(files), "truncated": len(files) > SAMPLE_LIMIT, "sample": files}
    readable = block.get("source_checkpoint_readable")
    return {
        "call": _text_or_none(block.get("call")),
        "code": code if type(code) is int else None,
        "stage": _text_or_none(block.get("stage")),
        "destination": _text_or_none(block.get("destination")),
        "source_checkpoint": _text_or_none(block.get("source_checkpoint")),
        "source_checkpoint_readable": readable if type(readable) is bool else None,
        "candidate_files": _bounded_generic_block(files),
        "candidate_readability": _normalize_readability(block.get("candidate_readability")),
    }


def _normalize_readability(value: Any) -> list[dict[str, Any]]:
    """Bounded read probes taken at the failure instant (BUG-113)."""
    if not isinstance(value, list):
        return []
    items: list[dict[str, Any]] = []
    for entry in value[:SAMPLE_LIMIT]:
        if not isinstance(entry, dict):
            continue
        name = _text_or_none(entry.get("name"))
        if name is None:
            continue
        readable = entry.get("readable")
        items.append({"name": name, "readable": readable if type(readable) is bool else None})
    return items


def _normalize_id_block(value: Any) -> dict[str, Any] | None:
    if not isinstance(value, dict):
        return None
    sample = value.get("sample")
    if not isinstance(sample, list) or any(type(item) is not int for item in sample):
        return None
    total = _bounded_count(value.get("total"))
    truncated = _bounded_truncated(value.get("truncated"))
    items = sample[:SAMPLE_LIMIT]
    if len(sample) > SAMPLE_LIMIT:
        truncated = True
    return {"total": total, "truncated": truncated, "sample": items}


def _normalize_collection_difference(value: Any) -> dict[str, Any]:
    entry: dict[str, Any] = {
        "available": False,
        "before": None,
        "after": None,
        "missing_ids": None,
        "added_ids": None,
        "reason": None,
    }
    if not isinstance(value, dict):
        entry["reason"] = "the executor did not report this collection"
        return entry
    before, after = value.get("before"), value.get("after")
    entry["before"] = before if _bounded_count(before) is not None else None
    entry["after"] = after if _bounded_count(after) is not None else None
    entry["reason"] = _text_or_none(value.get("reason"))
    available = value.get("available") is True
    malformed = False
    for key in ("missing_ids", "added_ids"):
        raw = value.get(key)
        if raw is None:
            continue
        normalized = _normalize_id_block(raw)
        if normalized is None:
            malformed = True
            continue
        entry[key] = normalized
    if malformed:
        # An unreadable id list cannot support a "matched" verdict.
        entry["missing_ids"] = None
        entry["added_ids"] = None
        entry["reason"] = "the executor reported malformed id lists"
        available = False
    entry["available"] = available
    if not available and entry["reason"] is None:
        entry["reason"] = "the executor did not report a usable difference"
    return entry


def _normalize_volume_difference(value: Any) -> dict[str, Any]:
    entry: dict[str, Any] = {"available": False, "before": None, "after": None, "reason": None}
    if not isinstance(value, dict):
        entry["reason"] = "the executor did not report volume evidence"
        return entry
    entry["before"] = _finite_number(value.get("before"))
    entry["after"] = _finite_number(value.get("after"))
    entry["available"] = (
        value.get("available") is True
        and entry["before"] is not None
        and entry["after"] is not None
    )
    entry["reason"] = _text_or_none(value.get("reason"))
    if not entry["available"] and entry["reason"] is None:
        entry["reason"] = "volume was not measured on both sides"
    return entry


def normalize_rollback_difference(block: Any) -> dict[str, Any] | None:
    """Validate the executor's ``rollback_difference`` block (BUG-113).

    ``status`` is only the executor's own verdict. When the reported evidence
    cannot be read the block degrades to ``unavailable`` with a reason; it never
    flips a rollback to succeeded and never infers a difference that was not
    measured.
    """
    if not isinstance(block, dict):
        return None
    features = _normalize_collection_difference(block.get("features"))
    bodies = _normalize_collection_difference(block.get("bodies"))
    volume = _normalize_volume_difference(block.get("volume_mm3"))
    available = block.get("available") is True and features["available"] and bodies["available"]
    status = block.get("status")
    if not available or status not in ROLLBACK_DIFFERENCE_STATUSES:
        available = False
        status = "unavailable"
    reason = _text_or_none(block.get("reason"))
    if not available and reason is None:
        reason = "the executor did not report a usable comparison"
    return {
        "available": available,
        "status": status,
        "reason": reason,
        "features": features,
        "bodies": bodies,
        "volume_mm3": volume,
    }


#: Structured error codes raised by C++ operation_guard before any model mutation.
PREFLIGHT_GUARD_ERROR_CODES = frozenset(
    {
        "ERR_EXECUTION_LOCKED",
        "ERR_SKETCH_ACTIVE",
        "ERR_NO_ACTIVE_MODEL",
        "ERR_WRONG_MODEL_TYPE",
        "ERR_MODEL_HANDLE_INVALID",
        "ERR_STATE_GUARD_FAILED",
    }
)


def normalize_guard_receipt(block: Any) -> dict[str, Any] | None:
    """Normalize the C++ operation_guard receipt without fabricating missing blocks."""
    if not isinstance(block, dict):
        return None
    error_code = _text_or_none(block.get("error_code"))
    pre_flight = block.get("pre_flight_rejection") is True
    mutation_started = block.get("mutation_started") is True
    # Mirror OperationGuard.cs: once mutation started, a failure is never pre-flight.
    if mutation_started:
        pre_flight = False
    return {
        "error_code": error_code,
        "pre_flight_rejection": pre_flight,
        "mutation_started": mutation_started,
        "lock_acquired": block.get("lock_acquired") is True,
        "abandoned_lock_recovered": block.get("abandoned_lock_recovered") is True,
        "creo_mode": block.get("creo_mode") if type(block.get("creo_mode")) is int else None,
        "creo_mode_name": _text_or_none(block.get("creo_mode_name")),
        "mode_query_code": (
            block.get("mode_query_code") if type(block.get("mode_query_code")) is int else None
        ),
        "has_active_model": block.get("has_active_model") is True,
        "active_model": _text_or_none(block.get("active_model")),
        "active_model_type": (
            block.get("active_model_type") if type(block.get("active_model_type")) is int else None
        ),
    }


def is_preflight_guard_rejection(result: Any) -> bool:
    """True when the native executor rejected a request before mutating any model."""
    if not isinstance(result, dict):
        return False
    guard = result.get("guard")
    if isinstance(guard, dict):
        if guard.get("mutation_started") is True:
            return False
        if guard.get("pre_flight_rejection") is True:
            return True
    code = result.get("error_code") or result.get("code")
    return (
        isinstance(code, str)
        and code in PREFLIGHT_GUARD_ERROR_CODES
        and result.get("model_unchanged") is not False
    )
