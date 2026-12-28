"""Unit tests for BUG-288 & FEAT-166 (2026-12-14 frigate round-2 feedback fixes)."""

from __future__ import annotations

import asyncio
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from pydantic import ValidationError

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from creo_mechdog import config, model_queries, server  # noqa: E402
from creo_mechdog.schemas.assembly import AssembleOp, ReplaceComponentOp  # noqa: E402
from creo_mechdog.schemas.entities import Arc  # noqa: E402
from creo_mechdog.server_parts.tools_model import ToolError  # noqa: E402

_DUMMY_MODEL_ID = "a" * 32


class TestBug288Feat166FrigateRound2Fixes(unittest.TestCase):
    def test_bug288_default_placement_rejects_non_identity_pose(self):
        # Non-zero translation with placement="default" must be rejected
        with self.assertRaises(ValidationError) as ctx:
            AssembleOp.model_validate(
                {
                    "op": "assemble_component",
                    "label": "bulb",
                    "source_model_id": _DUMMY_MODEL_ID,
                    "placement": "default",
                    "translation": [64094.7, 0.0, 0.0],
                }
            )
        self.assertIn("placement='fixed'", str(ctx.exception))

        # Non-zero Euler rotation with placement="default" must be rejected
        with self.assertRaises(ValidationError):
            AssembleOp.model_validate(
                {
                    "op": "assemble_component",
                    "label": "bulb",
                    "source_model_id": _DUMMY_MODEL_ID,
                    "placement": "default",
                    "rotation": [0.0, 90.0, 0.0],
                }
            )

        # Non-identity rotation_matrix with placement="default" must be rejected
        with self.assertRaises(ValidationError):
            AssembleOp.model_validate(
                {
                    "op": "assemble_component",
                    "label": "bulb",
                    "source_model_id": _DUMMY_MODEL_ID,
                    "placement": "default",
                    "rotation_matrix": [[0, 0, 1], [0, 1, 0], [-1, 0, 0]],
                }
            )

        # ReplaceComponentOp enforces the same guard
        with self.assertRaises(ValidationError):
            ReplaceComponentOp.model_validate(
                {
                    "op": "replace_component",
                    "component": "bulb",
                    "source_model_id": _DUMMY_MODEL_ID,
                    "placement": "default",
                    "translation": [10.0, 0.0, 0.0],
                }
            )

        # Zero / identity pose with placement="default" is allowed
        ok_default = AssembleOp.model_validate(
            {
                "op": "assemble_component",
                "label": "hull",
                "source_model_id": _DUMMY_MODEL_ID,
                "placement": "default",
                "translation": [0.0, 0.0, 0.0],
                "rotation_matrix": [[1, 0, 0], [0, 1, 0], [0, 0, 1]],
            }
        )
        self.assertEqual(ok_default.placement, "default")

        # Non-identity pose with placement="fixed" is allowed
        ok_fixed = AssembleOp.model_validate(
            {
                "op": "assemble_component",
                "label": "bulb",
                "source_model_id": _DUMMY_MODEL_ID,
                "placement": "fixed",
                "translation": [64094.7, 0.0, 0.0],
                "rotation_matrix": [[0, 0, 1], [0, 1, 0], [-1, 0, 0]],
            }
        )
        self.assertEqual(ok_fixed.placement, "fixed")

    def test_bug288_inspect_component_bounds_hoists_data_and_attaches_labels(self):
        model = {
            "model_id": _DUMMY_MODEL_ID,
            "model_name": "frigate_asm",
            "model_type": "assembly",
            "status": "ready",
            "revision": 1,
            "aliases": {
                "hull": {
                    "op": "assemble_component",
                    "feature_id": 40,
                    "source_model_id": "b" * 32,
                    "source_revision": 8,
                },
                "bulb": {
                    "op": "assemble_component",
                    "feature_id": 49,
                    "source_model_id": "c" * 32,
                    "source_revision": 1,
                },
            },
            "inspection": {
                "model_type": "assembly",
                "healthy": True,
                "has_solid": True,
                "component_bounds": {
                    "source": "solid_face_tessellation",
                    "applicability": "assembly",
                    "component_count": 2,
                    "measured_component_count": 2,
                    "truncated": False,
                    "items": [
                        {
                            "feature_id": 40,
                            "path": [40],
                            "bounding_box_mm": {
                                "min": [0.0, -6900.0, -9100.0],
                                "max": [81500.0, 6900.0, 9800.0],
                                "size": [81500.0, 13800.0, 18900.0],
                            },
                        },
                        {
                            "feature_id": 49,
                            "path": [49],
                            "bounding_box_mm": {
                                "min": [64094.7, -1818.5, -6608.8],
                                "max": [78094.7, 1818.5, -4593.7],
                                "size": [14000.0, 3637.0, 2015.0],
                            },
                        },
                    ],
                },
            },
        }
        page = model_queries.inspect_page(model, detail="full", section="component_bounds")
        keys = list(page.keys())
        self.assertLess(keys.index("data"), keys.index("inspection"))
        items = page["data"]["component_bounds"]
        self.assertEqual(len(items), 2)
        self.assertEqual(items[0]["label"], "hull")
        self.assertEqual(items[0]["source_model_id"], "b" * 32)
        self.assertEqual(items[1]["label"], "bulb")
        self.assertEqual(items[1]["source_model_id"], "c" * 32)
        self.assertIn("data.component_bounds", page["inspection"]["component_bounds"]["items_hint"])

    def test_bug288_callback_status_preserves_probe_readiness_on_source_drift(self):
        fake_probe_ready = {
            "readiness": "ready",
            "reason": "live_identity_verified",
            "artifact_status": "prepared",
        }
        with (
            mock.patch.object(
                server.startup, "status", return_value={"coordinator_running": False}
            ),
            mock.patch.object(
                server.bridge, "callback_status", return_value=dict(fake_probe_ready)
            ),
            mock.patch.object(
                server, "_source_fingerprints", return_value={"changed.py": "new_hash"}
            ),
            mock.patch.object(server, "_LOADED_FINGERPRINTS", {"changed.py": "old_hash"}),
        ):
            res = asyncio.run(server.creo_callback_status(detail="full"))
        self.assertEqual(res["readiness"], "unknown")
        self.assertEqual(res["reason"], "service_source_changed")
        self.assertEqual(res["probe_readiness"], "ready")
        self.assertEqual(res["probe_reason"], "live_identity_verified")
        self.assertTrue(res["loft_admittable_now"])
        self.assertTrue(any("loft_admittable_now=true" in s for s in res["recovery_steps"]))

    def test_bug288_surface_capabilities_exposes_callback_free_alternatives(self):
        resp = asyncio.run(server.creo_capabilities(category="surface"))
        self.assertIn("callback_free_alternatives", resp)
        routes = resp["callback_free_alternatives"]["routes"]
        tools = [r["tool"] for r in routes]
        self.assertIn("creo_new_loft_part", tools)
        self.assertIn("creo_execute_plan", tools)

    def test_bug288_arc_three_points_error_mentions_center_radius(self):
        with self.assertRaises(ValidationError) as ctx:
            Arc.model_validate(
                {
                    "type": "arc",
                    "name": "a1",
                    "three_points": [[0.0, 0.0], [1.0, 1.0], [2.0, 0.0]],
                    "start": [0.0, 0.0],
                    "end": [2.0, 0.0],
                }
            )
        msg = str(ctx.exception)
        self.assertIn("center/radius", msg)
        self.assertIn("three_points", msg)

    def test_feat166_new_loft_part_accepts_plan_file_replace_if_exists_wait_seconds(self):
        sections = [
            {
                "op": "sketch",
                "label": "s0",
                "plane": "XY",
                "offset": 0.0,
                "entities": [{"type": "circle", "center": [0, 0], "radius": 10}],
            },
            {
                "op": "sketch",
                "label": "s1",
                "plane": "XY",
                "offset": 20.0,
                "entities": [{"type": "circle", "center": [0, 0], "radius": 5}],
            },
        ]
        captured: dict = {}

        def fake_invoke(fn, *args, **kwargs):
            captured["fn"] = fn
            captured["args"] = args
            captured["kwargs"] = kwargs
            return {"job_id": "job_test", "status": "queued"}

        with tempfile.TemporaryDirectory() as tmp:
            plan_path = Path(tmp) / "sections.json"
            plan_path.write_text(json.dumps(sections), encoding="utf-8")
            with mock.patch.object(server, "invoke", side_effect=fake_invoke):
                res = asyncio.run(
                    server.creo_new_loft_part(
                        plan_file=str(plan_path),
                        model_name="hull_test",
                        interpolation="straight",
                        replace_if_exists=True,
                        wait_seconds=25,
                        response_detail="summary",
                    )
                )
        self.assertEqual(res["job_id"], "job_test")
        self.assertIn("plan_file", res)
        self.assertEqual(len(captured["args"][2]), 2)
        self.assertTrue(captured["kwargs"]["replace_if_exists"])
        self.assertEqual(captured["kwargs"]["_wait_seconds"], 25)
        self.assertEqual(captured["kwargs"]["_inline_detail"], "summary")

        # Both sections and plan_file -> ToolError
        with self.assertRaises(ToolError):
            asyncio.run(
                server.creo_new_loft_part(
                    sections=sections,  # type: ignore[arg-type]
                    plan_file="C:/fake.json",
                )
            )
        # Neither sections nor plan_file -> ToolError
        with self.assertRaises(ToolError):
            asyncio.run(server.creo_new_loft_part())

    def test_feat166_compact_whitelist_exposes_erase_session_models(self):
        self.assertIn("creo_erase_session_models", config.COMPACT_TOOL_SET)
        self.assertEqual(len(config.COMPACT_TOOL_WHITELIST), 21)


if __name__ == "__main__":
    unittest.main()
