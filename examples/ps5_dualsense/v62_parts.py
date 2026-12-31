"""FEAT-284 V6.2 surface-transition and icon-smoothness refinement (preserves V6.1).

Refinements over V6.1 (``v61_parts.py``):
1. Reverse-order large transition blends on ``white_shell`` BEFORE carving:
   - ``shoulder_blend`` (R=8.0 mm with ``propagate_tangent_chain=True`` on the
     26.5–27.1 mm shoulder return seam, replacing V6.1's post-carve R=1.2 mm)
     eliminates the hard shading split in the right view.
   - ``grip_blend`` (R=8.0 mm with ``propagate_tangent_chain=True`` on the
     36.0–41.5 mm inner grip root seam, up from V6.1's R=4.5 mm) eliminates the
     sharp crease/shadow at the grip root in isometric and closeup views.
2. High-segment 48-gon circle ring on ``btn_cir`` (outer r=1.9305 mm, inner
   r=1.254 mm) so the engraved ``○`` icon renders visually circular even under
   Creo's default viewport shading tessellation, while remaining fully compatible
   with C2 ``surface_selector`` bi-color optical recoloring.
"""

from __future__ import annotations

import math
from copy import deepcopy
from typing import Any

from examples.ps5_dualsense.v6_parts import (
    V6_FRONT_KEY_CENTERS,
    v6_clearance_pairs,
    v6_front_key_surface_queries,
    v6_white_shell_carve_ops,
    v6_white_shell_normal_pockets_ops,
)
from examples.ps5_dualsense.v61_parts import (
    all_v61_part_plans,
    assembly_ops,
    assembly_stages,
    icon_finish,
    rounded,
    v61_focused_views,
    v61_recolor_op,
)

V62_CIRCLE_SEGMENTS = 48
V62_CIRCLE_OUTER_R_MM = 1.65 * 1.17
V62_CIRCLE_INNER_R_MM = 1.65 * 0.76


def poly_ring_entities(
    cx: float,
    cy: float,
    radius: float,
    segments: int,
    prefix: str,
) -> list[dict[str, Any]]:
    """Build a closed regular N-gon loop in XY as explicit ``line`` entities."""
    pts = [
        [
            round(cx + radius * math.cos(2.0 * math.pi * i / segments), 6),
            round(cy + radius * math.sin(2.0 * math.pi * i / segments), 6),
        ]
        for i in range(segments)
    ]
    return [
        {
            "name": f"{prefix}{i}",
            "type": "line",
            "start": pts[i],
            "end": pts[(i + 1) % segments],
        }
        for i in range(segments)
    ]


def v62_shoulder_round() -> dict[str, Any]:
    """Pre-carve R=8.0 mm tangent-chain blend on the shoulder return seam."""
    return rounded(
        "shoulder_blend",
        8.0,
        length_range_mm=[26.5, 27.1],
        propagate_tangent_chain=True,
    )


def v62_grip_round() -> dict[str, Any]:
    """Pre-carve R=8.0 mm tangent-chain blend on the inner grip-to-body seam."""
    return rounded(
        "grip_blend",
        8.0,
        length_range_mm=[36.0, 41.5],
        z_range_mm=[-15.0, 20.0],
        propagate_tangent_chain=True,
    )


def v62_white_shell_pre_carve_stages() -> list[list[dict[str, Any]]]:
    """Stages applied to the base solidified white shell before A1 surface probing."""
    return [
        [v62_shoulder_round()],
        [v62_grip_round()],
        v6_white_shell_carve_ops(),
    ]


def v62_white_shell_post_a1_stages(frames: list[dict[str, Any]]) -> list[list[dict[str, Any]]]:
    """Normal-aligned front key pockets cut using A1 frames measured on V6.2 shell."""
    return [v6_white_shell_normal_pockets_ops(frames)]


def refine_circle_button_v62(ops: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Replace ``btn_cir`` circle loops with 48-gon loops to eliminate facet polygons."""
    out = deepcopy(ops)
    out[-2]["entities"] = poly_ring_entities(
        0.0, 0.0, V62_CIRCLE_OUTER_R_MM, V62_CIRCLE_SEGMENTS, "co"
    ) + poly_ring_entities(0.0, 0.0, V62_CIRCLE_INNER_R_MM, V62_CIRCLE_SEGMENTS, "ci")
    return out


def all_v62_part_plans() -> dict[str, list[list[dict[str, Any]]]]:
    """Return all 23 V6.2 part plans (preserving V6.1 plans untouched)."""
    plans = deepcopy(all_v61_part_plans())
    # Replace V6.1's R=4.5 grip_blend stage (index 3) with V6.2's shoulder R=8.0 + grip R=8.0
    plans["white_shell"] = (
        plans["white_shell"][:3]
        + [[v62_shoulder_round()], [v62_grip_round()]]
        + plans["white_shell"][4:]
    )
    plans["btn_cir"][0] = refine_circle_button_v62(plans["btn_cir"][0])
    return plans


def v62_focused_views() -> dict[str, dict[str, Any]]:
    """Return the exact same 5 focused 1920x1080 views as V6.1 for direct visual comparison."""
    return deepcopy(v61_focused_views())


__all__ = [
    "V62_CIRCLE_INNER_R_MM",
    "V62_CIRCLE_OUTER_R_MM",
    "V62_CIRCLE_SEGMENTS",
    "V6_FRONT_KEY_CENTERS",
    "all_v62_part_plans",
    "assembly_ops",
    "assembly_stages",
    "icon_finish",
    "poly_ring_entities",
    "refine_circle_button_v62",
    "v61_recolor_op",
    "v62_focused_views",
    "v62_grip_round",
    "v62_shoulder_round",
    "v62_white_shell_post_a1_stages",
    "v62_white_shell_pre_carve_stages",
    "v6_clearance_pairs",
    "v6_front_key_surface_queries",
]
