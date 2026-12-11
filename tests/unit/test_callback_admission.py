"""A confirmed callback preflight rejection preserves the owned model reservation."""

import asyncio
import subprocess
import unittest
from unittest.mock import patch

import bridge
import server
from creo_mechdog import generic_bridge as general
from tests.unit import test_toolkit_channel as channel_tests


class CallbackAdmission(unittest.TestCase):
    setUp = channel_tests.ToolkitChannel.setUp
    submit = channel_tests.ToolkitChannel.submit
    worker = channel_tests.ToolkitChannel.worker
    run_job = channel_tests.ToolkitChannel.run_job

    def reject(self, phase: str, unchanged: bool) -> dict:
        created = self.submit()
        self.run_job(created)
        before = general.model_info(created["model_id"])
        queued = self.submit(model_id=created["model_id"], expected_revision=before["revision"])

        def worker(*args, **kwargs):
            bridge.write_json(
                bridge.job_path(queued["job_id"]) / "native_result.json",
                {
                    "success": False,
                    "failed_stage": phase,
                    "model_unchanged": unchanged,
                    "rollback_succeeded": False,
                    "disconnect_code": 0,
                    "delivery_complete": True,
                    "message": "BLEND_CALLBACK_SETUP_REQUIRED",
                },
            )
            return subprocess.CompletedProcess(args[0], 1)

        with (
            patch.object(bridge, "build_native", return_value=self.root / "worker.exe"),
            patch.object(bridge, "native_environment", return_value={}),
            patch.object(bridge.subprocess, "run", side_effect=worker),
        ):
            bridge.run_job(queued["job_id"])
        after = general.model_info(created["model_id"])
        self.assertEqual(after["revision"], before["revision"])
        self.assertEqual(after["part_file"], before["part_file"])
        self.assertEqual(after["aliases"], before["aliases"])
        self.assertIsNone(after["pending_job"])
        return after

    def test_preflight_rejection_preserves_ready_model_without_claiming_rollback(self):
        self.assertEqual(self.reject("callback_preflight", True)["status"], "ready")

    def test_later_failure_without_no_dispatch_evidence_stays_failed(self):
        self.assertEqual(self.reject("callback_preflight", False)["status"], "failed")
        self.assertEqual(self.reject("executing_operations", False)["status"], "failed")

    def test_no_dispatch_marker_keeps_ready_at_any_stage(self):
        # BUG-105: the executor publishes model_unchanged only when no
        # operation was dispatched, so the stage no longer narrows the rule.
        self.assertEqual(self.reject("load_model", True)["status"], "ready")

    def test_unknown_reservation_still_rejects_loft_without_callback_or_replay(self):
        first = self.submit()
        self.run_job(first)
        model = general.model_info(first["model_id"])
        timed = self.submit(model_id=first["model_id"], expected_revision=model["revision"])
        self.run_job(timed, "timeout")
        with patch.object(bridge.subprocess, "Popen") as spawn:
            with self.assertRaises(bridge.ToolkitBusy):
                general.submit(
                    [{"op": "loft", "label": "blend", "sections": [40, 49]}],
                    model_id=first["model_id"],
                    expected_revision=model["revision"],
                )
        spawn.assert_not_called()
        self.assertEqual(general.model_info(first["model_id"])["pending_job"], timed["job_id"])

    def test_surface_loft_rejection_says_new_loft_part_is_no_substitute(self):
        # 0.51.0 feedback report II-2 suggestion 3 (dispatch F): the open
        # surface panel rejection must name the callback_free_route scope so
        # callers cannot assume creo_new_loft_part could fill an existing part.
        hint = general.callback_free_route_hint(has_loft=False, has_panel=True)
        self.assertIn("callback_free_route: none for surface_loft", hint)
        self.assertIn("scope=new_part_only", hint)
        self.assertIn("cannot generate open surfaces", hint)
        self.assertIn("creation_route='resident_panel'", hint)

    def test_loft_rejection_keeps_the_seeded_new_part_route_hint(self):
        hint = general.callback_free_route_hint(has_loft=True, has_panel=False)
        self.assertIn("callback_free_route=creo_new_loft_part", hint)
        self.assertIn("scope=new_part_only", hint)
        self.assertIn("cannot append", hint)

    def test_route_hint_absent_without_callback_routed_requests(self):
        self.assertEqual(general.callback_free_route_hint(has_loft=False, has_panel=False), "")

    def test_both_public_tools_are_registered_and_startup_probe_stays_offline(self):
        tools = {tool.name: tool for tool in asyncio.run(server.mcp.list_tools())}
        # 108 = the 97 published in 0.12.1 plus creo_surface_trim (live P3),
        # creo_project_curve (live S04), creo_surface_offset (live S07,
        # 2026-11-05), the offline creo_plan_product_variant (FEAT-063), the
        # read-only creo_get_mass_properties (FEAT-057), creo_surface_loft
        # (FEAT-009/H02, live 2026-11-07), the read-only
        # creo_measure_surface_group (FEAT-039/H04), creo_surface_round
        # (DEV-074/H08, live 2026-11-08), the read-only
        # creo_measure_surface_curvature (DEV-074/H08, live 2026-11-08) and
        # creo_quilt_merge (FEAT-039/H03, live 2026-11-08) and
        # creo_sheetmetal_base_flange (DEV-089 T3, live 2026-11-15) and
        # creo_cancel_job (BUG-131, job control);
        # creo_surface_boundary_fill is gated (DEV-074/H09 live refutation).
        # creo_get_mass_properties_batch (FEAT-073/T10) adds the bounded
        # read-only batch on top of those.
        # 115 = 112 plus creo_inspect_surface_quality (FEAT-099) and the two
        # creo_curve_* spatial curve tools (FEAT-100).
        # 120 adds creo_set_model_archived (FEAT-122).
        self.assertEqual(len(tools), 125)
        self.assertIn("creo_reconcile_model", tools)
        self.assertTrue(tools["creo_callback_status"].annotations.read_only_hint)
        with (
            patch.object(server.startup, "status", return_value={"coordinator_running": True}),
            patch.object(bridge, "callback_status") as native,
        ):
            result = asyncio.run(server.creo_callback_status())
        native.assert_not_called()
        self.assertEqual(result["readiness"], "unknown")
        self.assertEqual(result["reason"], "startup_in_progress")
