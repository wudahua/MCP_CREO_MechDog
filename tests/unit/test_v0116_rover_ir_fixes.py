"""Unit tests for v0.116.0 Mars rover IR feedback fixes.

Covers (layered cleanly on top of v0.115.0 excavator fixes):
- BUG-366: centered circular/annular sweep omits profile_frame (elbow_box, elbow, elbow_45)
- BUG-367: SW outward offset-face flipped-frame extrude kept (motor.n6) + top-level warnings
  promotion, while keeping v0.115.0 source_cad="creo" non-flipping untouched
- BUG-368: nested subassembly leaf label / source_model_id resolution in check_interference
  + incomplete native_bundle warning in compact/poll views
- FEAT-254: creo_execute_ir response_detail="summary"|"poll", infer_missing_datum_frames, clean hint
- FEAT-255: helix.reverse alias + sweep(path=helix, sketch=...) custom planar profile
- FEAT-256: creo-modeling skill and capability matrix aligned to 0.116.0
"""

from __future__ import annotations

import asyncio
import math
import unittest
from pathlib import Path
from unittest import mock

from creo_mechdog import bridge, component_identity, server
from creo_mechdog.bridge_parts import job_compact
from creo_mechdog.crosscad import CrossCADCompilationError, compile_sw_graph, validate_profile
from creo_mechdog.server_parts import tools_model


def _wrap(
    nodes: list[dict],
    *,
    schema_version: str = "0.8.0-mechdog-draft",
    **extra,
) -> dict:
    doc = {
        "schema_version": schema_version,
        "units": "meters",
        "nodes": nodes,
    }
    doc.update(extra)
    return doc


class Bug366CenteredCircularSweepTests(unittest.TestCase):
    def test_annular_centered_sweep_on_coplanar_3d_path_omits_profile_frame(self) -> None:
        a = math.radians(45.0)
        ca, sa = math.cos(a), math.sin(a)
        r_arc = 0.025
        p0 = [0.0, 0.0, 0.0]
        p1 = [0.02, 0.0, 0.0]
        pm = [0.02 + r_arc * math.sin(a / 2.0), r_arc * (1.0 - math.cos(a / 2.0)), 0.0]
        p2 = [0.02 + r_arc * sa, r_arc * (1.0 - ca), 0.0]
        p3 = [p2[0] + 0.02 * ca, p2[1] + 0.02 * sa, 0.0]
        graph = _wrap(
            [
                {
                    "id": "path_45",
                    "type": "sketch_3d",
                    "profile": [
                        {
                            "kind": "line",
                            "x1": p0[0],
                            "y1": p0[1],
                            "z1": 0.0,
                            "x2": p1[0],
                            "y2": p1[1],
                            "z2": 0.0,
                        },
                        {
                            "kind": "arc_3point",
                            "x1": p1[0],
                            "y1": p1[1],
                            "z1": 0.0,
                            "xm": pm[0],
                            "ym": pm[1],
                            "zm": 0.0,
                            "x2": p2[0],
                            "y2": p2[1],
                            "z2": 0.0,
                        },
                        {
                            "kind": "line",
                            "x1": p2[0],
                            "y1": p2[1],
                            "z1": 0.0,
                            "x2": p3[0],
                            "y2": p3[1],
                            "z2": 0.0,
                        },
                    ],
                },
                {
                    "id": "prof_ring",
                    "type": "sketch",
                    "frame": {
                        "origin": [0.0, 0.0, 0.0],
                        "xdir": [0.0, 0.0, -1.0],
                        "ydir": [0.0, 1.0, 0.0],
                    },
                    "profile": [
                        {"kind": "circle", "cx": 0.0, "cy": 0.0, "diameter": 0.016},
                        {"kind": "circle", "cx": 0.0, "cy": 0.0, "diameter": 0.012},
                    ],
                },
                {
                    "id": "sw_ring",
                    "type": "sweep",
                    "path": "path_45",
                    "sketch": "prof_ring",
                    "operation": "boss",
                },
            ],
            schema_version="crosscad-ir/1.1",
        )
        compiled = compile_sw_graph(graph)
        sw = next(op for op in compiled.operations if op["op"] == "sweep")
        self.assertEqual(len(sw["profile"]), 2)
        self.assertNotIn("profile_frame", sw)

    def test_off_center_circle_sweep_keeps_profile_frame(self) -> None:
        graph = _wrap(
            [
                {
                    "id": "path",
                    "type": "sketch",
                    "frame": {
                        "origin": [0.0, 0.0, 0.0],
                        "xdir": [1.0, 0.0, 0.0],
                        "ydir": [0.0, 0.0, 1.0],
                    },
                    "profile": [{"kind": "line", "x1": 0.0, "y1": 0.0, "x2": 0.05, "y2": 0.0}],
                },
                {
                    "id": "ps",
                    "type": "sketch",
                    "frame": {
                        "origin": [0.0, 0.0, 0.0],
                        "xdir": [0.0, 0.0, -1.0],
                        "ydir": [0.0, 1.0, 0.0],
                    },
                    "profile": [{"kind": "circle", "cx": 0.002, "cy": 0.0, "diameter": 0.01}],
                },
                {"id": "sw", "type": "sweep", "path": "path", "sketch": "ps"},
            ]
        )
        compiled = compile_sw_graph(graph)
        sw = next(op for op in compiled.operations if op["op"] == "sweep")
        self.assertEqual(sw["profile_frame"]["u_axis"], [0.0, 0.0, -1.0])


