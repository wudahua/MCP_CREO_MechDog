"""BUG-009: real process exclusion, actionable rejection and finalization order."""

import asyncio
import ctypes
import errno
import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from ctypes import wintypes
from pathlib import Path
from unittest.mock import patch

import bridge
import server
from creo_mechdog import generic_bridge as general


class ToolkitChannel(unittest.TestCase):
    def setUp(self):
        self.checkout = bridge.ROOT
        parent = self.checkout / ".tmp"
        parent.mkdir(exist_ok=True)
        directory = self.enterContext(tempfile.TemporaryDirectory(dir=parent, prefix="bug009_"))
        self.root = Path(directory)
        self.enterContext(patch.object(bridge, "ROOT", self.root))
        self.enterContext(patch.object(bridge, "JOBS", self.root / "jobs"))
        self.enterContext(patch.object(general, "MODELS", self.root / "models"))
        self.enterContext(
            patch.object(bridge, "config", return_value={"creo_root": str(self.root)})
        )
        template = self.root / "Common Files/templates/mmns_part_solid_abs.prt"
        template.parent.mkdir(parents=True)
        template.write_bytes(b"not a native template")

    def child(self, code):
        result = subprocess.run(
            [sys.executable, "-c", code, str(self.root)],
            cwd=self.checkout,
            capture_output=True,
            text=True,
            timeout=10,
            creationflags=bridge.HIDDEN,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def test_dense_preflight_releases_channel_and_rechecks_before_admission(self):
        from creo_mechdog import endpoint_welding, static_preflight

        operations = [
            {
                "op": "sketch",
                "label": "ring",
                "plane": "XY",
                "entities": [{"type": "circle", "name": "c", "center": [0, 0], "radius": 5}],
            }
        ]
        original = endpoint_welding.prepare_operations

        def prepare(plan):
            with bridge.toolkit_lock(operation="other_client"):
                return original(plan)

        def check(plan):
            with bridge.toolkit_lock(operation="other_client"):
                self.assertFalse(bridge.JOBS.exists())
            return []

        with (
            patch.object(endpoint_welding, "prepare_operations", side_effect=prepare) as weld,
            patch.object(static_preflight, "collect_profile_issues", side_effect=check) as profile,
            patch.object(bridge, "admission_holder", return_value={"job_id": "late"}),
            self.assertRaises(bridge.ToolkitBusy),
        ):
            general.submit(operations)
        weld.assert_called_once()
        profile.assert_called_once()
        self.assertFalse(bridge.JOBS.exists())

    def contender(self):
        return self.child("""
import bridge,json,sys
from pathlib import Path
bridge.ROOT=Path(sys.argv[1])
try:
    with bridge.toolkit_lock():
        print(json.dumps({'acquired':True}))
except bridge.ToolkitBusy as exc:
    print(json.dumps(exc.payload))
""")

    def submit(self, **kwargs):
        with patch.object(bridge.subprocess, "Popen"):
            return general.submit([], **kwargs)

    def worker(self, created, outcome="success"):
        def run(*args, **kwargs):
            if outcome == "timeout":
                raise subprocess.TimeoutExpired(args[0], 1)
            model = general.model_info(created["model_id"])
            part = general.model_path(created["model_id"]) / f"output/{model['model_name']}.prt.1"
            part.write_bytes(b"synthetic native result")
            bridge.write_json(
                bridge.job_path(created["job_id"]) / "native_result.json",
                {
                    "success": outcome == "success",
                    "part_file": str(part),
                    "saved_file_reloaded_and_verified": True,
                    "inspection": {"volume_mm3": 10},
                    "aliases": {},
                    "rollback_succeeded": outcome == "failure",
                    "message": "controlled outcome",
                },
            )
            return subprocess.CompletedProcess(args[0], 0 if outcome == "success" else 1)

        return run

    def run_job(self, created, outcome="success"):
        with (
            patch.object(bridge, "build_native", return_value=self.root / "worker.exe"),
            patch.object(bridge, "native_environment", return_value={}),
            patch.object(bridge.subprocess, "run", side_effect=self.worker(created, outcome)),
        ):
            bridge.run_job(created["job_id"])

    def test_cross_process_busy_identifies_holder_and_release_allows_retry(self):
        with bridge.toolkit_lock(operation="execute_plan", job_id="a" * 32, model_id="b" * 32):
            busy = self.contender()
            self.assertEqual(busy["blocking_job_id"], "a" * 32)
            self.assertEqual(busy["blocking_model_id"], "b" * 32)
            self.assertEqual(busy["blocking_operation"], "execute_plan")
            self.assertFalse(busy["accepted"])
            self.assertEqual(busy["retry_after_seconds"], 5)
            self.assertIn("suggested", busy["retry_guidance"].lower())
            self.assertIn("unknown_outcome", busy["retry_guidance"])
        self.assertEqual(self.contender(), {"acquired": True})
        self.assertFalse((self.root / "toolkit-owner.lock").exists())

    def test_unknown_owner_and_non_job_owner_do_not_invent_job(self):
        with bridge.toolkit_lock(operation="session_status"):
            self.assertIsNone(self.contender()["blocking_job_id"])
            (self.root / "toolkit-owner.lock").write_text("partial", encoding="utf-8")
            unknown = self.contender()
            self.assertFalse(unknown["owner_determined"])
            self.assertIsNone(unknown["blocking_job_id"])
            self.assertIn("No occupying job", unknown["retry_guidance"])

    def test_owner_publish_failure_releases_os_lock(self):
        with patch.object(bridge, "write_json", side_effect=OSError("metadata unavailable")):
            with self.assertRaises(OSError), bridge.toolkit_lock():
                self.fail("Admission must fail before native work")
        self.assertEqual(self.contender(), {"acquired": True})

    def test_non_contention_lock_error_is_not_mislabeled_busy(self):
        with patch.object(bridge.msvcrt, "locking", side_effect=OSError(errno.EIO, "I/O failure")):
            with self.assertRaises(OSError) as error, bridge.toolkit_lock():
                self.fail("Unexpected acquisition")
        self.assertNotIsInstance(error.exception, bridge.ToolkitBusy)

    def test_real_open_sharing_denial_is_permission_error_not_busy(self):
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        create = kernel.CreateFileW
        create.argtypes = [
            wintypes.LPCWSTR,
            wintypes.DWORD,
            wintypes.DWORD,
            wintypes.LPVOID,
            wintypes.DWORD,
            wintypes.DWORD,
            wintypes.HANDLE,
        ]
        create.restype = wintypes.HANDLE
        close = kernel.CloseHandle
        close.argtypes = [wintypes.HANDLE]
        close.restype = wintypes.BOOL
        lock = self.root / "toolkit.lock"
        lock.touch()
        # A real share-mode conflict fails at open, before byte-lock contention exists.
        handle = create(str(lock), 0x80000000 | 0x40000000, 0, None, 3, 0x80, None)
        if handle == ctypes.c_void_p(-1).value:
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            with self.assertRaises(PermissionError) as error, bridge.toolkit_lock():
                self.fail("An exclusive WinAPI holder must deny the Python open")
            self.assertNotIsInstance(error.exception, bridge.ToolkitBusy)
        finally:
            if not close(handle):
                raise ctypes.WinError(ctypes.get_last_error())
        with bridge.toolkit_lock():
            self.assertTrue(lock.exists())

    def test_first_creation_concurrent_admission_keeps_lock_file(self):
        retained = []
        with ThreadPoolExecutor(max_workers=2) as executor:
            for iteration in range(600):
                directory = self.root / f"first-create-{iteration}"
                directory.mkdir()
                lock = directory / "toolkit.lock"
                self.assertFalse(lock.exists())
                initial = (None, b"", b"\0")[iteration % 3]
                if initial is not None:
                    lock.write_bytes(initial)
                start = threading.Barrier(2, timeout=5)
                attempted = threading.Barrier(2, timeout=5)

                def acquire():
                    with ExitStack() as held:
                        start.wait()
                        try:
                            held.enter_context(bridge.toolkit_lock())
                        except bridge.ToolkitBusy:
                            outcome = "busy"
                        except OSError as exc:
                            outcome = exc
                        else:
                            outcome = "acquired"
                        # Hold the successful admission until both attempts have finished.
                        attempted.wait()
                        return outcome

                with patch.object(bridge, "ROOT", directory):
                    futures = [executor.submit(acquire) for _ in range(2)]
                    outcomes = [future.result(timeout=10) for future in futures]
                    self.assertCountEqual(outcomes, ["acquired", "busy"])
                    identity = lock.stat().st_ino
                    with bridge.toolkit_lock():
                        self.assertEqual(lock.stat().st_ino, identity)
                    self.assertEqual(lock.stat().st_ino, identity)
                    self.assertEqual(lock.read_bytes(), initial or b"")
                retained.append(lock)
        self.assertTrue(all(path.exists() for path in retained))

    def test_existing_lock_file_identity_and_bytes_survive_release(self):
        lock = self.root / "toolkit.lock"
        content = b"persistent-lock-file"
        lock.write_bytes(content)
        identity = lock.stat().st_ino
        # An independent open handle remains valid across repeated service admissions.
        with lock.open("rb") as observer:
            for _ in range(3):
                with bridge.toolkit_lock():
                    self.assertEqual(lock.stat().st_ino, identity)
                self.assertTrue(lock.exists())
                self.assertEqual(lock.stat().st_ino, identity)
            self.assertEqual(observer.read(), content)
        self.assertEqual(lock.read_bytes(), content)

    def test_open_handle_prevents_lock_file_deletion_or_replacement(self):
        lock = self.root / "toolkit.lock"
        with bridge.toolkit_lock():
            identity = lock.stat().st_ino
            with self.assertRaises(PermissionError):
                lock.unlink()
            replacement = self.root / "replacement.lock"
            replacement.write_bytes(b"different file")
            with self.assertRaises(PermissionError):
                replacement.replace(lock)
            self.assertEqual(lock.stat().st_ino, identity)
        with bridge.toolkit_lock():
            self.assertEqual(lock.stat().st_ino, identity)

    def test_open_failure_is_not_retried_or_reported_busy(self):
        from creo_mechdog import lock_files

        with (
            patch.object(
                lock_files, "_create_file", return_value=ctypes.c_void_p(-1).value
            ) as opened,
            patch.object(lock_files.ctypes, "get_last_error", return_value=5),
            patch.object(bridge.time, "sleep") as slept,
        ):
            with self.assertRaises(PermissionError) as failure, bridge.toolkit_lock():
                self.fail("Open failure must not admit native work")
        self.assertNotIsInstance(failure.exception, bridge.ToolkitBusy)
        self.assertEqual(failure.exception.winerror, 5)
        # The unified discipline opens once on an existing-file access denial
        # (ERROR_ACCESS_DENIED on OPEN_EXISTING raises without any fallback).
        opened.assert_called_once()
        slept.assert_not_called()

    def test_real_stdio_preserves_busy_fields_and_polling_during_contention(self):
        from mcp import Client
        from mcp.client.stdio import StdioServerParameters

        bridge.JOBS.mkdir()
        job_id = "a" * 32
        directory = bridge.JOBS / job_id
        directory.mkdir()
        bridge.write_json(
            directory / "job.json",
            {
                "job_id": job_id,
                "status": "running",
                "created_at": bridge.now(),
                "kind": "generic",
            },
        )
        bootstrap = """
import sys
from creo_mechdog import bridge, generic_bridge, server
from pathlib import Path
bridge.ROOT=Path(sys.argv[1])
bridge.JOBS=bridge.ROOT/'jobs'
generic_bridge.MODELS=bridge.ROOT/'models'
bridge.config=lambda:{'generic_timeout_seconds':600}
server.startup.start=lambda:None
server.startup.require_ready=lambda:None
server.updates.start=lambda:None
server.mcp.run()
"""

        async def check():
            async with Client(
                StdioServerParameters(
                    command=sys.executable,
                    args=["-c", bootstrap, str(self.root)],
                    cwd=self.checkout,
                    env={**os.environ, "PYTHONPATH": f"{self.checkout};{self.checkout / 'src'}"},
                ),
                read_timeout_seconds=10,
            ) as client:
                busy, poll, models = await asyncio.gather(
                    client.call_tool("creo_refresh_model", {"model_id": "b" * 32}),
                    client.call_tool("creo_get_job", {"job_id": job_id, "detail": "compact"}),
                    client.call_tool("creo_list_models", {}),
                )
                self.assertTrue(busy.is_error)
                self.assertFalse(busy.structured_content["accepted"])
                self.assertEqual(busy.structured_content["blocking_job_id"], job_id)
                self.assertEqual(json.loads(busy.content[0].text), busy.structured_content)
                self.assertFalse(poll.is_error)
                self.assertEqual(poll.structured_content["status"], "running")
                self.assertFalse(models.is_error)

        with bridge.toolkit_lock(operation="execute_plan", job_id=job_id, model_id="b" * 32):
            asyncio.run(check())

    def test_pending_job_rejects_before_worker_acquires_channel(self):
        first = self.submit()
        with self.assertRaises(bridge.ToolkitBusy) as error:
            self.submit(model_id=first["model_id"], expected_revision=0)
        self.assertEqual(error.exception.payload["blocking_job_id"], first["job_id"])
        self.assertEqual(error.exception.payload["blocking_operation"], "pending_job")
        self.assertEqual(len(list(bridge.JOBS.iterdir())), 1)

    def test_back_to_back_new_models_reject_instead_of_queueing(self):
        # BUG-100: the second submission arrives after acceptance but before
        # the first runner acquires the channel; it must be busy, never queued.
        first = self.submit()
        with self.assertRaises(bridge.ToolkitBusy) as error:
            self.submit()
        payload = error.exception.payload
        self.assertFalse(payload["accepted"])
        self.assertEqual(payload["blocking_job_id"], first["job_id"])
        self.assertEqual(payload["blocking_operation"], "execute_plan")
        self.assertEqual(len(list(bridge.JOBS.iterdir())), 1)
        self.assertEqual(bridge.channel_claim().get("job_id"), first["job_id"])
        # The runner releases the reservation together with its terminal state.
        self.run_job(first)
        self.assertEqual(bridge.channel_claim(), {})
        second = self.submit()
        self.assertNotEqual(second["job_id"], first["job_id"])

    def test_other_existing_model_is_also_rejected_in_admission_window(self):
        established = self.submit()
        self.run_job(established)
        pending = self.submit()
        with self.assertRaises(bridge.ToolkitBusy) as error:
            self.submit(model_id=established["model_id"], expected_revision=1)
        self.assertEqual(error.exception.payload["blocking_job_id"], pending["job_id"])
        self.assertEqual(len(list(bridge.JOBS.iterdir())), 2)

    def test_stale_claim_with_dead_runner_frees_channel(self):
        first = self.submit()
        dead = subprocess.Popen([sys.executable, "-c", "pass"], creationflags=bridge.HIDDEN)
        dead.wait()
        bridge.write_channel_claim(first["job_id"], runner_pid=dead.pid)
        second = self.submit()
        self.assertNotEqual(second["job_id"], first["job_id"])
        self.assertEqual(bridge.channel_claim().get("job_id"), second["job_id"])

    def test_terminal_job_claim_is_stale_and_does_not_block(self):
        first = self.submit()
        self.run_job(first)
        # Simulate a lost runner-side release: the terminal job no longer
        # reserves the channel, so the stale claim is dropped on admission.
        bridge.write_channel_claim(first["job_id"])
        second = self.submit()
        self.assertNotEqual(second["job_id"], first["job_id"])

    def test_plate_and_generic_submissions_share_one_reservation(self):
        first = self.submit()
        with (
            patch.object(bridge.subprocess, "Popen"),
            self.assertRaises(bridge.ToolkitBusy) as error,
        ):
            bridge.create_job({"model_name": None})
        self.assertEqual(error.exception.payload["blocking_job_id"], first["job_id"])
        self.run_job(first)
        with patch.object(bridge.subprocess, "Popen"):
            plate = bridge.create_job({"model_name": None})
        self.assertTrue(bridge.JOBS.joinpath(plate["job_id"]).is_dir())
        with self.assertRaises(bridge.ToolkitBusy) as error:
            self.submit()
        self.assertEqual(error.exception.payload["blocking_operation"], "create_plate")
        bridge.clear_channel_claim(plate["job_id"])
        accepted = self.submit()
        self.assertNotEqual(accepted["job_id"], plate["job_id"])

    def test_channel_wait_timeout_releases_reservation(self):
        task = self.submit()
        with patch.object(bridge, "toolkit_lock", side_effect=bridge.ToolkitBusy()):
            bridge.run_job(task["job_id"])
        self.assertEqual(bridge.get_job(task["job_id"])["status"], "failed")
        self.assertEqual(bridge.channel_claim(), {})

    def test_model_finalizes_under_lock_and_terminal_publishes_after_unlock(self):
        first = self.submit()
        real_write = bridge.write_json
        observed = []

        def write(path, value, **kwargs):
            if path.name == "model.json" and value.get("pending_job") is None:
                # Separate interpreter, so the test does not confuse a thread mutex with OS exclusion.
                observed.append(("model", self.contender()))
            if path.name == "job.json" and value["status"] == "succeeded":
                observed.append(("terminal", self.contender()))
            real_write(path, value, **kwargs)

        # The contender itself uses subprocess.run; keep the native stub specific to worker calls.
        native = self.worker(first)
        real_run = subprocess.run

        def run(args, **kwargs):
            return real_run(args, **kwargs) if "-c" in args else native(args, **kwargs)

        with (
            patch.object(bridge, "write_json", side_effect=write),
            patch.object(bridge, "build_native", return_value=self.root / "worker.exe"),
            patch.object(bridge, "native_environment", return_value={}),
            patch.object(bridge.subprocess, "run", side_effect=run),
        ):
            bridge.run_job(first["job_id"])
        self.assertEqual(observed[0][1]["blocking_job_id"], first["job_id"])
        self.assertEqual(observed[1], ("terminal", {"acquired": True}))
        job = bridge.get_job(first["job_id"])
        self.assertEqual(job["status"], "succeeded")
        second = self.submit(model_id=first["model_id"], expected_revision=job["revision"])
        self.assertEqual(general.model_info(first["model_id"])["pending_job"], second["job_id"])

    def test_succeeded_job_does_not_reserve_channel_against_another_owner(self):
        first = self.submit()
        self.run_job(first)
        with bridge.toolkit_lock(operation="session_status"):
            self.assertEqual(bridge.get_job(first["job_id"])["status"], "succeeded")
            general.list_models()
            general.inspect_model(first["model_id"])
            with self.assertRaises(bridge.ToolkitBusy) as error:
                self.submit(model_id=first["model_id"], expected_revision=1)
            self.assertEqual(error.exception.payload["blocking_operation"], "session_status")
            self.assertIsNone(error.exception.payload["blocking_job_id"])

    def test_rollback_and_timeout_keep_revision_and_readiness_guards(self):
        first = self.submit()
        self.run_job(first)
        mid = first["model_id"]
        for outcome, status in (("failure", "failed"), ("timeout", "unknown_outcome")):
            task = self.submit(model_id=mid, expected_revision=1)
            self.run_job(task, outcome)
            self.assertEqual(bridge.get_job(task["job_id"])["status"], status)
            model = general.model_info(mid)
            self.assertEqual(model["revision"], 1)
            self.assertEqual(model["pending_job"], task["job_id"] if outcome == "timeout" else None)
        with self.assertRaises(bridge.ToolkitBusy):
            self.submit(model_id=mid, expected_revision=1)

    def test_channel_wait_timeout_does_not_overwrite_reserved_model(self):
        task = self.submit()
        before = general.model_info(task["model_id"])
        with patch.object(bridge, "toolkit_lock", side_effect=bridge.ToolkitBusy()):
            bridge.run_job(task["job_id"])
        self.assertEqual(general.model_info(task["model_id"]), before)
        terminal = bridge.get_job(task["job_id"])
        self.assertEqual(terminal["status"], "failed")
        self.assertIn("retained", terminal["recovery_required"])

    def test_mcp_busy_is_structured_error_and_other_errors_stay_errors(self):
        task = self.submit()
        with (
            bridge.toolkit_lock(
                operation="execute_plan", job_id=task["job_id"], model_id=task["model_id"]
            ),
            patch.object(server.startup, "require_ready"),
        ):
            result = asyncio.run(server.creo_refresh_model(task["model_id"]))
        self.assertTrue(result.is_error)
        self.assertEqual(result.structured_content["blocking_job_id"], task["job_id"])
        self.assertEqual(json.loads(result.content[0].text), result.structured_content)
        self.assertFalse(result.structured_content["accepted"])

    def test_clear_channel_claim_retries_transient_winerror5_and_winerror32(self):
        job_id = "a" * 32
        bridge.write_channel_claim(job_id, operation="execute_plan", runner_pid=os.getpid())
        claim_path = self.root / bridge.CHANNEL_CLAIM_FILE
        self.assertTrue(claim_path.exists())

        real_unlink = Path.unlink
        attempts = {"count": 0}
        winerrors = [5, 32]

        def flaky_unlink(path_self, missing_ok=False):
            if path_self == claim_path and attempts["count"] < len(winerrors):
                code = winerrors[attempts["count"]]
                attempts["count"] += 1
                err = PermissionError(13, "Access denied", str(path_self))
                err.winerror = code
                raise err
            return real_unlink(path_self, missing_ok=missing_ok)

        clock = {"t": 0.0}
        sleeps: list[float] = []

        def fake_monotonic():
            return clock["t"]

        def fake_sleep(dt):
            sleeps.append(dt)
            clock["t"] += dt

        with (
            patch("creo_mechdog.bridge_parts.channel.os.name", "nt"),
            patch.object(Path, "unlink", autospec=True, side_effect=flaky_unlink),
            patch.object(bridge, "_is_readonly_file", return_value=False),
            patch.object(bridge.time, "monotonic", side_effect=fake_monotonic),
            patch.object(bridge.time, "sleep", side_effect=fake_sleep),
        ):
            bridge.clear_channel_claim(job_id)

        self.assertEqual(attempts["count"], 2)
        self.assertEqual(len(sleeps), 2)
        self.assertFalse(claim_path.exists())

    def test_clear_channel_claim_stops_if_owner_changes_during_retry(self):
        old_job = "a" * 32
        new_job = "b" * 32
        bridge.write_channel_claim(old_job, operation="execute_plan", runner_pid=os.getpid())
        claim_path = self.root / bridge.CHANNEL_CLAIM_FILE

        calls = {"unlink": 0}

        def takeover_unlink(path_self, missing_ok=False):
            if path_self == claim_path:
                calls["unlink"] += 1
                bridge.write_channel_claim(
                    new_job, operation="execute_plan", runner_pid=os.getpid()
                )
                err = PermissionError(13, "Sharing lock", str(path_self))
                err.winerror = 5
                raise err
            raise AssertionError(f"Unexpected unlink: {path_self}")

        with (
            patch("creo_mechdog.bridge_parts.channel.os.name", "nt"),
            patch.object(Path, "unlink", autospec=True, side_effect=takeover_unlink),
            patch.object(bridge, "_is_readonly_file", return_value=False),
            patch.object(bridge.time, "monotonic", return_value=0.0),
            patch.object(bridge.time, "sleep") as slept,
        ):
            bridge.clear_channel_claim(old_job)

        self.assertEqual(calls["unlink"], 1)
        slept.assert_called_once()
        self.assertEqual(bridge.channel_claim()["job_id"], new_job)

    def test_clear_channel_claim_does_not_retry_readonly_winerror5(self):
        job_id = "c" * 32
        bridge.write_channel_claim(job_id, operation="execute_plan", runner_pid=os.getpid())
        claim_path = self.root / bridge.CHANNEL_CLAIM_FILE

        calls = {"unlink": 0}

        def denied_unlink(path_self, missing_ok=False):
            if path_self == claim_path:
                calls["unlink"] += 1
                err = PermissionError(13, "Read-only access denied", str(path_self))
                err.winerror = 5
                raise err
            raise AssertionError(f"Unexpected unlink: {path_self}")

        with (
            patch("creo_mechdog.bridge_parts.channel.os.name", "nt"),
            patch.object(Path, "unlink", autospec=True, side_effect=denied_unlink),
            patch.object(bridge, "_is_readonly_file", return_value=True),
            patch.object(bridge.time, "sleep") as slept,
        ):
            with self.assertRaises(PermissionError):
                bridge.clear_channel_claim(job_id)

        self.assertEqual(calls["unlink"], 1)
        slept.assert_not_called()

    def test_toolkit_lock_release_uses_unlink_with_retry_for_owner_file(self):
        owner_path = self.root / "toolkit-owner.lock"
        real_unlink = Path.unlink
        attempts = {"count": 0}

        def flaky_owner_unlink(path_self, missing_ok=False):
            if path_self == owner_path and attempts["count"] == 0:
                attempts["count"] += 1
                err = PermissionError(13, "Access denied", str(path_self))
                err.winerror = 5
                raise err
            return real_unlink(path_self, missing_ok=missing_ok)

        with (
            patch("creo_mechdog.bridge_parts.json_io.os.name", "nt"),
            patch.object(Path, "unlink", autospec=True, side_effect=flaky_owner_unlink),
            patch.object(bridge, "_is_readonly_file", return_value=False),
            patch.object(bridge.time, "sleep") as slept,
        ):
            with bridge.toolkit_lock(operation="execute_plan"):
                self.assertTrue(owner_path.exists())

        self.assertEqual(attempts["count"], 1)
        slept.assert_called_once()
        self.assertFalse(owner_path.exists())


if __name__ == "__main__":
    unittest.main()
