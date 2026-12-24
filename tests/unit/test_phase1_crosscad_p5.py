"""Pure MIT offline tests for FEAT-235 (sketch design intent) and Profile 1.1.0 C1 & reverse export."""

from __future__ import annotations

import math
import unittest

from creo_mechdog.crosscad.compiler import (
    CrossCADCompilationError,
    compile_sw_graph,
)
from creo_mechdog.crosscad.exporter import normalize_creo_ir_source
from creo_mechdog.crosscad.profile import validate_profile

_XY_FRAME = {
    "origin": [0.0, 0.0, 0.0],
    "xdir": [1.0, 0.0, 0.0],
    "ydir": [0.0, 1.0, 0.0],
}


def _sample_ir_source_with_intent(*, drift_dim: bool = False) -> dict:
    return {
        "exporter": "creo_mechdog.export_ir_source",
        "exporter_version": "1.1.0",
        "source_model_name": "intent_test",
        "length_unit": "mm",
        "scale_to_mm": 1.0,
        "baseline": {
            "volume_mm3": 4000.0,
            "surface_area_mm2": 1600.0,
            "cg_mm": [10.0, 5.0, 10.0],
            "bbox_mm": {"min": [0.0, 0.0, 0.0], "max": [20.0, 10.0, 20.0]},
            "topology": {"bodies": 1, "faces": 6, "edges": 12, "vertices": 8},
        },
        "features": [
            {
                "feat_id": 10,
                "feat_name": "EXTRUDE_1",
                "feat_type_name": "PRO_FEAT_PROTRUSION",
                "suppressed": False,
                "section": {
                    "frame": {
                        "origin_mm": [0.0, 0.0, 0.0],
                        "xdir": [1.0, 0.0, 0.0],
                        "ydir": [0.0, 1.0, 0.0],
                        "zdir": [0.0, 0.0, 1.0],
                    },
                    "entities": [
                        {
                            "id": 1,
                            "kind": "line",
                            "is_construction": False,
                            "is_projection": False,
                            "end1_2d_mm": [0.0, 0.0],
                            "end2_2d_mm": [20.0, 0.0],
                        },
                        {
                            "id": 2,
                            "kind": "line",
                            "is_construction": False,
                            "is_projection": False,
                            "end1_2d_mm": [20.0, 0.0],
                            "end2_2d_mm": [20.0, 10.0],
                        },
                        {
                            "id": 3,
                            "kind": "line",
                            "is_construction": False,
                            "is_projection": False,
                            "end1_2d_mm": [20.0, 10.0],
                            "end2_2d_mm": [0.0, 10.0],
                        },
                        {
                            "id": 4,
                            "kind": "line",
                            "is_construction": False,
                            "is_projection": False,
                            "end1_2d_mm": [0.0, 10.0],
                            "end2_2d_mm": [0.0, 0.0],
                        },
                    ],
                    "constraints": [
                        {
                            "id": 101,
                            "type_name": "HORIZONTAL_ENT",
                            "status_enabled": True,
                            "entity_ids": [1],
                            "point_types": [1],
                        },
                        {
                            "id": 102,
                            "type_name": "VERTICAL_ENT",
                            "status_enabled": True,
                            "entity_ids": [2],
                            "point_types": [1],
                        },
                        {
                            "id": 103,
                            "type_name": "SAME_POINT",
                            "status_enabled": True,
                            "entity_ids": [1, 2],
                            "point_types": [3, 2],
                        },
                        {
                            "id": 104,
                            "type_name": "ORTHOG_ENTS",
                            "status_enabled": True,
                            "entity_ids": [1, 2],
                            "point_types": [1, 1],
                        },
                        # Deliberately drifted constraint: line 1 is horizontal, NOT vertical
                        {
                            "id": 105,
                            "type_name": "VERTICAL_ENT",
                            "status_enabled": True,
                            "entity_ids": [1],
                            "point_types": [1],
                        },
                    ],
                    "secdims": [
                        {
                            "id": 201,
                            "type_name": "DIM_LINE",
                            "is_angle": False,
                            "value": 25.0 if drift_dim else 20.0,
                            "unit": "mm",
                            "entity_ids": [1],
                            "point_types": [1],
                            "location_2d_mm": [10.0, -3.0],
                        },
                        {
                            "id": 202,
                            "type_name": "DIM_LINE",
                            "is_angle": False,
                            "value": 10.0,
                            "unit": "mm",
                            "entity_ids": [2],
                            "point_types": [1],
                            "location_2d_mm": [23.0, 5.0],
                        },
                        {
                            "id": 203,
                            "type_name": "DIM_LINES_ANGLE",
                            "is_angle": True,
                            "value": 90.0,
                            "unit": "deg",
                            "entity_ids": [1, 2],
                            "point_types": [1, 1],
                        },
                    ],
                },
                "extrude": {
                    "depth_to_type": 1 << 18,
                    "depth_to_value_mm": 20.0,
                    "is_surface": False,
                    "is_cut": False,
                },
            }
        ],
    }


