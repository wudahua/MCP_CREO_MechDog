"""Managed model-name and plate-spec validation (DEV-119).

Split out of ``bridge.py``; the bridge facade re-exports these names so
``bridge.normalize_model_name`` / ``bridge.validate_spec`` stay importable.
"""

from __future__ import annotations

import math
import re

MODEL_NAME = re.compile(r"[a-z0-9][a-z0-9_]{0,30}\Z")
MODEL_NAME_RULE = (
    "model_name must be 1-31 characters of lowercase letters, digits and "
    "underscores, starting with a letter or digit; uppercase input is normalized "
    "to lowercase (BUG-069)"
)
#: Prefix every rejection keeps, so a caller can key on one stable sentence.
MODEL_NAME_PREFIX = "model_name must be 1-31 characters"
MODEL_NAME_CHARACTERS = frozenset("abcdefghijklmnopqrstuvwxyz0123456789_")
MODEL_NAME_MAX_LENGTH = 31


def normalize_model_name(value: str) -> str:
    """Validate and normalize a managed model name (see MODEL_NAME_RULE).

    A rejection names the actual cause - type, empty input, length, first
    character or the illegal characters themselves - instead of repeating the
    whole rule (which used to mention the uppercase normalization even when the
    name was refused for its length). Uppercase is still accepted and lowered.
    """
    if not isinstance(value, str):
        raise ValueError(
            f"{MODEL_NAME_PREFIX}; got {type(value).__name__}, not a string. Example: 'bracket_01'"
        )
    normalized = value.lower()
    if not normalized:
        raise ValueError(f"{MODEL_NAME_PREFIX}; it is empty. Example: 'bracket_01'")
    if len(normalized) > MODEL_NAME_MAX_LENGTH:
        raise ValueError(
            f"{MODEL_NAME_PREFIX}; {len(normalized)} characters were given, at most "
            f"{MODEL_NAME_MAX_LENGTH} are allowed"
        )
    illegal = sorted({character for character in normalized} - MODEL_NAME_CHARACTERS)
    if illegal:
        listed = ", ".join(repr(character) for character in illegal)
        raise ValueError(
            f"{MODEL_NAME_PREFIX} of lowercase letters, digits and underscores; "
            f"{listed} cannot be used"
            + (" (uppercase is lowercased)" if value != normalized else "")
        )
    if not MODEL_NAME.fullmatch(normalized):
        raise ValueError(
            f"{MODEL_NAME_PREFIX} and must start with a letter or digit; "
            f"{normalized[0]!r} cannot start a model name"
        )
    return normalized


def validate_spec(
    length: float,
    width: float,
    thickness: float,
    radius: float,
    holes: list[dict],
    model_name: str | None = None,
) -> dict:
    values = {"length": length, "width": width, "thickness": thickness, "radius": radius}
    for name, v in values.items():
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
            raise ValueError(f"{name} must be a finite number in mm")
    if not 1 <= length <= 1000 or not 1 <= width <= 1000 or not 0.1 <= thickness <= 1000:
        raise ValueError("Supported size: length/width 1–1000 mm, thickness 0.1–1000 mm")
    if radius < 0 or radius >= min(length, width) / 2:
        raise ValueError("corner_radius must be >= 0 and less than half the shorter side")
    if model_name is not None:
        model_name = normalize_model_name(model_name)
    if len(holes) > 50:
        raise ValueError("At most 50 through holes are supported")
    checked: list[dict] = []
    for i, h in enumerate(holes):
        if set(h) != {"x", "y", "diameter"}:
            raise ValueError(f"Hole {i + 1} requires exactly x, y and diameter")
        for v in h.values():
            if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
                raise ValueError(f"Hole {i + 1} contains a non-finite number")
        if h["diameter"] <= 0:
            raise ValueError(f"Hole {i + 1}: diameter must be positive")
        qx = abs(h["x"]) - (length / 2 - radius)
        qy = abs(h["y"]) - (width / 2 - radius)
        signed_distance = math.hypot(max(qx, 0), max(qy, 0)) + min(max(qx, qy), 0) - radius
        if signed_distance + h["diameter"] / 2 >= -1e-4:
            raise ValueError(f"Hole {i + 1} intersects or touches the outer boundary")
        for j, prior in enumerate(checked):
            if (
                math.hypot(h["x"] - prior["x"], h["y"] - prior["y"])
                <= (h["diameter"] + prior["diameter"]) / 2 + 1e-4
            ):
                raise ValueError(f"Holes {j + 1} and {i + 1} overlap or touch")
        checked.append({k: float(v) for k, v in h.items()})
    return {**{k: float(v) for k, v in values.items()}, "holes": checked, "model_name": model_name}
