"""DEV-119: the bridge runtime seam keeps ``patch.object(bridge, name)`` effective."""

from __future__ import annotations

import unittest
from pathlib import Path
from unittest.mock import patch

from creo_mechdog import bridge


class BridgeRuntimeSeam(unittest.TestCase):
    def test_runtime_snapshots_live_patchable_bindings(self):
        root = Path("patched-root")
        jobs = Path("patched-jobs")
        clock = object()
        with (
            patch.object(bridge, "ROOT", root),
            patch.object(bridge, "JOBS", jobs),
            patch.object(bridge, "time", clock),
        ):
            runtime = bridge.runtime()
        self.assertIs(runtime.module, bridge)
        self.assertEqual(runtime.root, root)
        self.assertEqual(runtime.jobs, jobs)
        self.assertIs(runtime.clock, clock)

    def test_extracted_channel_reads_patched_collaborators(self):
        claim = {"job_id": "a" * 32}
        with patch.object(bridge, "read_json", return_value=claim) as read_json:
            self.assertEqual(bridge.channel_claim(), claim)
            read_json.assert_called_once_with(bridge.ROOT / bridge.CHANNEL_CLAIM_FILE)


if __name__ == "__main__":
    unittest.main()
