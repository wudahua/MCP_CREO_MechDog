"""Unit regression tests for v0.115.0 excavator undercarriage IR feedback fixes.

Covers:
- BUG-362: solid revolve injects centerline into compiled.raw_operations and promotes
  collinear construction line in-place
- BUG-363: FEAT-247 flipped-frame reversed alignment skips Creo-sourced IRs
  (explicit source_cad, extrude_direction_basis, and sibling baseline/manifest)
  while preserving SolidWorks behavior
- BUG-364: export_ir_source exports through_all_both, asymmetric blind depth2,
  and single-sided through_all reversed; compiler supports both_sides alias
- BUG-365: export_ir_source infers propagate_tangent from instr_types and groups
  same-radius/same-propagation sets within one PRO_FEAT_ROUND; compiler emits
  explicit propagate="single" when propagate_tangent is False
- FEAT-250: pure assembly IR yields one concise GAP with creo_new_assembly hint
- FEAT-251: summary_job surfaces native_bundle + incomplete warning; compact_sections
  protects native_bundle
- FEAT-252: compact/summary creo_execute_ir truncates >20-node ir_compilation maps;
  poll_job omits step_verifications by default unless selected
- FEAT-253: creo-modeling skill docs aligned with v0.115.0
"""

from __future__ import annotations

import asyncio
import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

import bridge
from creo_mechdog import compact_sections, crosscad, server
from creo_mechdog.crosscad import compile_sw_graph
from creo_mechdog.crosscad.compiler import CrossCADCompilationError
from creo_mechdog.crosscad.exporter import normalize_creo_ir_source


def _wrap(nodes: list[dict], **extra) -> dict:
    doc = {
        "schema_version": "crosscad-ir/1.0",
        "units": "meters",
        "nodes": nodes,
    }
    doc.update(extra)
    return doc


def _square_sketch(node_id: str, datum: str = "front", ydir: list[float] | None = None) -> dict:
    return {
        "id": node_id,
        "type": "sketch",
        "ref": {"datum": datum, "offset": 0.0},
        "frame": {
            "origin": [0.0, 0.0, 0.0],
            "xdir": [1.0, 0.0, 0.0],
            "ydir": ydir if ydir is not None else [0.0, 1.0, 0.0],
        },
        "profile": [
            {"kind": "line", "x1": 0.0, "y1": 0.0, "x2": 0.02, "y2": 0.0},
            {"kind": "line", "x1": 0.02, "y1": 0.0, "x2": 0.02, "y2": 0.02},
            {"kind": "line", "x1": 0.02, "y1": 0.02, "x2": 0.0, "y2": 0.02},
            {"kind": "line", "x1": 0.0, "y1": 0.02, "x2": 0.0, "y2": 0.0},
        ],
    }


class Bug362RevolveCenterlineTests(unittest.TestCase):
    def test_crosscad_revolve_writes_centerline_entity(self) -> None:
        doc = _wrap(
            [
                {
                    "id": "sk_rev",
                    "type": "sketch",
                    "ref": {"datum": "front", "offset": 0.0},
                    "frame": {
                        "origin": [0.0, 0.0, 0.0],
                        "xdir": [1.0, 0.0, 0.0],
                        "ydir": [0.0, 1.0, 0.0],
                    },
                    "profile": [
                        {"kind": "line", "x1": 0.01, "y1": 0.0, "x2": 0.02, "y2": 0.0},
                        {"kind": "line", "x1": 0.02, "y1": 0.0, "x2": 0.02, "y2": 0.03},
                        {"kind": "line", "x1": 0.02, "y1": 0.03, "x2": 0.01, "y2": 0.03},
                        {"kind": "line", "x1": 0.01, "y1": 0.03, "x2": 0.01, "y2": 0.0},
                        {
                            "kind": "line",
                            "x1": 0.0,
                            "y1": -0.01,
                            "x2": 0.0,
                            "y2": 0.04,
                            "construction": True,
                        },
                    ],
                },
                {
                    "id": "rev1",
                    "type": "revolve",
                    "sketch": "sk_rev",
                    "operation": "boss",
                    "axis": {"x1": 0.0, "y1": -0.01, "x2": 0.0, "y2": 0.04},
                    "angle": 6.283185307179586,
                },
            ]
        )
        compiled = compile_sw_graph(doc)
        sk_raw = next(op for op in compiled.raw_operations if op["op"] == "sketch")
        centerlines = [e for e in sk_raw["entities"] if e.get("type") == "centerline"]
        self.assertEqual(len(centerlines), 1)
        # Collinear construction line should be promoted in-place, not duplicated.
        construction_lines = [
            e
            for e in sk_raw["entities"]
            if e.get("type") == "line" and e.get("construction") is True
        ]
        self.assertEqual(construction_lines, [])
        self.assertEqual(centerlines[0]["start"], [0.0, -10.0])
        self.assertEqual(centerlines[0]["end"], [0.0, 40.0])


