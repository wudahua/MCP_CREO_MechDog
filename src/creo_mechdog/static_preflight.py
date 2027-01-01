"""FEAT-176: Python-side static geometry/topology preflight (zero Creo cost).

Every check here runs before a job directory exists and before the serial
Toolkit channel is touched, so an invalid request can never occupy the single
busy channel. The module produces structured self-healing issues
(``code`` / ``label`` / ``reason`` / ``suggested_fix``) that
:class:`~creo_mechdog.validation_errors.PreflightError` carries to the MCP
boundary as ``structured_content``.

Covered rules:

- ``collect_profile_issues``: solid-profile closure / branching /
  self-intersection verdicts for the sketch-consuming operations (reusing
  ``profile_diagnostics.solid_profile_issues`` and the same endpoint-policy
  preview ``schema.validate_operations`` applies), thin multi-open-chain and
  sheetmetal first-wall sections, and loft section closure. Duplicate
  vertices / zero-length edges are *rejected with a fix*, never silently
  filtered: dropping geometry would change entity names, dimension references
  and the built shape.
- ``bspline_preflight_warnings``: control/interpolation point collinear
  degeneracy and endpoint-tangent direction conflicts (warnings, never
  blocking).
- ``collect_reference_order_issues``: every label a plan references (sketch
  slots, loft sections/guides, pattern leaders, mirror/feature groups and
  ``{kind:..., label:...}`` selectors) must be defined by an earlier operation
  of the same plan or resolve to an existing model alias / built-in plane.
- ``collect_parameter_bound_issues``: post-adaptation invariant gate that
  re-validates numeric operation fields against their own schema annotations
  (so a constructed operation can never smuggle in a negative wall thickness
  or zero extrude depth).
"""

from __future__ import annotations

import difflib
import math
from dataclasses import dataclass, field
from typing import Any, Iterator, get_args

from creo_mechdog.validation_errors import PreflightError

# Datum/plane names every default Creo template provides (case-insensitive).
BUILTIN_LABELS = frozenset(
    {
        "xy",
        "xz",
        "yz",
        "right",
        "top",
        "front",
        "prt_csys_def",
        "asm_right",
        "asm_top",
        "asm_front",
        "asm_def_csys",
    }
)

# Bare-string label slots checked on every operation.
_STR_REF_FIELDS = ("sketch", "trajectory", "leader", "feature", "curve", "component")
# List slots whose string items (or {label:...} items) are label references.
_LIST_REF_FIELDS = ("sections", "guides", "features")
# Selector dicts whose ``label`` names a feature/sketch created earlier.
_SELECTOR_REF_KINDS = frozenset(
    {
        "feature",
        "datum_feature",
        "datum_axis_feature",
        "datum_plane",
        "sketch_curves",
        "quilt_feature",
        "datum_csys_feature",
        "datum_point_feature",
    }
)
# feature_state targets always name features that already exist in the model
# (delete/resize/restore); their own validator resolves them against the saved
# inspection, and a delete-then-recreate plan legitimately re-uses a label.
_SKIP_REF_OPS = frozenset({"feature_state"})

_TANGENT_CONFLICT_DOT = -0.2
_COLLINEAR_REL_TOL = 1e-9
_COLLINEAR_ABS_TOL = 1e-6


@dataclass
class PreflightReport:
    """Blocking errors and non-blocking warnings from one preflight pass."""

    errors: list[dict[str, Any]] = field(default_factory=list)
    warnings: list[dict[str, Any]] = field(default_factory=list)

    def raise_if_blocking(self, message: str | None = None) -> None:
        if not self.errors:
            return
        if message is None:
            first = self.errors[0]
            detail = first.get("reason") or first.get("code") or "issue"
            message = (
                f"Python preflight rejected the plan before job creation "
                f"({len(self.errors)} issue(s)): {detail}"
            )
        raise PreflightError(message, errors=self.errors, warnings=self.warnings)


def _entity_data(entity: Any) -> dict[str, Any]:
    if isinstance(entity, dict):
        return entity
    return {
        key: getattr(entity, key, None)
        for key in ("name", "control_points", "through_points", "start_tangent", "end_tangent")
    }


