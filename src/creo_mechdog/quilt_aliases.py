"""Cross-job persistent quilt alias ledger and Fail-Closed lifecycle tracker (FEAT-271 Task 4.1).

Extends the existing managed-model control record and reconciliation path with
an optional ``as_quilt`` alias ledger (``model["quilt_aliases"]``) rather than
creating a parallel selection system.

Core invariants:
- Every active alias binds ``model_id``, committed ``revision``, creating/last
  modifying feature identity (``source_feature_id`` / ``source_label``), and
  the currently surviving integer ``quilt_id``.
- Topology-changing operations (``surface_trim``, ``quilt_merge``,
  ``surface_extend``, ``surface_round``, ``mirror``, ``delete_quilt``,
  ``feature_state``) deterministically update, preserve, or invalidate aliases.
- Save-reload and recovery reconciliation verify each active alias against the
  reloaded ``inspection["quilts"]`` by exact ``quilt_id`` and exact
  ``feature_ids`` ownership only.
- **Fail-Closed**: whenever an alias cannot be uniquely traced to a surviving
  ``quilt_id``, is stale across revisions, belongs to another model, is
  invalidated, or has multiple candidate quilts, resolution raises a structured
  :class:`QuiltAliasError`. Bounding boxes, surface areas, face counts, and
  record order are NEVER used to guess a binding.
- Legacy integer references (``{"kind": "quilt", "id": N}``) and
  ``{"kind": "quilt_feature", "label": ...}`` continue to pass through
  unchanged for full backward compatibility.
"""

from __future__ import annotations

import copy
import re
from typing import Any

QUILT_ALIASES_KEY = "quilt_aliases"

_ALIAS_PATTERN = re.compile(r"^[a-z][a-z0-9_]{0,27}$")

#: Operations that can unconditionally declare ``as_quilt``.
QUILT_PRODUCING_OPS = frozenset(
    {
        "surface_loft",
        "surface_fill",
        "surface_trim",
        "quilt_merge",
        "surface_extend",
        "mirror",
        "surface_round",
        "surface_boundary_fill",
    }
)

#: Operations that may declare ``as_quilt`` only when ``mode == "surface"``.
SURFACE_MODE_QUILT_OPS = frozenset({"extrude", "revolve", "sweep"})

#: Operations that modify an existing target quilt in place.
IN_PLACE_QUILT_MODIFIER_OPS = frozenset({"surface_trim", "surface_extend", "surface_round"})

#: Reference field names on operations that may hold a single quilt reference dict.
_SINGLE_QUILT_REF_FIELDS = (
    "seam_quilt",
    "target",
    "tool",
    "reference",
    "quilt",
    "first",
    "second",
    "surface",
)

#: Reference field names on operations that may hold a list of reference dicts.
_LIST_QUILT_REF_FIELDS = ("references", "targets")


class QuiltAliasError(ValueError):
    """Structured Fail-Closed error for quilt alias declaration or resolution."""

    def __init__(
        self,
        code: str,
        message: str,
        *,
        alias: str | None = None,
        model_id: str | None = None,
        revision: int | None = None,
        status: str | None = None,
        reason: str | None = None,
        candidate_quilt_ids: list[int] | None = None,
    ) -> None:
        self.code = code
        self.alias = alias
        self.payload: dict[str, Any] = {
            "code": code,
            "alias": alias,
            "model_id": model_id,
            "revision": revision,
            "status": status,
            "reason": reason,
            "candidate_quilt_ids": candidate_quilt_ids,
            "message": message,
        }
        super().__init__(f"{code}: {message}")


def _int_id(value: Any) -> int | None:
    if type(value) is int and 0 <= value <= 2147483647:
        return value
    return None


def is_valid_alias_name(value: Any) -> bool:
    return isinstance(value, str) and bool(_ALIAS_PATTERN.fullmatch(value))


def quilt_alias_reference_problem(reference: Any) -> str | None:
    """Validate a ``{kind:'quilt_alias', alias:...}`` reference dict."""
    if not isinstance(reference, dict):
        return "quilt_alias reference must be a dict"
    if reference.get("kind") != "quilt_alias":
        return f"expected kind='quilt_alias', got {reference.get('kind')!r}"
    extra = set(reference) - {"kind", "alias", "label"}
    if extra:
        return f"quilt_alias reference has unsupported key(s): {sorted(extra)}"
    has_alias = "alias" in reference
    has_label = "label" in reference
    if not has_alias and not has_label:
        return "quilt_alias reference requires an 'alias' name"
    if has_alias and has_label and reference["alias"] != reference["label"]:
        return "quilt_alias reference cannot specify conflicting 'alias' and 'label'"
    name = reference.get("alias") if has_alias else reference.get("label")
    if not is_valid_alias_name(name):
        return (
            "quilt_alias name must start with a lowercase letter, contain only [a-z0-9_], "
            "and be at most 28 characters"
        )
    return None


def extract_alias_name(reference: Any) -> str | None:
    """Return the alias name if *reference* is a valid ``quilt_alias`` dict, else None."""
    if not isinstance(reference, dict) or reference.get("kind") != "quilt_alias":
        return None
    name = reference.get("alias") if "alias" in reference else reference.get("label")
    return name if isinstance(name, str) and name else None


def supports_as_quilt(op: dict[str, Any]) -> bool:
    """Whether *op* is allowed to declare ``as_quilt``."""
    kind = op.get("op")
    if kind in QUILT_PRODUCING_OPS:
        return True
    if kind in SURFACE_MODE_QUILT_OPS:
        return op.get("mode") == "surface"
    return False


def ledger_of(model: dict[str, Any] | None) -> dict[str, dict[str, Any]]:
    """Return a deep copy of the model's persisted quilt alias ledger."""
    if not isinstance(model, dict):
        return {}
    raw = model.get(QUILT_ALIASES_KEY)
    if not isinstance(raw, dict):
        return {}
    out: dict[str, dict[str, Any]] = {}
    for key, entry in raw.items():
        if isinstance(key, str) and isinstance(entry, dict):
            out[key] = copy.deepcopy(entry)
    return out


def _live_quilts_index(inspection: dict[str, Any] | None) -> dict[int, dict[str, Any]] | None:
    """Map live ``quilt_id -> quilt record`` from an inspection dict, or None if unavailable."""
    if not isinstance(inspection, dict):
        return None
    quilts = inspection.get("quilts")
    if not isinstance(quilts, list):
        return None
    index: dict[int, dict[str, Any]] = {}
    for record in quilts:
        if not isinstance(record, dict):
            continue
        qid = _int_id(record.get("quilt_id"))
        if qid is None:
            qid = _int_id(record.get("id"))
        if qid is not None:
            index[qid] = record
    return index


def _quilt_feature_ids(record: dict[str, Any]) -> set[int]:
    raw = record.get("feature_ids")
    if not isinstance(raw, list):
        return set()
    return {fid for fid in raw if _int_id(fid) is not None}


