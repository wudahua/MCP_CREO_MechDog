"""FEAT-012 / FEAT-008: one bounded failure context for failed jobs.

The native executor publishes ``failed_operation`` beside
``failed_operation_index`` with only reported facts: the failing input's index,
operation kind, stage, names, the failing Toolkit call and its raw ``ProError``
(or an explicit null plus a provenance ``source``), a length-bounded message,
and — for placement failures — the caller's own 4x4 row-vector matrix with its
determinant and orthogonality residual. The matrix is echoed, never
orthonormalized, normalized or transposed, and the batch rollback stays atomic.

This module keeps persisted job results on that frozen contract. Legacy
executors that only published an index are backfilled from fields the result
already carries (``failed_stage``, ``failed_toolkit_call`` and the requested
operations); no Toolkit code is ever fabricated.
"""

from __future__ import annotations

import json
import math
from typing import Any

from creo_mechdog.rotation_admission import (
    ADMISSION_TOLERANCE,
    NEAR_ORTHONORMAL_TOLERANCE,
    PRECISION_ADVICE,
    tolerance_text,
    validate_tolerance,
)

#: The raw message is cut to this many characters (the native producer cuts at
#: the same byte budget). ``message_truncated`` records that a cut happened.
FAILED_OPERATION_MESSAGE_LIMIT = 512

#: Operations that place a component with a caller-supplied pose. Only these
#: carry the echoed 4x4 matrix, determinant and orthogonality residual.
PLACEMENT_OPERATIONS = ("assemble_component", "component_placement")

PRO_ERROR_SOURCES = ("toolkit", "unsupported")

_MATRIX_FIELDS = (
    "input_matrix",
    "matrix_source",
    # BUG-133/FEAT-012: the request's own convention and the effective gate, so
    # the reported numbers can be checked against the admission the entry used.
    "matrix_convention",
    "admission_tolerance",
    "determinant",
    "orthogonality_residual",
    # BUG-045/FEAT-012: the numerical class of the admitted pose plus an
    # actionable note. Advice never claims a cause for a kernel rejection.
    "precision_class",
    "precision_advice",
)


def _text(value: Any) -> str | None:
    return value if isinstance(value, str) and value else None


def _integer(value: Any) -> int | None:
    # A Toolkit code may be negative; only its type matters.
    return value if type(value) is int and not isinstance(value, bool) else None


def _number(value: Any) -> float | None:
    if type(value) not in (int, float) or isinstance(value, bool):
        return None
    number = float(value)
    return number if math.isfinite(number) else None


def _vector3(value: Any) -> list[float] | None:
    if not isinstance(value, list) or len(value) != 3:
        return None
    numbers: list[float] = []
    for item in value:
        number = _number(item)
        if number is None:
            return None
        numbers.append(number)
    return numbers


def bounded_message(value: Any) -> tuple[str | None, bool]:
    """Return the raw message cut to the fixed bound, plus the cut flag."""
    if not isinstance(value, str) or not value:
        return None, False
    if len(value) <= FAILED_OPERATION_MESSAGE_LIMIT:
        return value, False
    return value[:FAILED_OPERATION_MESSAGE_LIMIT], True


def _determinant(rotation: list[list[float]]) -> float:
    return (
        rotation[0][0] * (rotation[1][1] * rotation[2][2] - rotation[1][2] * rotation[2][1])
        - rotation[0][1] * (rotation[1][0] * rotation[2][2] - rotation[1][2] * rotation[2][0])
        + rotation[0][2] * (rotation[1][0] * rotation[2][1] - rotation[1][1] * rotation[2][0])
    )


def _orthogonality_residual(rotation: list[list[float]]) -> float:
    residual = 0.0
    for left in range(3):
        for right in range(3):
            dot = sum(rotation[left][k] * rotation[right][k] for k in range(3))
            residual = max(residual, abs(dot - (1.0 if left == right else 0.0)))
    return residual


