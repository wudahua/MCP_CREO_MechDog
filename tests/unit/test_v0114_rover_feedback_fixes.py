"""Unit tests for v0.114.0 Mars rover feedback fixes.

Covers:
- BUG-359: recursive native_bundle closure via component_aliases + summary surfacing
- BUG-360: cross-job helical_sweep _c0.._cN / _s0.._sN expansion in expand_helical_sweep_ops
- BUG-361: validate_baseline compact hint + rollback_status feature/body count guidance
- FEAT-247: coplanar multi-segment sketch_3d lowering + sweep + flipped-frame reversed warning
- FEAT-248: creo_capabilities exact sketch entity compact response (arc, b_spline)
- FEAT-249: creo-modeling skill files aligned with 0.114.0 changes
"""

from __future__ import annotations

import asyncio
import json
import math
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from creo_mechdog import assembly_bundle, rollback_status, server
from creo_mechdog.crosscad import compile_sw_graph
from creo_mechdog.crosscad.compiler import CrossCADCompilationError
from creo_mechdog.reconciliation_parts.model import validate_baseline
from creo_mechdog.sketch_primitives import expand_helical_sweep_ops


def _wrap(nodes: list[dict], **extra) -> dict:
    doc = {
        "schema_version": "crosscad-ir/1.1",
        "units": "meters",
        "nodes": nodes,
    }
    doc.update(extra)
    return doc


