"""Regression unit tests for BUG-250, BUG-251, FEAT-127, and FEAT-128."""

from __future__ import annotations

import hashlib
import inspect
import tempfile
import unittest
from pathlib import Path

from creo_mechdog import blend_callback, endpoint_welding, schema, server
from creo_mechdog.schemas.solid import ExtrudeOp


def _line_arc_near_tolerance_entities(gap_mm: float = 4.38e-5) -> list[dict]:
    """Closed profile with one arc + 3 lines where one line-arc join has ``gap_mm``."""
    # Quarter circle R=100 centered at (0, 0) from 0 deg (100, 0) to 90 deg (0, 100).
    return [
        {
            "type": "arc",
            "name": "rim_up",
            "center": [0.0, 0.0],
            "radius": 100.0,
            "start_angle": 0.0,
            "end_angle": 90.0,
            "dir": 1,
        },
        {
            "type": "line",
            "name": "top_edge",
            "start": [0.0, 100.0 + gap_mm],
            "end": [0.0, 0.0],
        },
        {
            "type": "line",
            "name": "bot_edge",
            "start": [0.0, 0.0],
            "end": [100.0, 0.0],
        },
    ]


class ThinOpenChainTests(unittest.TestCase):
    """BUG-250: thin extrude rejects multiple disconnected open chains pre-submission."""

    def test_thin_extrude_rejects_multiple_open_chains(self):
        plan = [
            {
                "op": "sketch",
                "label": "bul_straight",
                "plane": "XY",
                "entities": [
                    {"type": "line", "name": "l1", "start": [0, 0], "end": [100, 0]},
                    {"type": "line", "name": "l2", "start": [200, 0], "end": [300, 0]},
                ],
            },
            {
                "op": "extrude",
                "label": "wall",
                "sketch": "bul_straight",
                "depth": 50,
                "thin": 20,
            },
        ]
        with self.assertRaises(ValueError) as caught:
            schema.validate_operations(plan)
        msg = str(caught.exception)
        self.assertIn("THIN_MULTIPLE_OPEN_CONTOURS", msg)
        self.assertIn("2 open contours", msg)
        self.assertIn("Split each disconnected chain", msg)

    def test_thin_extrude_allows_single_open_chain(self):
        plan = [
            {
                "op": "sketch",
                "label": "bul_single",
                "plane": "XY",
                "entities": [
                    {"type": "line", "name": "l1", "start": [0, 0], "end": [100, 0]},
                    {"type": "line", "name": "l2", "start": [100, 0], "end": [150, 50]},
                ],
            },
            {
                "op": "extrude",
                "label": "wall",
                "sketch": "bul_single",
                "depth": 50,
                "thin": 20,
            },
        ]
        validated = schema.validate_operations(plan)
        self.assertEqual(len(validated), 2)

    def test_thin_extrude_allows_closed_profile(self):
        plan = [
            {
                "op": "sketch",
                "label": "ring",
                "plane": "XY",
                "entities": [{"type": "circle", "name": "c0", "center": [0, 0], "radius": 50}],
            },
            {
                "op": "extrude",
                "label": "tube",
                "sketch": "ring",
                "depth": 50,
                "thin": 5,
            },
        ]
        validated = schema.validate_operations(plan)
        self.assertEqual(len(validated), 2)


class ExtrudeThinSideTests(unittest.TestCase):
    """FEAT-127: extrude thin_side enum validation and MCP signature."""

    def test_thin_side_defaults_to_both_and_accepts_one_sided_values(self):
        op_default = ExtrudeOp(op="extrude", label="w0", sketch="s", depth=10, thin=2)
        self.assertEqual(op_default.thin_side, "both")
        for side in ("both", "side_one", "side_two"):
            op = ExtrudeOp(op="extrude", label="w1", sketch="s", depth=10, thin=2, thin_side=side)
            self.assertEqual(op.thin_side, side)

    def test_thin_side_without_thin_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "thin_side requires thin"):
            ExtrudeOp(op="extrude", label="w_bad", sketch="s", depth=10, thin_side="side_one")

    def test_creo_extrude_exposes_thin_side_parameter(self):
        params = inspect.signature(server.creo_extrude).parameters
        self.assertIn("thin_side", params)
        self.assertEqual(params["thin_side"].default, "both")


