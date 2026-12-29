"""Component business-label identity projection (FEAT-023/008, T09A).

The native assembly inspection names every component by its physical copy
model name ("c_<token>_<n>"). That name is a uniqueness device of the
assemble_component copy step, not a business identity, and callers must not
have to guess it. This module projects the managed alias bindings onto the
component records at QUERY time so the business label and the
source_model_id/source_revision ride next to the record they describe.

Association key (fixed): the owning MODEL IDENTITY (the registry model_id of
the model whose inspection lists the component) plus the native component
feature_id. Labels are never identity: the same label can exist in different
models, and a removed-and-reinserted component keeps its label but gets a new
feature_id. Joins therefore happen strictly inside one model identity and
strictly by feature_id; a binding can never attach to a record of another
model or to a newer reinserted record.

Expression rules:

* exactly one component binding on a record -> label/source_model_id/
  source_revision mirror that binding and label_state is "single", and
  source_model_name resolves the source part's model_name from its managed
  control record (BUG-412; None when unreadable);
* several bindings on the same feature_id (multi-label) -> label and the
  singular source_* fields are null, label_state is "multi" and every binding
  stays visible in "bindings";
* no binding (older results, adopted assemblies) -> label_state is
  "unlabeled" and the derived fields stay null;
* a component binding whose feature_id is not among the current component
  records is a deleted identity: it is reported in "deleted_identities" and
  never merged onto a current record, so an old reference cannot mispoint at
  a newer component.

A binding is a real component binding when the alias entry records
op="assemble_component" (the native remember always stamps the op) or its
feature_id is one of the current component ids, the same rule
component_changes uses. Generic feature aliases (sketch, extrude, ...) are
never listed.

The projection never mutates the inspection or alias payloads and never
invents labels, ids or source values. Alias payloads resolve through
model_registry.aliases_of first, so controlled detail references (BUG-077)
work exactly like inline records and a tampered reference refuses instead of
silently losing labels.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

COMPONENT_OP = "assemble_component"
IDENTITY_KEY = "model_identity+feature_id"


def _binding_feature_id(entry: Any) -> int | None:
    value = entry.get("feature_id") if isinstance(entry, dict) else None
    return value if type(value) is int else None


def _binding_source(entry: dict[str, Any]) -> tuple[Any, Any]:
    model_id = entry.get("source_model_id")
    revision = entry.get("source_revision")
    return (
        model_id if isinstance(model_id, str) else None,
        revision if type(revision) is int else None,
    )


def _binding_record(label: str, entry: dict[str, Any]) -> dict[str, Any]:
    source_model_id, source_revision = _binding_source(entry)
    return {
        "label": label,
        "source_model_id": source_model_id,
        "source_revision": source_revision,
    }


def _is_component_binding(entry: Any, component_ids: set[int]) -> bool:
    if not isinstance(entry, dict):
        return False
    if entry.get("op") == COMPONENT_OP:
        return True
    feature_id = _binding_feature_id(entry)
    return feature_id is not None and feature_id in component_ids


def _bindings_by_feature_id(
    aliases: Any, component_ids: set[int]
) -> dict[int, list[dict[str, Any]]]:
    if not isinstance(aliases, dict):
        aliases = {}
    bindings_by_id: dict[int, list[dict[str, Any]]] = {}
    for label, entry in aliases.items():
        if not isinstance(label, str) or not _is_component_binding(entry, component_ids):
            continue
        feature_id = _binding_feature_id(entry)
        if feature_id is None:
            continue
        bindings_by_id.setdefault(feature_id, []).append(_binding_record(label, entry))
    return bindings_by_id


def _source_model_name_for(
    source_model_id: Any,
    loader: Callable[[str], dict[str, Any] | None],
    cache: dict[str, str | None],
) -> str | None:
    if not isinstance(source_model_id, str) or not source_model_id:
        return None
    if source_model_id in cache:
        return cache[source_model_id]
    name: str | None = None
    try:
        control = loader(source_model_id)
        if isinstance(control, dict) and isinstance(control.get("model_name"), str):
            candidate = control["model_name"].strip()
            name = candidate or None
    except Exception:  # noqa: BLE001
        name = None
    cache[source_model_id] = name
    return name


def project_component_identities(
    model: dict[str, Any],
    components: Any,
    aliases: Any = None,
    *,
    model_loader: Callable[[str], dict[str, Any] | None] | None = None,
) -> dict[str, Any]:
    """Project alias bindings onto one model's component records.

    components is the native component record list of THIS model's inspection;
    aliases defaults to the model's resolved alias map. The return value is
    {"identity_key", "components", "deleted_identities"}.
    """
    model_id = model.get("model_id") if isinstance(model.get("model_id"), str) else None
    if aliases is None:
        from creo_mechdog.model_registry import aliases_of

        aliases = aliases_of(model)
    if not isinstance(aliases, dict):
        aliases = {}
    records = components if isinstance(components, list) else []
    component_ids = {
        feature_id
        for feature_id in (_binding_feature_id(record) for record in records)
        if feature_id is not None
    }
    bindings_by_id = _bindings_by_feature_id(aliases, component_ids)
    loader = model_loader or _default_model_loader
    name_cache: dict[str, str | None] = {}
    projected = []
    for record in records:
        item = dict(record) if isinstance(record, dict) else {}
        feature_id = _binding_feature_id(record)
        bindings = sorted(bindings_by_id.get(feature_id, []), key=lambda binding: binding["label"])
        if not bindings:
            label_state = "unlabeled"
        elif len(bindings) == 1:
            label_state = "single"
        else:
            label_state = "multi"
        single = bindings[0] if label_state == "single" else None
        item["identity"] = {"model_id": model_id, "feature_id": feature_id}
        item["labels"] = [binding["label"] for binding in bindings]
        item["label"] = single["label"] if single else None
        item["label_state"] = label_state
        item["source_model_id"] = single["source_model_id"] if single else None
        item["source_revision"] = single["source_revision"] if single else None
        # BUG-412: model_name on the record is the physical C_* managed copy
        # name; expose the human-readable source part model_name alongside it.
        item["source_model_name"] = (
            _source_model_name_for(item["source_model_id"], loader, name_cache)
            if single is not None
            else None
        )
        item["bindings"] = bindings
        projected.append(item)
    deleted = []
    for feature_id in sorted(bindings_by_id):
        if feature_id in component_ids:
            continue
        bindings = sorted(bindings_by_id[feature_id], key=lambda binding: binding["label"])
        deleted.append(
            {
                "identity": {"model_id": model_id, "feature_id": feature_id},
                "labels": [binding["label"] for binding in bindings],
                "bindings": bindings,
                "reason": "feature_id_not_in_verified_components",
            }
        )
    return {
        "identity_key": {"model_id": model_id, "key": IDENTITY_KEY},
        "components": projected,
        "deleted_identities": deleted,
    }


def decorate_component_records(
    model: dict[str, Any],
    components: Any,
    aliases: Any = None,
    *,
    model_loader: Callable[[str], dict[str, Any] | None] | None = None,
) -> list[dict[str, Any]]:
    """Decorated component records only (the query-section projection)."""
    return project_component_identities(model, components, aliases, model_loader=model_loader)[
        "components"
    ]


_INTERFERENCE_PART_KEYS = ("part_1", "part_2")


def _interference_top_id(side: Any) -> int | None:
    path = side.get("component_path") if isinstance(side, dict) else None
    if isinstance(path, list):
        for entry in path:
            if type(entry) is int:
                return entry
    return None


def _default_model_loader(source_model_id: str) -> dict[str, Any] | None:
    try:
        from creo_mechdog import generic_bridge, model_registry

        return model_registry.read_control(generic_bridge.model_path(source_model_id))
    except Exception:  # noqa: BLE001
        return None


def _resolve_nested_interference_path(
    int_path: list[int],
    top_binding: dict[str, Any],
    top_raw_entry: dict[str, Any] | None,
    model_loader: Callable[[str], dict[str, Any] | None],
) -> tuple[str | None, str | None, str | None, int | None]:
    """Walk subassembly component aliases along ``int_path[1:]`` (BUG-368).

    Prefers embedded ``component_aliases`` on each parent alias entry (matching
    ``assembly_bundle``) and falls back to loading ``source_model_id`` via
    ``model_loader``. Returns ``(nested_label_path, leaf_label, leaf_source_id,
    leaf_source_revision)``; all four are ``None`` unless every segment resolves
    unambiguously.
    """
    from creo_mechdog.model_registry import aliases_of

    label_segments = [top_binding["label"]]
    cur_source_model_id = top_binding.get("source_model_id")
    cur_source_revision = top_binding.get("source_revision")
    cur_entry = top_raw_entry
    for fid in int_path[1:]:
        sub_aliases: Any = None
        if isinstance(cur_entry, dict) and isinstance(cur_entry.get("component_aliases"), dict):
            sub_aliases = cur_entry["component_aliases"]
        elif isinstance(cur_source_model_id, str):
            sub_model = model_loader(cur_source_model_id)
            if isinstance(sub_model, dict):
                try:
                    sub_aliases = aliases_of(sub_model)
                except Exception:  # noqa: BLE001
                    sub_aliases = None
        if not isinstance(sub_aliases, dict):
            return None, None, None, None
        sub_bindings_by_id = _bindings_by_feature_id(sub_aliases, {fid})
        matches = sorted(sub_bindings_by_id.get(fid, []), key=lambda b: b["label"])
        if len(matches) != 1:
            return None, None, None, None
        sub_single = matches[0]
        label_segments.append(sub_single["label"])
        cur_source_model_id = sub_single.get("source_model_id")
        cur_source_revision = sub_single.get("source_revision")
        raw_next = sub_aliases.get(sub_single["label"])
        cur_entry = raw_next if isinstance(raw_next, dict) else None
    return (
        "/".join(label_segments),
        label_segments[-1],
        cur_source_model_id if isinstance(cur_source_model_id, str) else None,
        cur_source_revision if type(cur_source_revision) is int else None,
    )


def _decorate_interference_side(
    side: dict[str, Any],
    model_id: Any,
    bindings_by_id: dict[int, list[dict[str, Any]]],
    aliases: dict[str, Any] | None = None,
    model_loader: Callable[[str], dict[str, Any] | None] | None = None,
) -> dict[str, Any]:
    item = dict(side)
    path = item.get("component_path")
    int_path = [entry for entry in path if type(entry) is int] if isinstance(path, list) else []
    depth = len(int_path)
    top = _interference_top_id(side)
    bindings = sorted(bindings_by_id.get(top, []), key=lambda binding: binding["label"])
    single = bindings[0] if len(bindings) == 1 else None
    if depth > 1:
        # A nested leaf copy name describes a subassembly member, never a bound
        # top-level business instance: ownership is reported through the top
        # component and the singular label stays null (no misbinding).
        item["label"] = None
        item["label_state"] = "nested_path"
        item["top_component_label"] = single["label"] if single else None
        item["top_source_model_id"] = single["source_model_id"] if single else None
        if single is not None:
            raw_top = (
                aliases.get(single["label"])
                if isinstance(aliases, dict) and isinstance(aliases.get(single["label"]), dict)
                else None
            )
            nested_path, leaf_label, leaf_src_id, leaf_src_rev = _resolve_nested_interference_path(
                int_path,
                single,
                raw_top,
                model_loader or _default_model_loader,
            )
        else:
            nested_path, leaf_label, leaf_src_id, leaf_src_rev = None, None, None, None
        item["nested_label_path"] = nested_path
        item["leaf_component_label"] = leaf_label
        item["leaf_source_model_id"] = leaf_src_id
        item["leaf_source_revision"] = leaf_src_rev
        return item
    if not bindings:
        label_state = "unlabeled"
    elif single is not None:
        label_state = "single"
    else:
        label_state = "multi"
    item["label"] = single["label"] if single else None
    item["label_state"] = label_state
    item["source_model_id"] = single["source_model_id"] if single else None
    item["source_revision"] = single["source_revision"] if single else None
    return item


def decorate_interference_parts(
    model: dict[str, Any],
    interferences: Any,
    aliases: Any = None,
    *,
    model_loader: Callable[[str], dict[str, Any] | None] | None = None,
) -> list[dict[str, Any]]:
    """Business identity for ``check_interference`` pairs (FEAT-179, BUG-368).

    The native interference report names each side by its physical copy name
    ("c_<token>_<n>") and a ``component_path``; callers must not have to page
    through ``component_bounds`` to learn which business instances collide.
    The same strict association rules as the component projection apply: joins
    happen inside THIS model identity and by ``component_path[0]`` feature id.

    * top-level side (``len(component_path) == 1``) -> ``label`` /
      ``source_model_id`` / ``source_revision`` / ``label_state`` mirror the one
      binding ("single"), stay null for "multi"/"unlabeled";
    * nested side -> ``top_component_label`` / ``top_source_model_id`` from the
      owning top component, ``label=None`` (``label_state="nested_path"``), and
      ``nested_label_path`` / ``leaf_component_label`` / ``leaf_source_model_id``
      / ``leaf_source_revision`` when every subassembly step resolves uniquely.

    The native ``component_path`` and ``model_name`` are preserved verbatim and
    the input list is never mutated.
    """
    model_id = model.get("model_id") if isinstance(model.get("model_id"), str) else None
    if aliases is None:
        from creo_mechdog.model_registry import aliases_of

        aliases = aliases_of(model)
    pairs = interferences if isinstance(interferences, list) else []
    top_ids = {
        top
        for top in (
            _interference_top_id(pair.get(key))
            for pair in pairs
            if isinstance(pair, dict)
            for key in _INTERFERENCE_PART_KEYS
        )
        if top is not None
    }
    bindings_by_id = _bindings_by_feature_id(aliases, top_ids)
    decorated = []
    for pair in pairs:
        item = dict(pair) if isinstance(pair, dict) else {}
        for key in _INTERFERENCE_PART_KEYS:
            side = item.get(key)
            if isinstance(side, dict):
                item[key] = _decorate_interference_side(
                    side,
                    model_id,
                    bindings_by_id,
                    aliases=aliases if isinstance(aliases, dict) else None,
                    model_loader=model_loader,
                )
        decorated.append(item)
    return decorated
