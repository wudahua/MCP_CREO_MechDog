"""BUG-030/BUG-031 worker launch mode, -4 fallback and Toolkit return-code hints."""

import contextlib
import json
import subprocess
import unittest
from unittest.mock import patch

import bridge
from creo_mechdog import desktop_worker

WORKER = "C:/repo/build/creo_worker.exe"


def probe(code, connected=False, state="connection_failed", exit_code=20):
    payload = json.dumps(
        {"connected": connected, "connection_state": state, "toolkit_code": code}
    ).encode()
    return subprocess.CompletedProcess([WORKER, "status", "2"], exit_code, payload, b"")


class HintTests(unittest.TestCase):
    def test_hints_name_the_observed_condition_without_local_paths(self):
        not_found = bridge.toolkit_hint({"toolkit_code": -4, "worker_exit_code": 20})
        busy = bridge.toolkit_hint({"toolkit_code": -38, "worker_exit_code": 20})
        self.assertIn("PRO_TK_E_NOT_FOUND", not_found)
        self.assertIn("PRO_TK_BAD_CONTEXT", bridge.toolkit_hint({"toolkit_code": -8}))
        self.assertIn("modal dialog", busy)
        self.assertIn("exit 20", busy)
        for text in (not_found, busy):
            self.assertNotIn(":\\", text)

    def test_unknown_code_and_success_are_described(self):
        self.assertEqual(bridge.toolkit_hint({"toolkit_code": 0}), "Toolkit connection verified")
        self.assertIn("-77", bridge.toolkit_hint({"toolkit_code": -77}))


class RefusedConnectionTests(unittest.TestCase):
    def test_minus_11_names_restart_instead_of_a_blind_retry(self):
        hint = bridge.toolkit_hint({"toolkit_code": -11, "worker_exit_code": 20})
        self.assertIn("PRO_TK_COMM_ERROR", hint)
        self.assertIn("Restart Creo", hint)
        self.assertIn("exit 20", hint)

    def test_job_outcome_records_a_refused_connection(self):
        with patch.object(bridge, "record_channel_health") as record:
            bridge.note_native_outcome(
                {
                    "status": "unknown_outcome",
                    "job_id": "a" * 32,
                    "finished_at": bridge.now(),
                    "result": {"connected": False, "toolkit_code": -11},
                    "message": "connect_creo failed with code -11 during connect",
                }
            )
        kwargs = record.call_args.kwargs
        self.assertEqual(kwargs["connection_state"], "session_refused_connection")
        self.assertEqual(kwargs["toolkit_code"], -11)
        self.assertIn("restart", kwargs["message"].lower())
        self.assertIn("PRO_TK_COMM_ERROR", kwargs["message"])


class LaunchModeTests(unittest.TestCase):
    def mode(self, value):
        config = {"creo_root": "C:/Creo"}
        if value is not None:
            config["creo_worker_launch"] = value
        with patch.object(bridge, "config", return_value=config):
            return bridge.worker_launch_mode()

    def test_default_is_auto_and_invalid_values_are_rejected(self):
        self.assertEqual(self.mode(None), "auto")
        self.assertEqual(self.mode("desktop"), "desktop")
        with self.assertRaisesRegex(ValueError, "creo_worker_launch"):
            self.mode("explorer")
        with self.assertRaisesRegex(ValueError, "creo_worker_launch"):
            self.mode(1)