def _euler_rows(euler: list[float]) -> list[list[float]]:
    """Mirror of native/assembly_pose.h: row vectors, transposed Rz Ry Rx."""
    radians = math.pi / 180
    x, y, z = (component * radians for component in euler)
    cx, sx = math.cos(x), math.sin(x)
    cy, sy = math.cos(y), math.sin(y)
    cz, sz = math.cos(z), math.sin(z)
    columns = (
        [cz * cy, cz * sy * sx - sz * cx, cz * sy * cx + sz * sx],
        [sz * cy, sz * sy * sx + cz * cx, sz * sy * cx - cz * sx],
        [-sy, cy * sx, cy * cx],
    )
    return [[columns[column][row] for column in range(3)] for row in range(3)]


def _precision(residual: float, tolerance: float = ADMISSION_TOLERANCE) -> dict[str, Any]:
    """Classify the admitted rotation; advice is a numerical fact, not a cause."""
    if residual > tolerance:
        return {"precision_class": "invalid", "precision_advice": None}
    if residual <= NEAR_ORTHONORMAL_TOLERANCE:
        return {"precision_class": "strict", "precision_advice": None}
    return {
        "precision_class": "near_orthonormal",
        "precision_advice": PRECISION_ADVICE.format(
            tolerance=tolerance_text(tolerance), residual=residual
        ),
    }


def _canonical_rows(rotation: list[list[float]], convention: str) -> list[list[float]]:
    """FEAT-012/T2: the row form every gate measures; transposed exactly once."""
    if convention != "column":
        return rotation
    return [[rotation[column][row] for column in range(3)] for row in range(3)]


def _matrix_block(
    rotation: list[list[float]],
    translation: list[float],
    source: str,
    convention: str = "row",
    tolerance: float | None = ADMISSION_TOLERANCE,
) -> dict[str, Any]:
    # The echoed matrix stays the caller's own array; only the measurement uses
    # the canonical row form.
    measured = _canonical_rows(rotation, convention)
    determinant = _determinant(measured)
    residual = _orthogonality_residual(measured)
    if not math.isfinite(determinant) or not math.isfinite(residual):
        return {}
    matrix = [[float(rotation[row][column]) for column in range(3)] + [0.0] for row in range(3)]
    matrix.append([float(value) for value in translation] + [1.0])
    effective = ADMISSION_TOLERANCE if tolerance is None else tolerance
    return {
        "input_matrix": matrix,
        "matrix_source": source,
        "matrix_convention": convention,
        "admission_tolerance": tolerance,
        "determinant": determinant,
        "orthogonality_residual": residual,
        **_precision(residual, effective),
    }


def placement_matrix(operation: Any) -> dict[str, Any]:
    """Echo the requested pose as the 4x4 row-vector matrix the kernel receives.

    A ``rotation_matrix`` input is echoed verbatim (no repair or transpose); a
    three-angle ``rotation`` input is expanded with the same row-vector
    convention the native side uses and tagged ``matrix_source: "euler"``.
    Unusable input leaves every matrix field null.
    """
    if not isinstance(operation, dict):
        return {}
    translation = operation.get("translation")
    translation = [0.0, 0.0, 0.0] if translation is None else _vector3(translation)
    if translation is None:
        return {}
    raw_matrix = operation.get("rotation_matrix")
    if raw_matrix is not None:
        if not isinstance(raw_matrix, list) or len(raw_matrix) != 3:
            return {}
        rotation: list[list[float]] = []
        for row in raw_matrix:
            numbers = _vector3(row)
            if numbers is None:
                return {}
            rotation.append(numbers)
        convention = operation.get("rotation_convention")
        convention = "row" if convention is None else convention
        if convention not in ("row", "column"):
            return {}
        try:
            tolerance: float | None = validate_tolerance(operation.get("rotation_tolerance"))
        except ValueError:
            tolerance = None
        return _matrix_block(rotation, translation, "rotation_matrix", convention, tolerance)
    euler = operation.get("rotation")
    euler = [0.0, 0.0, 0.0] if euler is None else _vector3(euler)
    if euler is None:
        return {}
    return _matrix_block(_euler_rows(euler), translation, "euler")


