"""Unit tests for BUG-293 and FEAT-169 (2026-12-15 0.79.0 nail-clipper feedback)."""

from __future__ import annotations

import math
import unittest
from pathlib import Path

from pydantic import ValidationError

from creo_mechdog.job_projection import compact_operation
from creo_mechdog.model_queries import inspect_page
from creo_mechdog.profile_diagnostics import analyze_profile
from creo_mechdog.results.annotations import annotate_profiles
from creo_mechdog.results.status import enforce_compact_budget
from creo_mechdog.schemas.entities import Arc, BSpline, Circle
from creo_mechdog.sketch_primitives import bspline_fit_and_fairness, evaluate_bspline


class Bug293CompactPrecheckTests(unittest.TestCase):
    def test_round_dry_run_precheck_and_matches_survive_compact_projection(self) -> None:
        raw_op = {
            "op": "round",
            "index": 0,
            "label": "dry_top",
            "succeeded": True,
            "execution_status": "succeeded",
            "effect_status": "no_effect",
            "dry_run": True,
            "size": 0.5,
            "resolved_count": 9,
            "edge_filter_matches": [
                {
                    "reference_index": 0,
                    "matched_count": 9,
                    "expected_count": 9,
                    "expected_count_mode": "exact",
                    "matched_edge_ids": list(range(101, 110)),
                    "extra_verbose_blob": "x" * 2000,
                }
            ],
            "precheck": {
                "non_tangent_edge_count": 9,
                "non_tangent_total_length_mm": 118.6489,
                "tangent_edge_ids": [],
                "estimated_material_delta_mm3": -6.3656,
                "suggested_expected_material_delta_mm3": {"min": -8.5935, "max": -4.1376},
                "half_thickness_warning": True,
                "half_thickness_warning_source": "adjacent_wall_span",
                "min_adjacent_wall_width_mm": 1.0,
                "thin_wall_edge_ids": list(range(256, 265)),
                "half_thickness_note": "Keep opposing sides in separate round features.",
            },
        }
        projected = compact_operation(raw_op)
        self.assertTrue(projected["dry_run"])
        self.assertEqual(projected["resolved_count"], 9)
        precheck = projected["precheck"]
        self.assertEqual(precheck["non_tangent_edge_count"], 9)
        self.assertEqual(precheck["tangent_edge_count"], 0)
        self.assertAlmostEqual(precheck["estimated_material_delta_mm3"], -6.3656, places=4)
        self.assertTrue(precheck["half_thickness_warning"])
        self.assertEqual(precheck["min_adjacent_wall_width_mm"], 1.0)
        self.assertEqual(precheck["thin_wall_edge_count"], 9)
        matches = projected["edge_filter_matches"]
        self.assertEqual(matches[0]["matched_count"], 9)
        self.assertNotIn("extra_verbose_blob", matches[0])

    def test_surface_loft_precheck_still_uses_loft_whitelist(self) -> None:
        raw_op = {
            "op": "surface_loft",
            "index": 0,
            "label": "hull",
            "succeeded": True,
            "precheck": {
                "status": "passed",
                "blocking": False,
                "pairs": [{"section": 0, "guide": 0, "gap_mm": 0.0}],
            },
        }
        projected = compact_operation(raw_op)
        self.assertEqual(projected["precheck"], {"status": "passed", "blocking": False})

    def test_32k_budget_trim_keeps_round_precheck_and_sketch_area_agreement(self) -> None:
        result = {
            "success": True,
            "operations": [
                {
                    "op": "round",
                    "index": 0,
                    "label": "dry_top",
                    "succeeded": True,
                    "execution_status": "succeeded",
                    "effect_status": "no_effect",
                    "dry_run": True,
                    "resolved_count": 9,
                    "edge_filter_matches": [{"matched_count": 9, "matched_edge_ids": [1, 2, 3]}],
                    "precheck": {
                        "non_tangent_edge_count": 9,
                        "tangent_edge_ids": [],
                        "estimated_material_delta_mm3": -6.3656,
                        "half_thickness_warning": True,
                    },
                    "bloat": "z" * 35000,
                },
                {
                    "op": "sketch",
                    "index": 1,
                    "label": "p04_sk",
                    "succeeded": True,
                    "execution_status": "succeeded",
                    "effect_status": "committed",
                    "section_area_agreement": {
                        "analytic_mm2": 91.8778,
                        "kernel_mm2": 91.8740,
                        "delta_pct": -0.0041,
                        "status": "ok",
                    },
                    "bloat": "y" * 20000,
                },
            ],
        }
        summary = {"result": result}
        trimmed = enforce_compact_budget(summary)
        ops = trimmed["result"]["operations"]
        self.assertNotIn("bloat", ops[0])
        self.assertNotIn("bloat", ops[1])
        self.assertEqual(ops[0]["precheck"]["non_tangent_edge_count"], 9)
        self.assertTrue(ops[0]["precheck"]["half_thickness_warning"])
        self.assertEqual(ops[0]["edge_filter_matches"][0]["matched_count"], 9)
        self.assertEqual(ops[1]["section_area_agreement"]["status"], "ok")

    def test_sketch_area_mismatch_message_guides_dimensioning_and_tangents(self) -> None:
        result = {
            "operations": [
                {
                    "op": "sketch",
                    "label": "p04_s1",
                    "native_section": {"solved_section_area_mm2": 70.0},
                }
            ]
        }
        req_ops = [
            {
                "op": "sketch",
                "label": "p04_s1",
                "entities": [{"type": "circle", "name": "c1", "center": [0, 0], "radius": 5}],
            }
        ]
        annotate_profiles(result, req_ops)
        agreement = result["operations"][0]["section_area_agreement"]
        self.assertEqual(agreement["status"], "mismatch")
        msg = agreement["warning"]
        self.assertIn("start_tangent/end_tangent", msg)
        self.assertIn("dimensioning='auto'", msg)
        self.assertIn("rather than 'autodim'", msg)


