"""Regression tests for BUG-410 / BUG-411 / BUG-412 / BUG-413 (0.128.10 feedback, 0.131.2 delivery).

Offline only: never connects to Creo. Live assembly tight-fit raster evidence is
captured separately after rebuilding ``creo_worker.exe``.
"""

from __future__ import annotations

import asyncio
import copy
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

import bridge
from creo_mechdog import component_identity, component_pages, preview
from creo_mechdog import server as _server  # noqa: F401  (load facade before tool module)
from creo_mechdog.bridge_parts.job_compact import summary_job
from creo_mechdog.schema import validate_operations
from creo_mechdog.server_parts import tools_model_io
from tools.native_code import read_native


def _native_preview(path: str, **overrides) -> dict:
    block = {
        "status": "written",
        "path": path,
        "bytes": 12345,
        "file_check": {"stage": "after_raster", "exists": True, "size": 12345},
        "window": 1001,
        "window_matches_model": True,
        "current_window_matches": True,
        "view_matrix_matches": True,
        "effective_zoom": 1.72,
        "aspect_crop_applied": False,
        "codes": {
            "display": 0,
            "refit": 0,
            "refresh": 0,
            "repaint": 0,
            "raster": 0,
            "effective_zoom": 1.72,
        },
        "failed_step": None,
        "failed_code": 0,
        "requested_view": "isometric",
        "requested_size_px": [800, 600],
        "requested_fit": "tight",
        "requested_zoom": 1.0,
        "fit_scope": "solids",
        "viewport_model_bbox_basis": "solid_tessellation",
        "viewport_bbox_excludes_hidden_curves": True,
        "viewport_model_bbox_mm": {
            "min": [-12.5, -12.5, -12.575],
            "max": [12.5, 12.5, 12.575],
        },
        "datum_display": {
            "model_type": "assembly",
            "type_query_code": 0,
            "applicable": True,
            "attempted": True,
            "hide_status": "hidden",
            "restore_status": "restored",
            "options": [{"name": "display_datum_planes", "get_code": 0}] * 13,
            "config_file_written": False,
            "hidden_curve_feature_count": 32,
            "hidden_curve_geomitem_count": 1506,
        },
    }
    block.update(overrides)
    return block


class Bug410AssemblyTightFitNativeSourceTests(unittest.TestCase):
    def test_assembly_tessellation_and_excluding_outline_are_wired(self) -> None:
        bounds_h = read_native("solid_bounds.h")
        self.assertIn("inline ProError scan_assembly(", bounds_h)
        self.assertIn("visit_assembly_feature", bounds_h)

        preview_h = read_native("preview.h")
        for token in (
            "solid_bounds::scan_part",
            "solid_bounds::scan_assembly",
            "PRO_ASSEMBLY",
            "ProSolidOutlineCompute",
            "PRO_OUTL_EXC_ALL_CRVS",
            "viewport_bbox_excludes_hidden_curves",
            "solid_tessellation",
        ):
            with self.subTest(token=token):
                self.assertIn(token, preview_h)
        self.assertIn("std::min(200.0", "".join(preview_h.split()))