def _vector4(value: Any) -> list[float] | None:
    if not isinstance(value, list) or len(value) != 4:
        return None
    numbers: list[float] = []
    for item in value:
        number = _number(item)
        if number is None:
            return None
        numbers.append(number)
    return numbers


def _native_matrix(block: dict[str, Any]) -> dict[str, Any]:
    """Project a native matrix echo, recomputing only arithmetic on that echo."""
    matrix = block.get("input_matrix")
    if not isinstance(matrix, list) or len(matrix) != 4:
        return {}
    rows: list[list[float]] = []
    for row in matrix:
        numbers = _vector4(row)
        if numbers is None:
            return {}
        rows.append(numbers)
    rotation = rows[:3]
    convention = _text(block.get("matrix_convention")) or "row"
    measured = _canonical_rows(rotation, convention)
    try:
        tolerance: float | None = validate_tolerance(block.get("admission_tolerance"))
    except ValueError:
        tolerance = None
    determinant = _number(block.get("determinant"))
    residual = _number(block.get("orthogonality_residual"))
    residual = residual if residual is not None else _orthogonality_residual(measured)
    return {
        "input_matrix": rows,
        "matrix_source": _text(block.get("matrix_source")),
        "matrix_convention": convention,
        "admission_tolerance": tolerance,
        "determinant": determinant if determinant is not None else _determinant(measured),
        "orthogonality_residual": residual,
        **_precision(residual, ADMISSION_TOLERANCE if tolerance is None else tolerance),
    }