class Feat235SketchDesignIntentTests(unittest.TestCase):
    def test_exports_constraints_dimensions_and_drops_drifted_constraint(self) -> None:
        raw = _sample_ir_source_with_intent(drift_dim=False)
        exp = normalize_creo_ir_source(raw, sketch_mode="design_intent")
        self.assertTrue(exp.ok, exp.gaps)
        sk = exp.graph["nodes"][0]
        self.assertEqual(sk["type"], "sketch")
        self.assertEqual(sk["sketch_mode"], "design_intent")
        self.assertEqual(sk["profile"][0]["eid"], "e1")

        # 4 valid constraints kept, 1 drifted vertical constraint dropped with warning
        ctypes = [c["type"] for c in sk["constraints"]]
        self.assertEqual(ctypes, ["horizontal", "vertical", "coincident", "perpendicular"])
        self.assertTrue(any(w["code"] == "SKETCH_CONSTRAINT_DRIFT_DROPPED" for w in exp.warnings))

        # 3 driving dimensions converted to meters / radians
        dims = sk["dimensions"]
        self.assertEqual(len(dims), 3)
        self.assertEqual(dims[0]["type"], "length")
        self.assertAlmostEqual(dims[0]["value"], 0.02, places=9)
        self.assertEqual(dims[0]["unit"], "m")
        self.assertEqual(dims[0]["refs"], [{"eid": "e1", "point": "whole"}])
        self.assertEqual(dims[0]["position"], [0.01, -0.003])
        self.assertEqual(dims[2]["type"], "angle")
        self.assertAlmostEqual(dims[2]["value"], math.pi / 2.0, places=9)
        self.assertEqual(dims[2]["unit"], "rad")

        # Passes strict profile validation AND compiles cleanly back to Creo
        rep = validate_profile(exp.graph)
        self.assertTrue(rep.ok, rep.errors)
        compiled = compile_sw_graph(exp.graph)
        self.assertEqual(len(compiled.operations), 2)

    def test_drifted_dimension_dropped_by_guardrail(self) -> None:
        raw = _sample_ir_source_with_intent(drift_dim=True)
        exp = normalize_creo_ir_source(raw)
        self.assertTrue(exp.ok)
        sk = exp.graph["nodes"][0]
        self.assertEqual(len(sk["dimensions"]), 2)
        self.assertTrue(any(w["code"] == "SKETCH_DIMENSION_DRIFT_DROPPED" for w in exp.warnings))

    def test_profile_only_sketch_mode_omits_intent(self) -> None:
        raw = _sample_ir_source_with_intent()
        exp = normalize_creo_ir_source(raw, sketch_mode="profile_only")
        sk = exp.graph["nodes"][0]
        self.assertEqual(sk["sketch_mode"], "profile_only")
        self.assertNotIn("constraints", sk)
        self.assertNotIn("dimensions", sk)
        self.assertNotIn("eid", sk["profile"][0])