class Bug363SourceCadFlippedFrameTests(unittest.TestCase):
    def test_crosscad_creo_source_no_flipped_frame_override(self) -> None:
        base_nodes = [
            _square_sketch("sk1", datum="front", ydir=[0.0, -1.0, 0.0]),
            {
                "id": "ext1",
                "type": "extrude",
                "sketch": "sk1",
                "operation": "boss",
                "depth": 0.01,
                "reversed": False,
            },
        ]
        # Explicit source_cad="creo" -> must NOT flip reversed=False.
        res_creo = compile_sw_graph(_wrap(base_nodes, source_cad="creo"))
        ext_creo = next(op for op in res_creo.operations if op["op"] == "extrude")
        self.assertEqual(ext_creo["direction"], "positive")
        self.assertFalse(
            any(
                w.get("code") == "CROSSCAD_FLIPPED_FRAME_REVERSED_ALIGNED"
                for w in res_creo.warnings
            )
        )

        # Explicit extrude_direction_basis="sketch_frame" -> must NOT flip.
        res_basis = compile_sw_graph(_wrap(base_nodes, extrude_direction_basis="sketch_frame"))
        ext_basis = next(op for op in res_basis.operations if op["op"] == "extrude")
        self.assertEqual(ext_basis["direction"], "positive")

        # Omitted source_cad (SW default) -> still flips and emits warning.
        res_sw = compile_sw_graph(_wrap(base_nodes))
        ext_sw = next(op for op in res_sw.operations if op["op"] == "extrude")
        self.assertEqual(ext_sw["direction"], "negative")
        self.assertTrue(
            any(w.get("code") == "CROSSCAD_FLIPPED_FRAME_REVERSED_ALIGNED" for w in res_sw.warnings)
        )

        # Sibling baseline/manifest auto-detection through load_ir_document + creo_execute_ir.
        with tempfile.TemporaryDirectory() as tmp:
            pkg = Path(tmp)
            parts = pkg / "parts"
            parts.mkdir()
            ir_path = parts / "idler.ir.json"
            ir_path.write_text(json.dumps(_wrap(base_nodes)), encoding="utf-8")
            (parts / "idler.baseline.json").write_text(
                json.dumps({"source_cad": "creo"}), encoding="utf-8"
            )
            _graph, rec = crosscad.load_ir_document(ir_path)
            self.assertEqual(rec.get("source_cad"), "creo")

            with (
                mock.patch.object(server.startup, "require_ready", return_value=None),
                mock.patch.object(
                    server.general,
                    "submit",
                    return_value={"job_id": "j1", "model_id": "m1", "status": "queued"},
                ) as mock_submit,
            ):
                asyncio.run(server.creo_execute_ir(ir_file=str(ir_path)))
            submitted_ops = mock_submit.call_args[0][0]
            ext_sub = next(op for op in submitted_ops if op["op"] == "extrude")
            self.assertEqual(ext_sub["direction"], "positive")

            # Also verify manifest.json fallback when baseline lacks source_cad.
            (parts / "idler.baseline.json").unlink()
            (pkg / "manifest.json").write_text(
                json.dumps({"package_schema": "crosscad-package/1", "source_cad": "creo"}),
                encoding="utf-8",
            )
            _graph2, rec2 = crosscad.load_ir_document(ir_path)
            self.assertEqual(rec2.get("source_cad"), "creo")