class NearToleranceWeldConsistencyTests(unittest.TestCase):
    """BUG-251: endpoint_policy='weld' resolves near_tolerance line-arc and line-line seams."""

    def test_line_arc_near_tolerance_rejected_under_report_and_accepted_under_weld(self):
        entities = _line_arc_near_tolerance_entities(4.38e-5)
        base_plan = [
            {
                "op": "sketch",
                "label": "rim_sk",
                "plane": "XY",
                "dimensioning": "coordinates",
                "entities": entities,
            },
            {
                "op": "extrude",
                "label": "rim_ext",
                "sketch": "rim_sk",
                "depth": 20,
            },
        ]
        with self.assertRaisesRegex(ValueError, "near_tolerance"):
            schema.validate_operations(base_plan)

        weld_plan = [
            {
                **base_plan[0],
                "endpoint_policy": "weld",
                "max_endpoint_move_mm": 0.001,
            },
            base_plan[1],
        ]
        validated = schema.validate_operations(weld_plan)
        self.assertEqual(len(validated), 2)
        prepared = endpoint_welding.prepare_operations(validated)
        sk = prepared[0]
        self.assertIn("snap_endpoint_receipt", sk)
        self.assertTrue(sk["snap_endpoint_receipt"]["snap"]["applied"])
        # Line start moved onto arc end (0, 100); arc itself stays untouched.
        top_edge = next(e for e in sk["entities"] if e.get("name") == "top_edge")
        self.assertAlmostEqual(top_edge["start"][0], 0.0, places=9)
        self.assertAlmostEqual(top_edge["start"][1], 100.0, places=9)
        rim_up = next(e for e in sk["entities"] if e.get("name") == "rim_up")
        self.assertEqual(rim_up["radius"], 100.0)
        self.assertEqual(rim_up["end_angle"], 90.0)

    def test_line_line_near_tolerance_accepted_under_weld_and_builds_weld_pairs(self):
        entities = [
            {"type": "line", "name": "l0", "start": [0, 0], "end": [10, 0]},
            {"type": "line", "name": "l1", "start": [10, 0], "end": [10, 10]},
            {"type": "line", "name": "l2", "start": [10, 10], "end": [0, 10]},
            {"type": "line", "name": "l3", "start": [0, 10], "end": [0, 4.38e-5]},
        ]
        plan = [
            {
                "op": "sketch",
                "label": "sq",
                "plane": "XY",
                "dimensioning": "coordinates",
                "endpoint_policy": "weld",
                "max_endpoint_move_mm": 0.001,
                "entities": entities,
            },
            {"op": "extrude", "label": "box", "sketch": "sq", "depth": 10},
        ]
        validated = schema.validate_operations(plan)
        prepared = endpoint_welding.prepare_operations(validated)
        self.assertGreaterEqual(len(prepared[0].get("weld_pairs") or []), 1)
        self.assertNotIn("snap_endpoint_receipt", prepared[0])


class CallbackAutostartOptInTests(unittest.TestCase):
    """FEAT-128: opt-in allow_resident_callback_autostart toggles delay_start."""

    def test_prepare_callback_defaults_delay_start_true_and_supports_autostart_opt_in(self):
        with tempfile.TemporaryDirectory() as tmp:
            build = Path(tmp) / "build"
            build.mkdir()
            payload = b"dummy-payload-dll"
            loader = b"dummy-loader-dll"
            (build / "creo_blend_sync.dll").write_bytes(payload)
            (build / "creo_blend_loader.dll").write_bytes(loader)
            sha = hashlib.sha256(payload).hexdigest()
            gen_key = "a" * 64

            meta_default = blend_callback.prepare_callback(build, sha, gen_key, generation="panel")
            self.assertTrue(meta_default["delay_start"])
            self.assertFalse(meta_default["autostart_enabled"])
            protk_default = (build / blend_callback.REGISTRY_FILENAME).read_text(encoding="utf-8")
            self.assertIn("delay_start true\n", protk_default)

            meta_auto = blend_callback.prepare_callback(
                build, sha, gen_key, generation="panel", autostart=True
            )
            self.assertFalse(meta_auto["delay_start"])
            self.assertTrue(meta_auto["autostart_enabled"])
            protk_auto = (build / blend_callback.REGISTRY_FILENAME).read_text(encoding="utf-8")
            self.assertIn("delay_start false\n", protk_auto)

    def test_callback_guidance_mentions_delay_start_and_autostart_opt_in(self):
        guidance = blend_callback.callback_guidance(
            {
                "readiness": "not_loaded",
                "artifact_status": "prepared",
                "reason": "no_runtime_identity_record",
                "registry_file": "D:/repo/build/blend_callback_protk.dat",
                "persistent_registration_config": "D:/repo/build/blend_callback.config.pro",
            }
        )
        text = " ".join(guidance["recovery_steps"])
        self.assertIn("delay_start=true", text)
        self.assertIn("allow_resident_callback_autostart", text)


if __name__ == "__main__":
    unittest.main()
