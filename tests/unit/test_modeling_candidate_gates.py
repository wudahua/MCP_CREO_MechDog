"""DEV-078 candidates are schema-valid but cannot submit native jobs."""

from __future__ import annotations

import asyncio
import unittest
from unittest.mock import patch


def profile_operation():
    return {
        "op": "sheetmetal_flange_profile",
        "label": "profile_candidate",
        "edge": {"kind": "edge", "id": 31},
        "profile": {
            "entities": [
                {"type": "line", "name": "leg1", "start": [0, 0], "end": [10, 0]},
                {"type": "line", "name": "leg2", "start": [10, 0], "end": [10, 5]},
            ]
        },
    }


def candidate_operations():
    return [
        {
            "op": "sheetmetal_corner_relief",
            "label": "corner_candidate",
            "flat": {"kind": "surface", "id": 12},
            "bends": [{"kind": "surface", "id": 20}, {"kind": "surface", "id": 21}],
            "width": 1.0,
            "depth": 1.0,
        },
        {
            "op": "sheetmetal_quilt_form",
            "label": "form_candidate",
            "quilt": {"kind": "quilt", "id": 82},
        },
    ]


class ModelingCandidateGateTests(unittest.TestCase):
    def test_candidates_validate_but_are_all_unavailable(self):
        from creo_mechdog.capabilities import REGISTERED_OPERATIONS, require_available
        from creo_mechdog.schema import validate_operations

        for op in candidate_operations():
            with self.subTest(op=op["op"]):
                normalized = validate_operations([op])
                self.assertIn(op["op"], REGISTERED_OPERATIONS)
                with self.assertRaisesRegex(ValueError, "no native job was queued"):
                    require_available(normalized)

    def test_plan_gate_rejects_before_creo_or_registry_work(self):
        from creo_mechdog import generic_bridge

        for op in candidate_operations():
            with self.subTest(op=op["op"]), patch("bridge.toolkit_lock") as channel:
                with self.assertRaises(ValueError):
                    generic_bridge.submit([op])
                channel.assert_not_called()

    def test_candidates_have_no_public_tools(self):
        import server

        names = {tool.name for tool in asyncio.run(server.mcp.list_tools())}
        # 110 adds creo_get_mass_properties_batch (FEAT-073/T10) to the 109
        # published tools; 109 added creo_cancel_job (BUG-131) and
        # creo_redefine_solidify_body (FEAT-070).
        # 115 = 112 plus creo_inspect_surface_quality (FEAT-099) and the two
        # creo_curve_* spatial curve tools (FEAT-100).
        # 120 adds creo_set_model_archived (FEAT-122).
        self.assertEqual(len(names), 124)
        for op in candidate_operations():
            self.assertNotIn("creo_" + op["op"], names)

    def test_profile_flange_is_available_for_line_sections(self):
        from creo_mechdog.capabilities import require_available
        from creo_mechdog.schema import validate_operations

        normalized = validate_operations([profile_operation()])
        require_available(normalized)
        arc_profile = profile_operation()
        arc_profile["profile"] = {
            "entities": [
                {"type": "line", "name": "leg", "start": [0, 0], "end": [10, 0]},
                {
                    "type": "arc",
                    "name": "round",
                    "center": [10, 5],
                    "radius": 5,
                    "start_angle": 270,
                    "end_angle": 0,
                    "dir": 1,
                },
            ]
        }
        with self.assertRaisesRegex(ValueError, "line-only"):
            validate_operations([arc_profile])

    def test_profile_cannot_enter_old_flange_or_override_height_angle(self):
        from creo_mechdog.schema import validate_operations

        profile = profile_operation()
        for extra in ({"height": 10}, {"angle": 90}):
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                validate_operations([profile | extra])
        with self.assertRaises(ValueError):
            validate_operations([profile | {"op": "sheetmetal_flange", "height": 10}])

    def test_profile_reuses_strict_edge_and_scalar_admission(self):
        from creo_mechdog.schema import validate_operations

        for extra in (
            {"edge": {"kind": "edge", "id": True}},
            {"radius": True},
            {"radius": 10**400},
            {"y_factor": float("nan")},
            {"end_trim_mm": True},
            {"flip": 1},
            {"miter_cuts": {"width": True}},
            {"relief": {"type": "rectangular", "width": 1, "depth": True}},
        ):
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                validate_operations([profile_operation() | extra])


if __name__ == "__main__":
    unittest.main()