def annotate_failed_operation(result: dict[str, Any], inputs: Any = None) -> dict[str, Any]:
    """Publish one bounded ``failed_operation`` block on a failed result.

    Successful results never carry the block. On failure every key is present
    and stable; a value the result cannot support stays ``null`` and
    ``pro_error_source`` says whether the code came from a real Toolkit call
    (``toolkit``) or was unavailable (``unsupported``).
    """
    if not isinstance(result, dict):
        return result
    if result.get("success") is True:
        result.pop("failed_operation", None)
        return result
    operations = inputs if isinstance(inputs, list) else None
    native = result.get("failed_operation")
    native = native if isinstance(native, dict) else {}
    index = _integer(native.get("index"))
    if index is None:
        index = _integer(result.get("failed_operation_index"))
    failing = None
    if operations is not None and index is not None and 0 <= index < len(operations):
        candidate = operations[index]
        failing = candidate if isinstance(candidate, dict) else None
    operation = _text(native.get("operation"))
    if operation is None and failing is not None:
        operation = _text(failing.get("op"))
    block: dict[str, Any] = {
        "index": index,
        "operation": operation,
        "stage": _text(native.get("stage")) or _text(result.get("failed_stage")),
        "feature_label": (
            _text(native.get("feature_label"))
            or _text(failing.get("label") if failing is not None else None)
        ),
        "sketch_name": (
            _text(native.get("sketch_name"))
            or _text(failing.get("sketch") if failing is not None else None)
        ),
        "toolkit_call": (
            _text(native.get("toolkit_call")) or _text(result.get("failed_toolkit_call"))
        ),
    }
    if "pro_error" in native or "pro_error_source" in native:
        pro_error = _integer(native.get("pro_error"))
        source = _text(native.get("pro_error_source"))
        source = (
            source
            if source in PRO_ERROR_SOURCES
            else ("toolkit" if pro_error is not None else "unsupported")
        )
    else:
        code = _integer(result.get("toolkit_code"))
        if block["toolkit_call"] and code is not None:
            pro_error, source = code, "toolkit"
        else:
            pro_error, source = None, "unsupported"
    raw_message = native.get("message")
    if isinstance(native.get("solver"), dict):
        from creo_mechdog.geometry_deviation import normalize_solver_receipt

        block["solver"] = normalize_solver_receipt(native["solver"])
    # Feature status is a separate observation, never a raw ProError. Keep
    # bounded pre-rollback ids/states already reported by the native health gate.
    features = result.get("failed_features")
    if isinstance(features, list) and features:
        sample = []
        for feature in features[:20]:
            if not isinstance(feature, dict):
                continue
            sample.append(
                {
                    "id": _integer(feature.get("id")),
                    "name": (_text(feature.get("name")) or "")[:128] or None,
                    "type": _integer(feature.get("type")),
                    "status": _integer(feature.get("status")),
                }
            )
        block["failed_features"] = {
            "total": len(features),
            "sample": sample,
            "truncated": len(features) > len(sample),
        }
    if not isinstance(raw_message, str) or not raw_message:
        raw_message = result.get("message")
    message, truncated = bounded_message(raw_message)
    if native.get("message_truncated") is True:
        truncated = True
    placement: dict[str, Any] = {}
    if block["operation"] in PLACEMENT_OPERATIONS:
        placement = _native_matrix(native) or placement_matrix(failing)
    block.update(
        {
            "pro_error": pro_error,
            "pro_error_source": source,
            "message": message,
            "message_truncated": truncated,
            **{field: placement.get(field) for field in _MATRIX_FIELDS},
            # DEV-092/T4: pre-parse failures name the constraint slot; a
            # whole-group solve failure keeps the index null.
            "failed_constraint_index": _integer(native.get("failed_constraint_index")),
            "failed_constraint_type": _text(native.get("failed_constraint_type")),
            "constraint_stage": _text(native.get("constraint_stage")),
            "constraint_reason": _text(native.get("constraint_reason")),
        }
    )
    if "placement_matches_constraints" in native:
        matches = native["placement_matches_constraints"]
        block["placement_matches_constraints"] = matches if isinstance(matches, bool) else None
        for field in (
            "max_distance_error_mm",
            "max_angle_error_deg",
            "distance_tolerance_mm",
            "angle_tolerance_deg",
        ):
            block[field] = _number(native.get(field))
    # G (report 2026-11-29 §3.2): a single connect-phase failure never ran a
    # model operation. The honest recovery is a NEW job with the same inputs -
    # never a replay of this job object, which would reuse the stale connection
    # state that just failed.
    call = (block.get("toolkit_call") or "").lower()
    if block.get("stage") == "connect" or call.startswith("connect_creo"):
        code = block.get("pro_error")
        advice = (
            "This failure happened while connecting to Creo, before any operation ran. "
            "Check creo_session_status; if the channel is connected again, submit a NEW "
            "job with the same operations (a new job_id). Do not replay or re-run this "
            "job object: a replay reuses the stale connection state that just failed."
        )
        if code == -4:
            advice += (
                " toolkit_code=-4 is a transient not-found during connect and was "
                "observed to succeed on immediate resubmission (report job "
                "9aaf1397d76b483ca9896595f91ff00e); if it repeats, call "
                "creo_startup_status(retry=true) before resubmitting."
            )
        block["connect_failure"] = {
            "phase": "connect",
            "toolkit_code": code,
            "model_unchanged": (
                result.get("model_unchanged") if result.get("model_unchanged") is not None else None
            ),
            "resubmit_as_new_job": True,
            "replay_this_job": False,
            "advice": advice,
        }
    result["failed_operation"] = block
    if isinstance(failing, dict):
        echoed: dict[str, Any] = {}
        for key in ("references", "reference", "plane", "tool", "target", "feature"):
            val = failing.get(key)
            if val is not None:
                echoed[key] = val
        if echoed:
            try:
                blob = json.dumps(echoed, ensure_ascii=False)
                if len(blob) <= 800:
                    block["input_echo"] = echoed
                else:
                    block["input_echo_json_preview"] = blob[:800]
            except (TypeError, ValueError):
                pass
    block["operations_scope_note"] = (
        "result.operations lists only operations completed before this failure; "
        "the failing operation is reported in failed_operation (index="
        + str(block.get("index"))
        + ")."
    )
    return result
