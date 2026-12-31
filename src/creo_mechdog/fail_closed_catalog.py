"""FEAT-279: explicit Fail-Closed capability catalog and surface_loft contract.

Why this exists (2026-12-31 patterned-handle feedback, problems 2/3/6):
- ``keyword='conic'`` matched ``round`` / ``surface_round`` (edge-round cross
  section ``conic_rho``), misleading callers into believing sketch Conic
  sections exist.
- ``keyword='style'`` matched ``creo_drawing_view_update`` (drawing view line
  style), unrelated to native Style surfaces.
- ``keyword='trajpar'`` matched nothing at all and left no Fail-Closed reason
  or callback-free alternative.
- ``surface_loft``'s 32-section cap and feature-id vs PRO_CURVE-id namespaces
  were only discoverable after a failed job.

This module keeps declarative entries in one place; it never turns an
unverified feature into an open capability.
"""

from __future__ import annotations

from typing import Any

SURFACE_LOFT_CONTRACT_NOTES: dict[str, Any] = {
    "sections_max": 32,
    "sections_max_includes_point": True,
    "point_sections_max": 1,
    "point_sections_position": "only sections[0] or sections[-1]",
    "guides_max": 8,
    "resident_panel_sections_max": 8,
    "two_plus_non_smooth_sections_max": 2,
    "id_namespaces": (
        "sections[].id for kind='curve' is a PRO_CURVE geometry ID (item type 62), NOT a "
        "PRO_FEATURE feature ID. BUG-415 resolves an id that hits a PRO_FEATURE owning "
        "exactly one non-composite PRO_CURVE automatically and reports "
        "section_sources[].resolved_from_feature_id; non-curve or multi-curve features "
        "are refused before create (SURFACE_LOFT_INPUT_REJECTED) with candidate_curve_ids. "
        "One-call discovery: creo_inspect_model(detail='full', section='features', "
        "include_geometry_ids=true) -> curve_geometry_ids."
    ),
    "curve_id_receipt_field": (
        "curve_from_points returns both feature_id (PRO_FEATURE) and curve_id "
        "(PRO_CURVE geometry id); pass curve_id into {kind:'curve',id}."
    ),
    "craft_precheck": (
        "Native pre-create block craft_precheck reports non-blocking warnings (adjacent "
        "correspondence displacement, area drop >20% / growth >25%, centroid-path bend "
        "radius vs max section radius <1.0, dominant lobe phase step >0.30 cycles/station) "
        "and hard-rejects coincident adjacent non-point sections (SURFACE_LOFT_PRECHECK_REJECTED) "
        "before creating anything."
    ),
    "end_cap_extrapolation": (
        "Never clamp station parameter s to S_TOTAL to synthesize end caps (it emits "
        "coincident end sections). Extrapolate along the end tangent: C_end + n_end * (s - S_TOTAL)."
    ),
    "compact_receipt": (
        "section_sources (with ids and resolved_from_feature_id) and compact craft_precheck "
        "warnings survive detail='compact'; full adjacent_pairs and section_metrics are "
        "returned with detail='full'."
    ),
}