class Profile110RemainingNodesAndReverseExportTests(unittest.TestCase):
    def test_helix_and_helical_sweep_c1_compile(self) -> None:
        graph = {
            "schema_version": "crosscad-ir/1.1",
            "units": "meters",
            "nodes": [
                {
                    "id": "n1",
                    "type": "sketch",
                    "frame": _XY_FRAME,
                    "profile": [{"kind": "circle", "cx": 0.0, "cy": 0.0, "radius": 0.015}],
                },
                {
                    "id": "n2",
                    "type": "helix",
                    "sketch": "n1",
                    "defined_by": "pitch_revolutions",
                    "pitch": 0.008,
                    "revolutions": 2.0,
                    "start_angle": 0.0,
                    "clockwise": False,
                },
                {
                    "id": "n3",
                    "type": "sweep",
                    "path": "n2",
                    "circular_diameter": 0.003,
                    "operation": "boss",
                },
            ],
        }
        compiled = compile_sw_graph(graph)
        op_names = [op["op"] for op in compiled.raw_operations]
        self.assertIn("curve_from_points", op_names)
        self.assertIn("helical_sweep", op_names)
        hs = next(op for op in compiled.raw_operations if op["op"] == "helical_sweep")
        self.assertAlmostEqual(hs["radius"], 15.0, places=6)
        self.assertAlmostEqual(hs["pitch"], 8.0, places=6)
        self.assertAlmostEqual(hs["turns"], 2.0, places=6)
        self.assertEqual(hs["handedness"], "right")

    def test_helix_taper_angle_fail_closed(self) -> None:
        graph = {
            "schema_version": "crosscad-ir/1.1",
            "units": "meters",
            "nodes": [
                {
                    "id": "n1",
                    "type": "sketch",
                    "frame": _XY_FRAME,
                    "profile": [{"kind": "circle", "cx": 0.0, "cy": 0.0, "radius": 0.015}],
                },
                {
                    "id": "n2",
                    "type": "helix",
                    "sketch": "n1",
                    "defined_by": "pitch_revolutions",
                    "pitch": 0.008,
                    "revolutions": 2.0,
                    "taper_angle": 0.1,
                },
            ],
        }
        with self.assertRaises(CrossCADCompilationError) as ctx:
            compile_sw_graph(graph)
        self.assertFalse(ctx.exception.payload["native_called"])
        self.assertEqual(ctx.exception.gaps[0]["code"], "GAP_EXT_PRECONDITION_FAILED")

    def test_curve_pattern_compiles_to_curve_array_extrude(self) -> None:
        graph = {
            "schema_version": "crosscad-ir/1.1",
            "units": "meters",
            "nodes": [
                {
                    "id": "n1",
                    "type": "sketch",
                    "frame": _XY_FRAME,
                    "profile": [{"kind": "rectangle", "width": 0.10, "height": 0.04}],
                },
                {
                    "id": "n2",
                    "type": "extrude",
                    "sketch": "n1",
                    "operation": "boss",
                    "end_condition": "blind",
                    "depth": 0.01,
                },
                {
                    "id": "n3",
                    "type": "sketch",
                    "frame": {
                        "origin": [0.0, 0.0, 0.01],
                        "xdir": [1.0, 0.0, 0.0],
                        "ydir": [0.0, 1.0, 0.0],
                    },
                    "profile": [{"kind": "line", "x1": -0.03, "y1": 0.0, "x2": 0.03, "y2": 0.0}],
                },
                {
                    "id": "n4",
                    "type": "sketch",
                    "frame": {
                        "origin": [0.0, 0.0, 0.01],
                        "xdir": [1.0, 0.0, 0.0],
                        "ydir": [0.0, 1.0, 0.0],
                    },
                    "profile": [{"kind": "circle", "cx": -0.03, "cy": 0.0, "radius": 0.003}],
                },
                {
                    "id": "n5",
                    "type": "extrude",
                    "sketch": "n4",
                    "operation": "boss",
                    "end_condition": "blind",
                    "depth": 0.005,
                },
                {
                    "id": "n6",
                    "type": "curve_pattern",
                    "curve": "n3",
                    "feature": "n5",
                    "count": 4,
                },
            ],
        }
        compiled = compile_sw_graph(graph)
        cae = next(op for op in compiled.raw_operations if op["op"] == "curve_array_extrude")
        self.assertEqual(cae["count"], 4)
        self.assertEqual(cae["skip_instances"], [1])
        self.assertAlmostEqual(cae["depth"], 5.0, places=6)
        self.assertEqual(cae["mode"], "add")

    def test_reverse_export_surface_revolve_sheetmetal_and_surface_fill(self) -> None:
        raw = {
            "exporter": "creo_mechdog.export_ir_source",
            "exporter_version": "1.1.0",
            "source_model_name": "rev_smt_fill",
            "length_unit": "mm",
            "scale_to_mm": 1.0,
            "sheetmetal_thickness_mm": 2.0,
            "baseline": {"volume_mm3": 100.0},
            "features": [
                {
                    "feat_id": 1,
                    "feat_name": "WALL_1",
                    "feat_type_name": "PRO_FEAT_FIRST_WALL",
                    "suppressed": False,
                    "section": {
                        "frame": {
                            "origin_mm": [0.0, 0.0, 0.0],
                            "xdir": [1.0, 0.0, 0.0],
                            "ydir": [0.0, 1.0, 0.0],
                            "zdir": [0.0, 0.0, 1.0],
                        },
                        "entities": [
                            {
                                "id": 1,
                                "kind": "line",
                                "end1_2d_mm": [0.0, 0.0],
                                "end2_2d_mm": [40.0, 0.0],
                            },
                            {
                                "id": 2,
                                "kind": "line",
                                "end1_2d_mm": [40.0, 0.0],
                                "end2_2d_mm": [40.0, 20.0],
                            },
                            {
                                "id": 3,
                                "kind": "line",
                                "end1_2d_mm": [40.0, 20.0],
                                "end2_2d_mm": [0.0, 20.0],
                            },
                            {
                                "id": 4,
                                "kind": "line",
                                "end1_2d_mm": [0.0, 20.0],
                                "end2_2d_mm": [0.0, 0.0],
                            },
                        ],
                    },
                },
                {
                    "feat_id": 2,
                    "feat_name": "FILL_1",
                    "feat_type_name": "PRO_FEAT_FILL",
                    "suppressed": False,
                    "section": {
                        "frame": {
                            "origin_mm": [0.0, 0.0, 10.0],
                            "xdir": [1.0, 0.0, 0.0],
                            "ydir": [0.0, 1.0, 0.0],
                            "zdir": [0.0, 0.0, 1.0],
                        },
                        "entities": [
                            {
                                "id": 1,
                                "kind": "line",
                                "end1_2d_mm": [0.0, 0.0],
                                "end2_2d_mm": [10.0, 0.0],
                            },
                            {
                                "id": 2,
                                "kind": "line",
                                "end1_2d_mm": [10.0, 0.0],
                                "end2_2d_mm": [10.0, 10.0],
                            },
                            {
                                "id": 3,
                                "kind": "line",
                                "end1_2d_mm": [10.0, 10.0],
                                "end2_2d_mm": [0.0, 10.0],
                            },
                            {
                                "id": 4,
                                "kind": "line",
                                "end1_2d_mm": [0.0, 10.0],
                                "end2_2d_mm": [0.0, 0.0],
                            },
                        ],
                    },
                },
                {
                    "feat_id": 3,
                    "feat_name": "SREV_1",
                    "feat_type_name": "PRO_FEAT_PROTRUSION",
                    "suppressed": False,
                    "section": {
                        "frame": {
                            "origin_mm": [0.0, 0.0, 0.0],
                            "xdir": [1.0, 0.0, 0.0],
                            "ydir": [0.0, 1.0, 0.0],
                            "zdir": [0.0, 0.0, 1.0],
                        },
                        "entities": [
                            {
                                "id": 1,
                                "kind": "line",
                                "end1_2d_mm": [10.0, 0.0],
                                "end2_2d_mm": [10.0, 20.0],
                            },
                            {
                                "id": 2,
                                "kind": "centerline",
                                "end1_2d_mm": [0.0, 0.0],
                                "end2_2d_mm": [0.0, 20.0],
                            },
                        ],
                    },
                    "revolve": {
                        "angle_to_val_deg": 360.0,
                        "is_surface": True,
                        "is_cut": False,
                    },
                },
            ],
        }
        exp = normalize_creo_ir_source(raw, schema_version="crosscad-ir/1.1")
        self.assertTrue(exp.ok, exp.gaps)
        ntypes = [n["type"] for n in exp.graph["nodes"]]
        self.assertEqual(
            ntypes, ["sketch", "sheet_metal", "sketch", "surface_fill", "sketch", "surface_revolve"]
        )
        rep = validate_profile(exp.graph)
        self.assertTrue(rep.ok, rep.errors)

    def test_hem_and_mirror_body_remain_fail_closed(self) -> None:
        hem_graph = {
            "schema_version": "crosscad-ir/1.1",
            "units": "meters",
            "nodes": [
                {
                    "id": "n1",
                    "type": "sketch",
                    "frame": _XY_FRAME,
                    "profile": [{"kind": "rectangle", "width": 0.05, "height": 0.05}],
                },
                {
                    "id": "n2",
                    "type": "sheet_metal",
                    "sketch": "n1",
                    "thickness": 0.002,
                },
                {
                    "id": "n3",
                    "type": "hem",
                    "edges": [{"near": [0.025, 0.0, 0.002]}],
                },
            ],
        }
        with self.assertRaises(CrossCADCompilationError) as ctx:
            compile_sw_graph(hem_graph)
        self.assertFalse(ctx.exception.payload["native_called"])
        self.assertEqual(ctx.exception.gaps[0]["code"], "GAP_UNSUPPORTED_NODE_V1")

        mb_graph = {
            "schema_version": "crosscad-ir/1.1",
            "units": "meters",
            "nodes": [
                {
                    "id": "n1",
                    "type": "sketch",
                    "frame": _XY_FRAME,
                    "profile": [{"kind": "rectangle", "width": 0.02, "height": 0.02}],
                },
                {
                    "id": "n2",
                    "type": "extrude",
                    "sketch": "n1",
                    "operation": "boss",
                    "end_condition": "blind",
                    "depth": 0.01,
                },
                {
                    "id": "n3",
                    "type": "mirror_body",
                    "plane": {"datum": "right"},
                    "bodies": ["n2"],
                },
            ],
        }
        with self.assertRaises(CrossCADCompilationError) as ctx2:
            compile_sw_graph(mb_graph)
        self.assertFalse(ctx2.exception.payload["native_called"])


