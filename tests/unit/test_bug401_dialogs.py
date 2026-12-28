import unittest

from creo_mechdog.window_observations import connection_guidance, dialog_kind


class DialogTests(unittest.TestCase):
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
