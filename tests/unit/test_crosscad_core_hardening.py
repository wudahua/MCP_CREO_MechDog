"""FEAT-238 offline regression cases."""

import json
import math
import unittest
from pathlib import Path
from unittest.mock import Mock

from creo_mechdog.crosscad import CrossCADCompilationError, compile_sw_graph, symmetric_eigen_3x3
from tools import crosscad_p3_live_interop as p3
from tools import crosscad_p3_sw_worker as worker


def _graph():
    return {
        "schema_version": "crosscad-ir/1.0",
        "units": "meters",
        "nodes": [
            {
                "type": "sketch",
                "id": "sk",
                "ref": {"datum": "front"},
                "frame": {"origin": [0, 0, 0], "xdir": [1, 0, 0], "ydir": [0, 1, 0]},
                "profile": [
                    {"kind": "line", "x1": x, "y1": y, "x2": u, "y2": v}
                    for (x, y), (u, v) in zip(
                        [(-0.03, -0.03), (0.03, -0.03), (0.03, 0.03), (-0.03, 0.03)],
                        [(0.03, -0.03), (0.03, 0.03), (-0.03, 0.03), (-0.03, -0.03)],
                    )
                ],
            },
            {
                "type": "extrude",
                "id": "base",
                "operation": "boss",
                "end": "blind",
                "depth": 0.02,
                "sketch": "sk",
            },
            {
                "type": "sketch",
                "id": "holes",
                "ref": {"datum": "front", "offset": 0.02},
                "frame": {"origin": [0, 0, 0.02], "xdir": [1, 0, 0], "ydir": [0, 1, 0]},
                "profile": [
                    {"kind": "circle", "cx": x, "cy": 0, "radius": 0.002} for x in [-0.01, 0.01]
                ],
            },
            {
                "type": "extrude",
                "id": "cut",
                "operation": "cut",
                "end": "blind",
                "depth": 0.01,
                "sketch": "holes",
                "reversed": True,
            },
        ],
    }


