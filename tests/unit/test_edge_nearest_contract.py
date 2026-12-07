"""FEAT-096/097: contracts for the read-only exact edge nearest-point job."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from creo_mechdog import capabilities, generic_bridge
from creo_mechdog.schema import validate_operations
from tools.native_code import read_native, read_server

ROOT = Path(__file__).resolve().parents[2]
NATIVE = ROOT / "native" / "edge_nearest.cpp"
GENERIC = ROOT / "native" / "generic.cpp"
SERVER = ROOT / "src" / "creo_mechdog" / "server.py"


def near(**overrides):
    operation = {"op": "edge_nearest", "point": [10.0, 20.0, 5.0]}
    operation.update(overrides)
    return operation


def native_reading():
    minimum = {"parameter": 0.5, "distance_mm": 1.25, "point_mm": [9.0, 20.0, 5.0]}
    edge = {
        "edge_id": 7,
        "edge_type": 3,
        "distance_mm": 1.25,
        "nearest_point_mm": [9.0, 20.0, 5.0],
        "parameter": 0.5,
        "method": "newton_polish",
        "polyline_distance_mm": 1.2503,
        "polyline_overestimate_mm": 0.0003,
        "local_minima": [dict(minimum, method="newton_polish")],
        "kernel_param_eval": dict(minimum, code=0),
        "evaluations": 70,
    }
    # The native stage keeps the reading under its own key, like mass_properties.
    return {
        "op": "edge_nearest",
        "edge_nearest": {
            "op": "edge_nearest",
            "status": {"available": True, "reason": None, "query_code": 0},
            "query": {"point_mm": [10.0, 20.0, 5.0], "samples": 64, "limit": 8},
            "scanned_total": 12,
            "measured_total": 12,
            "edge_budget_exhausted": False,
            "edges": [edge],
            "failed": [],
        },
    }


class EdgeNearestSchemaTests(unittest.TestCase):
    def validate(self, operation):
        return validate_operations([operation])[0]

    def test_defaults_and_point_passthrough(self):
        validated = self.validate(near())
        self.assertEqual(validated["op"], "edge_nearest")
        self.assertEqual(validated["point"], [10.0, 20.0, 5.0])
        # validate_operations dumps with exclude_none, so omitted optionals are
        # simply absent; the native side then applies its own default.
        self.assertNotIn("edges", validated)
        self.assertNotIn("max_distance_mm", validated)
        self.assertEqual(validated["limit"], 8)
        self.assertEqual(validated["samples"], 64)
        self.assertEqual(validated["local_minima_limit"], 4)
        explicit = self.validate(near(edges=[{"kind": "edge", "id": 7}]))
        self.assertEqual(explicit["edges"], [{"kind": "edge", "id": 7}])

    def test_inclusive_bounds(self):
        for limit in (1, 64):
            self.assertEqual(self.validate(near(limit=limit))["limit"], limit)
        for samples in (8, 512):
            self.assertEqual(self.validate(near(samples=samples))["samples"], samples)
        for count in (1, 16):
            self.assertEqual(
                self.validate(near(local_minima_limit=count))["local_minima_limit"], count
            )

    def test_refuses_bad_points(self):
        bad = (
            [1.0, 2.0],
            [1.0, 2.0, 3.0, 4.0],
            [1.0, "x", 3.0],
            [1.0, None, 3.0],
            [1.0, float("nan"), 3.0],
            [1.0, float("inf"), 3.0],
            None,
            "xyz",
        )
        for point in bad:
            with self.subTest(point=point), self.assertRaises(ValueError):
                self.validate(near(point=point))

    def test_refuses_bad_edges(self):
        bad = (
            [],
            [{"id": 7}],
            [{"kind": "surface", "id": 7}],
            [{"kind": "edge", "id": -1}],
            [{"kind": "edge", "id": "7"}],
            [{"kind": "edge", "id": 7}, {"kind": "edge", "id": 7}],
            [{"kind": "edge", "id": 7}] * 65,
        )
        for edges in bad:
            with self.subTest(edges=edges), self.assertRaises(ValueError):
                self.validate(near(edges=edges))

    def test_refuses_out_of_range_knobs(self):
        knobs = {
            "limit": (0, 65, 2.5, True, "8", None),
            "samples": (7, 513, 64.0, True, "64", None),
            "local_minima_limit": (0, 17, 1.5, True, "4", None),
            "max_distance_mm": (-0.001, float("inf"), float("nan"), "1", True, -1),
        }
        for key, values in knobs.items():
            for value in values:
                with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                    self.validate(near(**{key: value}))


class EdgeNearestBridgeTests(unittest.TestCase):
    def run_bridge(self, status="succeeded"):
        record = {"status": "succeeded", "result": {"operations": [native_reading()]}}
        if status != "succeeded":
            record = {"status": "failed", "message": "worker crashed"}
        submitted = []
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        # The wrapper polls <job_path>/job.json on disk, so the record has to
        # be a real file or the poll would run into the 120 s timeout.
        job_dir = Path(tmp.name)
        (job_dir / "job.json").write_text(json.dumps(record), encoding="utf-8")

        def fake_submit(operations, model_id=None, readonly=False, **_):
            submitted.append({"operations": operations, "model_id": model_id, "readonly": readonly})
            return {"job_id": "job01"}

        with (
            patch.object(generic_bridge, "submit", side_effect=fake_submit),
            patch.object(generic_bridge.bridge, "job_path", return_value=job_dir),
        ):
            result = generic_bridge.measure_edge_nearest(
                "model01", [10.0, 20.0, 5.0], [{"id": 7}, {"id": 9}], limit=3, max_distance_mm=5.0
            )
        return submitted, result

    def test_bridge_submits_readonly_and_returns_native_payload(self):
        submitted, result = self.run_bridge()
        self.assertEqual(len(submitted), 1)
        call = submitted[0]
        self.assertEqual(call["model_id"], "model01")
        self.assertTrue(call["readonly"])
        operation = call["operations"][0]
        self.assertEqual(operation["op"], "edge_nearest")
        self.assertEqual(operation["point"], [10.0, 20.0, 5.0])
        self.assertEqual(operation["edges"], [{"kind": "edge", "id": 7}, {"kind": "edge", "id": 9}])
        self.assertEqual(operation["limit"], 3)
        self.assertEqual(operation["max_distance_mm"], 5.0)
        self.assertEqual(operation["samples"], 64)
        self.assertEqual(operation["local_minima_limit"], 4)
        self.assertEqual(result["job_id"], "job01")
        self.assertEqual(result["model_id"], "model01")
        self.assertTrue(result["readonly"])
        self.assertEqual(result["scanned_total"], 12)
        self.assertEqual(result["edges"][0]["edge_id"], 7)
        self.assertEqual(result["edges"][0]["distance_mm"], 1.25)
        self.assertEqual(result["edges"][0]["method"], "newton_polish")
        self.assertEqual(result["edges"][0]["local_minima"][0]["parameter"], 0.5)

    def test_bridge_refuses_when_job_fails(self):
        with self.assertRaises(RuntimeError) as caught:
            self.run_bridge(status="failed")
        self.assertIn("worker crashed", str(caught.exception))


class EdgeNearestEntryStrictnessTests(unittest.TestCase):
    """The entry must not rewrite what the caller named before admission.

    Reported on review: {kind:'surface',id:7} became edge 7 and {id:7.9} became
    edge 7, so the job measured an edge the caller never chose.
    """

    def admitted(self, edges=None, **knobs):
        record = {"status": "succeeded", "result": {"operations": [native_reading()]}}
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        job_dir = Path(tmp.name)
        (job_dir / "job.json").write_text(json.dumps(record), encoding="utf-8")

        def admitting_submit(operations, model_id=None, readonly=False, **_):
            # The real submit() admits through the schema before a job exists;
            # mirror that so the entry cannot hide behind a permissive stub.
            return {"job_id": "job01", "operations": validate_operations(operations)}

        with (
            patch.object(generic_bridge, "submit", side_effect=admitting_submit) as submit,
            patch.object(generic_bridge.bridge, "job_path", return_value=job_dir),
        ):
            generic_bridge.measure_edge_nearest("model01", [10.0, 20.0, 5.0], edges, **knobs)
        return submit.call_args.args[0][0]

    def test_bare_ids_and_kindless_dicts_are_lifted_to_edge_references(self):
        operation = self.admitted([7, {"id": 9}, {"kind": "edge", "id": 11}])
        self.assertEqual(
            operation["edges"],
            [{"kind": "edge", "id": 7}, {"kind": "edge", "id": 9}, {"kind": "edge", "id": 11}],
        )

    def test_wrong_kinds_and_malformed_ids_are_refused_not_rewritten(self):
        bad = (
            {"kind": "surface", "id": 7},
            {"kind": "datum_feature", "label": "edge7"},
            {"kind": "edge", "id": 7.9},
            {"id": 7.9},
            7.9,
            "7",
            {"id": "7"},
            True,
            {"kind": "edge", "id": True},
            [7],
            {"kind": "edge", "id": 7, "label": "edge7"},
            {"kind": "edge"},
            None,
        )
        for ref in bad:
            with self.subTest(ref=ref), patch.object(generic_bridge, "submit") as submit:
                with self.assertRaises(ValueError) as caught:
                    generic_bridge.measure_edge_nearest("model01", [0.0, 0.0, 0.0], [ref])
                self.assertIn("edges[0]", str(caught.exception))
                submit.assert_not_called()

    def test_knobs_reach_the_schema_unchanged(self):
        operation = self.admitted(
            None, limit=3, samples=128, local_minima_limit=2, max_distance_mm=5.0
        )
        self.assertEqual(operation["limit"], 3)
        self.assertEqual(operation["samples"], 128)
        self.assertEqual(operation["local_minima_limit"], 2)
        self.assertEqual(operation["max_distance_mm"], 5.0)
        self.assertNotIn("edges", operation)
        for knobs in (
            {"limit": 2.5},
            {"limit": True},
            {"limit": "3"},
            {"samples": 64.0},
            {"local_minima_limit": "4"},
            {"max_distance_mm": "1"},
        ):
            with self.subTest(knobs=knobs), self.assertRaises(ValueError):
                self.admitted(None, **knobs)


class EdgeNearestRegistrationTests(unittest.TestCase):
    def test_operation_is_registered_as_readonly(self):
        self.assertIn("edge_nearest", capabilities.REGISTERED_OPERATIONS)
        self.assertIn("edge_nearest", generic_bridge.INSPECTION_ONLY_OPERATIONS)
        self.assertNotIn("edge_nearest", capabilities.UNAVAILABLE_OPERATIONS)

    def test_native_dispatches_the_op_without_regeneration(self):
        text = read_native("generic.cpp")
        self.assertIn('kind == "edge_nearest"', text)
        self.assertNotIn('#include "edge_nearest.cpp"', text)
        self.assertIn("J generic_edge_nearest(const J &op);", read_native("generic_api.h"))
        self.assertNotIn("ProSolidRegenerate", NATIVE.read_text(encoding="utf-8"))

    def test_server_exposes_the_tool_and_family(self):
        text = read_server()
        self.assertIn("async def creo_measure_edge_nearest(", text)
        self.assertIn("general.measure_edge_nearest,", text)
        families = capabilities.families()
        self.assertEqual(families["edge_nearest"]["tool"], "creo_measure_edge_nearest")
        self.assertTrue(families["edge_nearest"]["enabled"])

    def test_reference_syntax_names_the_point_parameter(self):
        # Reported on review: the signature line said point_mm; the tool takes point.
        text = (ROOT / "docs" / "REFERENCE_SYNTAX.md").read_text(encoding="utf-8")
        self.assertIn("creo_measure_edge_nearest(model_id, point, edges=None", text)
        self.assertNotIn("creo_measure_edge_nearest(model_id, point_mm", text)

    def test_tool_description_states_the_sampling_limit(self):
        text = read_server()
        start = text.index("async def creo_measure_edge_nearest(")
        description = text[start : text.index('"""', text.index('"""', start) + 3)]
        self.assertIn("uniformly spaced parameters", description)
        self.assertIn("missed", description)
        self.assertIn("not a guarantee", description)


if __name__ == "__main__":
    unittest.main()
