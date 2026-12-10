"""Post-solve sketch geometry deviation reporting (FEAT-010 / BUG-049).

The native executor measures the solved section against the entities it was
given and reports one ``geometry_deviation`` block per sketch creation and
in-place edit result. This module owns the public contract for that block:

- ``available`` with ``unavailable_reason``: measurement failures are never
  reported as success with zeros; unverifiable geometry stays ``null``.
- ``warning_threshold_mm``: coordinates keeps the current source rejection
  threshold of 1e-5 mm (the feedback text said 1e-4; the source is
  authoritative); autodim warns above 1e-3 mm without rejecting.
- an explicit ``geometry_tolerance_mm`` request forces the threshold for both
  modes and must be a finite, strictly positive number; booleans, NaN, Inf,
  zero and negatives are rejected.
- ``sample`` is bounded (20 entries) and ``truncated`` plus ``total`` keep the
  population size visible.

The module never invents measurements: it validates what the executor
reported and degrades uninterpretable records to an explicit unavailable
state instead of fabricating numbers.
"""

from __future__ import annotations

import math
from decimal import Decimal
from typing import Any

#: coordinates keeps the current source rejection threshold (verify_coordinate_plan).
COORDINATES_DEFAULT_TOLERANCE_MM = 1e-5
#: FEAT-133: when geometry_tolerance_mm is omitted, coordinates mode derives the
#: default from the printed precision of the supplied lengths instead of always
#: demanding 1e-5 mm. A value rounded to three decimals carries up to 0.0005 mm
#: of input uncertainty, so that becomes the acceptance floor; the count is
#: clamped to [3, 6] decimals (never looser than 5e-4, never tighter than 1e-5).
INPUT_PRECISION_MIN_DECIMALS = 3
INPUT_PRECISION_MAX_DECIMALS = 6
INPUT_PRECISION_TOLERANCE_SOURCE = "input_precision"


def _decimal_places(value: float) -> int:
    """Printed decimal places of a finite float (Decimal(repr) keeps short forms)."""
    try:
        exponent = Decimal(repr(float(value))).as_tuple().exponent
    except (ArithmeticError, ValueError):
        return INPUT_PRECISION_MIN_DECIMALS
    return -exponent if isinstance(exponent, int) else INPUT_PRECISION_MIN_DECIMALS


def input_precision_tolerance_mm(lengths: list[float]) -> float:
    """FEAT-133: tolerance implied by the least precise supplied length.

    Only called when the caller omitted geometry_tolerance_mm. ``repr`` keeps
    the shortest round-trip form a text export produced (``17.531`` stays three
    decimals), so the derived threshold absorbs input rounding without accepting
    a real shape change.
    """
    decimals = [
        min(max(_decimal_places(value), INPUT_PRECISION_MIN_DECIMALS), INPUT_PRECISION_MAX_DECIMALS)
        for value in lengths
        if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)
    ]
    if not decimals:
        return COORDINATES_DEFAULT_TOLERANCE_MM
    return max(COORDINATES_DEFAULT_TOLERANCE_MM, 0.5 * 10.0 ** -min(decimals))


def entity_input_lengths(entities: Any) -> list[float]:
    """Length-bearing inputs of a sketch entity, including input-only arc forms.

    Arc ``three_points`` / ``start`` / ``end`` are kept on the pydantic model
    after normalization (they are only excluded from the dump), so the original
    printed precision survives even though the submitted circle is full double
    precision. Angles are deliberately excluded: an integer degree does not
    imply millimetre rounding.
    """
    values: list[float] = []

    def add(items: Any) -> None:
        if items is None:
            return
        if isinstance(items, (int, float)) and not isinstance(items, bool):
            values.append(float(items))
            return
        for item in items:
            if isinstance(item, (list, tuple)):
                values.extend(float(value) for value in item)
            elif isinstance(item, (int, float)) and not isinstance(item, bool):
                values.append(float(item))

    for entity in entities or []:
        kind = getattr(entity, "type", None)
        if kind in ("line", "centerline"):
            add(getattr(entity, "start", None))
            add(getattr(entity, "end", None))
        elif kind == "circle":
            add(getattr(entity, "center", None))
            add(getattr(entity, "radius", None))
        elif kind == "arc":
            three_points = getattr(entity, "three_points", None)
            if three_points:
                add(three_points)
            else:
                add(getattr(entity, "start", None))
                add(getattr(entity, "end", None))
                add(getattr(entity, "center", None))
                add(getattr(entity, "radius", None))
        elif kind in ("polyline", "spline"):
            add(getattr(entity, "points", None))
        elif kind == "rectangle":
            add(getattr(entity, "min", None))
            add(getattr(entity, "max", None))
        elif kind == "ellipse":
            add(getattr(entity, "center", None))
            add(getattr(entity, "x_radius", None))
            add(getattr(entity, "y_radius", None))
        elif kind == "b_spline":
            add(getattr(entity, "through_points", None) or getattr(entity, "control_points", None))
        elif kind == "rounded_rectangle":
            add(getattr(entity, "min", None))
            add(getattr(entity, "max", None))
            add(getattr(entity, "corner_radius", None))
        elif kind == "slot":
            add(getattr(entity, "start", None))
            add(getattr(entity, "end", None))
            add(getattr(entity, "radius", None))
        elif kind == "polygon":
            add(getattr(entity, "center", None))
            add(getattr(entity, "radius", None))
    return values


