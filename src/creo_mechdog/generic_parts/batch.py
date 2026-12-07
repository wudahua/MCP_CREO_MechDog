"""Mass-properties batch helpers and small query utilities.

Moved verbatim out of :mod:`creo_mechdog.generic_bridge` (DEV-118)."""

from __future__ import annotations

from creo_mechdog import component_changes, model_registry

#: FEAT-073: one call may read this many models. Each model still gets its own
#: read-only job on the single Toolkit channel, so the bound is about the
#: caller's wait, not about native concurrency.
MASS_PROPERTIES_BATCH_LIMIT = 16


MASS_PROPERTIES_BATCH_BUDGET_SECONDS = 180.0


MASS_PROPERTIES_BATCH_MIN_BUDGET_SECONDS = 10.0


MASS_PROPERTIES_BATCH_MAX_BUDGET_SECONDS = 600.0


#: Below this much remaining budget a new item is not started: a mass query that
#: is cut off mid-flight would leave the channel busy for the next caller.
MASS_PROPERTIES_BATCH_MIN_ITEM_SECONDS = 5.0


def _batch_failure(
    model_id: str, kind: str, error: Exception, blocking_job_id: str | None = None
) -> dict:
    return {
        "model_id": model_id,
        "status": "failed",
        "error_kind": kind,
        "error": str(error),
        "blocking_job_id": blocking_job_id,
    }


def _batch_model_ids(value: object) -> list[str]:
    if not isinstance(value, (list, tuple)):
        raise ValueError("model_ids must be a list of model_id strings")
    if not value:
        raise ValueError("model_ids needs at least one model_id")
    if len(value) > MASS_PROPERTIES_BATCH_LIMIT:
        raise ValueError(
            f"model_ids accepts at most {MASS_PROPERTIES_BATCH_LIMIT} models per call; "
            "split the request and query the remainder in a second call"
        )
    ids: list[str] = []
    seen: set[str] = set()
    for index, item in enumerate(value):
        if not isinstance(item, str) or not item:
            raise ValueError(f"model_ids[{index}] must be a non-empty model_id string")
        if item in seen:
            raise ValueError(
                f"model_ids repeats {item}; one receipt per model keeps the batch unambiguous"
            )
        seen.add(item)
        ids.append(item)
    return ids


def _batch_budget(value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("time_budget_seconds must be a number")
    budget = float(value)
    if not (
        MASS_PROPERTIES_BATCH_MIN_BUDGET_SECONDS
        <= budget
        <= MASS_PROPERTIES_BATCH_MAX_BUDGET_SECONDS
    ):
        raise ValueError(
            "time_budget_seconds must be "
            f"{MASS_PROPERTIES_BATCH_MIN_BUDGET_SECONDS:.0f}–"
            f"{MASS_PROPERTIES_BATCH_MAX_BUDGET_SECONDS:.0f}"
        )
    return budget


def _edge_nearest_reference(ref: object, index: int) -> dict:
    """Lift a bare edge id or {"id": n} to {kind:'edge',id:n}; refuse the rest.

    submit() validates the operation strictly, but it only sees what this entry
    hands it: rewriting {kind:'surface',id:7} or a fractional id into an edge
    reference here would make the job measure a different edge than the caller
    named (FEAT-096/097 interface review).
    """
    label = f"edges[{index}]"
    if isinstance(ref, bool) or not isinstance(ref, (int, dict)):
        raise ValueError(f"edge_nearest {label} must be {{kind:'edge',id:N}}")
    if isinstance(ref, int):
        ref = {"id": ref}
    if ref.get("kind", "edge") != "edge" or "id" not in ref or set(ref) - {"kind", "id"}:
        raise ValueError(f"edge_nearest {label} must be {{kind:'edge',id:N}}")
    value = ref["id"]
    if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= 2147483647:
        raise ValueError(f"edge_nearest {label}.id must be a nonnegative 32-bit integer")
    return {"kind": "edge", "id": value}


def _request_view(model: dict) -> dict:
    """The model form sent to the native executor: references over payloads.

    A record with a controlled reference drops its inline payload (native
    resolves the reference); a legacy inline record keeps it, so an empty
    ``aliases`` object always reaches the executor as an object (BUG-077).
    """
    view = dict(model)
    for key in model_registry.DETAIL_KEYS:
        if f"{key}_ref" in view:
            view.pop(key, None)
    return view


def _checkpoint_present(request: dict) -> bool | None:
    """Whether the request's target already had a saved checkpoint.

    ``None`` means the request view did not carry ``part_file`` (legacy job):
    the caller must not read that absence as "no checkpoint".
    """
    model = request.get("model")
    if not isinstance(model, dict):
        return None
    if request.get("new"):
        return False
    if "part_file" in model:
        return bool(model.get("part_file"))
    return None


def _component_summary(
    request: dict,
    manifest: dict,
    result: dict | None,
    worker_started: bool,
    result_aliases: dict | None,
    result_inspection: dict | None,
    prior_state: dict,
) -> dict | None:
    """Build the summary from the pre-job snapshot plus native evidence.

    Returns None (no component_changes key at all) when the request targeted
    no component. A pre-job snapshot read failure is raised only when the
    summary status would actually use the prior state (committed net diff,
    rolled-back label resolution); statuses that never read the prior state
    (busy rejection, preflight refusal, unknown outcome) keep their original
    semantics instead of being masked as unavailable.
    """
    targeted = [op for op in request["operations"] if op.get("op") in component_changes.CHANGE_OPS]
    if not targeted:
        return None
    if prior_state.get("error") is not None:
        uses_prior = manifest["status"] == "succeeded" or (
            isinstance(result, dict) and result.get("rollback_succeeded") is True
        )
        if uses_prior:
            raise prior_state["error"]
    return component_changes.summarize(
        request["operations"],
        job_status=manifest["status"],
        rollback=result,
        executed=worker_started,
        is_new_model=bool(request.get("new")),
        checkpoint_present=_checkpoint_present(request),
        prior_aliases=prior_state.get("aliases"),
        prior_inspection=prior_state.get("inspection"),
        result_aliases=result_aliases,
        result_inspection=result_inspection,
    )
