"""FEAT-271 Task 1.2 restricted public control_points schema, boundary & bridge tests."""

from __future__ import annotations

import asyncio
import inspect
import unittest
from unittest.mock import patch

from creo_mechdog import server
from creo_mechdog.capabilities_parts.families_surface import surface_families
from creo_mechdog.schema import validate_operations
from creo_mechdog.surface_ops import SurfaceLoftOp


def _panel_op(**extra):
    base = {
        "op": "surface_loft",
        "label": "panel_cp_test",
        "creation_route": "resident_panel",
        "sections": [
            {"label": "sec_a", "open_confirmed": True},
            {"label": "sec_b", "open_confirmed": True},
        ],
    }
    base.update(extra)
    return base


class RestrictedPublicControlPointsTests(unittest.TestCase):
    def test_valid_one_and_two_sets_normalize(self):
        one = validate_operations(
            [_panel_op(control_points=[[{"section": 0, "t": 0}, {"section": 1, "t": 1}]])]
        )[0]
        self.assertEqual(
            one["control_points"], [[{"section": 0, "t": 0.0}, {"section": 1, "t": 1.0}]]
        )

        two = validate_operations(
            [
                _panel_op(
                    control_points=[
                        [{"section": 0, "t": 0.2}, {"section": 1, "t": 0.1}],
                        [{"section": 0, "t": 0.8}, {"section": 1, "t": 0.9}],
                    ]
                )
            ]
        )[0]
        self.assertEqual(len(two["control_points"]), 2)

        omitted = validate_operations([_panel_op()])[0]
        self.assertNotIn("control_points", omitted)

    def test_fail_closed_boundaries(self):
        skew = [[{"section": 0, "t": 0.79}, {"section": 1, "t": 0.50}]]
        cases = [
            (
                "element_tree",
                _panel_op(
                    creation_route="element_tree", sections=["sec_a", "sec_b"], control_points=skew
                ),
                "LOFT_CP_ROUTE",
            ),
            (
                "omitted_route",
                {
                    "op": "surface_loft",
                    "label": "omitted_cp",
                    "sections": ["sec_a", "sec_b"],
                    "control_points": skew,
                },
                "LOFT_CP_ROUTE",
            ),
            (
                "three_sections",
                _panel_op(
                    sections=[
                        {"label": "sec_a", "open_confirmed": True},
                        {"label": "sec_b", "open_confirmed": True},
                        {"label": "sec_c", "open_confirmed": True},
                    ],
                    interpolation="smooth",
                    control_points=skew,
                ),
                "LOFT_CP_SECTION_COUNT",
            ),
            (
                "with_guides",
                _panel_op(
                    guides=[
                        {"label": "g0", "open_confirmed": True},
                        {"label": "g1", "open_confirmed": True},
                    ],
                    control_points=skew,
                ),
                "LOFT_CP_GUIDES_UNSUPPORTED",
            ),
            (
                "point_section",
                _panel_op(
                    sections=[
                        {"kind": "datum_point_feature", "label": "pt0"},
                        {"label": "sec_b", "open_confirmed": True},
                    ],
                    control_points=skew,
                ),
                "LOFT_CP_POINT_SECTION",
            ),
            ("empty_sets", _panel_op(control_points=[]), "LOFT_CP_SET_COUNT"),
            (
                "three_sets",
                _panel_op(
                    control_points=[
                        [{"section": 0, "t": 0.1}, {"section": 1, "t": 0.1}],
                        [{"section": 0, "t": 0.5}, {"section": 1, "t": 0.5}],
                        [{"section": 0, "t": 0.9}, {"section": 1, "t": 0.9}],
                    ]
                ),
                "LOFT_CP_SET_COUNT",
            ),
            (
                "wrong_row_length",
                _panel_op(control_points=[[{"section": 0, "t": 0.5}]]),
                "LOFT_CP_COUNT",
            ),
            (
                "extra_key_format",
                _panel_op(
                    control_points=[
                        [{"section": 0, "t": 0.5, "xyz": [0, 0, 0]}, {"section": 1, "t": 0.5}]
                    ]
                ),
                "LOFT_CP_FORMAT",
            ),
            (
                "wrong_section_index",
                _panel_op(control_points=[[{"section": 1, "t": 0.5}, {"section": 0, "t": 0.5}]]),
                "LOFT_CP_SECTION",
            ),
            (
                "bool_section",
                _panel_op(
                    control_points=[[{"section": False, "t": 0.5}, {"section": 1, "t": 0.5}]]
                ),
                "LOFT_CP_SECTION",
            ),
            (
                "t_above_one",
                _panel_op(control_points=[[{"section": 0, "t": 0.5}, {"section": 1, "t": 1.2}]]),
                "LOFT_CP_RANGE",
            ),
            (
                "t_bool",
                _panel_op(control_points=[[{"section": 0, "t": True}, {"section": 1, "t": 0.5}]]),
                "LOFT_CP_RANGE",
            ),
            (
                "duplicate_t",
                _panel_op(
                    control_points=[
                        [{"section": 0, "t": 0.5}, {"section": 1, "t": 0.5}],
                        [{"section": 0, "t": 0.5}, {"section": 1, "t": 0.8}],
                    ]
                ),
                "LOFT_CP_DUPLICATE",
            ),
            (
                "decreasing_t",
                _panel_op(
                    control_points=[
                        [{"section": 0, "t": 0.7}, {"section": 1, "t": 0.5}],
                        [{"section": 0, "t": 0.3}, {"section": 1, "t": 0.8}],
                    ]
                ),
                "LOFT_CP_ORDER",
            ),
        ]
        for name, op, expected in cases:
            with self.subTest(case=name):
                with self.assertRaisesRegex(ValueError, expected):
                    validate_operations([op])

    def test_public_schema_tool_and_capabilities_alignment(self):
        self.assertIn("control_points", SurfaceLoftOp.model_json_schema()["properties"])
        self.assertIn("control_points", inspect.signature(server.creo_surface_loft).parameters)
        limits = surface_families()["surface_loft"]["limits"]
        self.assertIn("control_points", limits)
        self.assertIn("LOFT_CP_ROUTE", limits)
        # Normal/G2 remain Fail-Closed.
        self.assertIn("'curvature' is refused", limits)
        self.assertIn("'normal' because", limits)

    def test_creo_surface_loft_forwards_control_points(self):
        skew = [[{"section": 0, "t": 0.79}, {"section": 1, "t": 0.5}]]
        with (
            patch.object(server.startup, "require_ready", return_value=None),
            patch.object(server.general, "submit", return_value={"job_id": "j"}) as mocked,
        ):
            asyncio.run(
                server.creo_surface_loft(
                    model_id="m",
                    expected_revision=1,
                    label="loft_cp",
                    sections=[
                        {"label": "sec_a", "open_confirmed": True},
                        {"label": "sec_b", "open_confirmed": True},
                    ],
                    creation_route="resident_panel",
                    control_points=skew,
                )
            )
        sent_op = mocked.call_args.args[0][0]
        self.assertEqual(sent_op["control_points"], skew)


if __name__ == "__main__":
    unittest.main()