def _point2(value: Any) -> tuple[float, float] | None:
    if isinstance(value, (list, tuple)) and len(value) >= 2:
        try:
            return float(value[0]), float(value[1])
        except (TypeError, ValueError):
            return None
    return None


def _unit2(value: Any) -> tuple[float, float] | None:
    pt = _point2(value)
    if pt is None:
        return None
    norm = math.hypot(pt[0], pt[1])
    if norm <= 1e-12:
        return None
    return pt[0] / norm, pt[1] / norm


def bspline_preflight_warnings(entity: Any) -> list[dict[str, Any]]:
    """Collinear-degeneracy and endpoint-tangent conflict warnings (FEAT-176).

    Accepts the validated ``BSpline`` model or its dumped dict so it can run
    before ``model_dump`` drops ``through_points``/tangent fields. Warnings are
    advisory only: a straight b_spline segment is legal geometry.
    """
    data = _entity_data(entity)
    name = data.get("name")
    through = data.get("through_points")
    ctrl = data.get("control_points")
    warnings: list[dict[str, Any]] = []

    source: str | None = None
    pts: list[Any] = []
    if isinstance(through, list) and len(through) >= 3:
        source, pts = "through_points", through
    elif isinstance(ctrl, list) and len(ctrl) >= 3:
        source, pts = "control_points", ctrl
    if source is not None:
        pts2 = [p for p in (_point2(p) for p in pts) if p is not None]
        if len(pts2) >= 3:
            (a, b) = max(
                ((x, y) for x in pts2 for y in pts2),
                key=lambda pair: (pair[0][0] - pair[1][0]) ** 2 + (pair[0][1] - pair[1][1]) ** 2,
            )
            span = math.dist(a, b)
            if span > 1e-12:
                ux, uy = (b[0] - a[0]) / span, (b[1] - a[1]) / span
                max_dev = max(abs((p[0] - a[0]) * uy - (p[1] - a[1]) * ux) for p in pts2)
                threshold = max(_COLLINEAR_ABS_TOL, _COLLINEAR_REL_TOL * span)
                if max_dev <= threshold:
                    warnings.append(
                        {
                            "code": "BSPLINE_COLLINEAR",
                            "severity": "warning",
                            "entity": name,
                            "source": source,
                            "max_deviation_mm": max_dev,
                            "span_mm": span,
                            "reason": (
                                f"B-spline '{name}' {source} are collinear "
                                f"(max deviation {max_dev:.3g} mm over {span:.3g} mm): "
                                "the curve degenerates to a straight segment"
                            ),
                            "suggested_fix": {
                                "action": "use_line_or_add_noncollinear_point",
                                "source": source,
                            },
                            "message": (
                                f"B-spline '{name}' {source} are collinear "
                                f"(max deviation {max_dev:.3g} mm over {span:.3g} mm): "
                                "the curve degenerates to a straight segment"
                            ),
                        }
                    )

    if isinstance(through, list) and len(through) >= 2:
        pts2 = [p for p in (_point2(p) for p in through) if p is not None]
        if len(pts2) >= 2:
            for tangent_field, chord in (
                ("start_tangent", (pts2[1][0] - pts2[0][0], pts2[1][1] - pts2[0][1])),
                ("end_tangent", (pts2[-1][0] - pts2[-2][0], pts2[-1][1] - pts2[-2][1])),
            ):
                tangent = _unit2(data.get(tangent_field))
                chord_u = _unit2(chord)
                if tangent is None or chord_u is None:
                    continue
                dot = tangent[0] * chord_u[0] + tangent[1] * chord_u[1]
                if dot < _TANGENT_CONFLICT_DOT:
                    warnings.append(
                        {
                            "code": "BSPLINE_TANGENT_DIRECTION_CONFLICT",
                            "severity": "warning",
                            "entity": name,
                            "field": tangent_field,
                            "dot": round(dot, 6),
                            "reason": (
                                f"B-spline '{name}' {tangent_field} opposes the local chord "
                                f"direction (dot={dot:.3f}); the interpolation may fold back "
                                "at the endpoint"
                            ),
                            "suggested_fix": {
                                "action": "set_field",
                                "field": tangent_field,
                                "suggested_value": [-tangent[0], -tangent[1]],
                            },
                            "message": (
                                f"B-spline '{name}' {tangent_field} opposes the local chord "
                                f"direction (dot={dot:.3f}); the interpolation may fold back "
                                "at the endpoint"
                            ),
                        }
                    )
    return warnings