class Bug367MotorOffsetFaceAndTopLevelWarningsTests(unittest.TestCase):
    def _motor_graph(self, **extra) -> dict:
        return _wrap(
            [
                {
                    "id": "n1",
                    "type": "sketch",
                    "ref": {"datum": "front"},
                    "frame": {
                        "origin": [0.0, 0.0, 0.0],
                        "xdir": [1.0, 0.0, 0.0],
                        "ydir": [0.0, 1.0, 0.0],
                    },
                    "profile": [{"kind": "circle", "cx": 0.0, "cy": 0.0, "diameter": 0.016}],
                },
                {
                    "id": "n2",
                    "type": "extrude",
                    "sketch": "n1",
                    "operation": "boss",
                    "end": "blind",
                    "depth": 0.015,
                },
                {
                    "id": "n3",
                    "type": "sketch",
                    "ref": {"datum": "front"},
                    "frame": {
                        "origin": [0.0, 0.0, 0.0],
                        "xdir": [-1.0, 0.0, 0.0],
                        "ydir": [0.0, 1.0, 0.0],
                    },
                    "profile": [{"kind": "circle", "cx": 0.0, "cy": 0.0, "diameter": 0.018}],
                },
                {
                    "id": "n4",
                    "type": "extrude",
                    "sketch": "n3",
                    "operation": "boss",
                    "end": "blind",
                    "depth": 0.01,
                    "reversed": True,
                },
                {
                    "id": "n5",
                    "type": "sketch",
                    "ref": {"datum": "front", "offset": -0.01},
                    "frame": {
                        "origin": [0.0, 0.0, -0.01],
                        "xdir": [-1.0, 0.0, 0.0],
                        "ydir": [0.0, 1.0, 0.0],
                    },
                    "profile": [{"kind": "circle", "cx": 0.0, "cy": 0.0, "diameter": 0.004}],
                },
                {
                    "id": "n6",
                    "type": "extrude",
                    "sketch": "n5",
                    "operation": "boss",
                    "end": "blind",
                    "depth": 0.012,
                    "reversed": False,
                },
            ],
            **extra,
        )

    def test_motor_zero_offset_flips_and_outward_offset_keeps(self) -> None:
        compiled = compile_sw_graph(self._motor_graph())
        ops = {op["label"]: op for op in compiled.operations}
        self.assertEqual(ops["n4"]["direction"], "positive")
        self.assertEqual(ops["n6"]["direction"], "positive")
        codes = {w["node_id"]: w["code"] for w in compiled.warnings}
        self.assertEqual(codes["n4"], "CROSSCAD_FLIPPED_FRAME_REVERSED_ALIGNED")
        self.assertEqual(codes["n6"], "CROSSCAD_OFFSET_FACE_FLIPPED_FRAME_KEPT")

        # v0.115.0 compatibility: Creo-exported IRs skip SW datum flip completely.
        creo_compiled = compile_sw_graph(
            self._motor_graph(source_cad="creo", extrude_direction_basis="sketch_frame")
        )
        creo_ops = {op["label"]: op for op in creo_compiled.operations}
        self.assertEqual(creo_ops["n4"]["direction"], "negative")
        self.assertEqual(creo_ops["n6"]["direction"], "positive")
        self.assertEqual(creo_compiled.warnings, [])

    def test_creo_execute_ir_promotes_warnings_and_forwards_summary_detail(self) -> None:
        captured: dict = {}

        async def _fake_invoke(fn, *args, **kwargs):
            captured["args"] = args
            captured["kwargs"] = kwargs
            return {
                "job_id": "j_test",
                "status": "succeeded",
                "detail": kwargs.get("_inline_detail"),
                "warnings": [{"code": "NATIVE_EXISTING_WARNING"}],
                "result": {"success": True},
            }

        with mock.patch.object(server, "invoke", side_effect=_fake_invoke):
            res = asyncio.run(
                tools_model.creo_execute_ir(
                    ir=self._motor_graph(),
                    response_detail="summary",
                    wait_seconds=10,
                )
            )

        self.assertEqual(captured["kwargs"]["response_detail"], "compact")
        self.assertEqual(captured["kwargs"]["_inline_detail"], "summary")
        self.assertEqual(res["detail"], "summary")
        top_codes = {w.get("code") for w in res.get("warnings") or []}
        self.assertIn("NATIVE_EXISTING_WARNING", top_codes)
        self.assertIn("CROSSCAD_FLIPPED_FRAME_REVERSED_ALIGNED", top_codes)
        self.assertIn("CROSSCAD_OFFSET_FACE_FLIPPED_FRAME_KEPT", top_codes)
        self.assertEqual(len(res["ir_compilation"]["preflight_warnings"]), 2)