def _quilts_owned_by_feature(
    live_quilts: dict[int, dict[str, Any]] | None,
    feature_id: int | None,
) -> list[int]:
    """Return sorted surviving quilt IDs whose ``feature_ids`` explicitly contain *feature_id*."""
    if live_quilts is None or feature_id is None:
        return []
    matches: list[int] = []
    for qid, record in live_quilts.items():
        if feature_id in _quilt_feature_ids(record):
            matches.append(qid)
    return sorted(matches)


def _tracked_feature_ids(entry: dict[str, Any]) -> set[int]:
    ids: set[int] = set()
    for key in ("source_feature_id", "last_feature_id"):
        fid = _int_id(entry.get(key))
        if fid is not None:
            ids.add(fid)
    raw = entry.get("tracked_feature_ids")
    if isinstance(raw, list):
        for item in raw:
            fid = _int_id(item)
            if fid is not None:
                ids.add(fid)
    return ids


def _inspection_for_model(
    model: dict[str, Any] | None, inspection: dict[str, Any] | None
) -> dict[str, Any] | None:
    if isinstance(inspection, dict):
        return inspection
    if not isinstance(model, dict):
        return None
    inline = model.get("inspection")
    if isinstance(inline, dict) and inline:
        return inline
    if model.get("inspection_ref") is not None:
        from creo_mechdog import model_registry

        try:
            return model_registry.inspection_of(model)
        except Exception:  # noqa: BLE001 - caller/admission handles invalid ref separately
            return None
    return None


def resolve_alias(
    model: dict[str, Any] | None,
    alias: str,
    *,
    inspection: dict[str, Any] | None = None,
) -> int:
    """Resolve a persisted quilt alias to its unique surviving integer ``quilt_id``.

    Fail-Closed on unknown alias, model mismatch, cross-revision staleness,
    invalidated/ambiguous state, missing surviving quilt, or ownership conflict.
    Never falls back to bounding-box or area heuristics.
    """
    if not is_valid_alias_name(alias):
        raise QuiltAliasError(
            "QUILT_ALIAS_INVALID_NAME",
            f"Quilt alias {alias!r} is not a valid alias name",
            alias=str(alias),
        )
    if not isinstance(model, dict):
        raise QuiltAliasError(
            "QUILT_ALIAS_UNKNOWN",
            f"Quilt alias {alias!r} cannot be resolved without an existing managed model",
            alias=alias,
        )
    model_id = model.get("model_id")
    current_rev = model.get("revision")
    ledger = ledger_of(model)
    entry = ledger.get(alias)
    if entry is None:
        raise QuiltAliasError(
            "QUILT_ALIAS_UNKNOWN",
            f"Unknown quilt alias {alias!r} on model {model_id!r} (revision={current_rev})",
            alias=alias,
            model_id=model_id if isinstance(model_id, str) else None,
            revision=current_rev if isinstance(current_rev, int) else None,
        )

    entry_model_id = entry.get("model_id")
    if isinstance(model_id, str) and entry_model_id != model_id:
        raise QuiltAliasError(
            "QUILT_ALIAS_MODEL_MISMATCH",
            f"Quilt alias {alias!r} is bound to model {entry_model_id!r}, "
            f"not current model {model_id!r}",
            alias=alias,
            model_id=model_id,
            revision=current_rev if isinstance(current_rev, int) else None,
            status=str(entry.get("status") or ""),
            reason="model_id_mismatch",
        )

    entry_rev = entry.get("revision")
    if isinstance(current_rev, int) and entry_rev != current_rev:
        raise QuiltAliasError(
            "QUILT_ALIAS_REVISION_MISMATCH",
            f"Quilt alias {alias!r} was last verified at revision {entry_rev}, "
            f"but model {model_id!r} is at revision {current_rev}; re-reconcile or re-bind "
            "before referencing this alias",
            alias=alias,
            model_id=model_id if isinstance(model_id, str) else None,
            revision=current_rev,
            status=str(entry.get("status") or ""),
            reason="stale_revision",
        )

    status = entry.get("status")
    if status == "ambiguous":
        cands = entry.get("candidate_quilt_ids")
        cand_list = [c for c in cands if _int_id(c) is not None] if isinstance(cands, list) else []
        raise QuiltAliasError(
            "QUILT_ALIAS_AMBIGUOUS",
            f"Quilt alias {alias!r} is ambiguous (candidates={cand_list}, "
            f"reason={entry.get('invalidation_reason')!r}); refusing to guess by bbox or area",
            alias=alias,
            model_id=model_id if isinstance(model_id, str) else None,
            revision=current_rev if isinstance(current_rev, int) else None,
            status="ambiguous",
            reason=str(entry.get("invalidation_reason") or "ambiguous_quilt_ownership"),
            candidate_quilt_ids=cand_list,
        )

    if status != "active":
        reason = str(entry.get("invalidation_reason") or "alias_invalidated")
        raise QuiltAliasError(
            "QUILT_ALIAS_INVALIDATED",
            f"Quilt alias {alias!r} is no longer active (status={status!r}, reason={reason!r})",
            alias=alias,
            model_id=model_id if isinstance(model_id, str) else None,
            revision=current_rev if isinstance(current_rev, int) else None,
            status=str(status or "invalidated"),
            reason=reason,
        )

    qid = _int_id(entry.get("quilt_id"))
    if qid is None:
        raise QuiltAliasError(
            "QUILT_ALIAS_INVALIDATED",
            f"Quilt alias {alias!r} has no valid bound quilt_id",
            alias=alias,
            model_id=model_id if isinstance(model_id, str) else None,
            revision=current_rev if isinstance(current_rev, int) else None,
            status="invalidated",
            reason="missing_quilt_id",
        )

    resolved_insp = _inspection_for_model(model, inspection)
    live_quilts = _live_quilts_index(resolved_insp)
    if live_quilts is not None:
        if qid not in live_quilts:
            raise QuiltAliasError(
                "QUILT_ALIAS_MISSING_QUILT",
                f"Quilt alias {alias!r} points to quilt_id={qid}, which is absent from the "
                f"saved inspection at revision {current_rev}; refusing to guess another quilt",
                alias=alias,
                model_id=model_id if isinstance(model_id, str) else None,
                revision=current_rev if isinstance(current_rev, int) else None,
                status="invalidated",
                reason="quilt_absent_in_saved_inspection",
            )
        quilt_fids = _quilt_feature_ids(live_quilts[qid])
        tracked = _tracked_feature_ids(entry)
        if quilt_fids and tracked and not (quilt_fids & tracked):
            raise QuiltAliasError(
                "QUILT_ALIAS_OWNERSHIP_CONFLICT",
                f"Quilt alias {alias!r} points to quilt_id={qid}, whose owning features "
                f"{sorted(quilt_fids)} no longer match tracked features {sorted(tracked)}",
                alias=alias,
                model_id=model_id if isinstance(model_id, str) else None,
                revision=current_rev if isinstance(current_rev, int) else None,
                status="ambiguous",
                reason="quilt_feature_ownership_mismatch",
            )
    return qid