#: autodim stays creatable and warns above this deviation.
AUTODIM_WARNING_THRESHOLD_MM = 1e-3
#: BUG-108/R13: a *provable* rigid-body translation up to this magnitude is
#: accepted instead of rejected. The shape gate stays at 1e-5 mm: this is a
#: judgement fix (translation is not deformation), not a looser precision.
RIGID_TRANSLATION_LIMIT_MM = 1e-2
#: maximum number of per-entity sample entries in a report.
SAMPLE_LIMIT = 20

_STAGES = ("section_regenerate", "complete_feature")
#: BUG-241: the two stages that run before the native solver sees a profile.
#: They are measured by Python (the arc normaliser and the analytic profile
#: check), so they never claim a solver verdict - they only say how far the
#: submitted profile already is from what the caller wrote.
PYTHON_STAGES = ("parse", "python_profile_check")
_ALL_STAGES = PYTHON_STAGES + _STAGES
_TOLERANCE_SOURCES = (
    "default_coordinates",
    "default_autodim",
    "request",
    INPUT_PRECISION_TOLERANCE_SOURCE,
)
_SAMPLE_ENTRY_FIELDS = ("entity", "kind", "measurement", "deviation_mm", "reason")


def validate_tolerance_mm(value: Any) -> float | None:
    """Validate an explicit ``geometry_tolerance_mm`` request value.

    Returns ``None`` for an omitted value; anything else must be a finite,
    strictly positive real number. Booleans are rejected even though Python
    treats them as integers.
    """
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("geometry_tolerance_mm must be a finite positive number of millimeters")
    number = float(value)
    if not math.isfinite(number):
        raise ValueError("geometry_tolerance_mm must be a finite positive number of millimeters")
    if number <= 0:
        raise ValueError("geometry_tolerance_mm must be strictly positive")
    return number


