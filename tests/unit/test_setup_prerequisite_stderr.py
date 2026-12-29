"""BUG-086: exercise probe and virtual environment stderr in all shell forms."""

from tests.unit.test_setup_native_stderr import FORMS, SetupNativeFixture, completed_stages


class SetupPrerequisiteStderrTests(SetupNativeFixture):
    def test_probe_stderr_notice_does_not_fail_prerequisites(self):
        for form in FORMS:
            with self.subTest(form=form):
                root = self.fixture()
                result, output = self.run_setup(root, form, probe_mode="notice")
                self.assertIn("Prerequisites found", output, output)
                self.assertNotIn("Cannot run Python", output, output)
                self.assertIn("fixture probe notice", output, "probe stderr must stay visible")

    def test_probe_failure_reports_the_real_exit_code(self):
        for form in FORMS:
            with self.subTest(form=form):
                root = self.fixture()
                result, output = self.run_setup(root, form, probe_mode="fail")
                self.assertNotEqual(result.returncode, 0, output)
                self.assertIn("Cannot run Python", output)
                self.assertIn("exited with code 7", output)
                self.assertIn("fixture probe failure", output, "probe stderr must stay visible")
                self.assertNotIn("INSTALL_INCOMPLETE", output)

    def test_venv_stderr_notice_completes_the_stage(self):
        for form in FORMS:
            with self.subTest(form=form):
                root = self.fixture()
                result, output = self.run_setup(root, form, venv_mode="notice")
                self.assertIn("Python virtual environment", completed_stages(output), output)
                self.assertNotIn("failed at Python virtual environment", output)
                self.assertIn("fixture venv notice", output, "venv stderr must stay visible")

    def test_venv_failure_reports_install_incomplete_with_the_exit_code(self):
        for form in FORMS:
            with self.subTest(form=form):
                root = self.fixture()
                result, output = self.run_setup(root, form, venv_mode="fail")
                self.assertNotEqual(result.returncode, 0, output)
                self.assertIn("INSTALL_INCOMPLETE: failed at Python virtual environment", output)
                self.assertIn("exited with code 5", output)
                self.assertIn("fixture venv failure", output, "venv stderr must stay visible")
                self.assertNotIn("Python virtual environment", completed_stages(output))
