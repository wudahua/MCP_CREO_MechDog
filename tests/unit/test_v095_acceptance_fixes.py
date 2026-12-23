"""Unit tests for v0.95.0 acceptance fixes (FEAT-199..204, BUG-326..327)."""

from __future__ import annotations

import copy
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from creo_mechdog import (
    blend_callback,
    capability_pages,
    creo_startup,
    endpoint_welding,
    model_queries,
    model_replay,
    schema,
    server,
    session_candidates,
    session_choice,
)
from creo_mechdog.results import annotations


class TestV095AcceptanceFixes(unittest.TestCase):
    """Covers FEAT-199, FEAT-200, FEAT-201, FEAT-202, FEAT-203, FEAT-204, BUG-326, BUG-327."""

    def test_feat199_session_groups_and_not_responding_detection(self) -> None:
        snapshot = {
            "available": True,
            "observed_at": "2026-12-20T14:00:00Z",
            "uncertain": False,
            "processes": [
                {
                    "pid": 24612,
                    "name": "parametric.exe",
                    "created_at": "2026-12-20T10:53:30Z",
                    "matches": True,
                    "windows": {
                        "state": "visible",
                        "hung_window_observed": False,
                        "visible_hung_window_observed": False,
                    },
                },
                {
                    "pid": 23868,
                    "name": "xtop.exe",
                    "created_at": "2026-12-20T10:53:31Z",
                    "matches": True,
                    "windows": {
                        "state": "hidden_only",
                        "hung_window_observed": False,
                        "visible_hung_window_observed": False,
                    },
                },
                {
                    "pid": 20000,
                    "name": "parametric.exe",
                    "created_at": "2026-12-20T13:56:17Z",
                    "matches": True,
                    "windows": {
                        "state": "visible",
                        "hung_window_observed": True,
                        "visible_hung_window_observed": True,
                    },
                },
                {
                    "pid": 30664,
                    "name": "xtop.exe",
                    "created_at": "2026-12-20T13:56:18Z",
                    "matches": True,
                    "windows": {
                        "state": "hidden_only",
                        "hung_window_observed": False,
                        "visible_hung_window_observed": False,
                    },
                },
            ],
        }
        built = session_candidates.build(snapshot, session_choice.describe({}))
        self.assertEqual(built["count"], 4)
        self.assertEqual(built["session_group_count"], 2)
        self.assertEqual(built["responsive_session_count"], 1)
        self.assertEqual(built["unresponsive_session_count"], 1)
        self.assertIsNotNone(built["unresponsive_session_warning"])
        self.assertIn("20000", built["unresponsive_session_warning"])
        self.assertIn("close_unresponsive_sessions=true", built["next_step"])
        groups = built["session_groups"]
        self.assertEqual(groups[0]["responsive_status"], "responsive")
        self.assertEqual(groups[0]["pids"], [24612, 23868])
        self.assertEqual(groups[1]["responsive_status"], "not_responding")
        self.assertEqual(groups[1]["pids"], [20000, 30664])

    def test_feat199_close_unresponsive_sessions_skips_when_all_responsive(self) -> None:
        snap = {
            "available": True,
            "observed_at": "2026-12-20T14:00:00Z",
            "uncertain": False,
            "processes": [
                {
                    "pid": 24612,
                    "name": "parametric.exe",
                    "created_at": "2026-12-20T10:53:30Z",
                    "created_filetime": 12345,
                    "matches": True,
                    "windows": {
                        "state": "visible",
                        "hung_window_observed": False,
                        "visible_hung_window_observed": False,
                    },
                }
            ],
        }
        with (
            patch.object(creo_startup, "process_snapshot", return_value=snap),
            patch.object(creo_startup.Settings, "load", return_value=object()),
            patch.object(creo_startup.bridge, "config", return_value={}),
        ):
            res = creo_startup.close_unresponsive_sessions(wait_seconds=0.0)
        self.assertEqual(res["terminated_pids"], [])
        self.assertEqual(res["skipped_reason"], "no_visible_unresponsive_session_observed")

    def test_feat200_mirror_expansion_map_aggregated_for_cross_plan_and_same_plan(self) -> None:
        # Cross-plan mirror receipt from native executor
        result = {
            "operations": [
                {
                    "op": "mirror",
                    "label": "n13",
                    "succeeded": True,
                    "mirror_expanded": True,
                    "feature_level_mirror": False,
                    "expansion_map": [
                        {
                            "kind": "mirror_expansion",
                            "mirror_label": "n13",
                            "source_feature": "n12",
                            "source_op": "axis_pattern",
                            "expanded_features": [
                                {"role": "pattern_leader", "label": "n11_mir", "feature_id": 1130},
                                {"role": "axis_pattern", "label": "n13", "feature_id": 1133},
                            ],
                        }
                    ],
                }
            ]
        }
        annotations.annotate_mirror_expansion(result, None)
        self.assertEqual(result["mirror_expanded_count"], 1)
        self.assertFalse(result["feature_level_mirror"])
        self.assertEqual(len(result["expansion_map"]), 1)
        self.assertEqual(result["expansion_map"][0]["source_feature"], "n12")
        self.assertEqual(len(result["expansion_map"][0]["expanded_features"]), 2)

    def test_feat201_configure_callback_autostart_writes_config(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            build = root / "build"
            build.mkdir()
            (root / "config.json").write_text(
                json.dumps({"creo_root": "D:/Creo", "allow_resident_callback_autostart": False}),
                encoding="utf-8",
            )
            res = blend_callback.configure_callback_autostart(root, build, enabled=True)
            self.assertTrue(res["configured"])
            self.assertFalse(res["previous_autostart"])
            self.assertTrue(res["allow_resident_callback_autostart"])
            self.assertFalse(res["delay_start"])
            self.assertTrue(res["restart_creo_required"])
            saved = json.loads((root / "config.json").read_text(encoding="utf-8"))
            self.assertTrue(saved["allow_resident_callback_autostart"])
            self.assertEqual(saved["creo_root"], "D:/Creo")

    def test_feat202_capabilities_operations_index(self) -> None:
        entries = capability_pages._section_entries(
            {"operations": ["sketch", "extrude", "mirror", "helical_sweep"]},
            "operations_index",
        )
        by_op = dict(entries)
        self.assertIn("mirror", by_op)
        self.assertIn("helical_sweep", by_op)
        self.assertEqual(by_op["mirror"]["route"], "creo_execute_plan")
        self.assertIn("required_fields", by_op["mirror"])
        self.assertIn("minimal_example", by_op["mirror"])

    def test_feat203_extract_model_replay_plan(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            models_root = root / "models"
            jobs_root = root / "jobs"
            mid = "m_old_094"
            (models_root / mid).mkdir(parents=True)
            (models_root / mid / "model.json").write_text(
                json.dumps(
                    {
                        "model_id": mid,
                        "model_name": "p17_tyre",
                        "model_type": "part",
                        "revision": 2,
                        "status": "ready",
                        "last_job": "job_2",
                        "inspection_summary": {
                            "volume_mm3": 22274.8,
                            "total_surface_area_mm2": 15611.3,
                        },
                    }
                ),
                encoding="utf-8",
            )
            (jobs_root / "job_1").mkdir(parents=True)
            (jobs_root / "job_1" / "job.json").write_text(
                json.dumps(
                    {
                        "job_id": "job_1",
                        "status": "succeeded",
                        "readonly": False,
                        "operations": [
                            {
                                "op": "sketch",
                                "label": "sk1",
                                "plane": "XY",
                                "entities": [],
                                "sketch_warnings": [{"code": "TEST"}],
                            },
                            {"op": "extrude", "label": "e1", "sketch": "sk1", "depth": 10.0},
                        ],
                    }
                ),
                encoding="utf-8",
            )
            (jobs_root / "job_1" / "request.json").write_text(
                json.dumps({"model": {}}), encoding="utf-8"
            )
            (jobs_root / "job_2").mkdir(parents=True)
            (jobs_root / "job_2" / "job.json").write_text(
                json.dumps(
                    {
                        "job_id": "job_2",
                        "status": "succeeded",
                        "readonly": False,
                        "operations": [
                            {"op": "round", "label": "r1", "radius": 1.0, "references": []},
                            {"op": "save"},
                        ],
                    }
                ),
                encoding="utf-8",
            )
            (jobs_root / "job_2" / "request.json").write_text(
                json.dumps({"model": {"last_job": "job_1"}}), encoding="utf-8"
            )

            plan = model_replay.extract_model_replay_plan(
                mid, models_root=models_root, jobs_root=jobs_root
            )
            self.assertTrue(plan["replayable"])
            self.assertEqual(plan["source_job_ids"], ["job_1", "job_2"])
            self.assertEqual(
                [op["op"] for op in plan["operations"]], ["sketch", "extrude", "round"]
            )
            self.assertNotIn("sketch_warnings", plan["operations"][0])
            self.assertEqual(plan["source_metrics"]["volume_mm3"], 22274.8)

    def test_feat204_cross_cad_surface_summary_aliases(self) -> None:
        raw_summary = {
            "plane": {"count": 22, "area_mm2": 6169.96},
            "cylinder": {"count": 22, "area_mm2": 5973.212},
            "tabulated_cylinder": {"count": 80, "area_mm2": 2445.846},
            "fillet": {"count": 20, "area_mm2": 45.144},
        }
        res = model_queries._cross_cad_surface_summary(raw_summary)
        self.assertIsNotNone(res)
        cross, aliases = res
        self.assertEqual(cross["bspline"]["count"], 100)
        self.assertAlmostEqual(cross["bspline"]["area_mm2"], 2490.99, places=4)
        self.assertEqual(cross["bspline"]["creo_types"], ["fillet", "tabulated_cylinder"])
        self.assertEqual(aliases, {"tabulated_cylinder": "bspline", "fillet": "bspline"})

    def test_bug327_degenerate_segment_3um_and_polyline_bridging(self) -> None:
        # 0.003 mm degenerate line between a line and a polyline (previously > 1e-3 mm!)
        sketch_op = {
            "op": "sketch",
            "label": "sk_degen",
            "plane": "XY",
            "entities": [
                {"type": "line", "name": "l1", "start": [0.0, 0.0], "end": [10.0, 0.0]},
                {"type": "line", "name": "l_sliver", "start": [10.0, 0.0], "end": [10.003, 0.0]},
                {
                    "type": "polyline",
                    "name": "pl1",
                    "points": [[10.003, 0.0], [10.0, 10.0], [0.0, 10.0]],
                },
                {"type": "line", "name": "l3", "start": [0.0, 10.0], "end": [0.0, 0.0]},
            ],
        }
        extrude_op = {"op": "extrude", "label": "e1", "sketch": "sk_degen", "depth": 5.0}
        # Validation must succeed without requiring manual snap_endpoints
        validated = schema.validate_operations([copy.deepcopy(sketch_op), extrude_op])
        self.assertEqual(len(validated), 2)
        prepared = endpoint_welding.prepare_operations([copy.deepcopy(sketch_op)])
        names = [e["name"] for e in prepared[0]["entities"]]
        self.assertNotIn("l_sliver", names)
        l1 = next(e for e in prepared[0]["entities"] if e["name"] == "l1")
        pl1 = next(e for e in prepared[0]["entities"] if e["name"] == "pl1")
        self.assertEqual(l1["end"], pl1["points"][0])


class TestV095ToolContract(unittest.IsolatedAsyncioTestCase):
    async def test_startup_close_unresponsive_validation(self) -> None:
        with self.assertRaises(ValueError):
            await server.creo_startup_status(retry=False, close_unresponsive_sessions=True)
        with self.assertRaises(ValueError):
            await server.creo_startup_status(
                retry=True, force_new_session=True, close_unresponsive_sessions=True
            )


if __name__ == "__main__":
    unittest.main()