CATALOG: tuple[dict[str, Any], ...] = (
    {
        "capability": "sketch_conic_section",
        "aliases": ["conic", "conic_section", "conic_sketch", "conic_profile"],
        "status": "fail_closed_unsupported",
        "verified": False,
        "summary_zh": "草绘截面 Conic（原生参数化圆锥曲线截面）未作为已验证能力开放。",
        "keyword_disambiguation": (
            "keyword='conic' 命中的 round / surface_round 是边缘圆角横截面形状参数 conic_rho，"
            "与截面草绘 Conic 曲线不是一回事，严禁拿 surface_round 冒充 Conic 截面。"
        ),
        "do_not_use_as_substitute": ["surface_round(round_type='conic')"],
        "callback_free_alternatives": [
            {
                "route": "sketch circle / ellipse / arc primitives",
                "when": "圆锥曲线恰好为圆或椭圆（精确二次曲线）时，直接用草绘圆/椭圆弧表达。",
            },
            {
                "route": "exact mathematical conic points -> creo_curve_from_points / sketch_spline",
                "when": "抛物线或双曲线截面：按精确解析方程取足够密采样点拟合 B-spline，并在报告中如实标注为采样插值逼近（核对 max_point_error_mm），不宣称原生参数化 Conic 约束。",
            },
        ],
    },
    {
        "capability": "native_style_surface",
        "aliases": ["style", "style_surface", "native_style"],
        "status": "fail_closed_unsupported",
        "verified": False,
        "summary_zh": "原生 Style 曲面（交互造型面）未作为已验证原生工具开放。",
        "keyword_disambiguation": (
            "keyword='style' 目前仅命中 creo_drawing_view_update（工程图视图线型/比例修改），"
            "与原生 Style 曲面无关。"
        ),
        "do_not_use_as_substitute": ["drawing_view_update"],
        "callback_free_alternatives": [
            {
                "route": "surface_loft (smooth, element_tree)",
                "when": "用多截面曲线放样逼近造型曲面；端部切向/曲率边界以 element_tree 已验证范围为限。",
            },
            {
                "route": "boundary blend / CrossCAD-IR surface exchange (creo_crosscad_import)",
                "when": "跨端已有曲面网格/曲面定义时走显式交换并检查 GAP 与实机重开证据。",
            },
        ],
    },
    {
        "capability": "variable_section_sweep_trajpar",
        "aliases": ["trajpar", "vss", "variable_section_sweep", "graph_trajpar"],
        "status": "fail_closed_unsupported",
        "verified": False,
        "summary_zh": (
            "带 trajpar 关系式/图形驱动的原生可变截面扫描（VSS）保持 Fail-Closed"
            "（FEAT-271 Task 2.2 实机探针已记录 trajpar 关系式 API 硬缺口 GAP）；"
            "creo_sweep 当前是定截面扫描，不能通过自造 trajpar 参数使用。"
        ),
        "keyword_disambiguation": (
            "keyword='sweep' 只返回定截面 creo_sweep / op sweep；keyword='trajpar' 零命中"
            "不代表可以用未知字段去试 VSS。"
        ),
        "do_not_use_as_substitute": ["sweep with custom trajpar fields"],
        "callback_free_alternatives": [
            {
                "route": "multi-station surface_loft (<= 32 sections, interpolation='smooth')",
                "when": "把设计参数沿站位离散为显式截面轮廓曲线（解析生成闭合点集，curve_from_points 或草绘曲线）。",
                "constraints": [
                    "截面上限 32（含端部收敛点）；首尾收敛点最多 1 个。",
                    "减少扭转角或链接扭转使每站主导谐波相位步进 <= 0.30 瓣周期（craft_precheck.phase_aliasing）。",
                    "端帽站位必须沿端切向直线外推 C_end + n_end*(s-S_TOTAL)，禁止 clamp 到端点导致相邻截面重合。",
                    "验收 craft_precheck 无面积骤降 >20% 与混叠告警，并实机核对放样前后体积/面积（不能只信 feature_status）。",
                ],
            }
        ],
    },
    {
        "capability": "surface_loft_curve_boundary_tangent_and_g2",
        "aliases": ["loft_boundary_tangent", "loft_normal_g2", "g2_boundary_condition"],
        "status": "partial_fail_closed",
        "verified": False,
        "summary_zh": (
            "element_tree surface_loft 的 boundary_conditions 目前仅对首尾 edge 截面开放 "
            "tangent（依赖所属曲面求切向）；独立 curve 截面的端切向约束与 G2 normal/curvature "
            "在未完成原生探针与独立几何证明前保持 Fail-Closed。"
        ),
        "keyword_disambiguation": (
            "不要因为 boundary_conditions 字段存在就对 kind='curve' 传 tangent 或传 "
            "normal / curvature；已验证仅支持首尾 edge 截面的 tangent。"
        ),
        "do_not_use_as_substitute": ["Loft normal(G2) 或独立 curve 端 tangent 伪构造"],
        "callback_free_alternatives": [
            {
                "route": "切向端延曲线截面 + smooth surface_loft",
                "when": "对独立曲线截面要求出口切向时，在截面生成端额外放一段沿目标切向延伸的导圆/过渡截面并检查曲率与面积连续性；如实标注为几何过渡而非原生切向边界条件。",
            }
        ],
    },
)


def surface_fail_closed_catalog() -> list[dict[str, Any]]:
    return [dict(entry) for entry in CATALOG]


def matching_fail_closed_entries(keyword: str | None) -> list[dict[str, Any]]:
    if not keyword:
        return []
    kw = keyword.strip().lower()
    if kw in ("fail_closed", "unsupported", "unavailable", "surface"):
        return surface_fail_closed_catalog()
    hits: list[dict[str, Any]] = []
    for entry in CATALOG:
        aliases = [str(a).lower() for a in entry.get("aliases", ())]
        cap = str(entry.get("capability", "")).lower()
        if any(kw == a or kw in a or a in kw or kw in cap for a in aliases):
            hits.append(dict(entry))
    if kw == "sweep":
        # creo_sweep is constant-section; point at VSS/trajpar boundary so a
        # variable-section caller does not mistake fuzzy hits for VSS support.
        for entry in CATALOG:
            if entry["capability"] == "variable_section_sweep_trajpar" and entry not in hits:
                hits.append(dict(entry))
    return hits
