"""DEV-150: isolate the default output path with its own full ZIP smoke run."""

from tests.unit.test_release_integrity import ROOT, VERSION, PackagingSourceFixture


class PackageDefaultOutputTests(PackagingSourceFixture):
    def test_valid_seed_archive_packages_the_source_with_the_default_output(self):
        default = self.source_root.parent / f"MCP_CREO_MechDog-{VERSION}-source.zip"
        self.assertFalse(default.exists(), "default output path is already taken")
        result = self.run_package("--seed-archive", str(self.seed_archive))
        try:
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue(default.is_file())
            self.assertNotEqual(
                default.parent, ROOT.parent, "default output must stay in the fixture"
            )
        finally:
            default.unlink(missing_ok=True)
            default.with_suffix(".zip.sha256").unlink(missing_ok=True)