class Phase85Checks(unittest.TestCase):
    def test_pattern_includes_only_dependent_sketch(self):
        graph = _graph()
        graph["nodes"].append(
            dict(
                id="pat",
                type="circular_pattern",
                features=["base", "cut"],
                count=3,
                angle_deg=360,
                axis={"datums": ["front", "right"]},
            )
        )
        ops = compile_sw_graph(graph).raw_operations
        group = next(op for op in ops if op["op"] == "feature_group")
        self.assertTrue(group["include_between"])
        graph["nodes"].insert(2, dict(graph["nodes"][0], id="unrelated"))
        with self.assertRaises(CrossCADCompilationError):
            compile_sw_graph(graph)

    def test_reject_unlowered_before_submission(self):
        for fields in (
            dict(flip_side_to_cut=True),
            dict(draft_angle=0.1),
            dict(region_anchors=[]),
            dict(unregistered_field=True),
        ):
            graph = _graph()
            graph["nodes"][-1].update(fields)
            with self.subTest(fields=fields), self.assertRaises(CrossCADCompilationError) as caught:
                compile_sw_graph(graph)
            self.assertEqual(caught.exception.payload["error_code"], "CROSSCAD_GAP_REJECTED")
            self.assertFalse(caught.exception.payload["native_called"])

    def test_nearest_seam_requires_complementary_same_circle(self):
        from creo_mechdog.crosscad.refs_map import edge_anchor_to_ref

        edge = edge_anchor_to_ref({"near": [0, 0.0105, -0.001]})["edge"]
        self.assertEqual(edge["point_mm"], [0, 10.5, -1])
        self.assertEqual(edge["ambiguity"], "nearest")
        native = (Path(__file__).resolve().parents[2] / "native/geometry_selectors.cpp").read_text(
            encoding="utf8"
        )
        for guard in (
            "nearest && matched_arcs_same_circle",
            "fabs(span - 6.283185307179586)",
            "all_non_arcs_are_seams",
            "full_circle_chain",
        ):
            self.assertIn(guard, native)

    def test_g1_screening_preserves_chain_policy_and_real_failures(self):
        from creo_mechdog.bridge_parts.jobs_view import _outcome_fields

        for propagate in (True, False):
            graph = _graph()
            graph["nodes"] = graph["nodes"][:2] + [
                dict(
                    type="fillet",
                    id="rim",
                    radius=0.001,
                    edges=[{"near": [0, 0.03, 0]}],
                    propagate_tangent=propagate,
                )
            ]
            op = compile_sw_graph(graph).operations[-1]
            self.assertTrue(op["prefilter_g1"])
            self.assertEqual(op["propagate"], "chain" if propagate else "single")

        report = {
            "smooth_seam_ids": [88, 90, 92, 86],
            "tangent_chain_duplicates": [{"edge_id": 75, "representative": 76}],
            "remaining_count": 2,
        }
        result = dict(op="round", label="rim", g1_prefilter=report)
        manifest = {"result": {"operations": [result]}}
        fields = _outcome_fields(manifest)
        self.assertEqual(fields["g1_prefilter"][0]["severity"], "info")
        self.assertNotIn("degraded", fields)
        self.assertNotIn("skipped_edges", fields)
        result["round_degradation"] = dict(created_reference_count=1, skipped_reference_count=1)
        fields = _outcome_fields(manifest)
        self.assertFalse(fields["ok"])
        self.assertEqual((fields["attempted_edges"], fields["skipped_edges"]), (2, 1))
        self.assertEqual(fields["g1_prefilter"][0]["smooth_seam_ids"], [88, 90, 92, 86])

    def test_partial_edge_and_baseline_outcomes(self):
        from creo_mechdog.bridge_parts.jobs_view import _outcome_fields

        for op in ("round", "chamfer"):
            fields = _outcome_fields(
                {
                    "result": {
                        "operations": [
                            dict(op=op, created_reference_count=21, skipped_reference_count=43)
                        ]
                    }
                }
            )
            self.assertFalse(fields["ok"])
            self.assertTrue(fields["degraded"])
            self.assertEqual(
                (fields["attempted_edges"], fields["succeeded_edges"], fields["skipped_edges"]),
                (64, 21, 43),
            )
            self.assertEqual(fields["edge_warning"]["severity"], "high")
        partial = _outcome_fields(
            {
                "result": {
                    "operations": [
                        {
                            "op": "chamfer",
                            "per_edge": [{"status": "succeeded"}, {"status": "failed"}],
                        }
                    ]
                }
            }
        )
        self.assertEqual(partial["skipped_edges"], 1)
        self.assertFalse(partial["ok"])
        for verdict in ("UNKNOWN", "FAIL"):
            self.assertFalse(_outcome_fields({"baseline_verdict": verdict})["ok"])


