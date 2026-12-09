"""Regression unit tests for BUG-253, BUG-254, BUG-255, and BUG-256."""

from __future__ import annotations

import asyncio
import tempfile
import time
import unittest
from pathlib import Path

from creo_mechdog import capability_pages, generic_bridge, plan_mirror, schema, server


class MirrorPlaneThinSideTests(unittest.TestCase):
    """BUG-253: mirror_plane and feature mirror flip one-sided thin_side on 2D reflection."""

    def test_xy_sketch_mirrored_across_xz_flips_thin_side(self):
        plan = [
            {
                "op": "sketch",
                "label": "sk_bulwark",
                "plane": "XY",
                "entities": [
                    {"type": "line", "name": "l0", "start": [0, -6900], "end": [1000, -6900]}
                ],
            },
            {
                "op": "extrude",
                "label": "ext_bulwark",
                "sketch": "sk_bulwark",
                "depth": 1800,
                "thin": 20,
                "thin_side": "side_one",
                "mirror_plane": "XZ",
            },
        ]
        expanded, adaptations = plan_mirror.adapt_mirrored_extrudes(plan)
        self.assertEqual(len(adaptations), 1)
        self.assertTrue(adaptations[0]["flipped_thin_side"])
        mir_ext = expanded[-1]
        self.assertEqual(mir_ext["op"], "extrude")
        self.assertEqual(mir_ext["thin_side"], "side_two")
        # Original side keeps side_one.
        orig_ext = next(op for op in expanded if op.get("label") == "ext_bulwark")
        self.assertEqual(orig_ext["thin_side"], "side_one")

    def test_same_plane_mirror_does_not_flip_thin_side(self):
        plan = [
            {
                "op": "sketch",
                "label": "sk_xz",
                "plane": "XZ",
                "offset": 100.0,
                "entities": [{"type": "line", "name": "l0", "start": [0, 0], "end": [100, 0]}],
            },
            {
                "op": "extrude",
                "label": "ext_xz",
                "sketch": "sk_xz",
                "depth": 50,
                "thin": 10,
                "thin_side": "side_one",
                "mirror_plane": "XZ",
            },
        ]
        expanded, adaptations = plan_mirror.adapt_mirrored_extrudes(plan)
        self.assertFalse(adaptations[0]["flipped_thin_side"])
        self.assertEqual(expanded[-1]["thin_side"], "side_one")

    def test_both_thin_side_stays_both_under_reflection(self):
        plan = [
            {
                "op": "sketch",
                "label": "sk_xy",
                "plane": "XY",
                "entities": [{"type": "line", "name": "l0", "start": [0, 10], "end": [100, 10]}],
            },
            {
                "op": "extrude",
                "label": "ext_xy",
                "sketch": "sk_xy",
                "depth": 50,
                "thin": 10,
                "thin_side": "both",
                "mirror_plane": "XZ",
            },
        ]
        expanded, adaptations = plan_mirror.adapt_mirrored_extrudes(plan)
        self.assertFalse(adaptations[0]["flipped_thin_side"])
        self.assertEqual(expanded[-1]["thin_side"], "both")

    def test_feature_mirror_also_flips_thin_side_on_2d_reflection(self):
        plan = [
            {
                "op": "sketch",
                "label": "sk_bulwark",
                "plane": "XY",
                "entities": [
                    {"type": "line", "name": "l0", "start": [0, -6900], "end": [1000, -6900]}
                ],
            },
            {
                "op": "extrude",
                "label": "ext_bulwark",
                "sketch": "sk_bulwark",
                "depth": 1800,
                "thin": 20,
                "thin_side": "side_two",
            },
            {
                "op": "mirror",
                "label": "mir_bulwark",
                "plane": "XZ",
                "references": [{"kind": "feature", "label": "ext_bulwark"}],
            },
        ]
        expanded, adaptations = plan_mirror.adapt_feature_mirrors(plan)
        self.assertEqual(len(adaptations), 1)
        self.assertTrue(adaptations[0]["flipped_thin_side"])
        mir_ext = next(op for op in expanded if op.get("label") == "mir_bulwark")
        self.assertEqual(mir_ext["thin_side"], "side_one")