def _producer_map(operations: list[dict[str, Any]]) -> dict[str, int]:
    """First operation index that creates each managed feature name."""
    from creo_mechdog import native_planar_wall, sheetmetal

    producers: dict[str, int] = {}
    for index, op in enumerate(operations):
        names: list[str] = []
        for key in ("label", "body_label"):
            value = op.get(key)
            if isinstance(value, str) and value:
                names.append(value)
        try:
            names.extend(native_planar_wall.internal_labels(op))
        except Exception:  # noqa: BLE001 - name protection is best effort here
            pass
        try:
            names.extend(sheetmetal.base_flange_names(op))
        except Exception:  # noqa: BLE001
            pass
        for name in names:
            producers.setdefault(name, index)
    return producers


def _iter_refs(op: dict[str, Any]) -> Iterator[tuple[str, str]]:
    for fld in _STR_REF_FIELDS:
        value = op.get(fld)
        if isinstance(value, str) and value:
            yield fld, value
    for fld in _LIST_REF_FIELDS:
        value = op.get(fld)
        if not isinstance(value, list):
            continue
        for i, item in enumerate(value):
            if isinstance(item, str) and item:
                yield f"{fld}[{i}]", item
            elif isinstance(item, dict):
                lbl = item.get("label")
                if isinstance(lbl, str) and lbl:
                    yield f"{fld}[{i}].label", lbl
    yield from _walk_refs(op, "operation")


def _walk_refs(value: Any, path: str) -> Iterator[tuple[str, str]]:
    if isinstance(value, dict):
        kind = value.get("kind")
        if isinstance(kind, str):
            if kind in _SELECTOR_REF_KINDS:
                for key in ("label", "sketch"):
                    lbl = value.get(key)
                    if isinstance(lbl, str) and lbl:
                        yield f"{path}.{key}", lbl
                        break
            elif kind == "feature_face":
                feat = value.get("feature")
                if isinstance(feat, str) and feat:
                    yield f"{path}.feature", feat
        for key, sub in value.items():
            yield from _walk_refs(sub, f"{path}.{key}")
    elif isinstance(value, list):
        for i, item in enumerate(value):
            yield from _walk_refs(item, f"{path}[{i}]")


def _has_label(known_labels: Any, ref: str) -> bool:
    try:
        return ref in known_labels
    except TypeError:
        return False


def collect_reference_order_issues(
    operations: list[dict[str, Any]],
    *,
    known_labels: Any = None,
    operation_nodes: list[str] | None = None,
    check_unresolved: bool = False,
) -> list[dict[str, Any]]:
    """Reference dependency-order issues (FEAT-176).

    A reference produced by a *later* operation of the same plan is always a
    defect (the executor runs operations sequentially), except when the name
    already resolves to an existing model alias (a delete-then-recreate plan
    legitimately re-uses labels). Unresolved names are only reported when
    ``check_unresolved`` is set — i.e. for a brand-new model where nothing can
    exist outside the plan and the built-in template names. For an existing
    model the native resolver keeps authority over its own name fallbacks (its
    alias table may be empty while features stay name-resolvable), so an
    unknown name is left to it.
    """
    producers = _producer_map(operations)
    issues: list[dict[str, Any]] = []
    seen: set[tuple[int, str]] = set()
    for index, op in enumerate(operations):
        if op.get("op") in _SKIP_REF_OPS:
            continue
        for path, ref in _iter_refs(op):
            if not isinstance(ref, str) or (index, ref) in seen:
                continue
            seen.add((index, ref))
            producer_index = producers.get(ref)
            if producer_index is not None:
                if producer_index == index:
                    issues.append(
                        _ref_issue(
                            "REFERENCE_SELF",
                            index,
                            op,
                            path,
                            ref,
                            f"references its own label '{ref}'",
                            {"action": "set_field", "field": path, "suggested_value": None},
                        )
                    )
                elif producer_index > index and not (
                    known_labels is not None and _has_label(known_labels, ref)
                ):
                    issues.append(
                        _ref_issue(
                            "REFERENCE_DEFINED_LATER",
                            index,
                            op,
                            path,
                            ref,
                            (
                                f"'{ref}' is created by a later operation "
                                f"(operations[{producer_index}])"
                            ),
                            {
                                "action": "reorder_operations",
                                "move_op_index": producer_index,
                                "before_op_index": index,
                            },
                        )
                    )
                continue
            if not check_unresolved:
                continue
            if _has_label(known_labels, ref) or ref.lower() in BUILTIN_LABELS:
                continue
            candidates = sorted(set(known_labels or ()) | set(producers))
            close = difflib.get_close_matches(ref, candidates, n=3, cutoff=0.6)
            issues.append(
                _ref_issue(
                    "REFERENCE_UNRESOLVED",
                    index,
                    op,
                    path,
                    ref,
                    f"'{ref}' does not match any earlier operation label or model alias",
                    {
                        "action": "set_field",
                        "field": path,
                        "suggested_value": close[0] if close else None,
                        "close_matches": close,
                    },
                )
            )
    return issues