class SessionStatusTests(unittest.TestCase):
    def run_status(self, mode, direct, desktop, *, deadline=None):
        with (
            patch.object(bridge, "worker_launch_mode", return_value=mode),
            patch.object(
                bridge, "toolkit_lock", side_effect=lambda **kwargs: contextlib.nullcontext()
            ),
            patch.object(bridge, "build_native", return_value=WORKER),
            patch.object(bridge, "worker_build_identity", return_value={}),
            patch.object(
                bridge,
                "record_channel_health",
                side_effect=lambda connected, **fields: {"connected": connected, **fields},
            ),
            patch.object(bridge, "native_environment", return_value={"PATH": "x"}),
            patch.object(bridge.subprocess, "run", return_value=direct) as run,
            patch.object(
                desktop_worker,
                "run",
                side_effect=desktop if isinstance(desktop, Exception) else None,
                return_value=desktop,
            ) as desktop_run,
        ):
            value = bridge.session_status(2, deadline=deadline)
        return value, run, desktop_run

    def test_refused_connection_surfaces_restart_guidance(self):
        value, _run, _desktop = self.run_status("direct", probe(-11), Exception("unused"))
        self.assertFalse(value["connected"])
        self.assertEqual(value["toolkit_code"], -11)
        self.assertIn("PRO_TK_COMM_ERROR", value["toolkit_hint"])
        self.assertIn("Restart Creo", value["toolkit_hint"])

    def test_direct_mode_never_uses_the_desktop(self):
        value, run, desktop_run = self.run_status(
            "direct", probe(-4), probe(0, True, "connected", 0)
        )
        self.assertEqual(value["worker_launch"], "direct")
        self.assertEqual(value["toolkit_code"], -4)
        self.assertIn("PRO_TK_E_NOT_FOUND", value["toolkit_hint"])
        desktop_run.assert_not_called()
        self.assertEqual(run.call_count, 1)

    def test_auto_mode_retries_through_the_desktop_when_session_not_found(self):
        value, _, desktop_run = self.run_status("auto", probe(-4), probe(0, True, "connected", 0))
        self.assertEqual(value["worker_launch"], "desktop")
        self.assertTrue(value["connected"])
        self.assertEqual(desktop_run.call_count, 1)

    def test_desktop_failure_keeps_the_direct_result(self):
        value, _, desktop_run = self.run_status(
            "auto", probe(-4), desktop_worker.DesktopUnavailable("Explorer unavailable")
        )
        self.assertEqual(value["worker_launch"], "direct")
        self.assertEqual(value["desktop_retry"], "unavailable")
        self.assertEqual(value["desktop_retry_reason"], "Explorer unavailable")
        self.assertEqual(desktop_run.call_count, 1)

    def test_desktop_result_that_is_still_not_found_is_reported_but_not_adopted(self):
        value, _, _ = self.run_status("auto", probe(-4), probe(-4))
        self.assertEqual(value["worker_launch"], "direct")
        self.assertEqual(value["desktop_retry"]["toolkit_code"], -4)

    def test_desktop_fallback_gets_only_the_unused_startup_budget(self):
        with patch.object(bridge, "time", wraps=bridge.time) as fake_time:
            fake_time.monotonic.side_effect = [100, 103.5]
            value, run, desktop_run = self.run_status(
                "auto", probe(-4), probe(0, True, "connected", 0), deadline=104
            )
        self.assertTrue(value["connected"])
        self.assertEqual(run.call_args.kwargs["timeout"], 4)
        self.assertEqual(desktop_run.call_args.args[3], 0.5)
        self.assertEqual(desktop_run.call_args.args[0][-1], "1")

    def test_desktop_fallback_is_skipped_if_direct_uses_the_deadline(self):
        with patch.object(bridge, "time", wraps=bridge.time) as fake_time:
            fake_time.monotonic.side_effect = [100, 104]
            value, run, desktop_run = self.run_status(
                "auto", probe(-4), probe(0, True, "connected", 0), deadline=104
            )
        self.assertEqual(value["toolkit_code"], -4)
        self.assertEqual(run.call_args.kwargs["timeout"], 4)
        desktop_run.assert_not_called()

    def test_other_failures_do_not_trigger_a_desktop_attempt(self):
        value, _, desktop_run = self.run_status("auto", probe(-38), probe(0, True, "connected", 0))
        self.assertEqual(value["worker_launch"], "direct")
        desktop_run.assert_not_called()