class LoftArcFailureDiagnosticsTests(unittest.TestCase):
    """BUG-254: failed loft / seed_binding requests report >180 deg section arcs."""

    def test_detects_348_deg_reversed_arc_in_loft_seed_section(self):
        request = {
            "loft_seed": {"sections": ["sec0", "sec1"]},
            "operations": [
                {
                    "op": "sketch",
                    "label": "sec0",
                    "plane": "XY",
                    "entities": [
                        {
                            "type": "arc",
                            "name": "bow_arc2",
                            "center": [0, 0],
                            "radius": 50,
                            "start_angle": 90,
                            "end_angle": 78,
                            "dir": 1,
                        }
                    ],
                },
                {
                    "op": "sketch",
                    "label": "sec1",
                    "plane": "XY",
                    "offset": 100,
                    "entities": [
                        {
                            "type": "arc",
                            "name": "top_arc",
                            "center": [0, 0],
                            "radius": 50,
                            "start_angle": 78,
                            "end_angle": 90,
                            "dir": 1,
                        }
                    ],
                },
            ],
        }
        diags = generic_bridge._loft_arc_failure_diagnostics(request)
        self.assertEqual(len(diags), 1)
        self.assertEqual(diags[0]["section_index"], 0)
        self.assertEqual(diags[0]["section"], "sec0")
        self.assertEqual(diags[0]["entity"], "bow_arc2")
        self.assertAlmostEqual(diags[0]["resolved_sweep_deg"], 348.0, places=3)


class SessionVerifiedPathTests(unittest.TestCase):
    """BUG-255: _session_verified_path() resolves build/session_verified_ops.json."""

    def test_default_session_verified_path_is_not_none(self):
        path = capability_pages._session_verified_path()
        self.assertIsNotNone(path)
        assert path is not None
        self.assertEqual(path.name, "session_verified_ops.json")
        self.assertEqual(path.parent.name, "build")

    def test_persisted_verified_ops_round_trip(self):
        with tempfile.TemporaryDirectory() as tmp:
            state_file = Path(tmp) / "session_verified_ops.json"
            now = time.time()
            capability_pages.record_session_verified_ops(
                ["extrude", "sweep"], state_file=state_file, recorded_at=now + 1.0
            )
            ops = capability_pages.session_verified_ops(since=now, state_file=state_file)
            self.assertIn("extrude", ops)
            self.assertIn("sweep", ops)

    def test_compact_capabilities_maps_verified_ops_to_families(self):
        orig_started = capability_pages._SESSION_STARTED_AT
        capability_pages.reset_snapshot()
        try:
            capability_pages._SESSION_STARTED_AT = 0.0
            capability_pages.record_session_verified_ops(["extrude", "sketch"])
            res = asyncio.run(server.creo_capabilities(detail="compact"))
            rcs = res["runtime_callable_summary"]
            self.assertGreaterEqual(rcs["verified_in_session_count"], 2)
            self.assertIn("sketch_dimensioning", rcs["verified_in_session_families"])
            self.assertIn("surface_solid", rcs["verified_in_session_families"])
            self.assertIn("extrude", rcs["verified_in_session_ops"])
        finally:
            capability_pages._SESSION_STARTED_AT = orig_started
            capability_pages.reset_snapshot()


class ValidationErrorLabelTests(unittest.TestCase):
    """BUG-256: multi-op validation errors include [label='...'] for shifted indices."""

    def test_multi_op_validation_error_includes_operation_label(self):
        plan = [
            {
                "op": "sketch",
                "label": "sk_ok",
                "plane": "XY",
                "entities": [{"type": "circle", "name": "c0", "center": [0, 0], "radius": 10}],
            },
            {
                "op": "sketch",
                "label": "wing_pos",
                "plane": "XY",
                "entities": [
                    {
                        "type": "polyline",
                        "name": "p0",
                        "points": [[0, 0], [10, 0], [10, 10], [0, 0]],
                        "closed": True,
                    }
                ],
            },
        ]
        with self.assertRaises(ValueError) as caught:
            schema.validate_operations(plan)
        msg = str(caught.exception)
        self.assertIn("operations[1]", msg)
        self.assertIn("[label='wing_pos']", msg)
        self.assertIn("omit the duplicated final point", msg)

    def test_mcp_call_tool_validation_error_includes_operation_label(self):
        async def _call():
            await server.mcp.call_tool(
                "creo_execute_plan",
                {
                    "model_id": "74f5f4781b7c42b8946b3cc07d77071b",
                    "expected_revision": 3,
                    "operations": [
                        {
                            "op": "sketch",
                            "label": "sk_ok",
                            "plane": "XY",
                            "entities": [
                                {"type": "circle", "name": "c0", "center": [0, 0], "radius": 10}
                            ],
                        },
                        {
                            "op": "sketch",
                            "label": "wing_pos",
                            "plane": "XY",
                            "entities": [
                                {
                                    "type": "polyline",
                                    "name": "p0",
                                    "points": [[0, 0], [10, 0], [10, 10], [0, 0]],
                                    "closed": True,
                                }
                            ],
                        },
                    ],
                },
            )

        with self.assertRaises(Exception) as caught:
            asyncio.run(_call())
        msg = str(caught.exception)
        self.assertIn("operations[1]", msg)
        self.assertIn("[label='wing_pos']", msg)
        self.assertIn("omit the duplicated final point", msg)


if __name__ == "__main__":
    unittest.main()
