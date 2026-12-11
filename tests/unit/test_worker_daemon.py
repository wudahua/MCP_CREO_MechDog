"""Unit tests for FEAT-151 warm Creo worker daemon client and cold fallback."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from creo_mechdog import worker_daemon


class WorkerDaemonTests(unittest.TestCase):
    def test_idle_seconds_env_disable_and_clamp(self) -> None:
        with patch.dict(os.environ, {"MECHDOG_DISABLE_WORKER_DAEMON": "1"}, clear=False):
            self.assertEqual(worker_daemon.daemon_idle_seconds(), 0)
        with patch.dict(
            os.environ,
            {"MECHDOG_DISABLE_WORKER_DAEMON": "0", "MECHDOG_WORKER_DAEMON_IDLE_SECONDS": "2"},
            clear=False,
        ):
            self.assertEqual(
                worker_daemon.daemon_idle_seconds(), worker_daemon.MIN_DAEMON_IDLE_SECONDS
            )
        with patch.dict(
            os.environ,
            {"MECHDOG_DISABLE_WORKER_DAEMON": "0", "MECHDOG_WORKER_DAEMON_IDLE_SECONDS": "0"},
            clear=False,
        ):
            self.assertEqual(worker_daemon.daemon_idle_seconds(), 0)

    def test_eligibility_excludes_drawing_and_reconciliation(self) -> None:
        self.assertTrue(worker_daemon.is_eligible_for_daemon({"model": {"model_type": "part"}}))
        self.assertTrue(worker_daemon.is_eligible_for_daemon({"model": {"model_type": "assembly"}}))
        self.assertFalse(worker_daemon.is_eligible_for_daemon({"model": {"model_type": "drawing"}}))
        self.assertFalse(
            worker_daemon.is_eligible_for_daemon(
                {"model": {"model_type": "part"}, "reconciliation": {"action": "inspect"}}
            )
        )

    def test_run_generic_via_daemon_returns_returncode_on_success(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            fake_exe = Path(tmp) / "creo_worker.exe"
            fake_exe.write_bytes(b"stub")
            with (
                patch.object(worker_daemon, "daemon_idle_seconds", return_value=90),
                patch.object(worker_daemon, "_ensure_daemon_ready", return_value=r"\\.\pipe\test"),
                patch.object(
                    worker_daemon, "_pipe_exchange", return_value={"ok": True, "returncode": 0}
                ),
            ):
                rc = worker_daemon.run_generic_via_daemon(
                    fake_exe, Path("jobs/abc"), {"model": {"model_type": "part"}}
                )
                self.assertEqual(rc, 0)

    def test_run_generic_via_daemon_returns_none_for_cold_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            fake_exe = Path(tmp) / "creo_worker.exe"
            fake_exe.write_bytes(b"stub")
            with (
                patch.object(worker_daemon, "daemon_idle_seconds", return_value=90),
                patch.object(worker_daemon, "_ensure_daemon_ready", return_value=r"\\.\pipe\test"),
                patch.object(
                    worker_daemon,
                    "_pipe_exchange",
                    return_value={
                        "ok": False,
                        "fallback_cold": True,
                        "reason": "session_disconnected",
                    },
                ),
            ):
                rc = worker_daemon.run_generic_via_daemon(
                    fake_exe, Path("jobs/abc"), {"model": {"model_type": "part"}}
                )
                self.assertIsNone(rc)

    def test_pipe_name_is_deterministic_and_session_scoped(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p1 = worker_daemon.daemon_pipe_name(Path(tmp), "sessA")
            p2 = worker_daemon.daemon_pipe_name(Path(tmp), "sessA")
            p3 = worker_daemon.daemon_pipe_name(Path(tmp), "sessB")
            self.assertEqual(p1, p2)
            self.assertNotEqual(p1, p3)
            self.assertTrue(p1.startswith(r"\\.\pipe\mechdog_creo_worker_"))


if __name__ == "__main__":
    unittest.main()
