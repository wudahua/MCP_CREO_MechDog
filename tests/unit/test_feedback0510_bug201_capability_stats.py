"""v0.51.0 review P1-4 / BUG-201 regression.

The original compact receipt at build/evidence_0490/phase_c_continue.json
contained 41 families: 2 `callable`, 37 `unverified`, 2 `unknown`, yet the top
level reported `callable_family_count=39` and `status=ready`. `unverified` was
counted as confirmed callable and the `unknown` coverage gap was hidden.

These tests pin the corrected definitions, the top-level arithmetic (every
number must be recomputable from the per-family `runtime_status`), existing
client field compatibility, and the two compact session states (cold
`not_loaded` vs callback `ready`) including the element_tree / resident_panel
route distinction.
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from creo_mechdog import capability_pages as pages  # noqa: E402
from creo_mechdog.mcp_contract import FAMILY_INDEX_KEYS  # noqa: E402


def base_payload(families: dict) -> dict:
    return {
        "name": "MCP_CREO_MechDog",
        "version": "0.51.0",
        "tool_count": 112,
        "enabled_tool_count": 112,
        "disabled_tools_hidden": True,
        "operations": ["sketch", "extrude"],
        "tools": [],
        "families": families,
        "references": {},
        "seed_library": {},
        "verified_evidence": {},
        "runtime": {},
    }


def observed_distribution() -> dict:
    """The exact runtime_status distribution from phase_c_continue.json."""
    families = {
        "surface_loft": {
            "enabled": True,
            "runtime_ready": True,
            "tool": "creo_surface_loft",
        },
        "loft": {"enabled": True, "runtime_ready": True, "tool": "creo_loft"},
    }
    families.update({f"unverified_{i}": {"enabled": True, "tool": f"t{i}"} for i in range(37)})
    families["job_reporting"] = {}
    families["planar_constraint_verification"] = {}
    return families


def tearDownModule():
    pages.reset_snapshot()


class CompactStatisticsTests(unittest.TestCase):
    def setUp(self):
        pages.reset_snapshot()

    def compact(self, families: dict) -> dict:
        pages.reset_snapshot()
        return pages.capabilities_response(lambda: base_payload(families))

    def test_observed_receipt_does_not_count_unverified_as_callable(self):
        compact = self.compact(observed_distribution())
        summary = compact["runtime_callable_summary"]
        self.assertEqual(summary["family_count"], 41)
        self.assertEqual(summary["callable_family_count"], 2)
        self.assertNotEqual(summary["status"], "ready")
        self.assertEqual(
            summary["runtime_status_counts"],
            {"callable": 2, "unknown": 2, "unverified": 37},
        )
        coverage = summary["verification_coverage"]
        self.assertEqual(coverage["unknown"], 2)
        self.assertEqual(coverage["unverified"], 37)
        self.assertFalse(coverage["fully_verified"])
        self.assertEqual(coverage["descriptive_only"], 2)
        self.assertEqual(summary["blocked_families"], [])

    def test_every_top_level_number_is_recomputable_from_family_entries(self):
        compact = self.compact(observed_distribution())
        families = compact["families"]
        summary = compact["runtime_callable_summary"]
        recomputed: dict[str, int] = {}
        for entry in families.values():
            label = entry.get("runtime_status", "missing")
            recomputed[label] = recomputed.get(label, 0) + 1
        self.assertEqual(summary["runtime_status_counts"], dict(sorted(recomputed.items())))
        self.assertEqual(summary["family_count"], len(families))
        self.assertEqual(
            summary["callable_family_count"],
            sum(1 for e in families.values() if e.get("runtime_status") == "callable"),
        )
        self.assertEqual(
            summary["callable_family_count"]
            + recomputed.get("unverified", 0)
            + recomputed.get("unknown", 0)
            + recomputed.get("disabled", 0)
            + recomputed.get("registered_but_unavailable_on_this_release", 0),
            summary["family_count"],
        )

    def test_existing_client_fields_are_preserved(self):
        compact = self.compact(observed_distribution())
        for name, entry in compact["families"].items():
            with self.subTest(family=name):
                self.assertTrue(set(entry) <= set(FAMILY_INDEX_KEYS))
                self.assertIn("enabled", entry)
                self.assertIn("runtime_callable", entry)
                self.assertIn("runtime_status", entry)
        self.assertIn("note", compact["runtime_callable_summary"])
        self.assertEqual(compact["detail"], "compact")
        self.assertIn("pagination", compact)

    def test_fully_verified_page_is_the_only_ready_page(self):
        all_ready = {
            f"f{i}": {"enabled": True, "runtime_ready": True, "tool": f"t{i}"} for i in range(4)
        }
        summary = self.compact(all_ready)["runtime_callable_summary"]
        self.assertEqual(summary["status"], "ready")
        self.assertEqual(summary["callable_family_count"], 4)
        self.assertEqual(summary["runtime_status_counts"], {"callable": 4})
        self.assertTrue(summary["verification_coverage"]["fully_verified"])

    def test_blocked_families_still_report_partial(self):
        families = {
            "surface_loft": {
                "enabled": True,
                "runtime_ready": False,
                "tool": "creo_surface_loft",
                "runtime_admission": {"status": "requires_ready_callback"},
            },
            "extrude": {"enabled": True, "tool": "creo_execute_plan"},
        }
        summary = self.compact(families)["runtime_callable_summary"]
        self.assertEqual(summary["status"], "partial")
        self.assertEqual(summary["blocked_families"], ["surface_loft"])
        self.assertEqual(summary["callable_family_count"], 0)


class ColdStartVersusCallbackReadyTests(unittest.TestCase):
    """Offline shape assertions for the two compact receipts of one Creo 10 session."""

    def _loft_family(self, *, ready: bool) -> dict:
        return {
            "enabled": True,
            "runtime_ready": ready,
            "tool": "creo_surface_loft",
            "runtime_admission": {
                "status": "ready" if ready else "requires_ready_callback",
                "callback_readiness": "ready" if ready else "not_loaded",
            },
            "routes": {
                "element_tree": {
                    "default": True,
                    "available": False,
                    "runtime_ready": False,
                    "runtime_admission": {"status": "unavailable_on_this_release"},
                },
                "resident_panel": {
                    "runtime_ready": ready,
                    "runtime_admission": {
                        "status": "ready" if ready else "requires_ready_callback"
                    },
                },
            },
        }

    def test_cold_start_and_ready_receipts_are_distinguishable(self):
        cold = self._loft_family(ready=False)
        ready = self._loft_family(ready=True)
        pages.reset_snapshot()
        cold_compact = pages.capabilities_response(lambda: base_payload({"surface_loft": cold}))
        pages.reset_snapshot()
        ready_compact = pages.capabilities_response(lambda: base_payload({"surface_loft": ready}))
        cold_entry = cold_compact["families"]["surface_loft"]
        ready_entry = ready_compact["families"]["surface_loft"]
        self.assertEqual(cold_entry["runtime_status"], "registered_but_unavailable_on_this_release")
        self.assertEqual(ready_entry["runtime_status"], "callable")
        self.assertEqual(cold_compact["runtime_callable_summary"]["callable_family_count"], 0)
        self.assertEqual(ready_compact["runtime_callable_summary"]["callable_family_count"], 1)
        # The full families section must still separate resident_panel from the
        # element_tree route that is restricted on the current release.
        pages.reset_snapshot()
        page = pages.capabilities_response(
            lambda: base_payload({"surface_loft": ready}),
            detail="full",
            section="families",
            limit=10,
        )
        value = page["entries"][0]["value"]
        self.assertTrue(value["routes"]["resident_panel"]["runtime_ready"])
        self.assertFalse(value["routes"]["element_tree"]["available"])
        self.assertEqual(
            value["routes"]["element_tree"]["runtime_admission"]["status"],
            "unavailable_on_this_release",
        )


if __name__ == "__main__":
    unittest.main()
