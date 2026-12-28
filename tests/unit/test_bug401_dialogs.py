import unittest
from unittest.mock import Mock

from creo_mechdog.creo_startup import CreoStartup

from creo_mechdog.window_observations import connection_guidance, dialog_kind


class DialogTests(unittest.TestCase):
    def test_stop_even_with_cached_connection(self):
        coordinator = Mock()
        coordinator.status.return_value = {"connected": True, "session_stop_required": True}
        with self.assertRaisesRegex(RuntimeError, "IPC -97"):
            CreoStartup.require_ready(coordinator)

    def test_allowlist(self):
        self.assertIsNone(dialog_kind("UNNAMED"))
        self.assertIsNone(dialog_kind("retrieve.prt"))
        for title, kind in (
            ("安全警告", "security_warning"),
            ("Retrieve", "retrieve_or_recovery"),
            ("自动回溯信息", "crash_traceback"),
        ):
            self.assertEqual(dialog_kind(title), kind)
            row = {"matches": True, "windows": {"possible_dialogs": [kind]}}
            self.assertIn("Stop submissions", connection_guidance({"processes": [row]}))
