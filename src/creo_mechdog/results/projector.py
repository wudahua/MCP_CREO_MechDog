"""Declarative compact-result projection pipeline (DEV-127 / P1 convergence).

Compact projection rules used to be spread across :mod:`field_tiers` (tier
registry), :mod:`limits` (protected whitelists and nested compactors) and
:mod:`status` (stage-by-stage 32 KiB trimming). :class:`ResultProjector`
combines the same rules into one composable pipeline:

- field-tier resolution with unknown fields defaulting to ``verbose``;
- protected whitelists derived from declarative field-rule groups;
- declarative nested-block compactors;
- the staged budget ladder (``verbose`` -> ``diagnostic`` -> ``essential``)
  with honest overflow reporting;
- diagnostic metadata backfill (truncation markers and warning text).

The legacy public functions stay importable from their original modules and
delegate here, so existing callers and golden snapshots are unchanged.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any

from creo_mechdog.results.field_tiers import (
    FIELD_RULES,
    TRUNCATION_MARKER_KEYS,
    FieldRule,
    Tier,
)
from creo_mechdog.results.limits import (
    SAMPLE_LIMIT,
    compact_craft_precheck,
    compact_edge_filter_matches,
    compact_precheck,
)

#: Warning attached to every truncated compact operation record.
TRUNCATION_WARNING = (
    "Compact view omitted large detail fields to stay within the 32 KiB budget; "
    "fetch full operation fields via creo_get_job(detail='full', section='operations_result') "
    "or section='operations_result[i]'."
)

#: Compactor signature: ``(field_value, operation_kind) -> compacted_value``.
NestedCompactor = Callable[[Any, "str | None"], Any]


@dataclass(frozen=True)
class TruncationPolicy:
    """Diagnostic metadata written when a projection trims or overflows."""

    truncation_warning: str = TRUNCATION_WARNING
    max_reported_fields: int = 20
    exceeded_note: str = (
        "protected failure/rollback/save evidence kept in full; "
        "use detail=full sections for the rest"
    )
    oversized_block_note: str = (
        "protected failure/rollback/save evidence or one oversized block "
        "kept in full; use detail=full sections for the rest"
    )

    def markers(self, dropped_fields: Sequence[str], tiers: Sequence[str]) -> dict[str, Any]:
        unique_dropped = sorted(dict.fromkeys(dropped_fields))
        markers: dict[str, Any] = {
            "detail_truncated": True,
            "truncated_tiers": list(tiers),
        }
        if unique_dropped:
            markers["truncated_fields"] = unique_dropped[: self.max_reported_fields]
        markers["truncation_warning"] = self.truncation_warning
        return markers


@dataclass(frozen=True)
class NestedBlockRule:
    """Declarative compaction rule for one nested operation field."""

    field: str
    compactor: NestedCompactor
    ops: tuple[str, ...] = ()
    skip_failed: bool = False
    failed_only: bool = False

    def applies(self, *, op: str | None, failed: bool) -> bool:
        if self.failed_only and not failed:
            return False
        if self.skip_failed and failed:
            return False
        return not self.ops or op in self.ops


@dataclass(frozen=True)
class BudgetLadderStage:
    """One rung of the compact budget degradation ladder (DEV-127)."""

    name: str
    keep_tiers: tuple[Tier, ...]
    mark_tier: Tier
    always_mark: bool = False


DEFAULT_BUDGET_LADDER: tuple[BudgetLadderStage, ...] = (
    BudgetLadderStage(
        name="verbose",
        keep_tiers=("essential", "diagnostic"),
        mark_tier="verbose",
    ),
    BudgetLadderStage(
        name="diagnostic",
        keep_tiers=("essential",),
        mark_tier="diagnostic",
        always_mark=True,
    ),
)


def keys_for_groups(
    rules: Sequence[FieldRule], *groups: str, strip_prefix: str = ""
) -> tuple[str, ...]:
    """Derive a compatibility key tuple for ``groups`` from ``rules``."""
    keys: list[str] = []
    seen: set[str] = set()
    for rule in rules:
        if not any(group in rule.groups for group in groups):
            continue
        key = rule.path
        if strip_prefix and key.startswith(strip_prefix):
            key = key[len(strip_prefix) :]
        if key not in seen:
            seen.add(key)
            keys.append(key)
    return tuple(keys)


def _keep_keys_compactor(keys: tuple[str, ...]) -> NestedCompactor:
    def compact(value: Any, _op: str | None) -> Any:
        if not isinstance(value, dict):
            return value
        return {key: value[key] for key in keys if key in value}

    return compact


def _compact_precheck_block(value: Any, op: str | None) -> Any:
    if not isinstance(value, dict):
        return value
    return compact_precheck(value, op=op)


def _compact_craft_precheck_block(value: Any, _op: str | None) -> Any:
    return compact_craft_precheck(value) if isinstance(value, dict) else value


def _compact_edge_filter_block(value: Any, _op: str | None) -> Any:
    return compact_edge_filter_matches(value)


def _compact_constraint_placement_block(value: Any, _op: str | None) -> Any:
    if not isinstance(value, dict):
        return value
    return {key: item for key, item in value.items() if key not in ("transform", "residuals")}


def _geometry_deviation_compactor(keys: tuple[str, ...]) -> NestedCompactor:
    def compact(value: Any, _op: str | None) -> Any:
        if not isinstance(value, dict):
            return value
        from creo_mechdog.geometry_deviation import COMPACT_STAGE_KEYS, displaced_sample

        compacted = {key: value[key] for key in keys if key in value}
        stages = value.get("stages")
        if isinstance(stages, dict) and stages:
            # BUG-241: the per-stage scalars are what makes a compact record
            # say which stage moved the geometry.
            compacted["stages"] = {
                name: {key: stage[key] for key in COMPACT_STAGE_KEYS if key in stage}
                for name, stage in stages.items()
                if isinstance(stage, dict)
            }
        if value.get("exceeds_warning") is True:
            moved_items = displaced_sample(value.get("sample"), 5)
            if moved_items:
                compacted["displaced_sample"] = moved_items
        return compacted

    return compact


def _failed_geometry_deviation_block(value: Any, _op: str | None) -> Any:
    if not isinstance(value, dict):
        return value
    from creo_mechdog.geometry_deviation import compact_geometry_deviation

    return compact_geometry_deviation(value)


def build_nested_rules(rules: Sequence[FieldRule] = FIELD_RULES) -> tuple[NestedBlockRule, ...]:
    """Build the default nested block compaction table from ``rules``."""
    profile_keys = keys_for_groups(rules, "sketch_profile", strip_prefix="profile.")
    native_section_keys = keys_for_groups(
        rules, "sketch_native_section", strip_prefix="native_section."
    )
    geometry_deviation_keys = keys_for_groups(
        rules, "sketch_geometry_deviation", strip_prefix="geometry_deviation."
    )
    surface_group_keys = keys_for_groups(rules, "surface_group", strip_prefix="group.")
    return (
        NestedBlockRule("precheck", _compact_precheck_block),
        NestedBlockRule("craft_precheck", _compact_craft_precheck_block),
        NestedBlockRule("edge_filter_matches", _compact_edge_filter_block),
        NestedBlockRule("constraint_placement", _compact_constraint_placement_block),
        NestedBlockRule(
            "group", _keep_keys_compactor(surface_group_keys), ops=("surface_group_measure",)
        ),
        NestedBlockRule("profile", _keep_keys_compactor(profile_keys)),
        NestedBlockRule("native_section", _keep_keys_compactor(native_section_keys)),
        NestedBlockRule(
            "geometry_deviation",
            _geometry_deviation_compactor(geometry_deviation_keys),
            skip_failed=True,
        ),
        NestedBlockRule("geometry_deviation", _failed_geometry_deviation_block, failed_only=True),
    )


def _execution_counts(operations: list[Any]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for operation in operations:
        status = (
            str(operation.get("execution_status")) if isinstance(operation, dict) else "unknown"
        )
        counts[status] = counts.get(status, 0) + 1
    return counts


def _trim_order(
    keep: list[Any], operations: list[Any], failed_index: int | None
) -> list[tuple[int, bool]]:
    """Return ``(position, is_failed)`` with non-failed reversed first, failed reversed last."""
    non_failed: list[tuple[int, bool]] = []
    failed_positions: list[tuple[int, bool]] = []
    for position in range(len(keep) - 1, -1, -1):
        record = keep[position]
        if not isinstance(record, dict):
            continue
        is_failed = (failed_index is not None and operations[failed_index] is record) or record.get(
            "execution_status"
        ) == "failed"
        if is_failed:
            failed_positions.append((position, True))
        else:
            non_failed.append((position, False))
    return non_failed + failed_positions


def _serialized_size(value: Any) -> int:
    from creo_mechdog.model_queries import serialized_size

    return serialized_size(value)


def _default_budget() -> int:
    from creo_mechdog.model_queries import RESPONSE_BUDGET

    return RESPONSE_BUDGET


class ResultProjector:
    """Composable declarative projector for compact operation results."""

    def __init__(
        self,
        *,
        field_rules: Sequence[FieldRule] = FIELD_RULES,
        nested_rules: Sequence[NestedBlockRule] | None = None,
        ladder: Sequence[BudgetLadderStage] = DEFAULT_BUDGET_LADDER,
        sample_limit: int = SAMPLE_LIMIT,
        policy: TruncationPolicy | None = None,
        size_measurer: Callable[[Any], int] | None = None,
        budget_limit: int | None = None,
    ) -> None:
        self.field_rules = tuple(field_rules)
        self.nested_rules = tuple(
            build_nested_rules(self.field_rules) if nested_rules is None else nested_rules
        )
        self.ladder = tuple(ladder)
        self.sample_limit = sample_limit
        self.policy = policy or TruncationPolicy()
        self.size_measurer = size_measurer
        self.budget_limit = budget_limit
        self._top_level_rules = {
            rule.path: rule for rule in self.field_rules if "." not in rule.path
        }
        self.protected_operation_keys = keys_for_groups(self.field_rules, "protected_operation")
        self.outcome_operation_keys = keys_for_groups(self.field_rules, "outcome_operation")
        self.failed_evidence_keys = keys_for_groups(self.field_rules, "failed_evidence")
        self.protected_keys = tuple(
            dict.fromkeys(
                (
                    *self.protected_operation_keys,
                    *self.outcome_operation_keys,
                    *self.failed_evidence_keys,
                )
            )
        )
        self._always_protected = frozenset(
            (*self.protected_operation_keys, *self.outcome_operation_keys)
        )
        self._failed_protected = frozenset(self.failed_evidence_keys)

    def tier_of(self, key: str, *, op: str | None = None, failed: bool = False) -> Tier:
        """Resolve the budget tier for one top-level operation field.

        Protected whitelists are enforced even if a future rule table mislabels
        a protected key; every unregistered key defaults to ``verbose`` so new
        blobs are trimmed before established evidence.
        """
        if key in self._always_protected:
            return "essential"
        if failed and key in self._failed_protected:
            return "essential"
        rule = self._top_level_rules.get(key)
        if rule is None:
            return "verbose"
        return rule.resolve(op=op, failed=failed)

    def apply_markers(
        self, target: dict[str, Any], dropped_fields: Sequence[str], tiers: Sequence[str]
    ) -> None:
        """Backfill diagnostic truncation metadata onto ``target``."""
        target.update(self.policy.markers(dropped_fields, tiers))

    def project_nested_blocks(
        self, record: dict[str, Any], *, op: str | None, failed: bool
    ) -> list[str]:
        """Compact bulky nested blocks in place and return the shrank field names."""
        shrank: list[str] = []
        for rule in self.nested_rules:
            if rule.field not in record or not rule.applies(op=op, failed=failed):
                continue
            original = record[rule.field]
            compacted = rule.compactor(original, op)
            if compacted != original:
                shrank.append(rule.field)
            record[rule.field] = compacted
        return shrank

    def _project_record(
        self,
        record: dict[str, Any],
        *,
        failed: bool,
        keep_tiers: tuple[Tier, ...],
        marker_tiers: Sequence[str],
        prior_dropped: list[str] | None = None,
        always_mark: bool = False,
    ) -> tuple[dict[str, Any], list[str]]:
        op = record.get("op")
        projected: dict[str, Any] = {}
        dropped: list[str] = list(prior_dropped or ())
        for key, value in record.items():
            if key in TRUNCATION_MARKER_KEYS:
                continue
            if self.tier_of(key, op=op, failed=failed) in keep_tiers:
                projected[key] = value
            else:
                dropped.append(key)
        shrank = self.project_nested_blocks(projected, op=op, failed=failed)
        dropped.extend(shrank)
        if not always_mark and not dropped:
            return record, []
        self.apply_markers(projected, dropped, marker_tiers)
        return projected, sorted(dict.fromkeys(dropped))

    def drop_verbose(
        self, record: dict[str, Any], *, failed: bool
    ) -> tuple[dict[str, Any], list[str]]:
        """Stage 2a: drop ``verbose`` fields and compact nested bulky blocks."""
        return self._project_record(
            record,
            failed=failed,
            keep_tiers=("essential", "diagnostic"),
            marker_tiers=("verbose",),
        )

    def project_stage(
        self,
        record: dict[str, Any],
        *,
        failed: bool,
        stage: BudgetLadderStage,
        prior_dropped: list[str] | None = None,
        prior_tiers: Sequence[str] = (),
    ) -> tuple[dict[str, Any], list[str]]:
        """Apply one declarative ladder stage to a record."""
        return self._project_record(
            record,
            failed=failed,
            keep_tiers=stage.keep_tiers,
            marker_tiers=[*prior_tiers, stage.mark_tier],
            prior_dropped=prior_dropped,
            always_mark=stage.always_mark,
        )

    def status_core(
        self,
        record: dict[str, Any],
        *,
        failed: bool,
        prior_dropped: list[str] | None = None,
        tiers: Sequence[str] | None = None,
    ) -> dict[str, Any]:
        """Stage 2b / direct projection: keep ``essential`` fields only."""
        active_tiers = (
            list(tiers)
            if tiers is not None
            else (["verbose", "diagnostic"] if prior_dropped is None else ["diagnostic"])
        )
        projected, _dropped = self._project_record(
            record,
            failed=failed,
            keep_tiers=("essential",),
            marker_tiers=active_tiers,
            prior_dropped=prior_dropped,
            always_mark=True,
        )
        return projected

    def _has_non_kept_fields(
        self, record: dict[str, Any], *, failed: bool, keep_tiers: tuple[Tier, ...]
    ) -> bool:
        op = record.get("op")
        return any(
            key not in TRUNCATION_MARKER_KEYS
            and self.tier_of(key, op=op, failed=failed) not in keep_tiers
            for key in record
        )

    @staticmethod
    def _trim_component_audit_blocks(
        summary: dict[str, Any],
        result: Any,
        *,
        limit: int,
        measure: Callable[[Any], int],
    ) -> bool:
        # DEV-122: if explicitly selected per-component audit blocks push a large
        # assembly over the compact byte budget, trim their items to the largest
        # prefix that fits instead of cutting them at the 20-item SAMPLE_LIMIT.
        if not isinstance(result, dict):
            return False
        for block_key in ("component_cylindrical_axes", "component_bounds"):
            if measure(summary) <= limit:
                return True
            block = result.get(block_key)
            if not isinstance(block, dict) or not isinstance(block.get("items"), list):
                continue
            items = block["items"]
            total_items = len(items)
            lo, hi = 0, total_items
            block["truncated"] = True
            block["total_count"] = total_items
            while lo < hi:
                mid = (lo + hi + 1) // 2
                block["items"] = items[:mid]
                block["returned_count"] = mid
                if measure(summary) <= limit:
                    lo = mid
                else:
                    hi = mid - 1
            block["items"] = items[:lo]
            block["returned_count"] = lo
        return measure(summary) <= limit

    def _sample_operations(self, operations: list[Any], failed_index: int | None) -> list[Any]:
        keep = list(operations[: self.sample_limit])
        failed_outside = None
        for position in range(self.sample_limit, len(operations)):
            record = operations[position]
            if isinstance(record, dict) and record.get("execution_status") == "failed":
                failed_outside = position
                break
        if failed_index is not None and failed_index >= self.sample_limit:
            failed_outside = failed_index
        if failed_outside is not None:
            keep.append(operations[failed_outside])
        return keep

    @staticmethod
    def _report_overflow(
        summary: dict[str, Any],
        result: dict[str, Any],
        limit: int,
        measure: Callable[[Any], int],
        note: str,
    ) -> None:
        result["result_budget"] = {
            "budget_bytes": limit,
            "serialized_bytes": measure(summary),
            "exceeded": True,
            "note": note,
        }

    def enforce_budget(
        self, summary: dict[str, Any], *, budget: int | None = None
    ) -> dict[str, Any]:
        """Bound one compact job summary to the shared response budget.

        A summary that already fits is returned untouched. Over budget the
        optional detail is removed in declared tier order (``verbose`` ->
        ``diagnostic``) and every cut carries its markers:

        1. the operation records are capped at ``sample_limit`` plus one failed
           record outside that window (``operations_total`` /
           ``operations_truncated`` / ``operations_status_counts`` record the
           population), so a failure at the end of a long plan keeps its evidence;
        2. Stage 2a drops ``verbose`` fields (and bulky nested blocks) across kept
           records, non-failed reversed first and failed records last;
        3. Stage 2b drops ``diagnostic`` fields if still over budget, keeping
           all ``essential`` fields intact (and failed evidence promoted to
           ``essential`` on failed records).

        If ``essential`` evidence alone still exceeds the budget the summary
        keeps it whole and reports real sizes in ``result_budget``.
        """
        limit = self.budget_limit if budget is None else budget
        if limit is None:
            limit = _default_budget()
        measure = self.size_measurer or _serialized_size
        if measure(summary) <= limit:
            return summary
        result = summary.get("result")
        if self._trim_component_audit_blocks(summary, result, limit=limit, measure=measure):
            return summary
        operations = result.get("operations") if isinstance(result, dict) else None
        if not isinstance(operations, list) or not operations:
            if isinstance(result, dict):
                self._report_overflow(
                    summary, result, limit, measure, self.policy.oversized_block_note
                )
            return summary
        failed_index = result.get("failed_operation_index")
        failed_index = failed_index if isinstance(failed_index, int) else None
        if failed_index is not None and not 0 <= failed_index < len(operations):
            failed_index = None
        # Stage 1: cap the detailed records at sample_limit plus one failed record.
        keep = self._sample_operations(operations, failed_index)
        result["operations_total"] = len(operations)
        result["operations_truncated"] = len(keep) < len(operations)
        result["operations_status_counts"] = _execution_counts(operations)
        result["operations"] = keep
        if measure(summary) <= limit:
            return summary
        order = _trim_order(keep, operations, failed_index)
        prior_dropped_by_pos: dict[int, list[str]] = {}
        prior_tiers_by_pos: dict[int, list[str]] = {}
        for stage in self.ladder:
            for position, is_failed in order:
                record = keep[position]
                if stage.always_mark and not self._has_non_kept_fields(
                    record, failed=is_failed, keep_tiers=stage.keep_tiers
                ):
                    continue
                prior = prior_dropped_by_pos.get(position)
                prior_tiers = prior_tiers_by_pos.get(position, [])
                trimmed, dropped = self.project_stage(
                    record,
                    failed=is_failed,
                    stage=stage,
                    prior_dropped=prior,
                    prior_tiers=prior_tiers,
                )
                if not dropped and not stage.always_mark:
                    continue
                keep[position] = trimmed
                if dropped:
                    prior_dropped_by_pos[position] = dropped
                prior_tiers_by_pos[position] = [*prior_tiers, stage.mark_tier]
                if measure(summary) <= limit:
                    return summary
        # Stage 3: essential evidence alone exceeds the budget. Keep it whole.
        self._report_overflow(summary, result, limit, measure, self.policy.exceeded_note)
        return summary


DEFAULT_PROJECTOR = ResultProjector()
