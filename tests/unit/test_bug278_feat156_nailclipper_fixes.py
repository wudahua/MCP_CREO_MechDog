"""Regression tests for BUG-278 and FEAT-156 (2026-12-11/12 nail-clipper feedback fixes)."""

from __future__ import annotations

import unittest

from creo_mechdog import (
    geometry_selectors,
    plan_mirror,
    profile_diagnostics,
)
from creo_mechdog.results import limits, status
from creo_mechdog.schema import validate_operations
from creo_mechdog.sketch_primitives import (
    bspline_fit_and_fairness,
    interpolate_bspline_through_points,
)

P03_UPPER_POINTS = [
    [0.183, 1.75],
    [12.707, 1.095],
    [31.432, 0.461],
    [37.866, 0.62],
    [59.241, 2.907],
    [70.415, 4.509],
    [71.282, 4.659],
    [72.33, 4.539],
    [73.317, 3.851],
    [73.975, 2.924],
    [74.304, 2.176],
    [74.395, 1.339],
]


class TestBug278Feat156Fixes(unittest.TestCase):
    def test_p03_upper_spline_no_false_self_intersection(self):
        """BUG-278 §1.1: true centripetal Catmull-Rom eliminates false self-intersection."""
        entities = [
            {"type": "line", "name": "l1", "start": [0.183, 0.0], "end": [0.183, 1.75]},
            {"type": "spline", "name": "sp_upper", "points": P03_UPPER_POINTS},
            {"type": "line", "name": "l2", "start": [74.395, 1.339], "end": [74.395, 0.0]},
            {"type": "line", "name": "l3", "start": [74.395, 0.0], "end": [0.183, 0.0]},
        ]
        report = profile_diagnostics.analyze_profile(entities)
        self.assertEqual(report["categories"]["self_intersecting"]["count"], 0)
        self.assertEqual(report["closed_contour_count"], 1)
        self.assertGreater(report["material_area_mm2"], 100.0)
        self.assertEqual(report["material_area_basis"], "closed_region")

        # Also validate a full sketch+extrude plan passes admission without rejection.
        ops = validate_operations(
            [
                {
                    "op": "sketch",
                    "label": "s_p03",
                    "plane": {"kind": "datum_plane", "axis": "z"},
                    "entities": entities,
                },
                {"op": "extrude", "label": "e_p03", "sketch": "s_p03", "depth": 10.0},
            ]
        )
        self.assertEqual(len(ops), 2)

    def test_bspline_centripetal_default_and_fairness_warning(self):
        """FEAT-156 §2/§3: centripetal default avoids chord overshoot; chord triggers warning."""
        ctrl_c, knots_c = interpolate_bspline_through_points(
            P03_UPPER_POINTS, degree=3, parametrization="centripetal"
        )
        fit_c, fair_c = bspline_fit_and_fairness(
            ctrl_c, knots_c, 3, through_points=P03_UPPER_POINTS, parametrization="centripetal"
        )
        self.assertIsNotNone(fit_c)
        self.assertLess(fit_c["max_residual_mm"], 1e-10)
        self.assertEqual(fit_c["parametrization"], "centripetal")

        ctrl_ch, knots_ch = interpolate_bspline_through_points(
            P03_UPPER_POINTS, degree=3, parametrization="chord"
        )
        fit_ch, fair_ch = bspline_fit_and_fairness(
            ctrl_ch, knots_ch, 3, through_points=P03_UPPER_POINTS, parametrization="chord"
        )
        self.assertLess(fit_ch["max_residual_mm"], 1e-10)
        # Centripetal must have much smaller control-polygon overshoot than chord on P03.
        self.assertLess(fair_c["bbox_overshoot_mm"], fair_ch["bbox_overshoot_mm"])

        # Schema emits bspline_fit and bspline_fairness on sketch op.
        ops_centripetal = validate_operations(
            [
                {
                    "op": "sketch",
                    "label": "sk_bs_c",
                    "plane": {"kind": "datum_plane", "axis": "z"},
                    "entities": [
                        {
                            "type": "b_spline",
                            "name": "sp",
                            "degree": 3,
                            "through_points": P03_UPPER_POINTS,
                        }
                    ],
                }
            ]
        )
        self.assertEqual(ops_centripetal[0]["bspline_fit"][0]["parametrization"], "centripetal")
        self.assertLess(ops_centripetal[0]["bspline_fit"][0]["max_residual_mm"], 1e-10)
        self.assertIn("bspline_fairness", ops_centripetal[0])

    def test_arc_reseat_handles_equal_endpoint_radii_differing_from_declared_radius(self):
        """BUG-278 §7: arc_reseat must reseat when r_start==r_end != declared radius, and not leave stale audit."""
        # Center (0,0), declared radius=10.0, but both endpoints are at distance 10.0005.
        r_actual = 10.0005
        p_start = [r_actual, 0.0]
        p_end = [0.0, r_actual]
        ops = validate_operations(
            [
                {
                    "op": "sketch",
                    "label": "sk_arc",
                    "plane": {"kind": "datum_plane", "axis": "z"},
                    "arc_reseat": "fit_endpoints",
                    "max_arc_reseat_mm": 0.01,
                    "entities": [
                        {
                            "type": "arc",
                            "name": "a1",
                            "center": [0.0, 0.0],
                            "radius": 10.0,
                            "start": p_start,
                            "end": p_end,
                            "dir": 1,
                        },
                        {"type": "line", "name": "l1", "start": p_end, "end": [0.0, 0.0]},
                        {"type": "line", "name": "l2", "start": [0.0, 0.0], "end": p_start},
                    ],
                },
                {"op": "extrude", "label": "e_arc", "sketch": "sk_arc", "depth": 5.0},
            ]
        )
        rcpt = ops[0]["arc_reseat_receipt"]
        self.assertTrue(rcpt["applied"])
        self.assertAlmostEqual(ops[0]["entities"][0]["radius"], r_actual, places=6)

    def test_extrude_cut_side_and_keep_alias_validation(self):
        """FEAT-156 §5: cut_side='outside' and keep='inside' normalize cleanly and reject conflicts."""
        ops = validate_operations(
            [
                {
                    "op": "extrude",
                    "label": "cut_out",
                    "sketch": "sk1",
                    "mode": "cut",
                    "depth": 5.0,
                    "keep": "inside",
                }
            ]
        )
        self.assertEqual(ops[0]["cut_side"], "outside")
        self.assertNotIn("keep", ops[0])

        with self.assertRaises(ValueError):
            validate_operations(
                [
                    {
                        "op": "extrude",
                        "label": "bad_add",
                        "sketch": "sk1",
                        "mode": "add",
                        "depth": 5.0,
                        "cut_side": "outside",
                    }
                ]
            )
        with self.assertRaises(ValueError):
            validate_operations(
                [
                    {
                        "op": "extrude",
                        "label": "conflict",
                        "sketch": "sk1",
                        "mode": "cut",
                        "depth": 5.0,
                        "cut_side": "inside",
                        "keep": "inside",
                    }
                ]
            )

    def test_nested_loops_material_area_basis(self):
        """FEAT-156 §5: nested loops report material_area_basis='ring_between_loops'."""
        entities = [
            {"type": "rectangle", "name": "outer", "min": [-20, -20], "max": [20, 20]},
            {"type": "rectangle", "name": "inner", "min": [-5, -5], "max": [5, 5]},
        ]
        report = profile_diagnostics.analyze_profile(entities)
        self.assertAlmostEqual(report["material_area_mm2"], 1500.0, places=6)
        self.assertEqual(report["material_area_basis"], "ring_between_loops")

    def test_edge_filter_all_and_exclude_tangent_edges(self):
        """FEAT-156 §6/§18.4: edge_filter accepts expected_count='all' and exclude_tangent_edges."""
        ef = geometry_selectors.validate_edge_filter(
            {
                "kind": "edge_filter",
                "curve_type": "any",
                "expected_count": "all",
                "exclude_tangent_edges": True,
            }
        )
        self.assertEqual(ef["curve_type"], "any")
        self.assertNotIn("expected_count", ef)
        self.assertTrue(ef["exclude_tangent_edges"])

    def test_mirror_capability_and_mirror_expanded_flag(self):
        """FEAT-156 §4: mirror capability declares feature_level_mirror=False and plan_mirror sets mirror_expanded."""
        from creo_mechdog.capabilities_parts.families_surface import surface_families

        mirror_cap = surface_families()["mirror"]
        self.assertIs(mirror_cap["feature_level_mirror"], False)

        ops = [
            {
                "op": "sketch",
                "label": "sk_boss",
                "plane": "XY",
                "entities": [{"type": "rectangle", "name": "r", "min": [2, 0], "max": [6, 4]}],
            },
            {"op": "extrude", "label": "boss1", "sketch": "sk_boss", "depth": 5.0},
            {
                "op": "mirror",
                "label": "mir1",
                "plane": {"kind": "datum_plane", "axis": "x"},
                "references": [{"kind": "feature", "label": "boss1"}],
            },
        ]
        expanded, adaptations = plan_mirror.adapt_feature_mirrors(ops)
        self.assertTrue(adaptations)
        self.assertTrue(adaptations[0]["mirror_expanded"])
        self.assertGreater(len(expanded), 2)

    def test_arc_major_sweep_suggested_fix_and_severity(self):
        """FEAT-156 §8: >300 deg arc emits high-severity ARC_MAJOR_SWEEP with suggested_fix."""
        ops = validate_operations(
            [
                {
                    "op": "sketch",
                    "label": "sk_major",
                    "plane": {"kind": "datum_plane", "axis": "z"},
                    "entities": [
                        {
                            "type": "arc",
                            "name": "a_big",
                            "center": [0.0, 0.0],
                            "radius": 10.0,
                            "start_angle": 0.0,
                            "end_angle": 325.0,
                            "dir": 1,
                        }
                    ],
                }
            ]
        )
        warns = ops[0].get("sketch_warnings") or []
        major = [w for w in warns if w.get("code") == "ARC_MAJOR_SWEEP"]
        self.assertEqual(len(major), 1)
        self.assertEqual(major[0]["severity"], "high")
        self.assertEqual(major[0]["suggested_fix"], {"name": "a_big", "dir": -1})

    def test_compact_outcome_keys_preserve_round_degradation_and_material_delta(self):
        """BUG-278 §6/§9.2: compact budget trimming preserves round degradation and per-op volume delta."""
        for key in (
            "volume_before_mm3",
            "volume_after_mm3",
            "material_delta_mm3",
            "degraded",
            "degraded_to_per_edge",
            "applied_feature_count",
            "skipped_reference_count",
            "degradation_reason",
            "cut_side",
            "material_side_readback",
            "bspline_fit",
            "bspline_fairness",
        ):
            self.assertIn(key, limits.OUTCOME_OPERATION_KEYS)

        rec = {
            "op": "round",
            "label": "rf_all",
            "succeeded": True,
            "volume_before_mm3": 100.0,
            "volume_after_mm3": 93.16,
            "material_delta_mm3": -6.84,
            "degraded": True,
            "degraded_to_per_edge": True,
            "applied_feature_count": 18,
            "skipped_reference_count": 36,
            "degradation_reason": "single_feature_failed: -1",
        }
        core = status._status_core(rec, failed=False)
        self.assertTrue(core["degraded"])
        self.assertEqual(core["applied_feature_count"], 18)
        self.assertAlmostEqual(core["material_delta_mm3"], -6.84)


if __name__ == "__main__":
    unittest.main()