class Bug359AssemblyBundleRecursiveTests(unittest.TestCase):
    def _write_snap(self, directory: Path, name: str, data: bytes = b"cad") -> Path:
        path = directory / name
        path.write_bytes(data)
        return path

    def test_two_and_three_level_nested_subassemblies_complete_and_deduped(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "src"
            out = Path(tmp) / "out"
            src.mkdir()
            out.mkdir()
            root = self._write_snap(src, "rover_main.asm.2", b"root")
            self._write_snap(src, "c_sub1.asm.1", b"sub1")
            self._write_snap(src, "c_sub2.asm.1", b"sub2")
            self._write_snap(src, "c_leaf_shared.prt.1", b"leaf_shared")
            self._write_snap(src, "c_leaf_deep.prt.1", b"leaf_deep")

            model = {
                "model_type": "assembly",
                "part_file": str(root),
                "aliases": {
                    "cmp_sub1": {
                        "op": "assemble_component",
                        "feature_id": 10,
                        "snapshot_name": "c_sub1",
                        "source_model_type": "assembly",
                        "component_aliases": {
                            "sub1_leaf": {
                                "op": "assemble_component",
                                "feature_id": 101,
                                "snapshot_name": "c_leaf_shared",
                                "source_model_type": "part",
                            },
                            "sub1_nested": {
                                "op": "assemble_component",
                                "feature_id": 102,
                                "snapshot_name": "c_sub2",
                                "source_model_type": "assembly",
                                "component_aliases": {
                                    "sub2_deep": {
                                        "op": "assemble_component",
                                        "feature_id": 201,
                                        "snapshot_name": "c_leaf_deep",
                                        "source_model_type": "part",
                                    }
                                },
                            },
                        },
                    },
                    "cmp_shared": {
                        "op": "assemble_component",
                        "feature_id": 20,
                        "snapshot_name": "c_leaf_shared",
                        "source_model_type": "part",
                    },
                },
            }
            inspection = {
                "components": [
                    {"feature_id": 10, "model_type": "assembly"},
                    {"feature_id": 20, "model_type": "part"},
                ]
            }
            result = assembly_bundle.create_bundle(model, inspection, out, src)
            self.assertTrue(result["complete"])
            self.assertEqual(result["missing"], 0)
            self.assertEqual(result["files"], 5)
            manifest = json.loads(Path(result["manifest"]).read_text(encoding="utf-8"))
            copied_paths = sorted(item["path"] for item in manifest["files"])
            self.assertEqual(
                copied_paths,
                [
                    "c_leaf_deep.prt",
                    "c_leaf_shared.prt",
                    "c_sub1.asm",
                    "c_sub2.asm",
                    "rover_main.asm",
                ],
            )

    def test_missing_nested_child_file_marks_bundle_incomplete(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "src"
            out = Path(tmp) / "out"
            src.mkdir()
            out.mkdir()
            root = self._write_snap(src, "rover_main.asm.1", b"root")
            self._write_snap(src, "c_sub1.asm.1", b"sub1")
            # Intentionally omit c_missing.prt.1

            model = {
                "model_type": "assembly",
                "part_file": str(root),
                "aliases": {
                    "cmp_sub1": {
                        "op": "assemble_component",
                        "feature_id": 10,
                        "snapshot_name": "c_sub1",
                        "source_model_type": "assembly",
                        "component_aliases": {
                            "sub1_missing": {
                                "op": "assemble_component",
                                "feature_id": 101,
                                "snapshot_name": "c_missing",
                                "source_model_type": "part",
                            }
                        },
                    }
                },
            }
            inspection = {"components": [{"feature_id": 10, "model_type": "assembly"}]}
            result = assembly_bundle.create_bundle(model, inspection, out, src)
            self.assertFalse(result["complete"])
            self.assertEqual(result["missing"], 1)

    def test_absent_component_aliases_keeps_nested_closure_unknown(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "src"
            out = Path(tmp) / "out"
            src.mkdir()
            out.mkdir()
            root = self._write_snap(src, "rover_main.asm.1", b"root")
            self._write_snap(src, "c_sub1.asm.1", b"sub1")

            model = {
                "model_type": "assembly",
                "part_file": str(root),
                "aliases": {
                    "cmp_sub1": {
                        "op": "assemble_component",
                        "feature_id": 10,
                        "snapshot_name": "c_sub1",
                        "source_model_type": "assembly",
                    }
                },
            }
            inspection = {"components": [{"feature_id": 10, "model_type": "assembly"}]}
            result = assembly_bundle.create_bundle(model, inspection, out, src)
            self.assertFalse(result["complete"])
            manifest = json.loads(Path(result["manifest"]).read_text(encoding="utf-8"))
            self.assertTrue(
                any(
                    item.get("reason") == "nested_closure_unknown"
                    for item in manifest.get("unresolved_references", [])
                )
            )

    def test_export_model_summary_surfaces_native_bundle_and_warning(self) -> None:
        fake_payload = {
            "status": "succeeded",
            "job_id": "job_bundle_1",
            "model_id": "m_asm_1",
            "result": {
                "native_bundle": {
                    "complete": False,
                    "missing": 3,
                    "files": 18,
                    "manifest": "D:/tmp/manifest.json",
                },
                "operations": [{"op": "export", "format": "native_bundle"}],
            },
        }
        with mock.patch(
            "creo_mechdog.server_parts.tools_model_io._facade.invoke",
            new=mock.AsyncMock(return_value=fake_payload),
        ):
            res = asyncio.run(
                server.creo_export_model(
                    model_id="m_asm_1",
                    format="native_bundle",
                    response_detail="summary",
                )
            )
        self.assertIn("native_bundle", res)
        self.assertFalse(res["native_bundle"]["complete"])
        self.assertIn("warning", res)
        self.assertIn("missing=3", res["warning"])


class Bug360CrossJobHelicalSweepExpansionTests(unittest.TestCase):
    def test_cross_job_axis_pattern_and_mirror_expand_chunked_aliases(self) -> None:
        prior_aliases = {f"lug_top_c{i}": {"op": "sweep", "feature_id": 100 + i} for i in range(6)}
        prior_aliases.update(
            {f"lug_pat_s{i}": {"op": "axis_pattern", "feature_id": 200 + i} for i in range(6)}
        )
        ops = [
            {
                "op": "axis_pattern",
                "label": "lug_pat_next",
                "leader": "lug_top",
                "axis": {"kind": "datum_axis", "name": "A_1"},
                "count": 10,
                "spacing_deg": 36.0,
            },
            {
                "op": "mirror",
                "label": "lug_mir",
                "plane": {"kind": "datum_plane", "name": "RIGHT"},
                "references": [
                    {"kind": "feature", "label": "lug_top"},
                    {"kind": "feature", "label": "lug_pat"},
                ],
            },
        ]
        expanded = expand_helical_sweep_ops(ops, prior_aliases=prior_aliases)
        pat_ops = [op for op in expanded if op.get("op") == "axis_pattern"]
        self.assertEqual(len(pat_ops), 6)
        self.assertEqual([op["label"] for op in pat_ops], [f"lug_pat_next_s{i}" for i in range(6)])
        self.assertEqual([op["leader"] for op in pat_ops], [f"lug_top_c{i}" for i in range(6)])
        mir_ops = [op for op in expanded if op.get("op") == "mirror"]
        self.assertEqual(len(mir_ops), 1)
        mir_labels = [ref["label"] for ref in mir_ops[0]["references"]]
        self.assertEqual(
            mir_labels,
            [f"lug_top_c{i}" for i in range(6)] + [f"lug_pat_s{i}" for i in range(6)],
        )


class Bug361MemoryRollbackGuidanceTests(unittest.TestCase):
    def test_validate_baseline_keeps_prefix_and_adds_compact_hint(self) -> None:
        with self.assertRaises(ValueError) as ctx:
            validate_baseline({"part_file": None})
        msg = str(ctx.exception)
        self.assertTrue(
            msg.startswith(
                "model_reconciliation_required: no verified saved baseline; inspect creo_reconcile_model"
            )
        )
        self.assertIn("replace_if_exists=true", msg)
        self.assertIn("verify_mode='final_reload'", msg)

    def test_rollback_status_specific_guidance_for_feature_count_mismatch(self) -> None:
        manifest = {
            "status": "failed",
            "result": {
                "success": False,
                "rollback_succeeded": False,
                "rollback_status": "rollback_failed",
                "rollback_message": "Saved feature/body count changed (session=9, saved=4)",
            },
        }
        rollback_status.ensure_native_outcome(manifest)
        self.assertIn("recovery_guidance", manifest)
        guidance = manifest["recovery_guidance"]
        self.assertIn("verify_mode='memory'", guidance)
        self.assertIn("replace_if_exists=true", guidance)
        self.assertIn("verify_mode='final_reload'", guidance)


class Feat247CoplanarSketch3dAndFlippedFrameTests(unittest.TestCase):
    def test_elbow_45_coplanar_sketch_3d_sweep_compiles_offline(self) -> None:
        r = 0.05
        a45 = math.pi / 4.0
        a225 = math.pi / 8.0
        p0 = [0.0, 0.0, 0.0]
        p1 = [0.0, 0.06, 0.0]
        # Arc turning 45 deg toward +X around center (r, 0.06, 0)
        pm = [r * (1.0 - math.cos(a225)), 0.06 + r * math.sin(a225), 0.0]
        p2 = [r * (1.0 - math.cos(a45)), 0.06 + r * math.sin(a45), 0.0]
        p3 = [p2[0] + 0.05 * math.sin(a45), p2[1] + 0.05 * math.cos(a45), 0.0]
        doc = _wrap(
            [
                {
                    "id": "path_3d",
                    "type": "sketch_3d",
                    "profile": [
                        {
                            "kind": "line",
                            "x1": p0[0],
                            "y1": p0[1],
                            "z1": p0[2],
                            "x2": p1[0],
                            "y2": p1[1],
                            "z2": p1[2],
                        },
                        {
                            "kind": "arc_3point",
                            "x1": p1[0],
                            "y1": p1[1],
                            "z1": p1[2],
                            "xm": pm[0],
                            "ym": pm[1],
                            "zm": pm[2],
                            "x2": p2[0],
                            "y2": p2[1],
                            "z2": p2[2],
                        },
                        {
                            "kind": "line",
                            "x1": p2[0],
                            "y1": p2[1],
                            "z1": p2[2],
                            "x2": p3[0],
                            "y2": p3[1],
                            "z2": p3[2],
                        },
                    ],
                },
                {
                    "id": "pipe_sw",
                    "type": "sweep",
                    "path": "path_3d",
                    "circular_diameter": 0.02,
                },
            ]
        )
        res = compile_sw_graph(doc)
        ops = res.operations
        self.assertEqual(ops[0]["op"], "sketch")
        self.assertEqual(len(ops[0]["entities"]), 3)
        self.assertEqual(ops[0]["entities"][1]["type"], "arc")
        self.assertTrue(any(op["op"] == "sweep" for op in ops))
        self.assertTrue(any(w.get("code") == "COPLANAR_SKETCH_3D_LOWERED" for w in res.warnings))

    def test_tilted_coplanar_3d_chain_compiles(self) -> None:
        s = math.sqrt(0.5)
        doc = _wrap(
            [
                {
                    "id": "tilt_path",
                    "type": "sketch_3d",
                    "profile": [
                        {
                            "kind": "line",
                            "x1": 0.0,
                            "y1": 0.0,
                            "z1": 0.0,
                            "x2": 0.05 * s,
                            "y2": 0.05 * s,
                            "z2": 0.0,
                        },
                        {
                            "kind": "line",
                            "x1": 0.05 * s,
                            "y1": 0.05 * s,
                            "z1": 0.0,
                            "x2": 0.05 * s,
                            "y2": 0.05 * s,
                            "z2": 0.04,
                        },
                    ],
                }
            ]
        )
        res = compile_sw_graph(doc)
        self.assertEqual(res.operations[0]["op"], "sketch")
        self.assertEqual(len(res.operations[0]["entities"]), 2)

    def test_non_coplanar_3d_chain_fails_closed(self) -> None:
        doc = _wrap(
            [
                {
                    "id": "bad_3d",
                    "type": "sketch_3d",
                    "profile": [
                        {
                            "kind": "line",
                            "x1": 0.0,
                            "y1": 0.0,
                            "z1": 0.0,
                            "x2": 0.05,
                            "y2": 0.0,
                            "z2": 0.0,
                        },
                        {
                            "kind": "line",
                            "x1": 0.05,
                            "y1": 0.0,
                            "z1": 0.0,
                            "x2": 0.05,
                            "y2": 0.05,
                            "z2": 0.0,
                        },
                        {
                            "kind": "line",
                            "x1": 0.05,
                            "y1": 0.05,
                            "z1": 0.0,
                            "x2": 0.05,
                            "y2": 0.05,
                            "z2": 0.05,
                        },
                    ],
                }
            ]
        )
        with self.assertRaises(CrossCADCompilationError) as ctx:
            compile_sw_graph(doc)
        self.assertEqual(ctx.exception.gaps[0]["code"], "GAP_EXT_PRECONDITION_FAILED")

    def test_single_spatial_line_stays_curve_from_points(self) -> None:
        doc = _wrap(
            [
                {
                    "id": "line_3d",
                    "type": "sketch_3d",
                    "profile": [
                        {
                            "kind": "line",
                            "x1": 0.0,
                            "y1": 0.0,
                            "z1": 0.0,
                            "x2": 0.05,
                            "y2": 0.02,
                            "z2": 0.03,
                        }
                    ],
                }
            ]
        )
        res = compile_sw_graph(doc)
        self.assertEqual(res.operations[0]["op"], "curve_from_points")

    def test_flipped_frame_with_explicit_reversed_emits_warning(self) -> None:
        doc = _wrap(
            [
                {
                    "id": "sk1",
                    "type": "sketch",
                    "ref": {"kind": "datum_plane", "datum": "front"},
                    "frame": {
                        "origin": [0.0, 0.0, 0.0],
                        "xdir": [1.0, 0.0, 0.0],
                        "ydir": [0.0, -1.0, 0.0],
                    },
                    "profile": [
                        {"kind": "line", "x1": 0.0, "y1": 0.0, "x2": 0.02, "y2": 0.0},
                        {"kind": "line", "x1": 0.02, "y1": 0.0, "x2": 0.02, "y2": 0.02},
                        {"kind": "line", "x1": 0.02, "y1": 0.02, "x2": 0.0, "y2": 0.02},
                        {"kind": "line", "x1": 0.0, "y1": 0.02, "x2": 0.0, "y2": 0.0},
                    ],
                },
                {
                    "id": "ext1",
                    "type": "extrude",
                    "sketch": "sk1",
                    "operation": "boss",
                    "depth": 0.01,
                    "reversed": True,
                },
            ]
        )
        res = compile_sw_graph(doc)
        ext_op = next(op for op in res.operations if op["op"] == "extrude")
        self.assertEqual(ext_op["direction"], "positive")
        self.assertTrue(
            any(w.get("code") == "CROSSCAD_FLIPPED_FRAME_REVERSED_ALIGNED" for w in res.warnings)
        )


class Feat248CapabilitiesExactSketchEntityTests(unittest.TestCase):
    def test_arc_and_bspline_keyword_return_compact_exact_entity(self) -> None:
        for kw, marker in (("arc", "three_points"), ("b_spline", "periodic")):
            res = asyncio.run(server.creo_capabilities(category="sketch", keyword=kw))
            self.assertTrue(res.get("exact_match"))
            self.assertEqual(res.get("match_kind"), "sketch_entity")
            self.assertEqual(res.get("matching_sketch_entity_count"), 1)
            self.assertIn(kw, res.get("matching_sketch_entities", {}))
            self.assertEqual(res.get("matching_operation_count"), 0)
            serialized = json.dumps(res, ensure_ascii=False)
            self.assertIn(marker, serialized)


class Feat249SkillDocsTests(unittest.TestCase):
    def test_skill_docs_reference_v0114_updates(self) -> None:
        root = Path(__file__).resolve().parents[2]
        skill_text = (root / ".agents/skills/creo-modeling/SKILL.md").read_text(encoding="utf-8")
        self.assertIn("0.114.0", skill_text)
        crosscad_text = (
            root / ".agents/skills/creo-modeling/references/crosscad_interop.md"
        ).read_text(encoding="utf-8")
        self.assertIn("0.114.0", crosscad_text)
        self.assertIn("CROSSCAD_FLIPPED_FRAME_REVERSED_ALIGNED", crosscad_text)
        sweep_text = (root / ".agents/skills/creo-modeling/references/sweep.md").read_text(
            encoding="utf-8"
        )
        self.assertIn("BUG-360", sweep_text)
        asm_text = (root / ".agents/skills/creo-modeling/references/assembly.md").read_text(
            encoding="utf-8"
        )
        self.assertIn("BUG-359", asm_text)


if __name__ == "__main__":
    unittest.main()