class Bug364ExporterBothSidesAndDepth2Tests(unittest.TestCase):
    def _base_source(self, features: list[dict]) -> dict:
        return {
            "source_cad": "creo",
            "features": features,
            "baseline": {"volume_mm3": 1000.0},
        }

    def _rect_section(self) -> dict:
        return {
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
        }

    def test_export_ir_source_both_sides_and_depth2(self) -> None:
        features = [
            {
                "id": 10,
                "name": "EXT_BOTH_THRU",
                "type_name": "PRO_FEAT_CUT",
                "std_direction": 1,
                "section": self._rect_section(),
                "extrude": {
                    "is_cut": True,
                    "is_surface": False,
                    "depth_to_type": 1 << 20,  # PRO_EXT_DEPTH_TO_ALL
                    "depth_from_type": 1 << 9,  # PRO_EXT_DEPTH_FROM_ALL
                },
            },
            {
                "id": 20,
                "name": "EXT_SINGLE_THRU_NEG",
                "type_name": "PRO_FEAT_CUT",
                "std_direction": 1,
                "section": self._rect_section(),
                "extrude": {
                    "is_cut": True,
                    "is_surface": False,
                    "depth_to_type": 1 << 20,  # PRO_EXT_DEPTH_TO_ALL
                    "depth_from_type": 1 << 12,  # PRO_EXT_DEPTH_FROM_NONE
                    "world_extent_along_zdir_mm": {"min_mm": -50.0, "max_mm": 0.0},
                },
            },
            {
                "id": 30,
                "name": "EXT_ASYM_BLIND",
                "type_name": "PRO_FEAT_PROTRUSION",
                "std_direction": 1,
                "section": self._rect_section(),
                "extrude": {
                    "is_cut": False,
                    "is_surface": False,
                    "depth_to_type": 1 << 17,
                    "depth_to_value_mm": 2667.5,
                    "depth_from_type": 1 << 7,  # PRO_EXT_DEPTH_FROM_BLIND
                    "depth_from_value_mm": 2467.5,
                    "world_extent_along_zdir_mm": {"min_mm": -2667.5, "max_mm": 2467.5},
                },
            },
        ]
        exported = normalize_creo_ir_source(self._base_source(features))
        self.assertEqual(exported.graph.get("source_cad"), "creo")
        self.assertEqual(exported.graph.get("extrude_direction_basis"), "sketch_frame")
        exts = [n for n in exported.graph["nodes"] if n["type"] == "extrude"]
        self.assertEqual(len(exts), 3)
        self.assertEqual(exts[0]["end"], "through_all_both")
        self.assertNotIn("reversed", exts[0])
        self.assertEqual(exts[1]["end"], "through_all")
        self.assertIs(exts[1]["reversed"], True)
        self.assertEqual(exts[2]["end"], "blind")
        self.assertAlmostEqual(exts[2]["depth"], 2.6675, places=9)
        self.assertAlmostEqual(exts[2]["depth2"], 2.4675, places=9)
        self.assertIs(exts[2]["reversed"], True)

        # Compiler supports both_sides=True alias on through_all cuts.
        doc = _wrap(
            [
                _square_sketch("sk1"),
                {
                    "id": "cut_both",
                    "type": "extrude",
                    "sketch": "sk1",
                    "operation": "cut",
                    "end": "through_all",
                    "both_sides": True,
                },
            ]
        )
        compiled = compile_sw_graph(doc)
        cut_op = next(op for op in compiled.operations if op["op"] == "extrude")
        self.assertEqual(cut_op["depth_type"], "through_all")
        self.assertEqual(cut_op["direction"], "symmetric")


