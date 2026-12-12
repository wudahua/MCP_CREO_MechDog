"""FEAT-122: recoverable archiving of superseded managed models.

Archiving is a visibility flag beside status/revision: the default list hides
the model, an explicit query (or status="archived") lists it, the stable
model_id keeps reading, and existing assembly occurrences keep resolving while
a new selection is refused with the restore entry point.
"""

from __future__ import annotations

import hashlib
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from creo_mechdog import bridge, generic_bridge, model_archive, model_registry
from creo_mechdog.model_queries import model_summary


def write_model(root: Path, model_id: str, **overrides):
    directory = root / model_id
    directory.mkdir(parents=True, exist_ok=True)
    part = directory / "part.prt"
    part.write_bytes(b"native part bytes")
    record = {
        "model_id": model_id,
        "model_name": f"part_{model_id[-4:]}",
        "model_type": "part",
        "status": "ready",
        "revision": 3,
        "part_file": str(part),
        "part_sha256": hashlib.sha256(part.read_bytes()).hexdigest(),
        "created_at": "2026-12-05T00:00:00",
        "updated_at": "2026-12-05T00:00:01",
    }
    record.update(overrides)
    model_registry.write_model(directory, record)
    return record


class ModelArchiveTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.model_id = "a" * 32
        self.record = write_model(self.root, self.model_id)
        self.patch = mock.patch.object(generic_bridge, "MODELS", self.root)
        self.lock_patch = mock.patch.object(bridge, "ROOT", self.root)
        self.patch.start()
        self.lock_patch.start()

    def tearDown(self):
        self.lock_patch.stop()
        self.patch.stop()
        self.temp.cleanup()

    def list_ids(self, **kwargs):
        return [model["model_id"] for model in generic_bridge.list_models(**kwargs)["models"]]

    def test_archive_hides_by_default_and_restore_reveals_it(self):
        receipt = model_archive.set_archived(self.model_id, True, models_root=self.root)
        self.assertTrue(receipt["changed"])
        self.assertTrue(receipt["archived"])
        self.assertEqual(receipt["revision"], 3)
        self.assertEqual(self.list_ids(), [])
        archived = generic_bridge.list_models(status="archived")
        self.assertEqual([model["model_id"] for model in archived["models"]], [self.model_id])
        self.assertTrue(archived["models"][0]["archived"])
        self.assertEqual(
            [
                model["model_id"]
                for model in generic_bridge.list_models(include_archived=True)["models"]
            ],
            [self.model_id],
        )
        current = model_registry.read_control(self.root / self.model_id)
        self.assertEqual(current["revision"], 3)
        self.assertEqual(current["status"], "ready")
        self.assertEqual(current["part_sha256"], self.record["part_sha256"])
        restored = model_archive.set_archived(self.model_id, False, models_root=self.root)
        self.assertTrue(restored["changed"])
        self.assertFalse(restored["archived"])
        self.assertEqual(restored["revision"], 3)
        self.assertEqual(self.list_ids(), [self.model_id])

    def test_archive_is_idempotent(self):
        first = model_archive.set_archived(self.model_id, True, models_root=self.root)
        second = model_archive.set_archived(self.model_id, True, models_root=self.root)
        self.assertTrue(first["changed"])
        self.assertFalse(second["changed"])
        self.assertEqual(second["archived_at"], first["archived_at"])
        self.assertEqual(second["revision"], 3)
        self.assertEqual(second["restore"], first["restore"])

    def test_stale_revision_is_refused_without_changing_the_record(self):
        with self.assertRaises(ValueError) as caught:
            model_archive.set_archived(
                self.model_id, True, expected_revision=2, models_root=self.root
            )
        self.assertIn("Stale expected_revision=2", str(caught.exception))
        current = model_registry.read_control(self.root / self.model_id)
        self.assertNotIn("archived", current)
        self.assertEqual(current["revision"], 3)

    def test_active_job_or_recovery_protection_refuses_the_change(self):
        for overrides in (
            {"pending_job": "b" * 32},
            {"recovery_pending": True},
            {"status": "unknown"},
        ):
            with self.subTest(overrides=overrides):
                write_model(self.root, self.model_id, **overrides)
                with self.assertRaises(ValueError):
                    model_archive.set_archived(self.model_id, True, models_root=self.root)
                current = model_registry.read_control(self.root / self.model_id)
                self.assertNotIn("archived", current)
                self.assertEqual(current["status"], overrides.get("status", "ready"))

    def test_only_a_ready_verified_file_can_be_archived(self):
        # BUG-279 (P3-5): failed models may now be archived to clear list noise,
        # while non-terminal/unverified statuses and ready models missing a verified
        # native file remain refused.
        write_model(self.root, self.model_id, status="creating")
        with self.assertRaises(ValueError) as caught:
            model_archive.set_archived(self.model_id, True, models_root=self.root)
        self.assertIn("Only saved ready or failed models", str(caught.exception))
        write_model(self.root, self.model_id, status="failed", part_sha256=None, part_file=None)
        res = model_archive.set_archived(self.model_id, True, models_root=self.root)
        self.assertTrue(res["archived"])
        write_model(self.root, self.model_id, status="ready", part_sha256=None)
        with self.assertRaises(ValueError) as caught:
            model_archive.set_archived(self.model_id, True, models_root=self.root)
        self.assertIn("verified saved native file", str(caught.exception))

    def test_legacy_records_without_the_flag_stay_visible(self):
        current = model_registry.read_control(self.root / self.model_id)
        self.assertNotIn("archived", current)
        self.assertEqual(self.list_ids(), [self.model_id])
        self.assertFalse(model_summary(current).get("archived", False))

    def test_cursor_is_invalidated_when_visibility_changes(self):
        second_id = "c" * 32
        write_model(self.root, second_id, created_at="2026-12-05T00:00:02")
        first_page = generic_bridge.list_models(limit=1)
        self.assertIsNotNone(first_page["next_cursor"])
        model_archive.set_archived(second_id, True, models_root=self.root)
        with self.assertRaises(ValueError) as caught:
            generic_bridge.list_models(limit=1, cursor=first_page["next_cursor"])
        self.assertIn("Model list changed", str(caught.exception))

    def test_status_filter_and_archive_filter_have_separate_cursor_identity(self):
        first_page = generic_bridge.list_models(limit=1, status="archived")
        self.assertEqual(first_page["models"], [])
        self.assertIsNone(first_page["next_cursor"])

    def test_new_archived_component_is_refused_but_a_bound_occurrence_reloads(self):
        source = {
            "model_id": self.model_id,
            "model_name": self.record["model_name"],
            "archived": True,
        }
        operation = {
            "op": "assemble_component",
            "label": "wheel",
            "source_model_id": self.model_id,
        }
        message = model_archive.archived_component_problem(operation, source, {})
        self.assertIn("is archived and cannot be added", message)
        self.assertIn("creo_set_model_archived", message)
        self.assertIn("archived=False", message)
        bound = {"wheel": {"source_model_id": self.model_id}}
        self.assertIsNone(model_archive.archived_component_problem(operation, source, bound))
        other = {"wheel": {"source_model_id": "d" * 32}}
        self.assertIn(
            "cannot be added", model_archive.archived_component_problem(operation, source, other)
        )
        active = {**source, "archived": False}
        self.assertIsNone(model_archive.archived_component_problem(operation, active, {}))


if __name__ == "__main__":
    unittest.main()
