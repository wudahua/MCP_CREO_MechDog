"""FEAT-122: recoverable archiving of superseded managed models.

An archive flag lives next to the runtime status and the geometry revision,
never inside them: a saved healthy model keeps its status, revision, file and
digest while the default list hides it. Any model still referenced by an
existing assembly keeps resolving by its stable ``model_id``; new selection of
an archived model is refused with the restore entry point instead of silently
resurrecting a retired version.

Archive and restore are idempotent and serialized by the shared Toolkit lock.
They refuse an active job, a pending recovery or an unknown runtime state, and
never change revision or file bytes, so the record and its recovery evidence
stay intact on every conflict.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from creo_mechdog import bridge, model_registry

#: A record written before this feature simply omits the flag and stays visible.
ARCHIVE_FIELD = "archived"
ARCHIVE_HISTORY_LIMIT = 10
REASON_LIMIT = 200
_DIGEST = re.compile(r"[a-f0-9]{64}\Z")

BLOCKED_STATUSES = frozenset({"unknown", "recovering", "registry_entry_unreadable"})


def model_directory(model_id: str, models_root: Path | None = None) -> Path:
    if not isinstance(model_id, str) or not bridge.JOB_ID.fullmatch(model_id):
        raise ValueError("Invalid model_id")
    root = Path(models_root) if models_root is not None else bridge.ROOT / "models"
    directory = root / model_id
    if directory.is_symlink() or directory.is_junction():
        raise ValueError("Model directories cannot be links")
    return directory


def is_archived(model: dict) -> bool:
    value = model.get(ARCHIVE_FIELD)
    return value is True


def archived_component_problem(operation: dict, source: dict, aliases: dict | None) -> str | None:
    """FEAT-122: refuse only a *new* occurrence of an archived component.

    Existing assemblies must keep reloading their bound components even after a
    model is archived. A label that already names the same ``source_model_id``
    is such a reload; any other label is a new selection and gets the restore
    entry point instead of a silently resurrected retired revision.
    """
    if operation.get("op") != "assemble_component" or source.get("archived") is not True:
        return None
    bound = aliases.get(operation.get("label")) if isinstance(aliases, dict) else None
    if isinstance(bound, dict) and bound.get("source_model_id") == operation.get("source_model_id"):
        return None
    return (
        f"Model {operation.get('source_model_id')} "
        f"({source.get('model_name') or 'unnamed'}) is archived and cannot be added as a new "
        "component. Restore it with creo_set_model_archived("
        f"model_id='{operation.get('source_model_id')}', archived=False), or select an active "
        "model. Components already referenced by this assembly keep working."
    )


def _reason(value: Any) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError("reason must be a string")
    text = value.strip()
    if len(text) > REASON_LIMIT:
        raise ValueError(f"reason must be at most {REASON_LIMIT} characters")
    return text or None


def _conflict(model: dict, archived: bool) -> None:
    if model.get("recovery_pending"):
        raise ValueError(
            "Model has a pending recovery; finish or abandon it with creo_reconcile_model "
            "before archiving or restoring"
        )
    if model.get("pending_job"):
        raise ValueError(
            "Model has a pending job; poll creo_get_job until it is terminal before archiving "
            "or restoring"
        )
    status = model.get("status")
    if status in BLOCKED_STATUSES:
        raise ValueError(
            f"Model status {status!r} is not verified; reconcile it before archiving or restoring"
        )
    # BUG-279 (P3-5): allow archiving failed models (e.g. revision=0 failed creates)
    # so they can be hidden from creo_list_models without requiring a saved native file.
    if archived and status not in ("ready", "failed"):
        raise ValueError(
            f"Only saved ready or failed models can be archived; {model.get('model_id')} is {status!r}"
        )
    if archived and status == "ready":
        part_file = model.get("part_file")
        digest = model.get("part_sha256")
        if (
            not isinstance(part_file, str)
            or not part_file
            or not isinstance(digest, str)
            or not _DIGEST.fullmatch(digest)
            or not Path(part_file).is_file()
        ):
            raise ValueError(
                "Only a model with a verified saved native file can be archived; inspect or "
                "re-save it first"
            )


def set_archived(
    model_id: str,
    archived: bool = True,
    *,
    expected_revision: int | None = None,
    reason: str | None = None,
    models_root: Path | None = None,
) -> dict[str, Any]:
    """Archive or restore one managed model by its stable model_id.

    The call is idempotent: asking for the state a model already has returns
    ``changed=false`` with the same revision. A real change checks
    ``expected_revision`` first and refuses atomically on mismatch, so a stale
    tab cannot hide or publish a newer revision.
    """
    if type(archived) is not bool:
        raise ValueError("archived must be true or false")
    if expected_revision is not None and (
        type(expected_revision) is not int or expected_revision < 1
    ):
        raise ValueError("expected_revision must be a positive integer")
    reason_text = _reason(reason)
    directory = model_directory(model_id, models_root)
    with bridge.toolkit_lock(
        operation="archive_model" if archived else "restore_model", model_id=model_id
    ):
        model = model_registry.read_control(directory)
        current = is_archived(model)
        revision = model.get("revision")
        if current == archived:
            return {
                "model_id": model_id,
                "model_name": model.get("model_name"),
                "model_type": model.get("model_type"),
                "archived": current,
                "changed": False,
                "revision": revision,
                "status": model.get("status"),
                "archived_at": model.get("archived_at"),
                "restored_at": model.get("restored_at"),
                "message": (
                    "Model is already archived; nothing changed"
                    if current
                    else "Model is not archived; nothing changed"
                ),
                "restore": (
                    f"creo_set_model_archived(model_id='{model_id}', archived=False)"
                    if current
                    else None
                ),
            }
        _conflict(model, archived)
        if expected_revision is not None and expected_revision != revision:
            raise ValueError(
                f"Stale expected_revision={expected_revision}; the model is at revision "
                f"{revision}. Re-inspect it, then repeat the request with the current revision."
            )
        at = bridge.now()
        model[ARCHIVE_FIELD] = archived
        if archived:
            model["archived_at"] = at
            model["archive_reason"] = reason_text
            model.pop("restored_at", None)
        else:
            model["restored_at"] = at
        history = model.get("archive_history")
        if not isinstance(history, list):
            history = []
        history.append(
            {
                "action": "archive" if archived else "restore",
                "at": at,
                "revision": revision,
                "reason": reason_text,
            }
        )
        model["archive_history"] = history[-ARCHIVE_HISTORY_LIMIT:]
        # write_model splits detail payloads and writes durably; it never touches
        # revision, status, part_file or part_sha256.
        model_registry.write_model(directory, model)
        return {
            "model_id": model_id,
            "model_name": model.get("model_name"),
            "model_type": model.get("model_type"),
            "archived": archived,
            "changed": True,
            "revision": revision,
            "status": model.get("status"),
            "archived_at": model.get("archived_at"),
            "restored_at": model.get("restored_at"),
            "archive_reason": model.get("archive_reason"),
            "message": (
                "Model archived; the default list hides it while its model_id, revision and "
                "saved file stay unchanged"
                if archived
                else "Model restored; it is visible in the default list again at the same revision"
            ),
            "restore": (
                f"creo_set_model_archived(model_id='{model_id}', archived=False)"
                if archived
                else None
            ),
        }
