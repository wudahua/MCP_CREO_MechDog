"""BUG-420: real short edges and unpaged native design-intent evidence."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from creo_mechdog import bridge
from creo_mechdog.crosscad.sketch_map import job_intent_metrics
from creo_mechdog.endpoint_welding import prepare_operations
from creo_mechdog.static_preflight import select_profile_check_entities


class ShortEdgeTests(unittest.TestCase):
    def test_dimension_or_constraint_protects_non_tangent_line(self):
        entities = [
            {"name": "left", "type": "line", "start": [-1, 0], "end": [0, 0]},
            {"name": "step", "type": "line", "start": [0, 0], "end": [0, 0.002]},
            {"name": "right", "type": "line", "start": [0, 0.002], "end": [1, 0.002]},
        ]
        for group, kind in (("dimensions", "length"), ("constraints", "vertical")):
            op = {"op": "sketch", "entities": entities}
            op[group] = [{"type": kind, "refs": [{"entity": "step", "point": "whole"}]}]
            preview, _ = select_profile_check_entities(op)
            self.assertEqual(preview, entities)
            self.assertEqual(prepare_operations([op])[0]["entities"], entities)

    def test_paged_and_compact_views_use_native_receipt(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(bridge, "JOBS", root))
        job_id = "a" * 32
        directory = bridge.job_path(job_id)
        directory.mkdir()
        receipt = {
            "constraints_retained": 0,
            "constraints_rolled_back": 15,
            "dimensions_rolled_back": 3,
            "rollback_events": [{"kind": "section"}],
        }
        bridge.write_json(
            directory / "job.json",
            {
                "job_id": job_id,
                "status": "succeeded",
                "kind": "generic",
                "created_at": bridge.now(),
                "result": {
                    "operations": [{"label": "n1", "design_intent_receipt": receipt}],
                    "padding": "x" * 200000,
                },
            },
        )
        bridge.write_json(
            directory / "sketch_intent.json",
            {"job_id": job_id, "source": {"sketches_total": 1}, "metas": []},
        )
        for detail in ("full", "summary", "poll", "compact"):
            with self.subTest(detail=detail):
                metrics = bridge.get_job(job_id, detail=detail)["design_intent_metrics"]
                self.assertEqual(metrics["constraints_rolled_back"], 15)
                self.assertEqual(metrics["dimensions_rolled_back"], 3)
                self.assertEqual(metrics["constraints_retained"], 0)

    def test_two_micron_bridge_survives_preview_and_submission(self):
        entities = [
            {
                "name": "a",
                "type": "arc",
                "center": [0, 1],
                "radius": 1,
                "start_angle": 180,
                "end_angle": 270,
            },
            {"name": "link", "type": "line", "start": [0, 0], "end": [0.002, 0]},
            {
                "name": "b",
                "type": "arc",
                "center": [0.002, 1],
                "radius": 1,
                "start_angle": 270,
                "end_angle": 360,
            },
            {"name": "top", "type": "line", "start": [1.002, 1], "end": [-1, 1]},
        ]
        op = dict(op="sketch", entities=entities, endpoint_policy="weld", max_endpoint_move_mm=0.01)
        preview, _ = select_profile_check_entities(op)
        submitted = prepare_operations([op])[0]
        for curves in (preview, submitted["entities"]):
            self.assertEqual([e["name"] for e in curves], ["a", "link", "b", "top"])
            self.assertEqual(curves[1]["start"], [0, 0])
            self.assertEqual(curves[1]["end"], [0.002, 0])

    def test_only_attempted_sketch_counts_skipped_items(self):
        context = {
            "job_id": "a",
            "source": {"sketches_total": 2, "constraints_exported": 7},
            "metas": [
                {"node_id": "n1", "constraints_skipped": 1},
                {"node_id": "n3", "constraints_skipped": 2},
            ],
        }
        receipt = {"constraints_retained": 3, "dimensions_rolled_back": 1}
        op = {"label": "n1", "design_intent_receipt": receipt}
        manifest = {"job_id": "a", "result": {"operations": [op]}}
        metrics = job_intent_metrics(context, manifest)
        self.assertEqual(metrics["constraints_exported"], 7)
        self.assertEqual(metrics["constraints_retained"], 3)
        self.assertEqual(metrics["constraints_rolled_back"], 1)
        self.assertEqual(metrics["dimensions_rolled_back"], 1)
        with self.assertRaises(ValueError):
            job_intent_metrics(context, dict(manifest, job_id="b"))