class Bug368NestedInterferenceAndBundleWarningTests(unittest.TestCase):
    def _manifest(self, *, complete: bool) -> dict:
        return {
            "job_id": "j_bundle",
            "kind": "export",
            "model_id": "m_asm",
            "status": "succeeded",
            "revision": 3,
            "operations": [{"op": "export", "format": "native_bundle"}],
            "result": {
                "success": True,
                "native_bundle": {
                    "complete": complete,
                    "missing": 0 if complete else 2,
                    "files": 21 if complete else 19,
                    "manifest": "jobs/j_bundle/output/native_bundle/manifest.json",
                },
                "operations": [{"op": "export", "format": "native_bundle", "succeeded": True}],
            },
        }

    def test_summary_compact_and_poll_preserve_bundle_and_incomplete_warning(self) -> None:
        for complete in (True, False):
            manifest = self._manifest(complete=complete)
            summary = job_compact.summary_job(manifest)
            compact = bridge.compact_job(manifest)
            poll = bridge.poll_job(manifest)
            for view_name, view in (("summary", summary), ("compact", compact), ("poll", poll)):
                with self.subTest(view=view_name, complete=complete):
                    bundle = view["result"]["native_bundle"]
                    self.assertEqual(bundle["complete"], complete)
                    self.assertIn("manifest", bundle)
                    if complete:
                        self.assertNotIn("warning", view)
                    else:
                        self.assertIn("INCOMPLETE", view["warning"])

        stripped = bridge.compact_job(self._manifest(complete=True), sections=[])
        self.assertEqual(stripped["result"]["native_bundle"]["complete"], True)

    def test_two_and_three_level_nested_paths_resolve_leaf_and_fallback_loader(self) -> None:
        aliases = {
            "n39": {
                "op": "assemble_component",
                "feature_id": 121,
                "source_model_id": "sub_tyre_motor",
                "source_revision": 2,
                "component_aliases": {
                    "n1": {
                        "op": "assemble_component",
                        "feature_id": 40,
                        "source_model_id": "part_motor",
                        "source_revision": 5,
                    }
                },
            },
            "n50": {
                "op": "assemble_component",
                "feature_id": 200,
                "source_model_id": "sub_level2",
                "source_revision": 1,
            },
        }
        registry = {
            "sub_level2": {
                "model_id": "sub_level2",
                "aliases": {
                    "child_a": {
                        "op": "assemble_component",
                        "feature_id": 210,
                        "source_model_id": "sub_level3",
                        "source_revision": 3,
                    }
                },
            },
            "sub_level3": {
                "model_id": "sub_level3",
                "aliases": {
                    "leaf_pin": {
                        "op": "assemble_component",
                        "feature_id": 220,
                        "source_model_id": "part_pin",
                        "source_revision": 4,
                    }
                },
            },
        }
        raw = [
            {
                "part_1": {"component_path": [121, 40], "model_name": "c_5083a789_0001"},
                "part_2": {"component_path": [200, 210, 220], "model_name": "c_deep_0002"},
            }
        ]
        decorated = component_identity.decorate_interference_parts(
            {"model_id": "rover"},
            raw,
            aliases=aliases,
            model_loader=registry.get,
        )
        p1 = decorated[0]["part_1"]
        self.assertIsNone(p1["label"])
        self.assertEqual(p1["label_state"], "nested_path")
        self.assertEqual(p1["top_component_label"], "n39")
        self.assertEqual(p1["top_source_model_id"], "sub_tyre_motor")
        self.assertEqual(p1["nested_label_path"], "n39/n1")
        self.assertEqual(p1["leaf_component_label"], "n1")
        self.assertEqual(p1["leaf_source_model_id"], "part_motor")
        self.assertEqual(p1["leaf_source_revision"], 5)
        self.assertEqual(p1["model_name"], "c_5083a789_0001")

        p2 = decorated[0]["part_2"]
        self.assertIsNone(p2["label"])
        self.assertEqual(p2["nested_label_path"], "n50/child_a/leaf_pin")
        self.assertEqual(p2["leaf_component_label"], "leaf_pin")
        self.assertEqual(p2["leaf_source_model_id"], "part_pin")
        self.assertEqual(p2["leaf_source_revision"], 4)

    def test_missing_subassembly_record_degrades_gracefully_to_none(self) -> None:
        aliases = {
            "n50": {
                "op": "assemble_component",
                "feature_id": 200,
                "source_model_id": "missing_sub",
                "source_revision": 1,
            }
        }
        decorated = component_identity.decorate_interference_parts(
            {"model_id": "rover"},
            [{"part_1": {"component_path": [200, 999], "model_name": "c_x"}}],
            aliases=aliases,
            model_loader=lambda _mid: None,
        )
        p1 = decorated[0]["part_1"]
        self.assertIsNone(p1["label"])
        self.assertEqual(p1["top_component_label"], "n50")
        self.assertIsNone(p1["nested_label_path"])
        self.assertIsNone(p1["leaf_component_label"])
        self.assertIsNone(p1["leaf_source_model_id"])
        self.assertIsNone(p1["leaf_source_revision"])


