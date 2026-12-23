"""BUG-306: read-only jobs must not invalidate in-flight model paging cursors.

Repro (2026-12-17 gripper feedback): page 1 of
``creo_inspect_model(detail="full", section="component_bounds")`` followed by a
read-only ``check_interference`` job used to rewrite model bookkeeping keys
(``last_query_at``/``last_live_inspection_ref``/``last_job``/``pending_job``),
which moved the whole-record ``snapshot_hash`` and made every outstanding
cursor answer "Snapshot or query changed". The snapshot identity must cover
the SAVED snapshot body only, while real changes (revision / part_sha256 /
inspection_ref / feature_state) still reject the cursor.

The registry is private to each test. No server lifespan, Toolkit connection or
native worker is started.
"""

import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from mcp.server.mcpserver.exceptions import ToolError

import server
from creo_mechdog import bridge, generic_bridge, inspection_refs, model_registry


class ReadonlyCursorStabilityTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="bug306_cursor_")
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.model = {
            "model_id": "a" * 32,
            "model_name": "bug306_fixture",
            "status": "ready",
            "revision": 1,
            "part_file": "output/bug306_fixture.prt",
            "part_sha256": "0" * 64,
            "inspection": {
                "model_type": "part",
                "features": [{"id": number} for number in range(4)],
            },
        }
        self.folder = self.root / self.model["model_id"]
        self.folder.mkdir()
        self.write_model(self.model)
        self.pristine = self.load_model()
        for target, attribute, value in (
            (generic_bridge, "MODELS", self.root),
            (bridge, "ROOT", self.root),
        ):
            patcher = patch.object(target, attribute, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def write_model(self, model):
        (self.folder / "model.json").write_text(json.dumps(model), encoding="utf-8")

    def load_model(self):
        return json.loads((self.folder / "model.json").read_text(encoding="utf-8"))

    async def call(self, tool, arguments):
        result = await server.mcp.call_tool(tool, arguments)
        self.assertFalse(result.is_error)
        return result.structured_content

    async def page_features(self, cursor=None):
        return await self.call(
            "creo_inspect_model",
            {
                "model_id": self.model["model_id"],
                "detail": "full",
                "section": "features",
                "limit": 2,
                "cursor": cursor,
            },
        )

    async def test_readonly_bookkeeping_updates_keep_inspect_cursor_valid(self):
        first = await self.page_features()
        self.assertEqual([item["id"] for item in first["data"]["features"]], [0, 1])
        # The bookkeeping writes a read-only job performs on model.json
        # (generic_bridge readonly closeout + terminal stage).
        live_ref = inspection_refs.make_ref(
            {"model_type": "part", "features": [{"id": 7}]},
            self.folder / "details",
            "live",
            prefix="detail",
        )
        model = self.load_model()
        model.update(
            last_query_at="2026-12-17T12:00:00+08:00",
            last_job="c" * 32,
            pending_job=None,
            last_live_inspection_ref=live_ref,
        )
        model.pop("last_live_inspection", None)
        self.write_model(model)
        second = await self.page_features(first["next_cursor"])
        self.assertEqual([item["id"] for item in second["data"]["features"]], [2, 3])
        self.assertTrue(second["complete"])

    async def test_real_snapshot_changes_still_reject_cursor(self):
        refresh_ref = inspection_refs.make_ref(
            {"model_type": "part", "features": [{"id": 4}, {"id": 5}]},
            self.folder / "details",
            "inspection",
            prefix="detail",
        )
        mutations = (
            {"revision": 2},
            {"part_sha256": "1" * 64},
            {"inspection_ref": refresh_ref, "inspection": None},
            {"feature_state": {"tombstones": {"bad": "probe"}, "suppressed": {}}},
        )
        for mutation in mutations:
            first = await self.page_features()
            model = self.load_model()
            model.update(mutation)
            self.write_model(model)
            with self.assertRaisesRegex(ToolError, "Snapshot or query changed"):
                await self.page_features(first["next_cursor"])
            self.write_model(dict(self.pristine))

    async def test_detail_split_between_pages_keeps_cursor_valid(self):
        first = await self.page_features()
        # A read-only job's closeout calls write_model, which moves the inline
        # inspection into a content-addressed sidecar. The ref digest must not
        # move the snapshot identity (split-stable detail pair).
        model = self.load_model()
        model_registry.write_model(self.folder, model)
        second = await self.page_features(first["next_cursor"])
        self.assertEqual([item["id"] for item in second["data"]["features"]], [2, 3])
        self.assertTrue(second["complete"])

    async def test_list_cursor_survives_readonly_bookkeeping(self):
        # The list order is model.json mtime desc. A read-only write keeps the
        # already-newest model in place, so only the bookkeeping keys move and
        # the paging must continue; a write that REORDERS the listing is a real
        # sequence change and stays rejected (next test).
        models = []
        for index in range(4):
            model = {
                "model_id": str(index) * 32,
                "model_name": f"bug306_list_{index}",
                "status": "ready",
                "revision": 1,
                "inspection": {"model_type": "part", "features": []},
            }
            folder = self.root / model["model_id"]
            folder.mkdir()
            (folder / "model.json").write_text(json.dumps(model), encoding="utf-8")
            models.append(model)
        newest = self.folder / "model.json"
        os.utime(newest, (time.time() + 5,) * 2)
        first = await self.call("creo_list_models", {"limit": 2})
        listed = [item["model_id"] for item in first["models"]]
        self.assertEqual(listed[0], self.model["model_id"])
        model = self.load_model()
        model.update(
            last_query_at="2026-12-17T12:00:00+08:00",
            last_job="d" * 32,
            pending_job=None,
        )
        self.write_model(model)
        seen = list(listed)
        cursor = first["next_cursor"]
        while cursor is not None:
            page = await self.call("creo_list_models", {"limit": 2, "cursor": cursor})
            seen.extend(item["model_id"] for item in page["models"])
            cursor = page["next_cursor"]
        self.assertEqual(len(seen), 5)
        self.assertEqual(len(set(seen)), 5)

    async def test_list_cursor_rejects_when_a_write_reorders_the_listing(self):
        for index in range(2):
            model = {
                "model_id": str(index) * 32,
                "model_name": f"bug306_order_{index}",
                "status": "ready",
                "revision": 1,
                "inspection": {"model_type": "part", "features": []},
            }
            folder = self.root / model["model_id"]
            folder.mkdir()
            (folder / "model.json").write_text(json.dumps(model), encoding="utf-8")
        newest = self.folder / "model.json"
        stamp = time.time() + 5
        os.utime(newest, (stamp, stamp))
        first = await self.call("creo_list_models", {"limit": 2})
        self.assertEqual(len(first["models"]), 2)
        # Rewriting an older model.json moves it to the top of the mtime order:
        # the paged sequence itself changed, so the cursor must refuse. Pin its
        # mtime strictly above `newest` so the reorder does not depend on wall-clock
        # ticks or the query index's racy-mtime cache window.
        older = self.root / ("0" * 32) / "model.json"
        stored = json.loads(older.read_text(encoding="utf-8"))
        stored["last_query_at"] = "2026-12-17T12:00:00+08:00"
        older.write_text(json.dumps(stored), encoding="utf-8")
        os.utime(older, (stamp + 10, stamp + 10))
        with self.assertRaisesRegex(ToolError, "Model list changed"):
            await self.call("creo_list_models", {"limit": 2, "cursor": first["next_cursor"]})


if __name__ == "__main__":
    unittest.main()