class Bug411PreviewReceiptTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory(prefix="bug411_")
        self.addCleanup(tmp.cleanup)
        self.image = Path(tmp.name) / "preview.jpg"
        self.image.write_bytes(b"\xff\xd8\xff" + b"0" * 100)
        self.path = str(self.image)

    def test_normalize_preview_preserves_framing_fields_and_curve_counts(self) -> None:
        result = {"success": True, "preview": _native_preview(self.path), "preview_code": 0}
        preview.apply_preview_projection(result, directory=self.image.parent)
        block = result["preview"]
        self.assertEqual(block["status"], "written")
        self.assertAlmostEqual(block["effective_zoom"], 1.72)
        self.assertFalse(block["aspect_crop_applied"])
        self.assertEqual(block["fit_scope"], "solids")
        self.assertEqual(block["viewport_model_bbox_basis"], "solid_tessellation")
        self.assertEqual(
            block["viewport_model_bbox_mm"],
            {"min": [-12.5, -12.5, -12.575], "max": [12.5, 12.5, 12.575]},
        )
        self.assertTrue(block["viewport_bbox_excludes_hidden_curves"])
        self.assertEqual(block["datum_display"]["hidden_curve_feature_count"], 32)
        self.assertEqual(block["datum_display"]["hidden_curve_geomitem_count"], 1506)

    def test_compact_preview_merges_legacy_stripped_top_and_drops_options(self) -> None:
        rich = _native_preview(self.path)
        stripped_top = preview.normalize_preview(
            {"preview": rich, "preview_code": 0}, directory=self.image.parent
        )
        # Simulate a legacy stored manifest normalized before BUG-411.
        stripped_top = {
            k: v for k, v in stripped_top.items() if k not in preview.PREVIEW_FRAMING_KEYS
        }
        for k in preview.PREVIEW_FRAMING_KEYS:
            self.assertNotIn(k, stripped_top)
        for d_key in ("hidden_curve_feature_count", "hidden_curve_geomitem_count"):
            stripped_top["datum_display"].pop(d_key, None)

        result = {
            "preview": stripped_top,
            "operations": [{"op": "export", "preview": rich}],
        }
        before = copy.deepcopy(result)
        merged = preview.compact_preview(result)
        self.assertEqual(result, before)  # never mutates stored manifest
        self.assertAlmostEqual(merged["effective_zoom"], 1.72)
        self.assertEqual(merged["viewport_model_bbox_basis"], "solid_tessellation")
        self.assertEqual(merged["datum_display"]["hidden_curve_feature_count"], 32)
        self.assertEqual(merged["datum_display"]["hidden_curve_geomitem_count"], 1506)
        self.assertNotIn("options", merged["datum_display"])
        self.assertNotIn("file_check", merged)

    def test_summary_and_compact_jobs_expose_single_merged_preview(self) -> None:
        native_block = preview.normalize_preview(
            {"preview": _native_preview(self.path), "preview_code": 0},
            directory=self.image.parent,
        )
        manifest = {
            "status": "succeeded",
            "kind": "generic",
            "result": {
                "success": True,
                "preview": native_block,
                "preview_file": self.path,
                "preview_status": "written",
                "preview_code": 0,
                "operations": [
                    {
                        "op": "export",
                        "succeeded": True,
                        "file": self.path,
                        "preview_code": 0,
                        "preview": _native_preview(self.path),
                    }
                ],
            },
        }
        s = summary_job(manifest)
        self.assertEqual(s["detail"], "summary")
        self.assertEqual(s["result"]["preview"]["path"], self.path)
        self.assertAlmostEqual(s["result"]["preview"]["effective_zoom"], 1.72)
        self.assertNotIn("options", s["result"]["preview"]["datum_display"])

        c = bridge.compact_job(manifest)
        self.assertAlmostEqual(c["result"]["preview"]["effective_zoom"], 1.72)
        self.assertIn("viewport_model_bbox_mm", c["result"]["preview"])
        self.assertNotIn("preview", c["result"]["operations"][0])
        self.assertEqual(c["result"]["operations"][0]["preview_code"], 0)

    def test_export_model_summary_and_running_hint(self) -> None:
        native_block = preview.normalize_preview(
            {"preview": _native_preview(self.path), "preview_code": 0},
            directory=self.image.parent,
        )
        payload = {
            "job_id": "abc123",
            "status": "succeeded",
            "model_id": "m1",
            "result": {
                "success": True,
                "preview": native_block,
                "preview_file": self.path,
                "operations": [
                    {
                        "op": "export",
                        "format": "jpeg",
                        "file": self.path,
                        "bytes": 103,
                        "preview": _native_preview(self.path),
                    }
                ],
            },
        }
        with patch.object(tools_model_io._facade, "invoke", new=AsyncMock(return_value=payload)):
            out = asyncio.run(
                tools_model_io.creo_export_model(
                    model_id="m1", format="jpeg", response_detail="summary"
                )
            )
        self.assertEqual(out["preview"]["path"], self.path)
        self.assertEqual(out["preview_path"], self.path)
        self.assertAlmostEqual(out["preview"]["effective_zoom"], 1.72)
        self.assertIn("viewport_model_bbox_mm", out["preview"])
        self.assertNotIn("options", out["preview"]["datum_display"])
        self.assertEqual(out["export"]["bytes"], 103)
        self.assertNotIn("inspection", out)

        running = {"job_id": "abc124", "status": "running", "model_id": "m1"}
        with patch.object(tools_model_io._facade, "invoke", new=AsyncMock(return_value=running)):
            out_running = asyncio.run(
                tools_model_io.creo_export_model(
                    model_id="m1", format="jpeg", response_detail="summary"
                )
            )
        self.assertIn("poll_hint", out_running)