class Feat169BSplineNormalCircleTests(unittest.TestCase):
    def test_bspline_through_points_3pts_with_end_tangents_cubic(self) -> None:
        pts = [[0.0, 0.0], [5.0, 2.0], [10.0, 0.0]]
        b = BSpline(
            type="b_spline",
            name="sp1",
            degree=3,
            through_points=pts,
            start_tangent=[1.0, 1.0],
            end_tangent=[1.0, -1.0],
        )
        self.assertEqual(b.degree, 3)
        self.assertEqual(len(b.control_points), 5)
        self.assertEqual(len(b.knots), 9)
        # Excluded from native serialization
        dumped = b.model_dump()
        self.assertNotIn("start_tangent", dumped)
        self.assertNotIn("end_tangent", dumped)
        self.assertNotIn("through_points", dumped)
        # Passes through all 3 points
        self.assertLess(
            math.dist(evaluate_bspline(b.control_points, b.knots, 3, 0.0), pts[0]), 1e-11
        )
        self.assertLess(
            math.dist(evaluate_bspline(b.control_points, b.knots, 3, 0.5), pts[1]), 1e-11
        )
        self.assertLess(
            math.dist(evaluate_bspline(b.control_points, b.knots, 3, 1.0), pts[2]), 1e-11
        )
        # Endpoint tangent directions match requested vectors
        p0, p1 = b.control_points[0], b.control_points[1]
        t0 = [p1[0] - p0[0], p1[1] - p0[1]]
        t0_len = math.hypot(t0[0], t0[1])
        dot0 = (t0[0] / t0_len) * (1.0 / math.sqrt(2)) + (t0[1] / t0_len) * (1.0 / math.sqrt(2))
        self.assertGreater(dot0, 0.999999)
        pn1, pn = b.control_points[-2], b.control_points[-1]
        tn = [pn[0] - pn1[0], pn[1] - pn1[1]]
        tn_len = math.hypot(tn[0], tn[1])
        dotn = (tn[0] / tn_len) * (1.0 / math.sqrt(2)) + (tn[1] / tn_len) * (-1.0 / math.sqrt(2))
        self.assertGreater(dotn, 0.999999)

    def test_bspline_3pts_error_guidance_and_auto_degree(self) -> None:
        pts = [[0.0, 0.0], [5.0, 2.0], [10.0, 0.0]]
        auto_b = BSpline(type="b_spline", name="sp_auto", through_points=pts)
        self.assertEqual(auto_b.degree, 2)
        with self.assertRaises(ValidationError) as ctx:
            BSpline(type="b_spline", name="sp_bad", degree=3, through_points=pts)
        self.assertIn("omit 'degree'", str(ctx.exception))
        self.assertIn("start_tangent/end_tangent", str(ctx.exception))

    def test_bspline_uniform_fit_residual_is_exact(self) -> None:
        pts = [[0.0, 0.0], [1.0, 0.4], [6.0, 1.2], [10.0, 0.0]]
        b = BSpline(
            type="b_spline",
            name="sp_uni",
            through_points=pts,
            parametrization="uniform",
        )
        fit, _ = bspline_fit_and_fairness(
            b.control_points,
            b.knots,
            b.degree,
            through_points=pts,
            parametrization="uniform",
        )
        self.assertIsNotNone(fit)
        self.assertLess(fit["max_residual_mm"], 1e-11)

    def test_surface_filter_normal_directed_by_default(self) -> None:
        model = {
            "model_id": "m1",
            "name": "plate",
            "revision": 1,
            "kind": "part",
            "status": "verified",
            "inspection": {
                "surfaces": [
                    {"id": 97, "type": 34, "normal": [0.0, 1.0, 0.0], "area_mm2": 500.0},
                    {"id": 81, "type": 34, "normal": [0.0, -1.0, 0.0], "area_mm2": 500.0},
                    {"id": 50, "type": 36, "radius": 4.0, "axis": [0.0, 0.0, -1.0]},
                ]
            },
        }
        page_pos = inspect_page(
            model,
            detail="full",
            section="surfaces",
            surface_filter={"type": "plane", "normal": [0, 1, 0]},
        )
        self.assertEqual([r["id"] for r in page_pos["data"]["surfaces"]], [97])
        self.assertTrue(page_pos["surface_filter"]["normal_directed"])

        page_neg = inspect_page(
            model,
            detail="full",
            section="surfaces",
            surface_filter={"type": "plane", "normal": [0, -1, 0]},
        )
        self.assertEqual([r["id"] for r in page_neg["data"]["surfaces"]], [81])

        page_both = inspect_page(
            model,
            detail="full",
            section="surfaces",
            surface_filter={"type": "plane", "normal": [0, 1, 0], "normal_directed": False},
        )
        self.assertEqual([r["id"] for r in page_both["data"]["surfaces"]], [97, 81])

        # Cylinder axis stays undirected
        page_cyl = inspect_page(
            model,
            detail="full",
            section="surfaces",
            surface_filter={"type": "cylinder", "axis": [0, 0, 1]},
        )
        self.assertEqual([r["id"] for r in page_cyl["data"]["surfaces"]], [50])

    def test_circle_accepts_diameter_alias_and_clear_missing_fields(self) -> None:
        c = Circle(type="circle", name="c1", center=[0.0, 0.0], diameter=6.1)
        self.assertAlmostEqual(c.radius, 3.05, places=6)
        self.assertNotIn("diameter", c.model_dump())
        with self.assertRaises(ValidationError) as ctx_both:
            Circle(type="circle", name="c2", center=[0, 0], radius=3.0, diameter=6.0)
        self.assertIn("not both", str(ctx_both.exception))
        with self.assertRaises(ValidationError) as ctx_missing:
            Circle(type="circle", center=[0, 0], diameter=6.0)  # type: ignore[call-arg]
        self.assertIn("Required: name, center, radius (or diameter)", str(ctx_missing.exception))
        with self.assertRaises(ValidationError) as ctx_arc:
            Arc(type="arc", name="a1", center=[0, 0], diameter=6.0, start_angle=0, end_angle=90)  # type: ignore[call-arg]
        self.assertIn("radius (half of diameter)", str(ctx_arc.exception))

    def test_bspline_profile_has_complete_analytic_area_and_agreement(self) -> None:
        b = BSpline(
            type="b_spline",
            name="top_curve",
            degree=3,
            through_points=[[0.0, 20.0], [15.0, 24.0], [30.0, 20.0]],
            start_tangent=[1.0, 0.3],
            end_tangent=[1.0, -0.3],
        )
        entities = [
            b.model_dump(exclude_none=True),
            {"type": "line", "name": "r", "start": [30.0, 20.0], "end": [30.0, 0.0]},
            {"type": "line", "name": "b", "start": [30.0, 0.0], "end": [0.0, 0.0]},
            {"type": "line", "name": "l", "start": [0.0, 0.0], "end": [0.0, 20.0]},
        ]
        report = analyze_profile(entities)
        self.assertEqual(report["analysis"], "complete")
        self.assertEqual(report["area_status"], "complete")
        self.assertEqual(report["unsupported_entities"], [])
        # BUG-343: denser chord sampling converges to the true NURBS area
        # (de Boor 100k-segment limit = 671.29904 mm2; old 64-seg chord = 671.28794).
        self.assertAlmostEqual(report["material_area_mm2"], 671.298593, places=4)

        result = {
            "operations": [
                {
                    "op": "sketch",
                    "label": "sk_bs",
                    "native_section": {"solved_section_area_mm2": 671.2879385},
                }
            ]
        }
        annotate_profiles(result, [{"op": "sketch", "label": "sk_bs", "entities": entities}])
        agreement = result["operations"][0]["section_area_agreement"]
        self.assertEqual(agreement["status"], "ok")
        self.assertLess(abs(agreement["delta_pct"]), 0.05)

    def test_bspline_tangent_clamped_3pt_no_false_fairness_warning(self) -> None:
        pts = [[0.0, 0.0], [10.0, 5.0], [20.0, 0.0]]
        b = BSpline(
            type="b_spline",
            name="sp_tan",
            degree=3,
            through_points=pts,
            start_tangent=[1.0, 0.8],
            end_tangent=[1.0, -0.8],
        )
        _, fairness = bspline_fit_and_fairness(
            b.control_points,
            b.knots,
            b.degree,
            through_points=pts,
            parametrization="centripetal",
        )
        # Control polygon may overshoot the [0, 5] y-box, but the evaluated curve stays bounded.
        self.assertGreater(fairness["bbox_overshoot_mm"], 0.5)
        self.assertLess(fairness["curve_overshoot_mm"], 0.25)
        self.assertFalse(fairness["overshoot_warning"])

    def test_round_skill_uses_size_not_radius_in_plan_example(self) -> None:
        text = (
            Path(__file__).resolve().parents[2]
            / ".agents"
            / "skills"
            / "creo-modeling"
            / "references"
            / "round.md"
        ).read_text(encoding="utf-8")
        self.assertIn('"op": "round", "label": "p02_round_bot", "size": 0.5', text)
        self.assertNotIn('"op": "round", "label": "p02_round_bot", "radius": 0.5', text)


if __name__ == "__main__":
    unittest.main()