def _finite_non_negative(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    return number if math.isfinite(number) and number >= 0 else None


def _optional_finite_positive(value: Any) -> float | None:
    number = _finite_non_negative(value)
    return number if number is not None and number > 0 else None


def _optional_int(value: Any) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else None


def _optional_bool(value: Any) -> bool | None:
    return value if isinstance(value, bool) else None


def _optional_translation(value: Any) -> dict[str, float] | None:
    """Echo a ``{"u": .., "v": ..}`` vector only when both components are finite."""
    if not isinstance(value, dict):
        return None
    u = _finite_signed(value.get("u"))
    v = _finite_signed(value.get("v"))
    if u is None or v is None:
        return None
    return {"u": u, "v": v}


def _translation_within_limit(translation: dict[str, float] | None) -> bool:
    if not translation:
        return False
    return math.hypot(translation["u"], translation["v"]) <= RIGID_TRANSLATION_LIMIT_MM


def _optional_point2(value: Any) -> list[float] | None:
    if not isinstance(value, (list, tuple)) or len(value) != 2:
        return None
    u = _finite_signed(value[0])
    v = _finite_signed(value[1])
    if u is None or v is None:
        return None
    return [u, v]


def _normalize_sample(raw: Any) -> tuple[list[dict[str, Any]], bool]:
    entries: list[dict[str, Any]] = []
    truncated = False
    if isinstance(raw, list):
        for item in raw:
            if not isinstance(item, dict):
                truncated = True
                continue
            entry: dict[str, Any] = {
                "entity": item.get("entity") if isinstance(item.get("entity"), str) else None,
                "kind": item.get("kind") if isinstance(item.get("kind"), str) else None,
                "measurement": (
                    item.get("measurement") if isinstance(item.get("measurement"), str) else None
                ),
                "deviation_mm": _finite_non_negative(item.get("deviation_mm")),
                "reason": item.get("reason") if isinstance(item.get("reason"), str) else None,
            }
            if isinstance(item.get("point"), str):
                entry["point"] = item["point"]
            for vec_key in ("requested_mm", "actual_mm", "delta_mm"):
                vec = _optional_point2(item.get(vec_key))
                if vec is not None:
                    entry[vec_key] = vec
            if len(entries) < SAMPLE_LIMIT:
                entries.append(entry)
            else:
                truncated = True
    elif raw not in (None, []):
        truncated = True
    return entries, truncated


def _normalize_stage(raw: Any) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    available = raw.get("available") is True
    sample, sample_truncated = _normalize_sample(raw.get("sample"))
    return {
        "available": available,
        "max_deviation_mm": _finite_non_negative(raw.get("max_deviation_mm"))
        if available
        else None,
        "total": _optional_int(raw.get("total")),
        "sample": sample,
        "truncated": bool(raw.get("truncated")) or sample_truncated,
        "unavailable_reason": (
            raw.get("unavailable_reason")
            if isinstance(raw.get("unavailable_reason"), str)
            else None
        ),
    }


def unavailable_geometry_deviation(reason: str) -> dict[str, Any]:
    """An explicitly unavailable report; no measurement is ever fabricated."""
    return {
        "available": False,
        "unavailable_reason": reason,
        "measurement_scope": None,
        "warning_threshold_mm": None,
        "max_deviation_mm": None,
        "exceeds_warning": None,
        "total": None,
        "sample": [],
        "truncated": False,
        "enforced": None,
        "tolerance_source": None,
        "shift_detected": None,
        "accepted_by_request": None,
        # BUG-108/R13: shape-vs-translation fields stay explicit nulls here so a
        # consumer can tell "not measured" from "measured and rejected".
        "shape_deviation_mm": None,
        "residual_mm": None,
        "rigid": None,
        "translation_mm": None,
        "accepted_rigid": None,
        "stages": {},
    }


def _finite_signed(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    return number if math.isfinite(number) else None


def _unavailable_sketch_shift(note: str) -> dict[str, Any]:
    """An explicitly unmeasured shift report; no number is ever invented."""
    return {
        "detected": None,
        "rigid": None,
        "translation_mm": None,
        "max_point_mm": None,
        "point_count": None,
        "total": None,
        "sample": [],
        "truncated": False,
        "tolerance_source": None,
        "accepted_by_request": False,
        "accepted_rigid": False,
        "residual_mm": None,
        "shape_deviation_mm": None,
        "measurement_scope": None,
        "note": note,
    }


def _normalize_shift_sample(raw: Any) -> tuple[list[dict[str, Any]], bool]:
    entries: list[dict[str, Any]] = []
    truncated = False
    if isinstance(raw, list):
        for item in raw:
            if not isinstance(item, dict):
                truncated = True
                continue
            moved = _finite_non_negative(item.get("moved_mm"))
            if moved is None:
                truncated = True
                continue
            entry = {
                "entity": item.get("entity") if isinstance(item.get("entity"), str) else None,
                "point": item.get("point") if isinstance(item.get("point"), str) else None,
                "axis": _optional_int(item.get("axis")),
                "moved_mm": moved,
            }
            if len(entries) < SAMPLE_LIMIT:
                entries.append(entry)
            else:
                truncated = True
    elif raw not in (None, []):
        truncated = True
    return entries, truncated


def normalize_sketch_shifted(block: Any) -> dict[str, Any]:
    """Validate one native ``sketch_shifted`` block (BUG-108).

    The executor measures the solved section against the supplied geometry and
    decides whether the whole profile moved as a rigid body. This projection
    keeps that verdict, but only echoes numbers the executor actually measured:
    a contradictory or malformed record becomes an explicit unmeasured state,
    and ``accepted_by_request`` is never inferred — a request tolerance that let
    a shifted sketch through is stated, not implied.
    """
    if not isinstance(block, dict):
        return _unavailable_sketch_shift("malformed sketch_shifted record")
    detected = block.get("detected")
    if not isinstance(detected, bool):
        return _unavailable_sketch_shift("malformed sketch_shifted record")
    sample, sample_truncated = _normalize_shift_sample(block.get("sample"))
    total = _optional_int(block.get("total"))
    point_count = _optional_int(block.get("point_count"))
    truncated = bool(block.get("truncated")) or sample_truncated
    measurement_scope = (
        block.get("measurement_scope") if isinstance(block.get("measurement_scope"), str) else None
    )
    tolerance_source = block.get("tolerance_source")
    if tolerance_source not in _TOLERANCE_SOURCES:
        tolerance_source = None
    max_point = _finite_non_negative(block.get("max_point_mm"))
    if not detected:
        report = _unavailable_sketch_shift("no post-solve shift was measured")
        report.update(
            {
                "detected": False,
                "max_point_mm": max_point,
                "point_count": point_count,
                "total": total,
                "sample": sample,
                "truncated": truncated,
                "tolerance_source": tolerance_source,
                "measurement_scope": measurement_scope,
            }
        )
        return report
    if max_point is None:
        return _unavailable_sketch_shift(
            "native report claimed a shift without any usable measurement (contradictory record)"
        )
    rigid = block.get("rigid")
    if not isinstance(rigid, bool):
        return _unavailable_sketch_shift("malformed sketch_shifted record: rigid flag missing")
    translation: dict[str, float] | None = None
    if rigid:
        raw_translation = block.get("translation_mm")
        if not isinstance(raw_translation, dict):
            return _unavailable_sketch_shift(
                "malformed sketch_shifted record: translation vector missing"
            )
        u = _finite_signed(raw_translation.get("u"))
        v = _finite_signed(raw_translation.get("v"))
        if u is None or v is None:
            return _unavailable_sketch_shift(
                "malformed sketch_shifted record: translation vector is not finite"
            )
        translation = {"u": u, "v": v}
    accepted_by_request = block.get("accepted_by_request") is True and tolerance_source == "request"
    residual = _finite_non_negative(block.get("residual_mm"))
    shape = _finite_non_negative(block.get("shape_deviation_mm"))
    accepted_rigid = (
        block.get("accepted_rigid") is True
        and rigid
        and translation is not None
        and _translation_within_limit(translation)
    )
    if accepted_by_request:
        note = (
            "the solved profile translated as a rigid body; the request tolerance "
            "accepted it, this is not an exact solve"
        )
    elif accepted_rigid:
        note = (
            "the solved profile translated as a rigid body; the move was accepted as a "
            "rigid translation, the shape itself was not re-solved"
        )
    elif rigid:
        note = "the solved profile translated as a rigid body"
    else:
        note = "the solved profile deformed; per-point deviations differ"
    return {
        "detected": True,
        "rigid": rigid,
        "translation_mm": translation,
        "max_point_mm": max_point,
        "residual_mm": residual,
        "shape_deviation_mm": shape if shape is not None else residual,
        "point_count": point_count,
        "total": total,
        "sample": sample,
        "truncated": truncated,
        "tolerance_source": tolerance_source,
        "accepted_by_request": accepted_by_request,
        "accepted_rigid": accepted_rigid,
        "measurement_scope": measurement_scope,
        "note": note,
    }


def normalize_geometry_deviation(block: Any) -> dict[str, Any]:
    """Validate one native ``geometry_deviation`` record.

    A missing or uninterpretable record degrades to an explicit unavailable
    state; numbers are only ever echoed when the executor reported them in a
    well-formed shape.
    """
    if not isinstance(block, dict):
        return unavailable_geometry_deviation("malformed geometry_deviation record")
    reason = (
        block.get("unavailable_reason")
        if isinstance(block.get("unavailable_reason"), str)
        else None
    )
    if block.get("available") is not True and reason is None:
        # Neither a usable report nor an explanation: treat the record itself
        # as malformed instead of inventing an outcome.
        return unavailable_geometry_deviation("malformed geometry_deviation record")
    available = block.get("available") is True
    sample, sample_truncated = _normalize_sample(block.get("sample"))
    max_deviation = _finite_non_negative(block.get("max_deviation_mm")) if available else None
    threshold = _optional_finite_positive(block.get("warning_threshold_mm"))
    tolerance_source = block.get("tolerance_source")
    if tolerance_source not in _TOLERANCE_SOURCES:
        tolerance_source = None
    rigid = _optional_bool(block.get("rigid"))
    translation = _optional_translation(block.get("translation_mm"))
    if block.get("accepted_rigid") is None and rigid is None and translation is None:
        accepted_rigid: bool | None = None
    else:
        accepted_rigid = (
            block.get("accepted_rigid") is True
            and rigid is True
            and _translation_within_limit(translation)
        )
    stages = {
        name: normalized
        for name in _ALL_STAGES
        if (normalized := _normalize_stage(block.get("stages", {}).get(name))) is not None
    }
    if (
        available
        and max_deviation is None
        and not any(stage["available"] for stage in stages.values())
    ):
        # "available" without any usable measurement is contradictory; keep
        # the record explicitly unavailable instead of implying success.
        return unavailable_geometry_deviation(
            "native report claimed availability without a usable measurement"
        )
    return {
        "available": available,
        "unavailable_reason": reason,
        "measurement_scope": (
            block.get("measurement_scope")
            if isinstance(block.get("measurement_scope"), str)
            else None
        ),
        "warning_threshold_mm": threshold,
        "max_deviation_mm": max_deviation,
        # Recomputed from the reported values; the executor's own flag is
        # never trusted over the numbers it published.
        "exceeds_warning": (
            max_deviation > threshold
            if max_deviation is not None and threshold is not None
            else None
        ),
        "total": _optional_int(block.get("total")),
        "sample": sample,
        "truncated": bool(block.get("truncated")) or sample_truncated,
        "enforced": block.get("enforced") if isinstance(block.get("enforced"), bool) else None,
        "tolerance_source": tolerance_source,
        # BUG-108: additive only — the shift verdict also lives in the
        # top-level sketch_shifted block; both stay null when unmeasured.
        "shift_detected": (
            block.get("shift_detected") if isinstance(block.get("shift_detected"), bool) else None
        ),
        "accepted_by_request": (
            block.get("accepted_by_request")
            if isinstance(block.get("accepted_by_request"), bool)
            else None
        ),
        # BUG-108/R13: shape-versus-translation verdict. Additive only: records
        # written before this change keep explicit nulls, and a claimed
        # acceptance is never trusted over the numbers the executor published.
        "shape_deviation_mm": _finite_non_negative(block.get("shape_deviation_mm")),
        "residual_mm": _finite_non_negative(block.get("residual_mm")),
        "rigid": rigid,
        "translation_mm": translation,
        "accepted_rigid": accepted_rigid,
        "stages": stages,
    }


def normalize_solver_receipt(block: Any) -> dict[str, Any] | None:
    """Keep bounded native solver facts; missing stages never imply success."""
    if not isinstance(block, dict):
        return None
    stages = block.get("stages")
    stages = stages if isinstance(stages, dict) else {}
    result: dict[str, Any] = {
        key: block[key][:128] if isinstance(block.get(key), str) else None
        for key in ("requested", "used", "selection_reason")
    }
    result["stages"] = {
        key: stages[key] if type(stages.get(key)) is int else None
        for key in (
            "initial_solve",
            "retry_without_inference",
            "autodimension",
            "section_regenerate",
        )
    }
    for key in ("completed", "recovered"):
        result[key] = block[key] if type(block.get(key)) is bool else None
    return result


#: BUG-241: the keys a compact failed record keeps from its deviation block.
#: The stage maxima and the displacement verdict are what a refused sketch needs;
#: the full per-entity sample stays in the full result.
COMPACT_GEOMETRY_DEVIATION_KEYS = (
    "available",
    "unavailable_reason",
    "measurement_scope",
    "warning_threshold_mm",
    "max_deviation_mm",
    "exceeds_warning",
    "enforced",
    "tolerance_source",
    "shape_deviation_mm",
    "residual_mm",
    "rigid",
    "translation_mm",
    "accepted_by_request",
    "accepted_rigid",
    "shift_detected",
    "total",
    "truncated",
)

#: Keys of one stage verdict that a compact projection keeps.
COMPACT_STAGE_KEYS = (
    "available",
    "max_deviation_mm",
    "total",
    "truncated",
    "unavailable_reason",
)


def displaced_sample(raw: Any, limit: int = 5) -> list[dict[str, Any]]:
    """The largest displaced sample entries, or an empty list when none moved."""
    if not isinstance(raw, list):
        return []
    moved = [
        item
        for item in raw
        if isinstance(item, dict)
        and isinstance(item.get("deviation_mm"), (int, float))
        and not isinstance(item.get("deviation_mm"), bool)
        and float(item["deviation_mm"]) > 0
    ]
    moved.sort(key=lambda item: float(item["deviation_mm"]), reverse=True)
    return moved[:limit]


def compact_geometry_deviation(block: Any, *, displaced_limit: int = 5) -> dict[str, Any]:
    """Project one deviation block for a compact record (BUG-241).

    Stage verdicts keep their scalars and drop their per-entity samples; the
    largest displaced entities of the overall sample are kept so a refusing
    stage still names the geometry that moved. Nothing is measured or repaired
    here: an uninterpretable block degrades to an explicit unavailable state.
    """
    if not isinstance(block, dict):
        return {"available": False, "unavailable_reason": "malformed geometry_deviation record"}
    out: dict[str, Any] = {
        key: block[key] for key in COMPACT_GEOMETRY_DEVIATION_KEYS if key in block
    }
    stages = block.get("stages")
    if isinstance(stages, dict):
        out["stages"] = {
            name: {key: stage[key] for key in COMPACT_STAGE_KEYS if key in stage}
            for name, stage in stages.items()
            if isinstance(stage, dict)
        }
    moved = displaced_sample(block.get("sample"), displaced_limit)
    if moved:
        out["displaced_sample"] = moved
    return out


def _stage_parts(block: dict[str, Any]) -> list[str]:
    """The measured maximum of every available stage, in reporting order."""
    parts: list[str] = []
    stages = block.get("stages")
    if isinstance(stages, dict):
        for name in _ALL_STAGES:
            stage = stages.get(name)
            if not isinstance(stage, dict) or stage.get("available") is not True:
                continue
            value = stage.get("max_deviation_mm")
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                parts.append(f"{name} max {float(value):.6f} mm")
    return parts


def geometry_deviation_summary(block: Any) -> str | None:
    """One line naming the measured deviation of a refused sketch (BUG-241).

    Built only from recorded fields; an unmeasured block says so instead of
    implying a zero deviation, and a block without any number returns None so
    no summary is published at all. A record the executor never measured still
    reports the Python stages that did run.
    """
    if not isinstance(block, dict):
        return None
    stage_parts = _stage_parts(block)
    if block.get("available") is not True:
        reason = block.get("unavailable_reason")
        if stage_parts:
            prefix = "native geometry deviation not measured"
            if isinstance(reason, str) and reason:
                prefix += f" ({reason})"
            return f"{prefix}; " + ", ".join(stage_parts)
        if isinstance(reason, str) and reason:
            return f"geometry deviation not measured: {reason}"
        return None
    parts: list[str] = list(stage_parts)
    overall = block.get("max_deviation_mm")
    if isinstance(overall, (int, float)) and not isinstance(overall, bool):
        parts.append(f"overall max {float(overall):.6f} mm")
    threshold = block.get("warning_threshold_mm")
    if isinstance(threshold, (int, float)) and not isinstance(threshold, bool):
        parts.append(f"threshold {float(threshold):.6f} mm")
    enforced = block.get("enforced")
    if enforced is True:
        parts.append("enforced")
    elif enforced is False:
        parts.append("not enforced")
    shape = block.get("shape_deviation_mm")
    if isinstance(shape, (int, float)) and not isinstance(shape, bool):
        parts.append(f"shape deviation {float(shape):.6f} mm")
    if not parts:
        return None
    return ", ".join(parts)


def _python_stage(
    *,
    available: bool,
    max_deviation_mm: float | None,
    total: int | None,
    sample: list[dict[str, Any]],
    unavailable_reason: str | None,
) -> dict[str, Any]:
    """One pre-solver stage verdict in the native stage shape."""
    truncated = len(sample) > SAMPLE_LIMIT
    return {
        "available": available,
        "max_deviation_mm": max_deviation_mm if available else None,
        "total": total,
        "sample": sample[:SAMPLE_LIMIT],
        "truncated": truncated,
        "unavailable_reason": unavailable_reason,
    }


def parse_stage(normalization: Any) -> dict[str, Any]:
    """Stage evidence of the arc normaliser (BUG-241).

    The record comes from ``schema.arc_endpoint_normalization``: the distance
    between each requested arc endpoint and the endpoint that will be built.
    Nothing is recomputed here, and a missing record is an explicit
    "nothing moved" instead of a zero measurement.
    """
    if not isinstance(normalization, dict):
        return _python_stage(
            available=False,
            max_deviation_mm=None,
            total=None,
            sample=[],
            unavailable_reason="no requested arc endpoint was moved by normalization",
        )
    sample: list[dict[str, Any]] = []
    for entry in normalization.get("entities") or []:
        if not isinstance(entry, dict):
            continue
        for end in ("start", "end"):
            move = _finite_non_negative(entry.get(f"{end}_move_mm"))
            if move is None:
                continue
            sample.append(
                {
                    "entity": entry.get("entity") if isinstance(entry.get("entity"), str) else None,
                    "kind": "arc",
                    "measurement": f"{end}_endpoint",
                    "deviation_mm": move,
                    "reason": "requested endpoint projected onto the declared circle",
                }
            )
    return _python_stage(
        available=True,
        max_deviation_mm=max((item["deviation_mm"] for item in sample), default=None),
        total=len(sample),
        sample=sample,
        unavailable_reason=None,
    )


def arc_reseat_stage(receipt: Any) -> dict[str, Any]:
    """BUG-242/#4: stage evidence of the explicit endpoint-fixed arc re-seat.

    The receipt is ``schema``/``arc_reseat.plan``'s record of the centre and
    radius correction applied to the submitted geometry. It is a separate
    stage from ``parse`` (endpoint projection) and from the native
    ``section_regenerate``/``complete_feature`` stages, so an input correction
    can never be read as solver drift.
    """
    if not isinstance(receipt, dict) or not receipt.get("applied"):
        return _python_stage(
            available=False,
            max_deviation_mm=None,
            total=None,
            sample=[],
            unavailable_reason="no arc was re-seated onto its requested endpoints",
        )
    sample: list[dict[str, Any]] = []
    for entry in receipt.get("arcs") or []:
        if not isinstance(entry, dict):
            continue
        for measurement, key, reason in (
            (
                "center_shift",
                "center_shift_mm",
                "endpoint-fixed centre moved onto the chord perpendicular bisector",
            ),
            ("radius_change", "radius_change_mm", "radius follows the re-seated centre"),
        ):
            value = _finite_non_negative(entry.get(key))
            if value is None:
                continue
            sample.append(
                {
                    "entity": entry.get("entity") if isinstance(entry.get("entity"), str) else None,
                    "kind": "arc",
                    "measurement": measurement,
                    "deviation_mm": value,
                    "reason": reason,
                }
            )
    return _python_stage(
        available=True,
        max_deviation_mm=max((item["deviation_mm"] for item in sample), default=None),
        total=len(sample),
        sample=sample,
        unavailable_reason=None,
    )


def python_profile_check_stage(
    entities: Any, closure_tolerance_mm: float | None = None
) -> dict[str, Any]:
    """Stage evidence of the analytic profile check (BUG-241).

    ``profile_diagnostics.analyze_profile`` measures the joins of the profile
    that is actually submitted. The verdict is analytic: it says how far the
    submitted joins are from closed, never that the kernel solved anything.
    """
    if not isinstance(entities, list) or not entities:
        return _python_stage(
            available=False,
            max_deviation_mm=None,
            total=None,
            sample=[],
            unavailable_reason="no profile entity was submitted",
        )
    from creo_mechdog.profile_diagnostics import CLOSURE_TOLERANCE_MM, analyze_profile

    tolerance = (
        float(closure_tolerance_mm)
        if _optional_finite_positive(closure_tolerance_mm) is not None
        else CLOSURE_TOLERANCE_MM
    )
    try:
        report = analyze_profile(entities, tolerance)
    except Exception as error:  # noqa: BLE001 - an unanalyzable profile is a stage fact
        return _python_stage(
            available=False,
            max_deviation_mm=None,
            total=None,
            sample=[],
            unavailable_reason=f"analytic profile check failed: {error}",
        )
    sample: list[dict[str, Any]] = []
    for contour in report.get("contours") or []:
        if not isinstance(contour, dict):
            continue
        gap = _finite_non_negative(contour.get("max_join_gap_mm"))
        if gap is None:
            continue
        names = contour.get("entities")
        sample.append(
            {
                "entity": (
                    "/".join(str(name) for name in names[:2]) if isinstance(names, list) else None
                ),
                "kind": "contour",
                "measurement": "max_join_gap",
                "deviation_mm": gap,
                "reason": "closed contour" if contour.get("closed") else "open contour",
            }
        )
    near = _finite_non_negative(report.get("near_tolerance_max_gap_mm"))
    if near is not None and near > max((item["deviation_mm"] for item in sample), default=0.0):
        sample.append(
            {
                "entity": None,
                "kind": "join",
                "measurement": "near_tolerance_max_gap",
                "deviation_mm": near,
                "reason": "endpoints joined only by the closure tolerance",
            }
        )
    return _python_stage(
        available=True,
        max_deviation_mm=max((item["deviation_mm"] for item in sample), default=None),
        total=len(sample),
        sample=sample,
        unavailable_reason=None,
    )


def attach_python_stage_evidence(
    result: dict[str, Any], operations: list[dict[str, Any]] | None
) -> dict[str, Any]:
    """Merge the parse and profile-check stage verdicts into sketch records.

    BUG-241: only the native ``section_regenerate`` / ``complete_feature``
    stages reached a result, so a refused sketch could not be told apart from a
    profile that was already open before the solver ran. The two Python stages
    are merged into the record's ``geometry_deviation.stages``; a record the
    executor never measured gets an explicit unavailable block instead of a
    fabricated measurement.
    """
    records = result.get("operations")
    if not isinstance(records, list) or not isinstance(operations, list):
        return result
    for record in records:
        if not isinstance(record, dict):
            continue
        index = record.get("index")
        if type(index) is not int or not 0 <= index < len(operations):
            continue
        operation = operations[index]
        if not isinstance(operation, dict):
            continue
        if operation.get("op") not in ("sketch", "update_sketch_geometry"):
            continue
        stages: dict[str, Any] = {}
        normalization = operation.get("arc_endpoint_normalization")
        if isinstance(normalization, dict):
            stages["parse"] = parse_stage(normalization)
        # BUG-242/#4: an explicit arc re-seat is its own input stage; the
        # native stages below stay the only record of solver drift.
        reseat = operation.get("arc_reseat_receipt")
        if isinstance(reseat, dict) and reseat.get("applied"):
            stages["arc_reseat"] = arc_reseat_stage(reseat)
        if isinstance(operation.get("entities"), list) and operation["entities"]:
            stages["python_profile_check"] = python_profile_check_stage(
                operation["entities"], operation.get("closure_tolerance_mm")
            )
        if not stages:
            continue
        block = record.get("geometry_deviation")
        if not isinstance(block, dict):
            block = unavailable_geometry_deviation(
                "the executor reported no geometry deviation for this operation"
            )
            record["geometry_deviation"] = block
        merged = dict(block.get("stages") or {})
        merged.update(stages)
        block["stages"] = merged
    return result


def attach_failed_operation_geometry_deviation(result: dict[str, Any]) -> dict[str, Any]:
    """Copy the deviation summary of the failing record onto ``failed_operation``.

    BUG-241: the compact failure block used to omit the measured deviation, so a
    refused sketch had to be diagnosed from the full operation record. The key
    stays absent when no failing index, no record or no measurement exists.
    """
    block = result.get("failed_operation")
    if not isinstance(block, dict):
        return result
    index = block.get("index")
    if type(index) is not int:
        return result
    operations = result.get("operations")
    if not isinstance(operations, list) or not 0 <= index < len(operations):
        return result
    record = operations[index]
    deviation = record.get("geometry_deviation") if isinstance(record, dict) else None
    summary = geometry_deviation_summary(deviation)
    if summary:
        block["geometry_deviation_summary"] = summary
    return result