class Bug365ExporterRoundGroupingAndPropagateTests(unittest.TestCase):
    def test_export_ir_source_round_propagate_and_grouping(self) -> None:
        src = {
            "source_cad": "creo",
            "features": [
                {
                    "id": 100,
                    "name": "RND_MULTI",
                    "type_name": "PRO_FEAT_ROUND",
                    "round": {
                        "sets": [
                            {
                                "set_index": 0,
                                "radii_or_legs_mm": [5.0],
                                "instr_types": [101],  # PRO_CURVCOLL_ADD_ONE_INSTR
                                "edges": [{"geometry": "line", "near_mm": [10.0, 0.0, 0.0]}],
                            },
                            {
                                "set_index": 1,
                                "radii_or_legs_mm": [5.0],
                                "instr_types": [101],
                                "edges": [
                                    {"geometry": "line", "near_mm": [10.0, 0.0, 0.0]},
                                    {"geometry": "line", "near_mm": [20.0, 0.0, 0.0]},
                                ],
                            },
                            {
                                "set_index": 2,
                                "radii_or_legs_mm": [5.0],
                                "instr_types": [102],  # PRO_CURVCOLL_TAN_INSTR
                                "edges": [{"geometry": "line", "near_mm": [30.0, 0.0, 0.0]}],
                            },
                            {
                                "set_index": 3,
                                "radii_or_legs_mm": [8.0],
                                # Legacy set without instr_types -> defaults True.
                                "edges": [{"geometry": "line", "near_mm": [40.0, 0.0, 0.0]}],
                            },
                        ]
                    },
                }
            ],
            "baseline": {"volume_mm3": 1000.0},
        }
        exported = normalize_creo_ir_source(src)
        fillets = [n for n in exported.graph["nodes"] if n["type"] == "fillet"]
        self.assertEqual(len(fillets), 3)
        self.assertIs(fillets[0]["propagate_tangent"], False)
        self.assertEqual(len(fillets[0]["edges"]), 2)
        self.assertIs(fillets[1]["propagate_tangent"], True)
        self.assertIs(fillets[2]["propagate_tangent"], True)

        # Compiler emits explicit propagate="single" when propagate_tangent is False.
        compiled = compile_sw_graph(_wrap([fillets[0]]))
        self.assertEqual(compiled.operations[0]["propagate"], "single")
        compiled_chain = compile_sw_graph(_wrap([fillets[1]]))
        self.assertEqual(compiled_chain.operations[0]["propagate"], "chain")


class Feat250And251Tests(unittest.TestCase):
    def test_execute_ir_assembly_hint_and_summary_bundle_path(self) -> None:
        nodes = [
            {
                "id": f"c{i}",
                "type": "component",
                "source": {"path": f"p{i}.ir.json"},
                "transform": [1, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0, 1],
            }
            for i in range(1, 80)
        ]
        with self.assertRaises(CrossCADCompilationError) as ctx:
            compile_sw_graph(_wrap(nodes))
        self.assertEqual(ctx.exception.code, "CROSSCAD_GAP_REJECTED")
        self.assertEqual(len(ctx.exception.gaps), 1)
        gap = ctx.exception.gaps[0]
        self.assertEqual(gap["code"], "GAP_UNSUPPORTED_NODE_V1")
        self.assertEqual(gap["assembly_node_counts"], {"component": 79, "mate": 0})
        self.assertIn("creo_new_assembly", gap["hint"])
        self.assertIn("assemble_component", gap["hint"])

        # FEAT-251: summary_job surfaces native_bundle and incomplete warning.
        with tempfile.TemporaryDirectory() as tmp:
            jobs = Path(tmp) / "jobs"
            jid = "d" * 32
            (jobs / jid).mkdir(parents=True)
            manifest = {
                "job_id": jid,
                "kind": "generic",
                "model_id": "e" * 32,
                "status": "succeeded",
                "revision": 2,
                "created_at": datetime.now(timezone.utc).isoformat(),
                "finished_at": datetime.now(timezone.utc).isoformat(),
                "result": {
                    "success": True,
                    "native_bundle": {
                        "complete": False,
                        "missing": 2,
                        "files": 4,
                        "manifest": "D:/tmp/bundle/manifest.json",
                    },
                },
            }
            bridge.write_json(jobs / jid / "job.json", manifest)
            with mock.patch.object(bridge, "JOBS", jobs):
                summary = bridge.get_job(jid, detail="summary")
            self.assertIn("native_bundle", summary["result"])
            self.assertFalse(summary["result"]["native_bundle"]["complete"])
            self.assertIn("warning", summary)
            self.assertIn("missing=2", summary["warning"])
            self.assertIn("native_bundle", compact_sections.PROTECTED_RESULT_KEYS)