def _ref_issue(
    code: str,
    index: int,
    op: dict[str, Any],
    path: str,
    ref: str,
    reason: str,
    suggested_fix: dict[str, Any],
) -> dict[str, Any]:
    return {
        "code": code,
        "severity": "error",
        "op_index": index,
        "op": op.get("op"),
        "label": op.get("label"),
        "field": path,
        "reference": ref,
        "reason": f"operations[{index}] ({op.get('op')}) {path}='{ref}' {reason}",
        "suggested_fix": suggested_fix,
    }


def _numeric_constraints(*sources: Any) -> list[tuple[str, float]]:
    """Exact ``(kind, bound)`` numeric constraints of an annotation / metadata.

    Pydantic stores ``Field(gt=0)`` constraints in ``FieldInfo.metadata`` (and
    inside ``Annotated`` aliases), so both sources are walked.
    """
    out: list[tuple[str, float]] = []
    stack = list(sources)
    seen: set[int] = set()
    while stack:
        item = stack.pop()
        if id(item) in seen:
            continue
        seen.add(id(item))
        meta = getattr(item, "__metadata__", None)
        if meta:
            stack.extend(meta)
        args = get_args(item)
        if args:
            stack.extend(args)
        for attr, kind in (("gt", "gt"), ("ge", "ge"), ("lt", "lt"), ("le", "le")):
            value = getattr(item, attr, None)
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                out.append((kind, float(value)))
    return out


def _violates_constraints(value: float, constraints: list[tuple[str, float]]) -> bool:
    for kind, bound in constraints:
        if kind == "gt" and not value > bound:
            return True
        if kind == "ge" and not value >= bound:
            return True
        if kind == "lt" and not value < bound:
            return True
        if kind == "le" and not value <= bound:
            return True
    return False


def _bounded_suggestion(value: float, constraints: list[tuple[str, float]]) -> float:
    suggested = abs(value) if value != 0 else 1.0
    for kind, bound in constraints:
        if kind in ("gt", "ge") and suggested <= bound:
            suggested = bound + max(abs(bound), 1.0) * 0.001 + 1e-9
        elif kind == "lt" and suggested >= bound:
            suggested = bound - max(abs(bound), 1.0) * 0.01 - 1e-9
        elif kind == "le" and suggested > bound:
            suggested = bound
    return suggested


def _op_models_by_kind() -> dict[str, Any]:
    from creo_mechdog.schema import Operation

    models: dict[str, Any] = {}
    union = None
    for arg in get_args(Operation):
        if get_args(arg) and not hasattr(arg, "model_fields"):
            union = arg
    members = get_args(union) if union is not None else ()
    for member in members:
        if not hasattr(member, "model_fields"):
            continue
        op_field = member.model_fields.get("op")
        for arg in get_args(getattr(op_field, "annotation", None)):
            if isinstance(arg, str):
                models[arg] = member
    return models


