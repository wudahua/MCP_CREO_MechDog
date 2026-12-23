"""Regression: section="runtime" pagination must yield all identity keys when paged."""

from __future__ import annotations

import asyncio
import unittest

from creo_mechdog import capability_pages, server


class RuntimeCapabilityPaginationTests(unittest.TestCase):
    def test_paging_runtime_section_collects_all_keys(self) -> None:
        capability_pages.reset_snapshot()
        entries = []
        cursor = None
        page_count = 0
        while True:
            page = asyncio.run(
                server.creo_capabilities(detail="full", section="runtime", limit=200, cursor=cursor)
            )
            page_count += 1
            entries.extend(page["entries"])
            cursor = page.get("next_cursor")
            if not cursor:
                break
        self.assertGreaterEqual(page_count, 1)
        runtime = {entry["key"]: entry["value"] for entry in entries}
        self.assertIn("source_changed_since_startup", runtime)
        self.assertIn("source_fingerprints_at_startup", runtime)
        self.assertIs(runtime["source_changed_since_startup"], False)


if __name__ == "__main__":
    unittest.main()