class Feat254DatumFrameInferenceAndHintsTests(unittest.TestCase):
    def _missing_frame_pipe(self) -> dict:
        return _wrap(
            [
                {
                    "id": "sk1",
                    "type": "sketch",
                    "ref": {"datum": "front", "offset": 0.005},
                    "profile": [
                        {"kind": "circle", "cx": 0.0, "cy": 0.0, "diameter": 0.016},
                        {"kind": "circle", "cx": 0.0, "cy": 0.0, "diameter": 0.012},
                    ],
                },
                {
                    "id": "ex1",
                    "type": "extrude",
                    "sketch": "sk1",
                    "operation": "boss",
                    "end": "blind",
                    "depth": 0.02,
                },
            ]
        )

    def test_default_strict_rejects_and_opt_in_infers_canonical_frames(self) -> None:
        pipe = self._missing_frame_pipe()
        with self.assertRaises(CrossCADCompilationError) as ctx:
            compile_sw_graph(pipe)
        self.assertEqual(ctx.exception.errors[0]["code"], "MISSING_SKETCH_FRAME")

        compiled = compile_sw_graph(pipe, infer_missing_datum_frames=True)
        inferred_warns = [
            w for w in compiled.warnings if w["code"] == "CROSSCAD_SKETCH_FRAME_INFERRED"
        ]
        self.assertEqual(len(inferred_warns), 1)
        sk_op = next(op for op in compiled.operations if op["op"] == "sketch")
        self.assertEqual(sk_op["plane"]["origin"], [0.0, 0.0, 5.0])
        self.assertEqual(sk_op["plane"]["u_axis"], [1.0, 0.0, 0.0])
        self.assertEqual(sk_op["plane"]["v_axis"], [0.0, 1.0, 0.0])

        face_only = _wrap(
            [
                {
                    "id": "sk_face",
                    "type": "sketch",
                    "ref": {"face": {"kind": "plane", "near": [0.01, 0.01, 0.0]}},
                    "profile": [{"kind": "circle", "cx": 0.0, "cy": 0.0, "diameter": 0.01}],
                }
            ]
        )
        with self.assertRaises(CrossCADCompilationError) as ctx2:
            compile_sw_graph(face_only, infer_missing_datum_frames=True)
        self.assertEqual(ctx2.exception.errors[0]["code"], "MISSING_SKETCH_FRAME")

    def test_assembly_mate_gap_hint_removes_internal_m4_label(self) -> None:
        asm = _wrap(
            [
                {
                    "id": "c1",
                    "type": "component",
                    "source": {"path": "a.graph.json"},
                    "transform": [1, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0, 1],
                },
                {
                    "id": "m1",
                    "type": "mate",
                    "mate_type": "concentric",
                    "sides": [{"component": "c1", "anchor": {"kind": "origin"}}],
                },
            ]
        )
        report = validate_profile(asm)
        mate_gaps = [g for g in report.gaps if g["code"] == "GAP_DEFERRED_ASSEMBLY_MATE"]
        self.assertEqual(len(mate_gaps), 1)
        self.assertNotIn("M4", mate_gaps[0]["hint"])
        self.assertIn("creo_execute_plan", mate_gaps[0]["hint"])


