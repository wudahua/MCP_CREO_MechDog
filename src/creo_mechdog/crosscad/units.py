"""Unit conversions and strict numeric/vector helpers for CrossCAD (MIT)."""

from __future__ import annotations

import math
from typing import Any

M_TO_MM = 1000.0


def m_to_mm(value: float | int) -> float:
    return float(value) * M_TO_MM


def pt2_m_to_mm(pt: list[float] | tuple[float, float]) -> list[float]:
    return [float(pt[0]) * M_TO_MM, float(pt[1]) * M_TO_MM]


def pt3_m_to_mm(pt: list[float] | tuple[float, float, float]) -> list[float]:
    return [float(pt[0]) * M_TO_MM, float(pt[1]) * M_TO_MM, float(pt[2]) * M_TO_MM]


def rad_to_deg(value: float | int) -> float:
    return math.degrees(float(value))


def is_finite_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def is_positive_number(value: Any) -> bool:
    return is_finite_number(value) and float(value) > 0.0


def is_vec3(value: Any) -> bool:
    return isinstance(value, list) and len(value) == 3 and all(is_finite_number(c) for c in value)


def vec_norm(v: list[float] | tuple[float, float, float]) -> float:
    return math.sqrt(float(v[0]) ** 2 + float(v[1]) ** 2 + float(v[2]) ** 2)


def vec_dot(
    a: list[float] | tuple[float, float, float],
    b: list[float] | tuple[float, float, float],
) -> float:
    return float(a[0]) * float(b[0]) + float(a[1]) * float(b[1]) + float(a[2]) * float(b[2])


def vec_cross(
    a: list[float] | tuple[float, float, float],
    b: list[float] | tuple[float, float, float],
) -> list[float]:
    ax, ay, az = float(a[0]), float(a[1]), float(a[2])
    bx, by, bz = float(b[0]), float(b[1]), float(b[2])
    return [
        ay * bz - az * by,
        az * bx - ax * bz,
        ax * by - ay * bx,
    ]


def normalize_vec3(v: list[float] | tuple[float, float, float]) -> list[float]:
    norm = vec_norm(v)
    if norm <= 1e-12:
        raise ValueError("Cannot normalize a zero-length 3D vector")
    return [float(v[0]) / norm, float(v[1]) / norm, float(v[2]) / norm]


def det3(m: list[list[float]]) -> float:
    return (
        m[0][0] * (m[1][1] * m[2][2] - m[1][2] * m[2][1])
        - m[0][1] * (m[1][0] * m[2][2] - m[1][2] * m[2][0])
        + m[0][2] * (m[1][0] * m[2][1] - m[1][1] * m[2][0])
    )
