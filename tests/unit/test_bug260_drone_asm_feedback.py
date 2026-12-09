"""Regression unit tests for 2026-12-09 full drone assembly feedback fixes (BUG-260..262)."""

from __future__ import annotations

import asyncio
import unittest
from unittest.mock import patch

from creo_mechdog import blend_callback, capabilities, server
from creo_mechdog.server_parts import tools_service, tools_surface


class CallbackSourceChangedAlignmentTests(unittest.TestCase):
    def test_callback_advisory_converges_when_source_changed(self):
        advisory = blend_callback.callback_advisory(
            {
                "readiness": "not_loaded",
                "reason": "recorded_application_not_active",
                "next_action": "start_or_register_application_manually",
            },
            source_changed=True,
        )
        self.assertEqual(advisory["readiness"], "unknown")
        self.assertEqual(advisory["reason"], "service_source_changed")
        self.assertEqual(advisory["next_action"], "restart_mcp_service")
        self.assertFalse(advisory["ready_for_direct_loft"])
        self.assertIn("Restart this MCP service", advisory["note"])

    def test_callback_guidance_keeps_service_source_changed_instruction(self):
        guidance = blend_callback.callback_guidance({"reason": "service_source_changed"})
        self.assertEqual(guidance["next_action"], "restart_mcp_service")
        self.assertIn("Restart this MCP service", guidance["instruction"])
        self.assertNotIn("did not reach Creo Toolkit", guidance["instruction"])

    def test_session_status_overrides_callback_advisory_when_source_changed(self):
        fake_session = {
            "connected": True,
            "toolkit_code": 0,
            "callback_advisory": {
                "readiness": "not_loaded",
                "ready_for_direct_loft": False,
                "reason": "recorded_application_not_active",
                "next_action": "start_or_register_application_manually",
            },
            "startup": {
                "state": "ready",
                "callback_advisory": {
                    "readiness": "not_loaded",
                    "ready_for_direct_loft": False,
                    "reason": "recorded_application_not_active",
                    "next_action": "start_or_register_application_manually",
                },
            },
        }
        with (
            patch.object(server.startup, "session_status", return_value=fake_session),
            patch.object(server, "session_health", return_value={"status": "healthy"}),
            patch.object(
                server,
                "_source_fingerprints",
                return_value={"changed": "1"},
            ),
        ):
            res = asyncio.run(tools_service.creo_session_status(detail="full"))
        self.assertEqual(res["callback_advisory"]["readiness"], "unknown")
        self.assertEqual(res["callback_advisory"]["reason"], "service_source_changed")
        self.assertEqual(res["callback_advisory"]["next_action"], "restart_mcp_service")
        self.assertEqual(res["startup"]["callback_advisory"]["readiness"], "unknown")
        self.assertEqual(res["startup"]["callback_advisory"]["reason"], "service_source_changed")


class PrincipalPlanesAndBooleanDocsTests(unittest.TestCase):
    def test_capabilities_publish_principal_planes_triads(self):
        planes = capabilities.families()["sketch_dimensioning"]["principal_planes"]
        self.assertEqual(planes["XY"]["normal"], [0, 0, 1])
        self.assertEqual(planes["XZ"]["normal"], [0, -1, 0])
        self.assertEqual(planes["YZ"]["normal"], [1, 0, 0])
        self.assertEqual(planes["XZ"]["u_axis"], [1, 0, 0])
        self.assertEqual(planes["XZ"]["v_axis"], [0, 0, 1])

    def test_boolean_bodies_docstring_states_no_union_keep_bodies(self):
        doc = tools_surface.creo_boolean_bodies.__doc__ or ""
        self.assertIn("union_keep_bodies", doc)


if __name__ == "__main__":
    unittest.main()