class CoreChecks(unittest.TestCase):
    def test_small_tensor_retains_rotation(self):
        for scale in (1, 1e-15, 1e-22):
            values, axes = symmetric_eigen_3x3(
                [[2 * scale, 0.5 * scale, 0], [0.5 * scale, 2 * scale, 0], [0, 0, 5 * scale]]
            )
            self.assertAlmostEqual(values[0] / scale, 1.5)
            self.assertAlmostEqual(abs(axes[0][0]), math.sqrt(0.5))

    def test_region_boundary_midpoint_and_rejections(self):
        g = _graph()
        cut = g["nodes"][-1]
        a = {"center": [0.012, 0, 0.02], "edge_count": 1, "perimeter": 0.012566}
        cut["region_anchors"] = [a]
        with self.assertRaises(CrossCADCompilationError) as caught:
            compile_sw_graph(g)
        self.assertEqual(caught.exception.payload["error_code"], "CROSSCAD_GAP_REJECTED")
        for anchors in ([a, a], [dict(a, center=[0.012, 0, 0.03])], [dict(a, perimeter=0.001)], []):
            cut["region_anchors"] = anchors
            with self.assertRaises(CrossCADCompilationError):
                compile_sw_graph(g)

    def test_verified_back_face_requires_interior(self):
        g = _graph()
        node = g["nodes"][-1]
        del node["depth"]
        node.update(end="up_to_surface", up_to={"face": {"near": [0, 0, 0], "normal": [0, 0, -1]}})
        self.assertEqual(compile_sw_graph(g).raw_operations[-1]["depth_type"], "to_surface")
        self.assertNotIn("origin_anchor_verified", node["up_to"]["face"])
        for e in g["nodes"][0]["profile"]:
            e["x1"] += 0.03
            e["x2"] += 0.03
        with self.assertRaises(CrossCADCompilationError):
            compile_sw_graph(g)

    def test_profile_13_requires_explicit_origin_verification(self):
        g = _graph()
        g.update(
            schema_version="crosscad-ir/1.3",
            profile_version="1.3.0",
            extrude_direction_basis="sketch_frame",
        )
        node = g["nodes"][-1]
        del node["depth"]
        face = {"near": [0, 0, 0], "normal": [0, 0, -1]}
        node.update(end="up_to_surface", up_to={"face": face})
        with self.assertRaisesRegex(CrossCADCompilationError, "FAKE_ZERO_ANCHOR"):
            compile_sw_graph(g)
        face["origin_anchor_verified"] = True
        with self.assertRaisesRegex(CrossCADCompilationError, "kind"):
            compile_sw_graph(g)
        face["kind"] = "plane"
        self.assertEqual(compile_sw_graph(g).raw_operations[-1]["depth_type"], "to_surface")

    def test_explicit_cut_inside_prism(self):
        g = _graph()
        section, cut = g["nodes"][-2:]
        section["frame"]["origin"][2] = section["ref"]["offset"] = 0.008
        del cut["depth"]
        for flag, direction in ((True, "negative"), (False, "positive")):
            cut.update(end="through_all", reversed=flag)
            self.assertEqual(compile_sw_graph(g).raw_operations[-1]["direction"], direction)

    def test_mirror_pattern_requires_entire_row(self):
        g = _graph()
        g["nodes"][-1].update(operation="boss", reversed=False)
        g["nodes"].extend(
            [
                {
                    "id": "row",
                    "type": "linear_pattern",
                    "feature": "cut",
                    "direction": "x",
                    "spacing": 0.004,
                    "count": 3,
                },
                {
                    "id": "mir",
                    "type": "mirror",
                    "plane": {"datum": "right"},
                    "features": ["cut", "row"],
                },
            ]
        )
        ops = compile_sw_graph(g).raw_operations
        self.assertEqual(ops[-1]["leader"], ops[-2]["label"])
        self.assertEqual(ops[-1]["direction"], [-1, 0, 0])
        # v0.113.0 (FEAT-245): mirroring a linear_pattern alone now compiles cleanly
        # because plan_mirror and native mirror replay recursively mirror its leader.
        g["nodes"][-1]["features"] = ["row"]
        ops_solo = compile_sw_graph(g).raw_operations
        self.assertIn("mir", [op.get("label") for op in ops_solo])

    def test_session_refuses_dirty_or_foreign(self):
        target = str(Path("out/a.SLDPRT").resolve())
        other = str(Path("other/a.SLDPRT").resolve())
        for path, dirty in ((target, True), (target, None), (other, False)):
            payload = {"count": 1, "documents": [{"path": path, "dirty": dirty}]}
            call = Mock(return_value={"cadState": {"features": [json.dumps(payload)]}})
            with self.assertRaises(RuntimeError):
                worker.close_saved_document(call, target)
            call.assert_called_once_with("list_documents", {})
        self.assertFalse(worker.same_document(other, target))

    def test_nested_pose_mismatch(self):
        matrix = [1, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0.01, 1]
        sub = {"nodes": [{"type": "component", "source": {"path": "part"}, "transform": matrix}]}
        g = {
            "nodes": [
                {
                    "type": "component",
                    "save_as": "asm",
                    "subassembly_graph": sub,
                    "transform": matrix,
                }
            ]
        }
        actual = matrix.copy()
        actual[11] = 0.02
        m = {
            "top_level_components": [{"fixed": True, "path": "asm", "transform": matrix}],
            "leaf_components": [{"fixed": True, "path": "part", "transform": actual}],
        }
        self.assertTrue(p3._fixed_poses_match(g, m))
        actual[11] += 0.001
        self.assertFalse(p3._fixed_poses_match(g, m))