def collect_parameter_bound_issues(operations: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Post-adaptation numeric invariants against each op's own schema bounds.

    Pydantic already guards the public request; this gate exists for operations
    that were *constructed* after validation (endpoint welding, helical
    expansion, IR lowering) so a negative thickness or zero depth can never
    reach the native executor.
    """
    try:
        models = _op_models_by_kind()
    except Exception:  # noqa: BLE001 - never block on introspection
        return []
    issues: list[dict[str, Any]] = []
    for index, op in enumerate(operations):
        model = models.get(op.get("op"))
        if model is None:
            continue
        for field_name, value in op.items():
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                continue
            field_info = model.model_fields.get(field_name)
            if field_info is None:
                continue
            if not math.isfinite(float(value)):
                issues.append(
                    _param_issue(
                        index,
                        op,
                        field_name,
                        value,
                        "must be a finite number",
                        {"action": "set_field", "field": field_name, "suggested_value": 1.0},
                    )
                )
                continue
            constraints = _numeric_constraints(field_info.annotation, *(field_info.metadata or ()))
            if not constraints or not _violates_constraints(float(value), constraints):
                continue
            suggested = _bounded_suggestion(float(value), constraints)
            issues.append(
                _param_issue(
                    index,
                    op,
                    field_name,
                    value,
                    f"violates the schema bounds for this field (got {value!r})",
                    {"action": "set_field", "field": field_name, "suggested_value": suggested},
                )
            )
    return issues


def _param_issue(
    index: int,
    op: dict[str, Any],
    field_name: str,
    value: Any,
    reason: str,
    suggested_fix: dict[str, Any],
) -> dict[str, Any]:
    return {
        "code": "PARAM_OUT_OF_RANGE",
        "severity": "error",
        "op_index": index,
        "op": op.get("op"),
        "label": op.get("label"),
        "field": field_name,
        "value": value,
        "reason": f"operations[{index}] ({op.get('op')}).{field_name} {reason}",
        "suggested_fix": suggested_fix,
    }


def select_profile_check_entities(source: dict[str, Any]) -> tuple[list[dict], Any]:
    """Endpoint-policy preview shared with ``schema.validate_operations``.

    Returns the entity list a closure verdict should judge (applying the same
    snap/weld preview the sketch path applies) and the arc audit to quote.
    """
    entities_to_check = source.get("entities") or []
    want_snap = bool(source.get("snap_endpoints"))
    want_repair_degen = bool(source.get("repair_degenerate_segments"))
    policy = source.get("endpoint_policy", "report")
    want_weld = policy == "weld"
    max_move = source.get("max_endpoint_move_mm")
    if want_weld and max_move is None:
        max_move = 0.01
    # FEAT-197: apply the same near-zero-length degenerate line repair preview
    # that endpoint_welding.prepare_operations applies before submission.
    allow_auto_degen = policy != "reject" and not (max_move is not None and float(max_move) == 0.0)
    if entities_to_check and (want_repair_degen or allow_auto_degen):
        from creo_mechdog import endpoint_welding

        cluster_tol = source.get("closure_tolerance_mm")
        if want_repair_degen:
            degen_tol = max(
                float(max_move) if max_move is not None else 0.0,
                float(cluster_tol) if cluster_tol is not None else 0.0,
                0.01,
            )
        elif want_snap and max_move is not None:
            degen_tol = max(float(max_move), endpoint_welding.AUTO_DEGENERATE_SEGMENT_MM)
        else:
            degen_tol = endpoint_welding.AUTO_DEGENERATE_SEGMENT_MM
        entities_to_check, _ = endpoint_welding._repair_degenerate_segments(
            entities_to_check, degen_tol, protected=endpoint_welding._referenced_entities(source)
        )
    # BUG-303: "report" without snap is exactly endpoint_welding.prepare_operations'
    # micro default, including a caller-supplied max_endpoint_move_mm bound.
    want_micro_default = (not want_snap) and policy == "report"
    if want_snap or want_weld or want_micro_default:
        from creo_mechdog import endpoint_welding
        from creo_mechdog.profile_diagnostics import CLOSURE_TOLERANCE_MM

        preview_tol = source.get("closure_tolerance_mm")
        if want_micro_default:
            # Mirror the submission path's auto-weld scales (BUG-303): pairs up to
            # AUTO_MICRO_GAP_SNAP_MM are welded closed before the native build, so
            # the verdict must judge that geometry, not a 5e-7 stub that rejected
            # seams the pipeline actually fixes. The caller's own
            # max_endpoint_move_mm stays the rewrite bound, exactly like
            # prepare_operations.
            preview_max_move = max_move
            preview_tol_eff = max(
                float(preview_tol) if preview_tol is not None else CLOSURE_TOLERANCE_MM,
                endpoint_welding.AUTO_MICRO_GAP_SNAP_MM,
            )
        else:
            preview_max_move = max_move
            if preview_tol is None and isinstance(max_move, (int, float)):
                preview_tol = max(CLOSURE_TOLERANCE_MM, 2.0 * float(max_move))
            preview_tol_eff = preview_tol
        # BUG-165: mirror prepare_operations' B-spline shared-vertex unification
        # so preflight judges the unified profile geometry.
        if not (preview_max_move is not None and float(preview_max_move) == 0.0):
            bs_tol = float(preview_tol_eff) if preview_tol_eff is not None else CLOSURE_TOLERANCE_MM
            bs_bound = (
                float(preview_max_move)
                if preview_max_move is not None
                else (endpoint_welding.AUTO_MICRO_GAP_SNAP_MM if want_micro_default else bs_tol)
            )
            entities_to_check, _ = endpoint_welding.unify_bspline_shared_vertices(
                entities_to_check,
                tolerance_mm=bs_tol,
                max_move_mm=bs_bound,
            )
        preview = endpoint_welding.prepare_endpoint_weld(
            entities_to_check,
            policy=policy,
            max_move_mm=preview_max_move,
            snap=True,
            cluster_tolerance_mm=preview_tol_eff,
            overrides=endpoint_welding._endpoint_overrides(source),
            normalization=source.get("arc_endpoint_normalization"),
        )
        snapped = preview.get("_snapped_entities")
        snap_failed = bool((preview.get("snap") or {}).get("failure_reason"))
        if isinstance(snapped, list) and not snap_failed:
            if want_snap or want_micro_default:
                entities_to_check = snapped
            else:
                entity_types = {
                    str(e.get("name") or f"{e.get('type')}_{i}"): e.get("type")
                    for i, e in enumerate(source.get("entities") or [])
                    if isinstance(e, dict)
                }
                has_arc_arc = any(
                    entity_types.get(p.get("entity_a")) == "arc"
                    and entity_types.get(p.get("entity_b")) == "arc"
                    for p in (preview.get("pairs") or [])
                )
                if not has_arc_arc:
                    entities_to_check = snapped
    arc_audit = (
        None
        if (source.get("arc_reseat_receipt") or {}).get("applied")
        else source.get("arc_input_audit")
    )
    return entities_to_check, arc_audit


def collect_profile_issues(operations: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Closure/topology verdicts for sketch-consuming operations (FEAT-176).

    Mirrors the ``schema.validate_operations`` consumer rules and adds the
    final defense after plan adaptation (endpoint welding, region derivation,
    mirror expansion): the verdict runs on the entities as they will be built.
    """
    from creo_mechdog.profile_checks import closed_profile
    from creo_mechdog.profile_diagnostics import (
        CLOSURE_TOLERANCE_MM,
        analyze_profile,
        solid_profile_issues,
    )
    from creo_mechdog.sheetmetal import first_wall_section_problem

    sketches = {
        op.get("label"): op
        for op in operations
        if op.get("op") == "sketch" and isinstance(op.get("entities"), list)
    }
    issues: list[dict[str, Any]] = []
    for index, op in enumerate(operations):
        kind = op.get("op")
        label = op.get("label")
        sketch_ref = op.get("sketch")
        source = sketches.get(sketch_ref) if isinstance(sketch_ref, str) else None
        if (
            kind in ("extrude", "revolve")
            and source is not None
            and op.get("mode") != "surface"
            and op.get("thin") is None
        ):
            entities, arc_audit = select_profile_check_entities(source)
            for issue in solid_profile_issues(
                entities,
                source.get("dimensioning", "auto"),
                kind,
                source.get("closure_tolerance_mm") or CLOSURE_TOLERANCE_MM,
                arc_audit=arc_audit,
            ):
                issues.append(_with_op_context(issue, index, kind, label))
        elif (
            kind == "extrude"
            and source is not None
            and op.get("mode") != "surface"
            and op.get("thin") is not None
        ):
            if not source.get("dimensions") and not source.get("constraints"):
                thin_entities, _ = select_profile_check_entities(source)
                thin_report = analyze_profile(
                    thin_entities,
                    source.get("closure_tolerance_mm") or CLOSURE_TOLERANCE_MM,
                )
                if (
                    thin_report.get("analysis") == "complete"
                    and thin_report.get("open_contour_count", 0) > 1
                ):
                    issues.append(
                        _with_op_context(
                            {
                                "code": "THIN_MULTIPLE_OPEN_CONTOURS",
                                "severity": "error",
                                "reason": (
                                    "Thin extrude with open contours requires a single "
                                    "continuous open chain per sketch "
                                    f"(detected {thin_report['open_contour_count']} open "
                                    f"contours in sketch '{sketch_ref}')"
                                ),
                                "suggested_fix": {
                                    "action": "split_chains_into_own_sketches",
                                },
                            },
                            index,
                            kind,
                            label,
                        )
                    )
        elif kind == "sheetmetal_wall" and source is not None:
            problem = first_wall_section_problem(source.get("entities") or [])
            if problem:
                issues.append(
                    _with_op_context(
                        {
                            "code": "SHEETMETAL_FIRST_WALL_SECTION",
                            "severity": "error",
                            "reason": problem,
                            "suggested_fix": {
                                "action": "use_one_open_straight_line_section",
                            },
                        },
                        index,
                        kind,
                        label,
                    )
                )
        elif kind == "loft":
            for sec_index, sec in enumerate(op.get("sections") or ()):
                sec_label = sec if isinstance(sec, str) else None
                if isinstance(sec, dict):
                    sec_label = sec.get("label") if isinstance(sec.get("label"), str) else None
                section = sketches.get(sec_label) if sec_label else None
                if section is None:
                    continue
                try:
                    closed_profile(
                        section.get("entities") or [],
                        tolerance=section.get("closure_tolerance_mm") or CLOSURE_TOLERANCE_MM,
                    )
                except ValueError as error:
                    issues.append(
                        _with_op_context(
                            {
                                "code": "LOFT_SECTION_NOT_CLOSED",
                                "severity": "error",
                                "field": f"sections[{sec_index}]",
                                "reason": f"section '{sec_label}' is not one closed contour "
                                f"({error})",
                                "suggested_fix": {
                                    "action": "snap_endpoints_or_fix_section",
                                    "set": {"snap_endpoints": True, "max_endpoint_move_mm": 0.01},
                                },
                            },
                            index,
                            kind,
                            label,
                        )
                    )
    return issues


def _with_op_context(
    issue: dict[str, Any], index: int, kind: str | None, label: Any
) -> dict[str, Any]:
    out = dict(issue)
    out.setdefault("op_index", index)
    out.setdefault("op", kind)
    out.setdefault("label", label)
    out.setdefault("severity", "error")
    return out


def run_static_preflight(
    operations: list[dict[str, Any]],
    *,
    known_labels: Any = None,
    operation_nodes: list[str] | None = None,
    check_unresolved: bool = False,
    include_warnings: bool = True,
    include_profile: bool = True,
) -> PreflightReport:
    """Run every static preflight rule and return errors plus warnings."""
    report = PreflightReport()
    report.errors.extend(
        collect_reference_order_issues(
            operations,
            known_labels=known_labels,
            operation_nodes=operation_nodes,
            check_unresolved=check_unresolved,
        )
    )
    report.errors.extend(collect_parameter_bound_issues(operations))
    if include_profile:
        report.errors.extend(collect_profile_issues(operations))
    if include_warnings:
        for index, op in enumerate(operations):
            for entity in op.get("entities") or ():
                for warning in bspline_preflight_warnings(entity):
                    report.warnings.append(
                        _with_op_context(warning, index, op.get("op"), op.get("label"))
                    )
    return report


__all__ = [
    "BUILTIN_LABELS",
    "PreflightError",
    "PreflightReport",
    "bspline_preflight_warnings",
    "collect_parameter_bound_issues",
    "collect_profile_issues",
    "collect_reference_order_issues",
    "run_static_preflight",
    "select_profile_check_entities",
]