def _iter_quilt_ref_slots(op: dict[str, Any]) -> list[tuple[str, Any]]:
    """Return ``(path, ref_dict)`` pairs for every quilt reference slot on *op*."""
    slots: list[tuple[str, Any]] = []
    for field in _SINGLE_QUILT_REF_FIELDS:
        val = op.get(field)
        if isinstance(val, dict):
            slots.append((field, val))
    for field in _LIST_QUILT_REF_FIELDS:
        val = op.get(field)
        if isinstance(val, list):
            for idx, item in enumerate(val):
                if isinstance(item, dict):
                    slots.append((f"{field}[{idx}]", item))
    return slots


def _set_quilt_ref_slot(op: dict[str, Any], path: str, value: dict[str, Any]) -> None:
    if "[" in path and path.endswith("]"):
        field, rest = path.split("[", 1)
        idx = int(rest[:-1])
        op[field][idx] = value
    else:
        op[path] = value


def prepare_plan(
    model: dict[str, Any] | None,
    operations: list[dict[str, Any]],
    *,
    inspection: dict[str, Any] | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Validate ``as_quilt`` declarations and resolve ``quilt_alias`` references before dispatch.

    - Cross-job ``quilt_alias`` references are verified Fail-Closed against the
      model's persisted ledger and saved inspection, then rewritten to native
      ``{"kind": "quilt", "id": <live_quilt_id>}``.
    - Same-plan ``quilt_alias`` references are rewritten to
      ``{"kind": "quilt_feature", "label": <producer_label>}`` (refusing
      same-plan ``surface_trim -> mirror`` per BUG-374).
    - ``as_quilt`` is stripped from the native-dispatched operation dicts and
      preserved in the returned ``quilt_alias_plan`` metadata for post-job
      ledger updates.
    """
    existing_ledger = ledger_of(model)
    has_any_alias_activity = bool(existing_ledger) or any(
        isinstance(op, dict)
        and (
            op.get("as_quilt") is not None
            or any(extract_alias_name(ref) is not None for _, ref in _iter_quilt_ref_slots(op))
        )
        for op in operations
    )
    if not has_any_alias_activity:
        return operations, {}

    resolved_insp = _inspection_for_model(model, inspection)
    rewritten: list[dict[str, Any]] = []
    declarations: list[dict[str, Any]] = []
    resolutions: list[dict[str, Any]] = []

    # Same-plan state: alias_name -> {label, op, index}
    same_plan_active: dict[str, dict[str, Any]] = {}
    same_plan_invalidated: dict[str, str] = {}
    # Map existing active alias names to their resolved quilt_id when needed for conflict checks
    existing_active_names = {
        name for name, entry in existing_ledger.items() if entry.get("status") == "active"
    }

    for index, raw_op in enumerate(operations):
        if not isinstance(raw_op, dict):
            rewritten.append(raw_op)
            continue
        op = copy.deepcopy(raw_op)
        kind = op.get("op")
        op_label = op.get("label") if isinstance(op.get("label"), str) else None

        # 1. Resolve all quilt_alias references in this operation BEFORE handling its as_quilt
        referenced_aliases_in_op: set[str] = set()
        for path, ref in _iter_quilt_ref_slots(op):
            alias_name = extract_alias_name(ref)
            if alias_name is None:
                continue
            problem = quilt_alias_reference_problem(ref)
            if problem:
                raise QuiltAliasError(
                    "QUILT_ALIAS_INVALID_NAME",
                    f"operations[{index}].{path}: {problem}",
                    alias=alias_name,
                )
            referenced_aliases_in_op.add(alias_name)
            if alias_name in same_plan_invalidated:
                raise QuiltAliasError(
                    "QUILT_ALIAS_INVALIDATED",
                    f"operations[{index}].{path}: quilt alias {alias_name!r} was invalidated "
                    f"earlier in this plan ({same_plan_invalidated[alias_name]})",
                    alias=alias_name,
                    status="invalidated",
                    reason=same_plan_invalidated[alias_name],
                )
            if alias_name in same_plan_active:
                producer = same_plan_active[alias_name]
                if kind == "mirror" and producer["op"] == "surface_trim":
                    raise QuiltAliasError(
                        "QUILT_ALIAS_SAME_PLAN_TRIM_MIRROR_UNSUPPORTED",
                        f"operations[{index}].{path}: cannot mirror same-plan surface_trim "
                        f"quilt alias {alias_name!r} in the same job (BUG-374); commit the "
                        "surface_trim job first, then mirror using quilt_alias in the next job",
                        alias=alias_name,
                        reason="same_plan_trim_mirror_unsupported",
                    )
                if not producer.get("label"):
                    raise QuiltAliasError(
                        "QUILT_ALIAS_UNRESOLVABLE_SAME_PLAN",
                        f"operations[{index}].{path}: same-plan producer of quilt alias "
                        f"{alias_name!r} has no feature label",
                        alias=alias_name,
                    )
                native_ref = {"kind": "quilt_feature", "label": producer["label"]}
                _set_quilt_ref_slot(op, path, native_ref)
                resolutions.append(
                    {
                        "op_index": index,
                        "op": kind,
                        "path": path,
                        "alias": alias_name,
                        "scope": "same_plan",
                        "resolved_ref": native_ref,
                    }
                )
            else:
                qid = resolve_alias(model, alias_name, inspection=resolved_insp)
                native_ref = {"kind": "quilt", "id": qid}
                _set_quilt_ref_slot(op, path, native_ref)
                resolutions.append(
                    {
                        "op_index": index,
                        "op": kind,
                        "path": path,
                        "alias": alias_name,
                        "scope": "cross_job",
                        "resolved_quilt_id": qid,
                        "resolved_ref": native_ref,
                    }
                )

        # 2. Track same-plan invalidations caused by delete_quilt / feature_state
        if kind == "delete_quilt":
            for alias_name in referenced_aliases_in_op:
                same_plan_active.pop(alias_name, None)
                same_plan_invalidated[alias_name] = "deleted_by_delete_quilt"
        elif kind == "feature_state" and op.get("action") in ("delete", "suppress"):
            targets = op.get("targets") or []
            target_labels = {t for t in targets if isinstance(t, str)}
            reason = (
                "deleted_by_feature_state"
                if op.get("action") == "delete"
                else "suppressed_by_feature_state"
            )
            for alias_name, info in list(same_plan_active.items()):
                if info.get("label") in target_labels:
                    same_plan_active.pop(alias_name, None)
                    same_plan_invalidated[alias_name] = reason
            for alias_name, entry in existing_ledger.items():
                if entry.get("status") == "active" and (
                    entry.get("source_label") in target_labels
                    or entry.get("last_label") in target_labels
                ):
                    same_plan_invalidated[alias_name] = reason

        # 3. Validate and extract optional as_quilt declaration
        as_quilt = op.pop("as_quilt", None)
        if as_quilt is not None:
            if not supports_as_quilt(op):
                raise QuiltAliasError(
                    "QUILT_ALIAS_UNSUPPORTED_OP",
                    f"operations[{index}]: op={kind!r} does not produce a quilt and cannot "
                    f"declare as_quilt={as_quilt!r}",
                    alias=str(as_quilt),
                )
            if not is_valid_alias_name(as_quilt):
                raise QuiltAliasError(
                    "QUILT_ALIAS_INVALID_NAME",
                    f"operations[{index}].as_quilt={as_quilt!r} must start with a lowercase "
                    "letter, contain only [a-z0-9_], and be at most 28 characters",
                    alias=str(as_quilt),
                )
            # Re-declaring an already-active alias is allowed ONLY when this op
            # modifies/merges that exact alias in place (e.g. trim/extend/round/merge).
            is_rebind_on_self = (
                kind in (IN_PLACE_QUILT_MODIFIER_OPS | {"quilt_merge"})
                and as_quilt in referenced_aliases_in_op
            )
            if (
                as_quilt in same_plan_active or as_quilt in existing_active_names
            ) and not is_rebind_on_self:
                raise QuiltAliasError(
                    "QUILT_ALIAS_CONFLICT",
                    f"operations[{index}].as_quilt={as_quilt!r} conflicts with an already-active "
                    "quilt alias; choose a distinct alias name or reference it on an in-place "
                    "modifier/merge operation",
                    alias=as_quilt,
                    reason="alias_already_active",
                )
            same_plan_invalidated.pop(as_quilt, None)
            same_plan_active[as_quilt] = {
                "label": op_label,
                "op": kind,
                "index": index,
            }
            declarations.append(
                {
                    "op_index": index,
                    "op": kind,
                    "label": op_label,
                    "as_quilt": as_quilt,
                }
            )

        rewritten.append(op)

    plan_meta = {
        "declarations": declarations,
        "resolutions": resolutions,
    }
    return rewritten, plan_meta


def _find_op_result_quilt(
    op_kind: str,
    op_result: dict[str, Any],
    feature_id: int | None,
    live_quilts: dict[int, dict[str, Any]] | None,
    aliases_map: dict[str, Any] | None = None,
    op_label: str | None = None,
) -> tuple[int | None, str | None, list[int] | None]:
    """Determine the surviving quilt_id for one committed operation strictly from native evidence.

    Returns ``(quilt_id, failure_reason, candidate_quilt_ids)``.
    Never guesses by bbox, area, or face count.
    """
    explicit_keys = (
        ("result_quilt_id", "kept_quilt_id", "quilt_id")
        if op_kind == "surface_trim"
        else ("result_quilt_id", "quilt_id")
        if op_kind in ("quilt_merge", "surface_extend")
        else ("quilt_id", "result_quilt_id")
    )
    explicit_id: int | None = None
    for key in explicit_keys:
        val = _int_id(op_result.get(key))
        if val is not None:
            explicit_id = val
            break

    # Fall back to result["aliases"][label]["quilt_id"] if op_result omitted it
    if explicit_id is None and isinstance(aliases_map, dict) and isinstance(op_label, str):
        a_entry = aliases_map.get(op_label)
        if isinstance(a_entry, dict):
            for key in ("result_quilt_id", "quilt_id"):
                val = _int_id(a_entry.get(key))
                if val is not None:
                    explicit_id = val
                    break

    if explicit_id is not None:
        if live_quilts is not None and explicit_id not in live_quilts:
            # Check if exact feature ownership uniquely re-tracks it after reload
            if feature_id is not None:
                owned = _quilts_owned_by_feature(live_quilts, feature_id)
                if len(owned) == 1:
                    return owned[0], None, None
                if len(owned) > 1:
                    return None, "ambiguous_quilt_ownership", owned
            return None, "quilt_not_found_after_reload", None
        return explicit_id, None, None

    # No explicit quilt_id in receipt: check exact feature_id ownership in inspection["quilts"]
    if feature_id is not None and live_quilts is not None:
        owned = _quilts_owned_by_feature(live_quilts, feature_id)
        if len(owned) == 1:
            return owned[0], None, None
        if len(owned) > 1:
            return None, "ambiguous_quilt_ownership", owned
        return None, "quilt_not_found_for_feature", None

    return None, "quilt_id_unavailable_in_receipt", None


def _invalidate_entry(
    entry: dict[str, Any],
    *,
    reason: str,
    revision: int,
    op_kind: str | None = None,
    feature_id: int | None = None,
    superseded_by_quilt_id: int | None = None,
    superseded_by_alias: str | None = None,
    ambiguous: bool = False,
    candidate_quilt_ids: list[int] | None = None,
) -> None:
    if _int_id(entry.get("quilt_id")) is not None:
        entry["previous_quilt_id"] = entry["quilt_id"]
    entry["status"] = "ambiguous" if ambiguous else "invalidated"
    entry["quilt_id"] = None
    entry["revision"] = revision
    entry["invalidation_reason"] = reason
    entry["invalidated_at_revision"] = revision
    entry["invalidated_by_op"] = op_kind
    entry["invalidated_by_feature_id"] = feature_id
    if superseded_by_quilt_id is not None:
        entry["superseded_by_quilt_id"] = superseded_by_quilt_id
    if superseded_by_alias is not None:
        entry["superseded_by_alias"] = superseded_by_alias
    if candidate_quilt_ids is not None:
        entry["candidate_quilt_ids"] = list(candidate_quilt_ids)


def _record_tracked_feature(entry: dict[str, Any], feature_id: int | None) -> None:
    if feature_id is None:
        return
    tracked = list(_tracked_feature_ids(entry))
    if feature_id not in tracked:
        tracked.append(feature_id)
    entry["tracked_feature_ids"] = sorted(tracked)


def reconcile_ledger(
    ledger: dict[str, dict[str, Any]],
    *,
    model_id: str,
    revision: int,
    inspection: dict[str, Any] | None,
) -> tuple[dict[str, dict[str, Any]], list[dict[str, Any]]]:
    """Reconcile every active alias in *ledger* against a reloaded ``inspection``.

    - If ``quilt_id`` is present in ``inspection["quilts"]`` and feature
      ownership does not contradict it -> advance ``revision`` and keep active.
    - If ``quilt_id`` is absent from ``inspection["quilts"]`` -> attempt exact
      unique re-tracking via ``last_feature_id`` (or ``source_feature_id``).
      - Exactly 1 matching quilt -> update ``quilt_id`` and record event.
      - >= 2 matching quilts -> mark ``ambiguous`` (Fail-Closed).
      - 0 matching quilts -> mark ``invalidated`` (Fail-Closed).
    - Never uses bounding box, area, face count, or list order.
    """
    updated = copy.deepcopy(ledger)
    events: list[dict[str, Any]] = []
    live_quilts = _live_quilts_index(inspection)

    for alias_name, entry in updated.items():
        if entry.get("status") != "active":
            continue
        if entry.get("model_id") != model_id:
            _invalidate_entry(
                entry,
                reason="model_id_mismatch_during_reconcile",
                revision=revision,
            )
            events.append(
                {"alias": alias_name, "event": "invalidated", "reason": "model_id_mismatch"}
            )
            continue

        qid = _int_id(entry.get("quilt_id"))
        if qid is None:
            _invalidate_entry(
                entry,
                reason="missing_quilt_id",
                revision=revision,
            )
            events.append(
                {"alias": alias_name, "event": "invalidated", "reason": "missing_quilt_id"}
            )
            continue

        if live_quilts is None:
            # No inspection quilts available (e.g. identity-only check): keep binding
            # only if revision did not move; otherwise cannot verify.
            if entry.get("revision") == revision:
                continue
            _invalidate_entry(
                entry,
                reason="inspection_unavailable_after_revision_change",
                revision=revision,
            )
            events.append(
                {
                    "alias": alias_name,
                    "event": "invalidated",
                    "reason": "inspection_unavailable_after_revision_change",
                }
            )
            continue

        tracked = _tracked_feature_ids(entry)
        preferred_fid = _int_id(entry.get("last_feature_id")) or _int_id(
            entry.get("source_feature_id")
        )

        if qid in live_quilts:
            quilt_fids = _quilt_feature_ids(live_quilts[qid])
            if not quilt_fids or not tracked or (quilt_fids & tracked):
                entry["revision"] = revision
                continue
            # Quilt ID was reused by an unrelated feature; try exact unique re-track
            candidates = _quilts_owned_by_feature(live_quilts, preferred_fid)
            if len(candidates) == 1:
                old_qid = qid
                entry["previous_quilt_id"] = old_qid
                entry["quilt_id"] = candidates[0]
                entry["revision"] = revision
                events.append(
                    {
                        "alias": alias_name,
                        "event": "rebound_after_reload",
                        "previous_quilt_id": old_qid,
                        "quilt_id": candidates[0],
                    }
                )
            elif len(candidates) > 1:
                _invalidate_entry(
                    entry,
                    reason="ambiguous_quilt_ownership_after_reload",
                    revision=revision,
                    ambiguous=True,
                    candidate_quilt_ids=candidates,
                )
                events.append(
                    {
                        "alias": alias_name,
                        "event": "ambiguous",
                        "candidate_quilt_ids": candidates,
                        "reason": "ambiguous_quilt_ownership_after_reload",
                    }
                )
            else:
                _invalidate_entry(
                    entry,
                    reason="quilt_ownership_lost_after_reload",
                    revision=revision,
                )
                events.append(
                    {
                        "alias": alias_name,
                        "event": "invalidated",
                        "reason": "quilt_ownership_lost_after_reload",
                    }
                )
        else:
            # Bound quilt_id disappeared from inspection["quilts"]; try exact feature ownership
            candidates = _quilts_owned_by_feature(live_quilts, preferred_fid)
            if len(candidates) == 1:
                old_qid = qid
                entry["previous_quilt_id"] = old_qid
                entry["quilt_id"] = candidates[0]
                entry["revision"] = revision
                events.append(
                    {
                        "alias": alias_name,
                        "event": "rebound_after_reload",
                        "previous_quilt_id": old_qid,
                        "quilt_id": candidates[0],
                    }
                )
            elif len(candidates) > 1:
                _invalidate_entry(
                    entry,
                    reason="ambiguous_quilt_ownership_after_reload",
                    revision=revision,
                    ambiguous=True,
                    candidate_quilt_ids=candidates,
                )
                events.append(
                    {
                        "alias": alias_name,
                        "event": "ambiguous",
                        "candidate_quilt_ids": candidates,
                        "reason": "ambiguous_quilt_ownership_after_reload",
                    }
                )
            else:
                _invalidate_entry(
                    entry,
                    reason="quilt_not_found_after_reload",
                    revision=revision,
                )
                events.append(
                    {
                        "alias": alias_name,
                        "event": "invalidated",
                        "reason": "quilt_not_found_after_reload",
                    }
                )

    return updated, events


def apply_job_result(
    model: dict[str, Any],
    operations: list[dict[str, Any]],
    result: dict[str, Any],
    *,
    quilt_alias_plan: dict[str, Any] | None = None,
    inspection: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Update ``model["quilt_aliases"]`` after a committed non-readonly job.

    Handles creation, in-place modification (``surface_trim``,
    ``surface_extend``, ``surface_round``), ``quilt_merge`` (consumption &
    supersession), ``mirror`` (preserve/invalidate source + bind mirror),
    ``delete_quilt``, ``feature_state`` (delete/suppress/resume), and final
    save-reload reconciliation against ``inspection["quilts"]``.
    """
    ledger = ledger_of(model)
    plan_decls = (
        quilt_alias_plan.get("declarations")
        if isinstance(quilt_alias_plan, dict)
        and isinstance(quilt_alias_plan.get("declarations"), list)
        else []
    )
    plan_resolutions = (
        quilt_alias_plan.get("resolutions")
        if isinstance(quilt_alias_plan, dict)
        and isinstance(quilt_alias_plan.get("resolutions"), list)
        else []
    )
    if not ledger and not plan_decls and not plan_resolutions:
        return {}

    model_id = str(model.get("model_id") or "")
    new_rev = int(model.get("revision") or 0)
    resolved_insp = _inspection_for_model(model, inspection)
    if resolved_insp is None and isinstance(result.get("inspection"), dict):
        resolved_insp = result["inspection"]
    live_quilts = _live_quilts_index(resolved_insp)
    aliases_map = result.get("aliases") if isinstance(result.get("aliases"), dict) else None

    decl_by_index: dict[int, str] = {}
    for item in plan_decls:
        if (
            isinstance(item, dict)
            and type(item.get("op_index")) is int
            and isinstance(item.get("as_quilt"), str)
        ):
            decl_by_index[item["op_index"]] = item["as_quilt"]

    resolutions_by_index: dict[int, list[dict[str, Any]]] = {}
    for item in plan_resolutions:
        if isinstance(item, dict) and type(item.get("op_index")) is int:
            resolutions_by_index.setdefault(item["op_index"], []).append(item)

    op_results = result.get("operations") if isinstance(result.get("operations"), list) else []
    events: list[dict[str, Any]] = []

    for pos, op_res in enumerate(op_results):
        if not isinstance(op_res, dict):
            continue
        if op_res.get("execution_status") not in (None, "succeeded"):
            continue
        if op_res.get("effect_status") not in (None, "committed"):
            continue
        op_index = op_res.get("index") if type(op_res.get("index")) is int else pos
        req_op = (
            operations[op_index]
            if 0 <= op_index < len(operations) and isinstance(operations[op_index], dict)
            else {}
        )
        op_kind = str(op_res.get("op") or req_op.get("op") or "")
        op_label = (
            op_res.get("label")
            if isinstance(op_res.get("label"), str)
            else req_op.get("label")
            if isinstance(req_op.get("label"), str)
            else None
        )
        fid = _int_id(op_res.get("feature_id"))
        if fid is None and isinstance(aliases_map, dict) and isinstance(op_label, str):
            a_entry = aliases_map.get(op_label)
            if isinstance(a_entry, dict):
                fid = _int_id(a_entry.get("feature_id"))

        declared_alias = decl_by_index.get(op_index)
        op_resolutions = resolutions_by_index.get(op_index, [])

        # Helper to find aliases targeted by a specific path or quilt_id
        def _aliases_for_path_or_qid(path_prefix: str, qid: int | None) -> list[str]:
            matched: set[str] = set()
            for r in op_resolutions:
                if r.get("path") == path_prefix or str(r.get("path") or "").startswith(
                    f"{path_prefix}["
                ):
                    if isinstance(r.get("alias"), str):
                        matched.add(r["alias"])
            if qid is not None:
                for name, entry in ledger.items():
                    if entry.get("status") == "active" and entry.get("quilt_id") == qid:
                        matched.add(name)
            return sorted(matched)

        # --- Case 1: In-place modifiers (surface_trim, surface_extend, surface_round) ---
        if op_kind in IN_PLACE_QUILT_MODIFIER_OPS:
            target_qid = _int_id(op_res.get("target_quilt_id"))
            if target_qid is None:
                for r in op_resolutions:
                    if (
                        r.get("path") in ("target", "quilt")
                        and _int_id(r.get("resolved_quilt_id")) is not None
                    ):
                        target_qid = r["resolved_quilt_id"]
                        break
            target_path = "quilt" if op_kind == "surface_extend" else "target"
            affected_aliases = _aliases_for_path_or_qid(target_path, target_qid)
            surviving_qid, fail_reason, cands = _find_op_result_quilt(
                op_kind, op_res, fid, live_quilts, aliases_map, op_label
            )
            for name in affected_aliases:
                entry = ledger.get(name)
                if entry is None or entry.get("status") != "active":
                    continue
                if surviving_qid is not None:
                    if entry.get("quilt_id") != surviving_qid:
                        entry["previous_quilt_id"] = entry.get("quilt_id")
                    entry["quilt_id"] = surviving_qid
                    entry["revision"] = new_rev
                    entry["last_op"] = op_kind
                    entry["last_label"] = op_label
                    entry["last_feature_id"] = fid
                    _record_tracked_feature(entry, fid)
                    events.append(
                        {
                            "alias": name,
                            "event": "updated",
                            "op": op_kind,
                            "quilt_id": surviving_qid,
                        }
                    )
                else:
                    reason = fail_reason or f"{op_kind}_result_quilt_missing"
                    _invalidate_entry(
                        entry,
                        reason=reason,
                        revision=new_rev,
                        op_kind=op_kind,
                        feature_id=fid,
                        ambiguous=(reason == "ambiguous_quilt_ownership"),
                        candidate_quilt_ids=cands,
                    )
                    events.append(
                        {"alias": name, "event": entry["status"], "op": op_kind, "reason": reason}
                    )

            if declared_alias is not None:
                if surviving_qid is not None:
                    prior = ledger.get(declared_alias)
                    created_rev = (
                        int(prior["created_at_revision"])
                        if isinstance(prior, dict) and type(prior.get("created_at_revision")) is int
                        else new_rev
                    )
                    quilt_owned_fids = (
                        _quilt_feature_ids(live_quilts[surviving_qid])
                        if live_quilts is not None and surviving_qid in live_quilts
                        else set()
                    )
                    tracked_ids = sorted(
                        (_tracked_feature_ids(prior) if isinstance(prior, dict) else set())
                        | quilt_owned_fids
                        | ({fid} if fid is not None else set())
                    )
                    ledger[declared_alias] = {
                        "alias": declared_alias,
                        "status": "active",
                        "model_id": model_id,
                        "revision": new_rev,
                        "created_at_revision": created_rev,
                        "source_op": op_kind,
                        "source_label": op_label,
                        "source_feature_id": fid,
                        "last_op": op_kind,
                        "last_label": op_label,
                        "last_feature_id": fid,
                        "tracked_feature_ids": tracked_ids,
                        "quilt_id": surviving_qid,
                        "invalidation_reason": None,
                    }
                    events.append(
                        {
                            "alias": declared_alias,
                            "event": "bound",
                            "op": op_kind,
                            "quilt_id": surviving_qid,
                        }
                    )
                else:
                    reason = fail_reason or f"{op_kind}_result_quilt_missing"
                    ledger[declared_alias] = {
                        "alias": declared_alias,
                        "status": "ambiguous"
                        if reason == "ambiguous_quilt_ownership"
                        else "invalidated",
                        "model_id": model_id,
                        "revision": new_rev,
                        "created_at_revision": new_rev,
                        "source_op": op_kind,
                        "source_label": op_label,
                        "source_feature_id": fid,
                        "last_op": op_kind,
                        "last_label": op_label,
                        "last_feature_id": fid,
                        "tracked_feature_ids": [fid] if fid is not None else [],
                        "quilt_id": None,
                        "invalidation_reason": reason,
                        "invalidated_at_revision": new_rev,
                        "invalidated_by_op": op_kind,
                        "invalidated_by_feature_id": fid,
                        **({"candidate_quilt_ids": cands} if cands is not None else {}),
                    }
                    events.append(
                        {
                            "alias": declared_alias,
                            "event": ledger[declared_alias]["status"],
                            "op": op_kind,
                            "reason": reason,
                        }
                    )
            continue

        # --- Case 2: quilt_merge ---
        if op_kind == "quilt_merge":
            result_qid, fail_reason, cands = _find_op_result_quilt(
                op_kind, op_res, fid, live_quilts, aliases_map, op_label
            )
            consumed_raw = op_res.get("consumed_quilt_ids")
            consumed_qids = (
                {q for q in consumed_raw if _int_id(q) is not None}
                if isinstance(consumed_raw, list)
                else set()
            )
            inputs_block = op_res.get("inputs") if isinstance(op_res.get("inputs"), dict) else {}
            target_qid = _int_id(inputs_block.get("target_quilt_id"))
            tool_qid = _int_id(inputs_block.get("tool_quilt_id"))
            input_qids = {q for q in (target_qid, tool_qid) if q is not None}

            for name, entry in ledger.items():
                if entry.get("status") != "active":
                    continue
                eqid = _int_id(entry.get("quilt_id"))
                if eqid is None:
                    continue
                if eqid in consumed_qids and eqid != result_qid:
                    _invalidate_entry(
                        entry,
                        reason="consumed_by_merge",
                        revision=new_rev,
                        op_kind=op_kind,
                        feature_id=fid,
                        superseded_by_quilt_id=result_qid,
                        superseded_by_alias=declared_alias,
                    )
                    events.append(
                        {
                            "alias": name,
                            "event": "invalidated",
                            "op": op_kind,
                            "reason": "consumed_by_merge",
                            "superseded_by_quilt_id": result_qid,
                        }
                    )
                elif result_qid is not None and eqid == result_qid:
                    entry["revision"] = new_rev
                    entry["last_op"] = op_kind
                    entry["last_label"] = op_label
                    entry["last_feature_id"] = fid
                    _record_tracked_feature(entry, fid)
                    events.append(
                        {"alias": name, "event": "updated", "op": op_kind, "quilt_id": result_qid}
                    )
                elif eqid in input_qids and (result_qid is None or eqid != result_qid):
                    _invalidate_entry(
                        entry,
                        reason="consumed_by_merge",
                        revision=new_rev,
                        op_kind=op_kind,
                        feature_id=fid,
                        superseded_by_quilt_id=result_qid,
                        superseded_by_alias=declared_alias,
                    )
                    events.append(
                        {
                            "alias": name,
                            "event": "invalidated",
                            "op": op_kind,
                            "reason": "consumed_by_merge",
                            "superseded_by_quilt_id": result_qid,
                        }
                    )

            if declared_alias is not None:
                if result_qid is not None:
                    quilt_owned_fids = (
                        _quilt_feature_ids(live_quilts[result_qid])
                        if live_quilts is not None and result_qid in live_quilts
                        else set()
                    )
                    ledger[declared_alias] = {
                        "alias": declared_alias,
                        "status": "active",
                        "model_id": model_id,
                        "revision": new_rev,
                        "created_at_revision": new_rev,
                        "source_op": op_kind,
                        "source_label": op_label,
                        "source_feature_id": fid,
                        "last_op": op_kind,
                        "last_label": op_label,
                        "last_feature_id": fid,
                        "tracked_feature_ids": sorted(
                            quilt_owned_fids | ({fid} if fid is not None else set())
                        ),
                        "quilt_id": result_qid,
                        "invalidation_reason": None,
                    }
                    events.append(
                        {
                            "alias": declared_alias,
                            "event": "bound",
                            "op": op_kind,
                            "quilt_id": result_qid,
                        }
                    )
                else:
                    reason = fail_reason or "merge_result_quilt_missing"
                    ledger[declared_alias] = {
                        "alias": declared_alias,
                        "status": "ambiguous"
                        if reason == "ambiguous_quilt_ownership"
                        else "invalidated",
                        "model_id": model_id,
                        "revision": new_rev,
                        "created_at_revision": new_rev,
                        "source_op": op_kind,
                        "source_label": op_label,
                        "source_feature_id": fid,
                        "last_op": op_kind,
                        "last_label": op_label,
                        "last_feature_id": fid,
                        "tracked_feature_ids": [fid] if fid is not None else [],
                        "quilt_id": None,
                        "invalidation_reason": reason,
                        "invalidated_at_revision": new_rev,
                        "invalidated_by_op": op_kind,
                        "invalidated_by_feature_id": fid,
                        **({"candidate_quilt_ids": cands} if cands is not None else {}),
                    }
                    events.append(
                        {
                            "alias": declared_alias,
                            "event": ledger[declared_alias]["status"],
                            "op": op_kind,
                            "reason": reason,
                        }
                    )
            continue

        # --- Case 3: mirror ---
        if op_kind == "mirror":
            keep_original = req_op.get("keep_original", True) is not False
            if not keep_original:
                source_aliases = _aliases_for_path_or_qid("references", None)
                for name in source_aliases:
                    entry = ledger.get(name)
                    if entry is not None and entry.get("status") == "active":
                        eqid = _int_id(entry.get("quilt_id"))
                        if live_quilts is None or (eqid is not None and eqid not in live_quilts):
                            _invalidate_entry(
                                entry,
                                reason="removed_by_mirror_without_keep_original",
                                revision=new_rev,
                                op_kind=op_kind,
                                feature_id=fid,
                            )
                            events.append(
                                {
                                    "alias": name,
                                    "event": "invalidated",
                                    "op": op_kind,
                                    "reason": "removed_by_mirror_without_keep_original",
                                }
                            )
            if declared_alias is not None:
                mirrored_qid, fail_reason, cands = _find_op_result_quilt(
                    op_kind, op_res, fid, live_quilts, aliases_map, op_label
                )
                if mirrored_qid is not None:
                    ledger[declared_alias] = {
                        "alias": declared_alias,
                        "status": "active",
                        "model_id": model_id,
                        "revision": new_rev,
                        "created_at_revision": new_rev,
                        "source_op": op_kind,
                        "source_label": op_label,
                        "source_feature_id": fid,
                        "last_op": op_kind,
                        "last_label": op_label,
                        "last_feature_id": fid,
                        "tracked_feature_ids": [fid] if fid is not None else [],
                        "quilt_id": mirrored_qid,
                        "invalidation_reason": None,
                    }
                    events.append(
                        {
                            "alias": declared_alias,
                            "event": "bound",
                            "op": op_kind,
                            "quilt_id": mirrored_qid,
                        }
                    )
                else:
                    reason = fail_reason or "mirror_quilt_not_found"
                    ledger[declared_alias] = {
                        "alias": declared_alias,
                        "status": "ambiguous"
                        if reason == "ambiguous_quilt_ownership"
                        else "invalidated",
                        "model_id": model_id,
                        "revision": new_rev,
                        "created_at_revision": new_rev,
                        "source_op": op_kind,
                        "source_label": op_label,
                        "source_feature_id": fid,
                        "last_op": op_kind,
                        "last_label": op_label,
                        "last_feature_id": fid,
                        "tracked_feature_ids": [fid] if fid is not None else [],
                        "quilt_id": None,
                        "invalidation_reason": reason,
                        "invalidated_at_revision": new_rev,
                        "invalidated_by_op": op_kind,
                        "invalidated_by_feature_id": fid,
                        **({"candidate_quilt_ids": cands} if cands is not None else {}),
                    }
                    events.append(
                        {
                            "alias": declared_alias,
                            "event": ledger[declared_alias]["status"],
                            "op": op_kind,
                            "reason": reason,
                        }
                    )
            continue

        # --- Case 4: delete_quilt ---
        if op_kind == "delete_quilt":
            target_qid = _int_id(op_res.get("target_quilt_id"))
            if target_qid is None:
                for r in op_resolutions:
                    if (
                        r.get("path") == "reference"
                        and _int_id(r.get("resolved_quilt_id")) is not None
                    ):
                        target_qid = r["resolved_quilt_id"]
                        break
            for name in _aliases_for_path_or_qid("reference", target_qid):
                entry = ledger.get(name)
                if entry is not None and entry.get("status") == "active":
                    _invalidate_entry(
                        entry,
                        reason="deleted_by_delete_quilt",
                        revision=new_rev,
                        op_kind=op_kind,
                        feature_id=fid,
                    )
                    events.append(
                        {
                            "alias": name,
                            "event": "invalidated",
                            "op": op_kind,
                            "reason": "deleted_by_delete_quilt",
                        }
                    )
            continue

        # --- Case 5: feature_state (delete / suppress / resume) ---
        if op_kind == "feature_state":
            action = str(op_res.get("action") or req_op.get("action") or "")
            affected_fids: set[int] = set()
            affected_labels: set[str] = set()
            for item in op_res.get("targets") or []:
                if isinstance(item, dict):
                    tfid = _int_id(item.get("feature_id"))
                    if tfid is not None:
                        affected_fids.add(tfid)
                    if isinstance(item.get("label"), str):
                        affected_labels.add(item["label"])
                elif _int_id(item) is not None:
                    affected_fids.add(item)
                elif isinstance(item, str):
                    affected_labels.add(item)
            for raw_target in req_op.get("targets") or []:
                if _int_id(raw_target) is not None:
                    affected_fids.add(raw_target)
                elif isinstance(raw_target, str):
                    affected_labels.add(raw_target)

            if action in ("delete", "suppress"):
                reason = (
                    "deleted_by_feature_state"
                    if action == "delete"
                    else "suppressed_by_feature_state"
                )
                for name, entry in ledger.items():
                    if entry.get("status") != "active":
                        continue
                    tracked = _tracked_feature_ids(entry)
                    labels = {
                        lbl
                        for lbl in (entry.get("source_label"), entry.get("last_label"))
                        if isinstance(lbl, str)
                    }
                    if (tracked & affected_fids) or (labels & affected_labels):
                        _invalidate_entry(
                            entry,
                            reason=reason,
                            revision=new_rev,
                            op_kind=op_kind,
                        )
                        events.append(
                            {"alias": name, "event": "invalidated", "op": op_kind, "reason": reason}
                        )
            elif action == "resume":
                for name, entry in ledger.items():
                    if (
                        entry.get("status") != "invalidated"
                        or entry.get("invalidation_reason") != "suppressed_by_feature_state"
                    ):
                        continue
                    tracked = _tracked_feature_ids(entry)
                    labels = {
                        lbl
                        for lbl in (entry.get("source_label"), entry.get("last_label"))
                        if isinstance(lbl, str)
                    }
                    if not ((tracked & affected_fids) or (labels & affected_labels)):
                        continue
                    preferred_fid = _int_id(entry.get("last_feature_id")) or _int_id(
                        entry.get("source_feature_id")
                    )
                    cands = _quilts_owned_by_feature(live_quilts, preferred_fid)
                    if len(cands) == 1:
                        entry["status"] = "active"
                        entry["quilt_id"] = cands[0]
                        entry["revision"] = new_rev
                        entry["invalidation_reason"] = None
                        entry["invalidated_at_revision"] = None
                        entry["invalidated_by_op"] = None
                        events.append(
                            {"alias": name, "event": "resumed", "op": op_kind, "quilt_id": cands[0]}
                        )
                    elif len(cands) > 1:
                        _invalidate_entry(
                            entry,
                            reason="ambiguous_quilt_ownership_after_resume",
                            revision=new_rev,
                            op_kind=op_kind,
                            ambiguous=True,
                            candidate_quilt_ids=cands,
                        )
                        events.append(
                            {
                                "alias": name,
                                "event": "ambiguous",
                                "op": op_kind,
                                "candidate_quilt_ids": cands,
                            }
                        )
            continue

        # --- Case 6: New quilt-producing ops (surface_loft, surface_fill, extrude/revolve/sweep surface, etc.) ---
        if declared_alias is not None:
            created_qid, fail_reason, cands = _find_op_result_quilt(
                op_kind, op_res, fid, live_quilts, aliases_map, op_label
            )
            if created_qid is not None:
                ledger[declared_alias] = {
                    "alias": declared_alias,
                    "status": "active",
                    "model_id": model_id,
                    "revision": new_rev,
                    "created_at_revision": new_rev,
                    "source_op": op_kind,
                    "source_label": op_label,
                    "source_feature_id": fid,
                    "last_op": op_kind,
                    "last_label": op_label,
                    "last_feature_id": fid,
                    "tracked_feature_ids": [fid] if fid is not None else [],
                    "quilt_id": created_qid,
                    "invalidation_reason": None,
                }
                events.append(
                    {
                        "alias": declared_alias,
                        "event": "bound",
                        "op": op_kind,
                        "quilt_id": created_qid,
                    }
                )
            else:
                reason = fail_reason or "quilt_not_found_after_creation"
                ledger[declared_alias] = {
                    "alias": declared_alias,
                    "status": "ambiguous"
                    if reason == "ambiguous_quilt_ownership"
                    else "invalidated",
                    "model_id": model_id,
                    "revision": new_rev,
                    "created_at_revision": new_rev,
                    "source_op": op_kind,
                    "source_label": op_label,
                    "source_feature_id": fid,
                    "last_op": op_kind,
                    "last_label": op_label,
                    "last_feature_id": fid,
                    "tracked_feature_ids": [fid] if fid is not None else [],
                    "quilt_id": None,
                    "invalidation_reason": reason,
                    "invalidated_at_revision": new_rev,
                    "invalidated_by_op": op_kind,
                    "invalidated_by_feature_id": fid,
                    **({"candidate_quilt_ids": cands} if cands is not None else {}),
                }
                events.append(
                    {
                        "alias": declared_alias,
                        "event": ledger[declared_alias]["status"],
                        "op": op_kind,
                        "reason": reason,
                    }
                )

    # Final save-reload reconciliation pass over all active aliases
    reconciled, reconcile_events = reconcile_ledger(
        ledger,
        model_id=model_id,
        revision=new_rev,
        inspection=resolved_insp,
    )
    events.extend(reconcile_events)

    if reconciled:
        model[QUILT_ALIASES_KEY] = reconciled
        result["quilt_aliases"] = {
            name: {
                "status": entry.get("status"),
                "quilt_id": entry.get("quilt_id"),
                "revision": entry.get("revision"),
                "source_feature_id": entry.get("source_feature_id"),
                "source_label": entry.get("source_label"),
                **(
                    {"invalidation_reason": entry["invalidation_reason"]}
                    if entry.get("invalidation_reason")
                    else {}
                ),
                **(
                    {"candidate_quilt_ids": entry["candidate_quilt_ids"]}
                    if entry.get("candidate_quilt_ids")
                    else {}
                ),
            }
            for name, entry in reconciled.items()
        }
        if events:
            result["quilt_alias_events"] = events
    return reconciled


def reconcile_model_quilt_aliases(
    model: dict[str, Any],
    *,
    inspection: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Reconcile ``model["quilt_aliases"]`` in place after recovery or save-reload."""
    ledger = ledger_of(model)
    if not ledger:
        return []
    model_id = str(model.get("model_id") or "")
    revision = int(model.get("revision") or 0)
    resolved_insp = _inspection_for_model(model, inspection)
    reconciled, events = reconcile_ledger(
        ledger,
        model_id=model_id,
        revision=revision,
        inspection=resolved_insp,
    )
    model[QUILT_ALIASES_KEY] = reconciled
    return events


def active_aliases_by_quilt_id(model: dict[str, Any] | None) -> dict[int, list[str]]:
    """Map surviving ``quilt_id -> sorted list of active alias names`` for inspection projection."""
    by_qid: dict[int, list[str]] = {}
    if not isinstance(model, dict):
        return by_qid
    current_rev = model.get("revision")
    model_id = model.get("model_id")
    for name, entry in ledger_of(model).items():
        if entry.get("status") != "active":
            continue
        if isinstance(model_id, str) and entry.get("model_id") != model_id:
            continue
        if isinstance(current_rev, int) and entry.get("revision") != current_rev:
            continue
        qid = _int_id(entry.get("quilt_id"))
        if qid is not None:
            by_qid.setdefault(qid, []).append(name)
    for names in by_qid.values():
        names.sort()
    return by_qid