class Feat234WarmDaemonReconcileTests(unittest.TestCase):
    def test_warm_daemon_completed_failed_job_unblocks_reconcile(self) -> None:
        import json
        import os
        import tempfile
        from pathlib import Path
        from unittest.mock import patch

        import creo_mechdog.reconciliation  # noqa: F401
        from creo_mechdog.reconciliation_parts import state as rec_state

        with tempfile.TemporaryDirectory() as td:
            jdir = Path(td)
            # Simulate a terminal failed job whose runner exited cleanly,
            # native_result.json was written, and worker PID is the live warm daemon.
            (jdir / "job.json").write_text(
                json.dumps(
                    {
                        "job_id": "job_warm_failed",
                        "status": "failed",
                        "runner_identity": {"pid": 999999999, "created": 1},
                    }
                ),
                encoding="utf-8",
            )
            (jdir / "native_owner.json").write_text(
                json.dumps(
                    {
                        "pid": os.getpid(),
                        "session_fingerprint": "warm-daemon-fp-123",
                    }
                ),
                encoding="utf-8",
            )
            (jdir / "native_result.json").write_text(
                json.dumps({"ok": False, "error": "simulated"}), encoding="utf-8"
            )
            with patch.object(rec_state.bridge, "job_path", return_value=jdir):
                status = rec_state._owners("job_warm_failed")
            self.assertTrue(status["stopped"])
            self.assertTrue(status["worker"].get("warm_daemon_idle"))


if __name__ == "__main__":
    unittest.main()