class Bug412SourceModelNameTests(unittest.TestCase):
    def _model_and_components(self) -> tuple[dict, list[dict]]:
        model = {"model_id": "a" * 32}
        components = [
            {"feature_id": 40, "model_name": "C_TOKEN_0"},
            {"feature_id": 41, "model_name": "C_TOKEN_1"},
            {"feature_id": 42, "model_name": "C_TOKEN_2"},
        ]
        return model, components

    def test_single_binding_resolves_and_caches_source_model_name(self) -> None:
        model, components = self._model_and_components()
        aliases = {
            "part_a": {
                "op": "assemble_component",
                "feature_id": 40,
                "source_model_id": "b" * 32,
                "source_revision": 2,
            },
            "part_b": {
                "op": "assemble_component",
                "feature_id": 41,
                "source_model_id": "b" * 32,
                "source_revision": 2,
            },
        }
        calls: list[str] = []

        def loader(mid: str) -> dict:
            calls.append(mid)
            return {"model_name": "cmx_mx_down_pcb"}

        before = copy.deepcopy((model, components, aliases))
        out = component_identity.project_component_identities(
            model, components, aliases, model_loader=loader
        )
        recs = out["components"]
        self.assertEqual(recs[0]["source_model_name"], "cmx_mx_down_pcb")
        self.assertEqual(recs[1]["source_model_name"], "cmx_mx_down_pcb")
        self.assertEqual(recs[2]["source_model_name"], None)  # unlabeled -> no lookup
        self.assertEqual(calls, ["b" * 32])  # cached per source_model_id
        self.assertEqual((model, components, aliases), before)
        self.assertEqual(recs[0]["model_name"], "C_TOKEN_0")  # physical copy name untouched

        page = component_pages.component_page(
            model["model_id"],
            3,
            recs,
            fields=["label", "model_name", "source_model_name"],
        )
        listed = page.get("components") or page.get("data", {}).get("components")
        self.assertEqual(listed[0]["source_model_name"], "cmx_mx_down_pcb")

    def test_loader_failure_is_non_fatal_and_multi_binding_is_none(self) -> None:
        model, components = self._model_and_components()
        aliases = {
            "one": {
                "op": "assemble_component",
                "feature_id": 40,
                "source_model_id": "c" * 32,
                "source_revision": 1,
            },
            "two": {
                "op": "assemble_component",
                "feature_id": 41,
                "source_model_id": "d" * 32,
                "source_revision": 1,
            },
            "two_alias": {
                "op": "assemble_component",
                "feature_id": 41,
                "source_model_id": "e" * 32,
                "source_revision": 1,
            },
        }

        def broken_loader(mid: str) -> dict:
            raise OSError("registry unavailable")

        out = component_identity.project_component_identities(
            model, components, aliases, model_loader=broken_loader
        )
        recs = out["components"]
        self.assertIsNone(recs[0]["source_model_name"])
        self.assertIsNone(recs[1]["source_model_name"])  # multi-label
        self.assertIsNone(recs[2]["source_model_name"])  # unlabeled

    def test_default_loader_resolves_real_control_model_name_shape(self) -> None:
        model, components = self._model_and_components()
        aliases = {
            "part_a": {
                "op": "assemble_component",
                "feature_id": 40,
                "source_model_id": "f" * 32,
            }
        }
        with patch.object(
            component_identity,
            "_default_model_loader",
            return_value={"model_name": "cmx_mx_pin"},
        ):
            (record,) = component_identity.decorate_component_records(
                model, components[:1], aliases
            )
        self.assertEqual(record["source_model_name"], "cmx_mx_pin")


class Bug413MajorArcWarningTests(unittest.TestCase):
    @staticmethod
    def _major_warnings(**extra) -> list[dict]:
        arc = {
            "type": "arc",
            "name": "pin_arc",
            "center": [0.0, 0.0],
            "radius": 2.0,
            "start_angle": 0.0,
            "end_angle": 183.78,
        }
        arc.update(extra)
        ops = validate_operations(
            [
                {
                    "op": "sketch",
                    "label": "sk_pin",
                    "plane": {"kind": "datum_plane", "axis": "z"},
                    "entities": [arc],
                }
            ]
        )
        return [w for w in (ops[0].get("sketch_warnings") or []) if w["code"] == "ARC_MAJOR_SWEEP"]

    def test_explicit_dir_major_arc_is_info(self) -> None:
        warns = self._major_warnings(dir=1)
        self.assertEqual(len(warns), 1)
        self.assertEqual(warns[0]["severity"], "info")
        self.assertEqual(warns[0]["source"], "explicit")
        self.assertEqual(warns[0]["suggested_fix"], {"name": "pin_arc", "dir": -1})

    def test_default_dir_major_arc_remains_medium(self) -> None:
        warns = self._major_warnings()
        self.assertEqual(len(warns), 1)
        self.assertEqual(warns[0]["severity"], "medium")
        self.assertEqual(warns[0]["source"], "default")

    def test_over_300_deg_explicit_dir_remains_high(self) -> None:
        warns = self._major_warnings(end_angle=325.0, dir=1)
        self.assertEqual(len(warns), 1)
        self.assertEqual(warns[0]["severity"], "high")


if __name__ == "__main__":
    unittest.main()