class Feat252CompactQueuedIrAndPollCapTests(unittest.TestCase):
    def test_compact_queued_ir_and_poll_terminal_size_cap(self) -> None:
        # Build a 22-node IR (11 sketch + 11 extrude) to exceed the 20-node compact threshold.
        nodes: list[dict] = []
        for i in range(11):
            sk = _square_sketch(f"sk{i}")
            nodes.append(sk)
            nodes.append(
                {
                    "id": f"ext{i}",
                    "type": "extrude",
                    "sketch": f"sk{i}",
                    "operation": "boss",
                    "depth": 0.01,
                    "reversed": False,
                }
            )
        doc = _wrap(nodes, source_cad="creo")
        with (
            mock.patch.object(server.startup, "require_ready", return_value=None),
            mock.patch.object(
                server.general,
                "submit",
                side_effect=lambda *a, **kw: {
                    "job_id": "job_big",
                    "model_id": "m_big",
                    "status": "running",
                },
            ),
        ):
            compact_res = asyncio.run(server.creo_execute_ir(doc, response_detail="compact"))
            full_res = asyncio.run(server.creo_execute_ir(doc, response_detail="full"))
        comp_meta = compact_res["ir_compilation"]
        self.assertTrue(comp_meta.get("node_to_labels_truncated"))
        self.assertEqual(comp_meta.get("node_to_labels_count"), 22)
        self.assertNotIn("node_to_labels", comp_meta)
        self.assertTrue(comp_meta.get("compatibility_truncated"))
        self.assertIn("compatibility_summary", comp_meta)
        self.assertNotIn("compatibility", comp_meta)
        self.assertIn("node_to_labels", full_res["ir_compilation"])
        self.assertIn("compatibility", full_res["ir_compilation"])

        # poll_job omits step_verifications by default, keeps it when explicitly selected.
        with tempfile.TemporaryDirectory() as tmp:
            jobs = Path(tmp) / "jobs"
            jid = "f" * 32
            (jobs / jid).mkdir(parents=True)
            manifest = {
                "job_id": jid,
                "kind": "generic",
                "model_id": "m" * 32,
                "status": "succeeded",
                "revision": 3,
                "created_at": datetime.now(timezone.utc).isoformat(),
                "finished_at": datetime.now(timezone.utc).isoformat(),
                "result": {
                    "success": True,
                    "step_verifications": [{"step": i, "ok": True} for i in range(15)],
                    "inspection_summary": {"volume_mm3": 100.0},
                },
            }
            bridge.write_json(jobs / jid / "job.json", manifest)
            with mock.patch.object(bridge, "JOBS", jobs):
                poll_default = bridge.get_job(jid, detail="poll")
                poll_selected = bridge.get_job(jid, detail="poll", sections=["step_verifications"])
                compact_default = bridge.get_job(jid, detail="compact")
            self.assertNotIn("step_verifications", poll_default["result"])
            self.assertTrue(poll_default["result"]["step_verifications_omitted"])
            self.assertEqual(poll_default["result"]["step_verifications_count"], 15)
            self.assertEqual(len(poll_selected["result"]["step_verifications"]), 15)
            self.assertEqual(len(compact_default["result"]["step_verifications"]), 15)


class Feat253SkillDocsTests(unittest.TestCase):
    def test_skill_docs_reference_v0115_updates(self) -> None:
        root = Path(__file__).resolve().parents[2]
        skill_text = (root / ".agents/skills/creo-modeling/SKILL.md").read_text(encoding="utf-8")
        self.assertIn("0.115.0", skill_text)
        crosscad_text = (
            root / ".agents/skills/creo-modeling/references/crosscad_interop.md"
        ).read_text(encoding="utf-8")
        self.assertIn("0.115.0", crosscad_text)
        self.assertIn("BUG-363", crosscad_text)
        self.assertIn("BUG-362", crosscad_text)
        round_text = (root / ".agents/skills/creo-modeling/references/round.md").read_text(
            encoding="utf-8"
        )
        self.assertIn("BUG-365", round_text)
        job_text = (root / ".agents/skills/creo-modeling/references/job_results.md").read_text(
            encoding="utf-8"
        )
        self.assertIn("FEAT-251", job_text)
        self.assertIn("FEAT-252", job_text)


if __name__ == "__main__":
    unittest.main()
