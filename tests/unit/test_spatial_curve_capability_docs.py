"""BUG-408 (R-T06): spatial curve capability docs must match in-memory PRO_INTF_NEUTRAL."""

import asyncio
import json
import os
import unittest
from unittest.mock import patch

from creo_mechdog import capability_pages, server
from creo_mechdog.capabilities_parts.families_surface import surface_families
from creo_mechdog.schemas.pattern import CompositeCurveOp
from creo_mechdog.server_parts.tools_surface import creo_curve_from_points
from creo_mechdog.surface_ops import CurveFromPointsOp, CurveFromSurfaceUvOp


class SpatialCurveCapabilityDocs(unittest.TestCase):
    def test_surface_families_distinguish_in_memory_creation(self):
        fams = surface_families()
        sc = fams["spatial_curves"]
        combined = f"{sc['scope']} {sc['limits']}"
        self.assertIn("PRO_INTF_NEUTRAL", combined)
        self.assertIn("curve_from_points", combined)
        self.assertIn("composite_curve", combined)
        self.assertIn("helical_sweep", combined)
        self.assertIn("no temporary .ibl file", combined.lower())
        hs = fams["helical_sweep"]["sampling_and_chunking"]
        self.assertIn("PRO_INTF_NEUTRAL", hs)
        self.assertNotIn("per IBL curve", hs)

    def test_tool_and_schema_docstrings_consistent(self):
        for obj in (
            creo_curve_from_points,
            CompositeCurveOp,
            CurveFromPointsOp,
            CurveFromSurfaceUvOp,
        ):
            doc = obj.__doc__ or ""
            self.assertIn("PRO_INTF_NEUTRAL", doc)
            self.assertNotIn("PRO_INTF_IBL", doc)
            self.assertNotIn("ProDatumcurveFromfileCreate", doc)

    def test_capabilities_keyword_import_compact_and_full(self):
        # A reused worker may hold a synthetic family snapshot from another suite.
        capability_pages.reset_snapshot()
        self.addCleanup(capability_pages.reset_snapshot)
        with patch.dict(os.environ, {"CREO_MCP_TOOL_PROFILE": "full"}):
            compact = asyncio.run(server.creo_capabilities(detail="compact", keyword="import"))
            entries = []
            cursor = None
            while True:
                kwargs = {"detail": "full", "section": "families"}
                if cursor is not None:
                    kwargs["cursor"] = cursor
                page = asyncio.run(server.creo_capabilities(**kwargs))
                entries.extend(page.get("entries") or [])
                if page.get("complete") or not page.get("next_cursor"):
                    break
                cursor = page["next_cursor"]
        compact_text = json.dumps(compact, ensure_ascii=False)
        full_text = json.dumps(entries, ensure_ascii=False)
        self.assertIn("PRO_INTF_NEUTRAL", compact_text)
        self.assertNotIn("PRO_INTF_IBL", compact_text)
        self.assertIn("PRO_INTF_NEUTRAL", full_text)
        self.assertNotIn("PRO_INTF_IBL", full_text)
        self.assertNotIn("all write a temporary .ibl", full_text)