class Feat255HelixReverseAndCustomProfileSweepTests(unittest.TestCase):
    def _tyre_like_helix_sweep(
        self,
        *,
        prof_origin: list[float] | None = None,
        prof_xdir: list[float] | None = None,
        prof_ydir: list[float] | None = None,
    ) -> dict:
        origin = prof_origin if prof_origin is not None else [0.0, 0.0, 0.0125]
        xdir = prof_xdir if prof_xdir is not None else [1.0, 0.0, 0.0]
        ydir = prof_ydir if prof_ydir is not None else [0.0, 1.0, 0.0]
        return _wrap(
            [
                {
                    "id": "n8",
                    "type": "sketch",
                    "ref": {"datum": "front", "offset": 0.0125},
                    "frame": {
                        "origin": [0.0, 0.0, 0.0125],
                        "xdir": [1.0, 0.0, 0.0],
                        "ydir": [0.0, 1.0, 0.0],
                    },
                    "profile": [{"kind": "circle", "diameter": 0.048, "cx": 0.0, "cy": 0.0}],
                },
                {
                    "id": "n9",
                    "type": "helix",
                    "sketch": "n8",
                    "defined_by": "height_and_pitch",
                    "pitch": 0.1,
                    "revolutions": 0.125,
                    "height": 0.0125,
                    "start_angle": 2.35619449,
                    "clockwise": True,
                    "reverse": True,
                },
                {
                    "id": "n10",
                    "type": "sketch",
                    "ref": {"datum": "front", "offset": 0.0125},
                    "frame": {"origin": origin, "xdir": xdir, "ydir": ydir},
                    "profile": [
                        {"kind": "line", "x1": -0.0175, "y1": 0.0145, "x2": -0.0145, "y2": 0.0175},
                        {"kind": "line", "x1": -0.0145, "y1": 0.0175, "x2": -0.0165, "y2": 0.0195},
                        {"kind": "line", "x1": -0.0165, "y1": 0.0195, "x2": -0.0195, "y2": 0.0165},
                        {"kind": "line", "x1": -0.0195, "y1": 0.0165, "x2": -0.0175, "y2": 0.0145},
                    ],
                },
                {
                    "id": "n11",
                    "type": "sweep",
                    "sketch": "n10",
                    "path": "n9",
                    "operation": "boss",
                    "merge_result": True,
                },
            ]
        )

    def test_helix_reverse_and_custom_planar_sketch_compile_to_helical_sweep(self) -> None:
        compiled = compile_sw_graph(self._tyre_like_helix_sweep())
        curve_op = next(op for op in compiled.operations if op["label"] == "n9")
        self.assertAlmostEqual(curve_op["points"][0][0], -24.0 * math.sqrt(0.5), places=3)
        self.assertAlmostEqual(curve_op["points"][0][1], 24.0 * math.sqrt(0.5), places=3)
        self.assertAlmostEqual(curve_op["points"][0][2], 12.5, places=3)
        self.assertAlmostEqual(curve_op["points"][-1][0], 0.0, places=3)
        self.assertAlmostEqual(curve_op["points"][-1][1], 24.0, places=3)
        self.assertAlmostEqual(curve_op["points"][-1][2], 0.0, places=3)

        hs = next(op for op in compiled.raw_operations if op["op"] == "helical_sweep")
        self.assertEqual(hs["axis"], [0.0, 0.0, -1.0])
        self.assertAlmostEqual(hs["start_angle_deg"], -135.0, places=3)
        self.assertEqual(hs["handedness"], "right")
        self.assertEqual(hs["frame_mode"], "constant_normal_follow_axis")
        self.assertEqual(
            hs["profile_frame"], {"u_axis": [1.0, 0.0, 0.0], "v_axis": [0.0, 1.0, 0.0]}
        )
        self.assertEqual(len(hs["profile"]), 4)
        self.assertAlmostEqual(
            hs["profile"][0]["start"][0], -17.5 + 24.0 * math.sqrt(0.5), places=3
        )
        self.assertAlmostEqual(hs["profile"][0]["start"][1], 14.5 - 24.0 * math.sqrt(0.5), places=3)

    def test_helix_sweep_off_plane_or_non_parallel_sketch_fails_closed(self) -> None:
        with self.assertRaises(CrossCADCompilationError) as ctx_off:
            compile_sw_graph(self._tyre_like_helix_sweep(prof_origin=[0.0, 0.0, 0.02]))
        self.assertEqual(ctx_off.exception.gaps[0]["code"], "GAP_EXT_PRECONDITION_FAILED")

        with self.assertRaises(CrossCADCompilationError) as ctx_rot:
            compile_sw_graph(
                self._tyre_like_helix_sweep(prof_xdir=[1.0, 0.0, 0.0], prof_ydir=[0.0, 0.0, 1.0])
            )
        self.assertEqual(ctx_rot.exception.gaps[0]["code"], "GAP_EXT_PRECONDITION_FAILED")


class Feat256SkillDocsV0116Tests(unittest.TestCase):
    def test_skill_and_capability_docs_reference_v0116_updates(self) -> None:
        root = Path(__file__).resolve().parents[2]
        skill_text = (root / ".agents/skills/creo-modeling/SKILL.md").read_text(encoding="utf-8")
        self.assertIn("0.116.0", skill_text)
        crosscad_text = (
            root / ".agents/skills/creo-modeling/references/crosscad_interop.md"
        ).read_text(encoding="utf-8")
        for token in (
            "0.116.0",
            "BUG-366",
            "BUG-367",
            "CROSSCAD_OFFSET_FACE_FLIPPED_FRAME_KEPT",
            "infer_missing_datum_frames",
        ):
            self.assertIn(token, crosscad_text)
        job_text = (root / ".agents/skills/creo-modeling/references/job_results.md").read_text(
            encoding="utf-8"
        )
        self.assertIn("BUG-368", job_text)


if __name__ == "__main__":
    unittest.main()
