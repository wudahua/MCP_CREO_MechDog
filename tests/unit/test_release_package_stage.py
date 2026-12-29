"""DEV-150: isolate the stage output path with its own full ZIP smoke run."""

from tests.unit.test_release_integrity import VERSION, PackagingSourceFixture


class PackageStageTests(PackagingSourceFixture):
    def test_valid_seed_archive_packages_a_new_empty_stage_directory(self):
        stage = self.temp / "stage"
        result = self.run_package(
            "--seed-archive",
            str(self.seed_archive),
            "--output",
            str(self.temp / f"MCP_CREO_MechDog-{VERSION}-source.zip"),
            "--stage",
            str(stage),
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue((stage / "version.py").is_file())
        self.assertTrue((stage / "docs/seed_manifest.json").is_file())
