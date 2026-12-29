"""BUG-058 / BUG-404: describe windows and block submissions on confirmed dialogs without killing."""

import asyncio
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from creo_mechdog import bridge, creo_startup
from creo_mechdog import generic_bridge as general
from creo_mechdog import window_observations as windows
from creo_mechdog.status_projection import compact_status_response


class WindowObservations(unittest.TestCase):
    def test_window_states_and_unresponsive_observations_are_separate(self):
        with patch.object(
            windows,
            "_enumerate_windows",
            return_value=[(10, True, False), (10, False, False), (11, False, True)],
        ):
            result = windows.window_observations({10, 11, 12})
        self.assertEqual(result[10]["state"], "visible")
        self.assertEqual(result[10]["top_level_count"], 2)
        self.assertEqual(result[11]["state"], "hidden_only")
        self.assertTrue(result[11]["hung_window_observed"])
        self.assertIn("not proof", result[11]["hung_window_note"])
        self.assertIn("unresponsive", result[11]["hung_window_note"])
        self.assertNotIn("hung_window_note", result[10])
        self.assertEqual(result[12]["state"], "none_observed")

    def test_access_failure_is_unknown_not_no_window(self):
        with patch.object(windows, "_enumerate_windows", side_effect=OSError("denied")):
            obs = windows.window_observations({10})[10]
        self.assertEqual(obs["state"], "unknown")
        snap = {
            "available": True,
            "observed_at": "t",
            "processes": [{"pid": 10, "matches": True, "windows": obs}],
        }
        bd = windows.classify_blocking_dialogs(snap)
        self.assertEqual(bd["status"], "probe_failed")
        self.assertIsNone(bd["blocking"])
        self.assertTrue(bd["probe_error"])

    def test_guidance_never_infers_death_from_window_absence(self):
        snapshot = {"processes": [{"matches": True, "windows": {"state": "none_observed"}}]}
        text = windows.connection_guidance(snapshot)
        self.assertIn("does not prove", text)
        self.assertIn("does not authorize", text)
        snapshot["processes"][0]["windows"]["state"] = "visible"
        self.assertIn("Dashboard", windows.connection_guidance(snapshot))
        snapshot["processes"][0]["matches"] = False
        self.assertIn("unconfirmed", windows.connection_guidance(snapshot))

    def test_visible_hung_guidance_distinguishes_dialogs_and_bounds_ending(self):
        snapshot = {
            "processes": [
                {
                    "matches": True,
                    "windows": {"state": "visible", "visible_hung_window_observed": True},
                }
            ]
        }
        text = windows.connection_guidance(snapshot)
        self.assertIn("hung", text)
        self.assertIn("Dashboard", text)
        self.assertIn("different condition", text)
        self.assertIn("does not prove the root cause", text)
        self.assertIn("explicit operator recovery choice", text)
        self.assertIn("never performed automatically", text)
        self.assertIn("never a precondition for retry", text)
        self.assertIn("does not authorize clearing any protection", text)

    def test_hidden_hung_windows_are_reported_separately_from_visible_ones(self):
        snapshot = {
            "processes": [
                {
                    "matches": True,
                    "windows": {
                        "state": "hidden_only",
                        "hung_window_observed": True,
                        "visible_hung_window_observed": False,
                    },
                }
            ]
        }
        text = windows.connection_guidance(snapshot)
        self.assertIn("Hung hidden windows", text)
        self.assertIn("separately", text)
        self.assertIn("does not prove a dead process", text)
        self.assertIn("explicit operator recovery choice", text)

    def test_every_actionable_branch_keeps_prechecks_and_diagnostics(self):
        states = [
            {"state": "visible", "visible_hung_window_observed": True},
            {"state": "hidden_only", "hung_window_observed": True},
            {"state": "none_observed"},
            {"state": "visible"},
        ]
        for windows_state in states:
            with self.subTest(state=windows_state["state"]):
                snapshot = {"processes": [{"matches": True, "windows": windows_state}]}
                text = windows.connection_guidance(snapshot)
                self.assertIn("unsaved models", text)
                self.assertIn("unknown or pending jobs", text)
                self.assertIn("diagnostics", text)

    def test_chinese_and_english_dialog_categories(self):
        for title, expected in (
            ("安全警告", "security_warning"),
            ("Security Warning", "security_warning"),
            ("检索", "retrieve_or_recovery"),
            ("Retrieve", "retrieve_or_recovery"),
            ("自动回溯信息", "crash_traceback"),
            ("Automatic Traceback Information", "crash_traceback"),
        ):
            self.assertEqual(windows.dialog_kind(title), expected)

    def test_stacked_dialogs_and_recovery_only(self):
        rows = [
            {
                "pid": 100,
                "hwnd": 1,
                "owner_hwnd": 0,
                "visible": True,
                "enabled": False,
                "hung": False,
                "class_name": "HCS1",
                "dialog_kind": None,
                "is_main_window": True,
                "child_classes": None,
            },
            {
                "pid": 100,
                "hwnd": 2,
                "owner_hwnd": 1,
                "visible": True,
                "enabled": True,
                "hung": False,
                "class_name": "#32770",
                "dialog_kind": "security_warning",
                "is_main_window": False,
                "child_classes": None,
            },
            {
                "pid": 100,
                "hwnd": 3,
                "owner_hwnd": 1,
                "visible": True,
                "enabled": True,
                "hung": False,
                "class_name": "#32770",
                "dialog_kind": "retrieve_or_recovery",
                "is_main_window": False,
                "child_classes": ["Static", "Button", "Button"],
            },
        ]
        with patch.object(windows, "_enumerate_windows", return_value=rows):
            obs = windows.window_observations({100})
        snap = {
            "available": True,
            "observed_at": obs[100]["observed_at"],
            "processes": [{"pid": 100, "matches": True, "windows": obs[100]}],
        }
        bd = windows.classify_blocking_dialogs(snap)
        self.assertEqual(bd["status"], "blocking")
        self.assertTrue(bd["blocking"])
        self.assertFalse(bd["main_window_enabled"])
        self.assertEqual(
            {d["category"] for d in bd["dialogs"]}, {"security_warning", "crash_recovery"}
        )
        self.assertFalse(bd["auto_click_performed"])

        # After closing security warning, recovery-only dialog still blocks.
        rows_only_recovery = [rows[0], rows[2]]
        with patch.object(windows, "_enumerate_windows", return_value=rows_only_recovery):
            obs2 = windows.window_observations({100})
        snap2 = {
            "available": True,
            "observed_at": obs2[100]["observed_at"],
            "processes": [{"pid": 100, "matches": True, "windows": obs2[100]}],
        }
        bd2 = windows.classify_blocking_dialogs(snap2)
        self.assertTrue(bd2["blocking"])
        self.assertEqual([d["category"] for d in bd2["dialogs"]], ["crash_recovery"])

    def test_ordinary_file_retrieve_dialog_is_not_crash_recovery(self):
        rows = [
            {
                "pid": 100,
                "hwnd": 1,
                "owner_hwnd": 0,
                "visible": True,
                "enabled": False,
                "hung": False,
                "class_name": "HCS1",
                "dialog_kind": None,
                "is_main_window": True,
                "child_classes": None,
            },
            {
                "pid": 100,
                "hwnd": 2,
                "owner_hwnd": 1,
                "visible": True,
                "enabled": True,
                "hung": False,
                "class_name": "#32770",
                "dialog_kind": "retrieve_or_recovery",
                "is_main_window": False,
                "child_classes": ["SysListView32", "ComboBox", "Edit", "Button"],
            },
        ]
        with patch.object(windows, "_enumerate_windows", return_value=rows):
            obs = windows.window_observations({100})
        snap = {
            "available": True,
            "observed_at": obs[100]["observed_at"],
            "processes": [{"pid": 100, "matches": True, "windows": obs[100]}],
        }
        bd = windows.classify_blocking_dialogs(snap)
        self.assertEqual(bd["status"], "none")
        self.assertFalse(bd["blocking"])
        self.assertEqual(len(bd["non_blocking_dialogs"]), 1)
        self.assertFalse(bd["non_blocking_dialogs"][0]["is_crash_recovery"])

    def test_title_only_retrieve_is_not_classified_as_crash_recovery(self):
        rows = [
            {
                "pid": 100,
                "hwnd": 1,
                "owner_hwnd": 0,
                "visible": True,
                "enabled": True,
                "hung": False,
                "class_name": "HCS1",
                "dialog_kind": None,
                "is_main_window": True,
                "child_classes": None,
            },
            {
                "pid": 100,
                "hwnd": 2,
                "owner_hwnd": 0,
                "visible": True,
                "enabled": True,
                "hung": False,
                "class_name": "#32770",
                "dialog_kind": "retrieve_or_recovery",
                "is_main_window": False,
                "child_classes": None,
            },
        ]
        with patch.object(windows, "_enumerate_windows", return_value=rows):
            obs = windows.window_observations({100})
        snap = {
            "available": True,
            "observed_at": obs[100]["observed_at"],
            "processes": [{"pid": 100, "matches": True, "windows": obs[100]}],
        }
        bd = windows.classify_blocking_dialogs(snap)
        self.assertEqual(bd["status"], "none")
        self.assertFalse(bd["blocking"])
        self.assertEqual(
            bd["non_blocking_dialogs"][0]["basis"], "title_only_insufficient_for_crash_recovery"
        )

    def test_other_creo_process_and_hidden_dialogs_do_not_block(self):
        rows = [
            {
                "pid": 200,
                "hwnd": 2,
                "owner_hwnd": 0,
                "visible": True,
                "enabled": True,
                "hung": False,
                "class_name": "#32770",
                "dialog_kind": "security_warning",
                "is_main_window": False,
                "child_classes": None,
            },
            {
                "pid": 100,
                "hwnd": 3,
                "owner_hwnd": 0,
                "visible": False,
                "enabled": True,
                "hung": False,
                "class_name": "#32770",
                "dialog_kind": "security_warning",
                "is_main_window": False,
                "child_classes": None,
            },
        ]
        with patch.object(windows, "_enumerate_windows", return_value=rows):
            obs = windows.window_observations({100, 200})
        snap = {
            "available": True,
            "observed_at": obs[100]["observed_at"],
            "processes": [
                {"pid": 100, "matches": True, "windows": obs[100]},
                {"pid": 200, "matches": False, "windows": obs[200]},
            ],
        }
        bd = windows.classify_blocking_dialogs(snap)
        self.assertEqual(bd["status"], "none")
        self.assertFalse(bd["blocking"])
        self.assertEqual(bd["target_pids"], [100])

    def test_inventory_failure_is_probe_failed(self):
        bd = windows.classify_blocking_dialogs(
            {"available": False, "reason": "inventory_failed_OSError"}
        )
        self.assertEqual(bd["status"], "probe_failed")
        self.assertIsNone(bd["blocking"])
        self.assertEqual(bd["probe_error"], "inventory_failed_OSError")

    def test_compact_status_preserves_blocking_dialogs(self):
        payload = {
            "server_version": "0.129.0",
            "connected": True,
            "blocking_dialogs": {
                "status": "blocking",
                "blocking": True,
                "dialogs": [{"category": "crash_recovery"}],
            },
            "dialog_guidance": "Resolve manually.",
            "creo_process_snapshot": {
                "available": True,
                "processes": [
                    {
                        "pid": 10,
                        "matches": True,
                        "windows": {
                            "possible_dialogs": ["retrieve_or_recovery"],
                            "blocking_dialog_details": [{"category": "crash_recovery"}],
                        },
                    }
                ],
            },
        }
        compact = compact_status_response(payload, tool_name="creo_session_status")
        self.assertEqual(compact["blocking_dialogs"]["status"], "blocking")
        self.assertEqual(compact["dialog_guidance"], "Resolve manually.")
        self.assertEqual(compact["creo_process_snapshot"]["blocking_dialog_count"], 1)

    def test_submit_rejects_blocking_dialog_without_creating_job_or_calling_worker(self):
        blocking = {
            "status": "blocking",
            "blocking": True,
            "dialogs": [
                {"pid": 100, "category": "crash_recovery", "operator_action": "Close manually"}
            ],
            "guidance": "Blocking Creo dialog detected.",
        }
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            jobs_dir = tmp_path / "jobs"
            models_dir = tmp_path / "models"
            jobs_dir.mkdir()
            models_dir.mkdir()
            fake_template = tmp_path / "mmns_part_solid_abs.prt"
            fake_template.write_bytes(b"tpl")
            with (
                patch.object(general, "MODELS", models_dir),
                patch.object(bridge, "JOBS", jobs_dir),
                patch.object(
                    bridge,
                    "toolkit_lock",
                    return_value=unittest.mock.MagicMock(
                        __enter__=lambda s: None, __exit__=lambda s, *a: False
                    ),
                ),
                patch.object(bridge, "config", return_value={"creo_root": str(tmp_path)}),
                patch.object(bridge, "admission_holder", return_value=None),
                patch.object(creo_startup, "check_blocking_dialogs", return_value=blocking),
                patch.object(bridge, "spawn_detached_runner") as spawn_mock,
            ):
                # Point template lookup at fake file.
                orig_is_file = Path.is_file
                with patch.object(
                    Path,
                    "is_file",
                    lambda p: True if p.name == "mmns_part_solid_abs.prt" else orig_is_file(p),
                ):
                    with self.assertRaises(creo_startup.BlockingDialogError) as ctx:
                        general.submit([], None, "test_part")
            self.assertEqual(ctx.exception.payload["error_code"], "CREO_UI_BLOCKING_DIALOG")
            self.assertFalse(ctx.exception.payload["job_created"])
            self.assertFalse(ctx.exception.payload["worker_invoked"])
            self.assertFalse(ctx.exception.payload["auto_clicked"])
            spawn_mock.assert_not_called()
            self.assertEqual(list(jobs_dir.iterdir()), [])

    def test_busy_channel_takes_precedence_over_blocking_dialog(self):
        blocking = {
            "status": "blocking",
            "blocking": True,
            "dialogs": [{"category": "crash_recovery"}],
        }
        holder = {"job_id": "a" * 32, "model_id": "b" * 32, "operation": "generic"}
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            jobs_dir = tmp_path / "jobs"
            models_dir = tmp_path / "models"
            jobs_dir.mkdir()
            models_dir.mkdir()
            with (
                patch.object(general, "MODELS", models_dir),
                patch.object(bridge, "JOBS", jobs_dir),
                patch.object(
                    bridge,
                    "toolkit_lock",
                    return_value=unittest.mock.MagicMock(
                        __enter__=lambda s: None, __exit__=lambda s, *a: False
                    ),
                ),
                patch.object(bridge, "config", return_value={"creo_root": str(tmp_path)}),
                patch.object(bridge, "admission_holder", return_value=holder),
                patch.object(
                    creo_startup, "check_blocking_dialogs", return_value=blocking
                ) as dlg_mock,
            ):
                orig_is_file = Path.is_file
                with patch.object(
                    Path,
                    "is_file",
                    lambda p: True if p.name == "mmns_part_solid_abs.prt" else orig_is_file(p),
                ):
                    with self.assertRaises(bridge.ToolkitBusy):
                        general.submit([], None, "test_part")
            dlg_mock.assert_not_called()

    def test_server_invoke_returns_structured_blocking_dialog_error(self):
        from creo_mechdog import server

        err = creo_startup.BlockingDialogError(
            {
                "status": "blocking",
                "blocking": True,
                "dialogs": [{"category": "crash_recovery"}],
                "guidance": "Stop",
            }
        )
        with (
            patch.object(server.startup, "require_ready"),
            patch.object(general, "submit", side_effect=err),
        ):
            res = asyncio.run(server.invoke(general.submit, [], None, "m"))
        self.assertTrue(res.is_error)
        self.assertEqual(res.structured_content["error_code"], "CREO_UI_BLOCKING_DIALOG")
        self.assertEqual(json.loads(res.content[0].text)["status"], "blocked_by_dialog")

    def test_running_job_surfaces_blocking_dialogs_without_resubmitting(self):
        jid = "c" * 32
        blocking = {
            "status": "blocking",
            "blocking": True,
            "dialogs": [{"category": "crash_recovery"}],
        }
        with tempfile.TemporaryDirectory() as tmp:
            jobs_dir = Path(tmp) / "jobs"
            jdir = jobs_dir / jid
            jdir.mkdir(parents=True)
            manifest = {
                "job_id": jid,
                "kind": "generic",
                "model_id": "d" * 32,
                "status": "running",
                "created_at": bridge.now(),
                "operations": [],
            }
            (jdir / "job.json").write_text(json.dumps(manifest), encoding="utf-8")
            with (
                patch.object(bridge, "JOBS", jobs_dir),
                patch.object(bridge, "config", return_value={}),
                patch.object(creo_startup, "check_blocking_dialogs", return_value=blocking),
            ):
                compact = bridge.get_job(jid, detail="compact")
        self.assertEqual(compact["blocking_dialogs"]["status"], "blocking")
        self.assertIn("do not resubmit", compact["ui_blocking_hint"])
