"""2026-12-10 feedback batch (0.62.2 -> next).

Covers the Python-visible contracts added for:

* BUG-267 full round (``surface_type="full_round"``) shape and admission;
* BUG-268 degenerate-full-round guidance in the native failure path;
* BUG-269 adaptive outline-vs-tessellation tolerance;
* FEAT-132 ``circle_policy="largest_arc"``;
* FEAT-133 input-precision sketch tolerance;
* FEAT-134 one-step ``discard_new``;
* DEV-122 ``detail="summary"`` and component blocks on compact/poll;
* DEV-123 documentation/data entries.
"""

from __future__ import annotations

import copy
import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

import bridge
from creo_mechdog import geometry_selectors, inspection_refs
from creo_mechdog.geometry_deviation import input_precision_tolerance_mm
from creo_mechdog.schema import RoundOp, validate_operations
from tools.native_code import read_native

ROOT = Path(__file__).resolve().parents[2]


def _read_reference_syntax(root: Path) -> str:
    parts = [(root / "docs" / "REFERENCE_SYNTAX.md").read_text(encoding="utf-8")]
    ref_dir = root / "docs" / "reference"
    if ref_dir.is_dir():
        parts.extend(p.read_text(encoding="utf-8") for p in sorted(ref_dir.glob("*.md")))
    return "\n\n".join(parts)


EDGE = {"kind": "edge", "id": 7}
EDGE2 = {"kind": "edge", "id": 8}
FACE = {"kind": "surface", "id": 11}


def round_op(**overrides):
    payload = {
        "op": "round",
        "label": "full_edge",
        "size": 1.27,
        "references": [{"edge": EDGE}],
    }
    payload.update(overrides)
    return payload


class FullRoundContractTests(unittest.TestCase):
    def test_edge_pair_without_size_is_admitted_as_full_round(self):
        payload = round_op(
            size=None,
            surface_type="full_round",
            references=[{"edges": [EDGE, EDGE2]}],
        )
        payload.pop("size")
        validated = validate_operations([payload])
        self.assertEqual(validated[0]["surface_type"], "full_round")
        self.assertEqual(validated[0]["references"], [{"edges": [EDGE, EDGE2]}])
        self.assertNotIn("size", validated[0])

    def test_surface_triplet_is_admitted(self):
        validated = RoundOp.model_validate(
            round_op(
                surface_type="full_round",
                references=[
                    {
                        "surfaces": [
                            FACE,
                            {"kind": "surface", "id": 12},
                            {"kind": "surface", "id": 13},
                        ]
                    }
                ],
            )
        )
        self.assertEqual(validated.surface_type, "full_round")

    def test_optional_size_is_an_echo_only(self):
        validated = RoundOp.model_validate(
            round_op(surface_type="full_round", references=[{"edges": [EDGE, EDGE2]}])
        )
        self.assertEqual(validated.size, 1.27)
        self.assertEqual(validated.surface_type, "full_round")

    def test_circular_shape_is_unchanged(self):
        validated = validate_operations([round_op()])
        self.assertEqual(validated[0], round_op())

    def test_malformed_second_set_full_round_is_rejected(self):
        # FEAT-222: multi-set full_round is now supported, but malformed sets are still rejected.
        with self.assertRaises(Exception) as raised:
            RoundOp.model_validate(
                round_op(
                    surface_type="full_round",
                    references=[{"edges": [EDGE, EDGE2]}, {"edge": EDGE}],
                )
            )
        self.assertIn("references[1]", str(raised.exception))

    def test_wrong_edge_or_surface_count_is_rejected(self):
        for references in (
            [{"edges": [EDGE]}],
            [{"edges": [EDGE, EDGE2, {"kind": "edge", "id": 9}]}],
            [{"surfaces": [FACE, {"kind": "surface", "id": 12}]}],
        ):
            with self.subTest(references=references):
                with self.assertRaises(Exception):
                    RoundOp.model_validate(
                        round_op(surface_type="full_round", references=references)
                    )

    def test_duplicate_edge_is_rejected(self):
        with self.assertRaises(Exception):
            RoundOp.model_validate(
                round_op(surface_type="full_round", references=[{"edges": [EDGE, EDGE]}])
            )

    def test_inapplicable_modifiers_are_rejected(self):
        # FEAT-222: reference_mode and on_reference_failure now apply to multi-set full_round.
        for extra in (
            {"curvature_continuous": True},
            {"on_reference_failure": "fail"},
            {"expected_round_kind": "convex"},
        ):
            with self.subTest(extra=extra):
                with self.assertRaises(Exception):
                    RoundOp.model_validate(
                        round_op(
                            surface_type="full_round",
                            references=[{"edges": [EDGE, EDGE2]}],
                            **extra,
                        )
                    )

    def test_native_tree_writes_full_round_elements(self):
        source = read_native("generic_round.cpp")
        for token in (
            "PRO_ROUND_TYPE_FULL",
            "PRO_ROUND_REF_EDGE_EDGE",
            "PRO_E_RNDCH_REFERENCE_EDGE1",
            "PRO_E_RNDCH_REFERENCE_EDGE2",
            "PRO_E_RNDCH_REPLACE_SURFACE",
            'details["round_kind"] = "full"',
        ):
            with self.subTest(token=token):
                self.assertIn(token, source)


class CirclePolicyTests(unittest.TestCase):
    def selector(self, **overrides):
        value = {
            "kind": "geometry_selector",
            "target": "edge",
            "center_mm": [0, 0, 0],
            "radius_mm": 12.7,
            "axis": [0, 0, 1],
            "full_circle": True,
            "tolerance_mm": 1e-3,
        }
        value.update(overrides)
        return value

    def test_largest_arc_is_kept(self):
        normalized = geometry_selectors.validate_geometry_selector(
            self.selector(circle_policy="largest_arc")
        )
        self.assertEqual(normalized["circle_policy"], "largest_arc")

    def test_policy_requires_full_circle(self):
        with self.assertRaises(ValueError):
            geometry_selectors.validate_geometry_selector(
                self.selector(full_circle=False, circle_policy="largest_arc")
            )

    def test_unknown_policy_is_rejected(self):
        with self.assertRaises(ValueError):
            geometry_selectors.validate_geometry_selector(self.selector(circle_policy="union"))

    def test_native_partial_arc_exit_is_wired(self):
        source = read_native("geometry_selectors.cpp")
        self.assertIn('circle_policy == "largest_arc"', source)
        self.assertIn('"selected_sweep_deg"', source)


class InputPrecisionToleranceTests(unittest.TestCase):
    def test_three_printed_decimals_allow_five_e_minus_four(self):
        self.assertAlmostEqual(input_precision_tolerance_mm([17.531, 0.0, 45.2]), 5e-4)

    def test_five_decimals_fall_back_to_the_floor(self):
        self.assertAlmostEqual(input_precision_tolerance_mm([0.12345, 2.12345]), 1e-5)

    def test_no_numbers_keep_the_old_default(self):
        self.assertAlmostEqual(input_precision_tolerance_mm([]), 1e-5)

    def test_sketch_op_derives_and_serializes_the_value(self):
        payload = {
            "op": "sketch",
            "label": "profile",
            "plane": "XY",
            "entities": [
                {
                    "type": "polyline",
                    "name": "outer",
                    "points": [[0, 0], [20.001, 0], [20.001, 10.002]],
                    "closed": True,
                }
            ],
        }
        validated = validate_operations([payload])[0]
        self.assertAlmostEqual(validated["input_precision_tolerance_mm"], 5e-4)

    def test_explicit_tolerance_does_not_derive(self):
        payload = {
            "op": "sketch",
            "label": "profile",
            "plane": "XY",
            "geometry_tolerance_mm": 1e-4,
            "entities": [
                {
                    "type": "polyline",
                    "name": "outer",
                    "points": [[0, 0], [20.001, 0], [20.001, 10.002]],
                    "closed": True,
                }
            ],
        }
        validated = validate_operations([payload])[0]
        self.assertNotIn("input_precision_tolerance_mm", validated)

    def test_native_reads_the_derived_value(self):
        source = read_native("sketch_coordinates.cpp")
        self.assertIn('"input_precision_tolerance_mm"', source)
        self.assertIn('"input_precision"', source)


class DegenerateFullRoundDiagnosticTests(unittest.TestCase):
    def test_native_classifies_and_guides(self):
        source = read_native("generic_round.cpp") + "\n" + read_native("round_per_edge.h")
        for token in (
            "degenerate_full_round",
            "find_degenerate_full_round_pair",
            "pre_degenerate_full_round",
            "min_distance <= 1e-6",
            "surface_type='full_round'",
        ):
            with self.subTest(token=token):
                self.assertIn(token, source)


class OutlineToleranceTests(unittest.TestCase):
    def test_native_tolerance_follows_chord_height_and_envelope(self):
        source = read_native("solid_bounds.h")
        self.assertIn("2.0 * target_chord_mm", source)
        # BUG-345: 0.001*extent tolerance floor covers curved-envelope chord residuals.
        self.assertIn("1.0e-3 * extent", source)
        self.assertIn("tolerance_basis", source)


def _job_result(success: bool) -> dict:
    return {
        "success": success,
        "message": "ok" if success else "Extrude failed",
        "code": 0 if success else 940,
        "part_file": r"E:\jobs\model.prt.1",
        "sha256": "b" * 64,
        "saved_file_reloaded_and_verified": success,
        "rollback_succeeded": None if success else True,
        "rollback_status": "not_attempted" if success else "succeeded",
        "volume_mm3": 6000.0,
        "inspection_summary": {
            "inspection_available": True,
            "health": "healthy",
            "volume_mm3": 6000.0,
            "total_surface_area_mm2": 1200.0,
            "bounding_box_mm": {"min": [0, 0, 0], "max": [10, 20, 30]},
            "counts": {"components": 1},
        },
        "operations": [
            {
                "index": 0,
                "op": "extrude",
                "label": "body",
                "execution_status": "succeeded" if success else "failed",
                "native_section": {"available": True, "entities": 4},
            }
        ],
        "failed_operation_index": 0,
        "failed_stage": "execute_extrude",
    }


def _manifest(job_id: str, status: str) -> dict:
    base = {
        "job_id": job_id,
        "kind": "generic",
        "model_id": "c" * 32,
        "status": status,
        "stage": "executing",
        "revision": 7,
        "readonly": False,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "message": "working",
        "operations": [{"op": "extrude", "label": "body"}],
        "runner_identity": {"pid": 999999, "alive": False},
    }
    if status != "running":
        base["finished_at"] = datetime.now(timezone.utc).isoformat()
        base["result"] = _job_result(success=status == "succeeded")
        base["revision"] = 8 if status == "succeeded" else 7
        base["message"] = "done" if status == "succeeded" else "failed"
    return base


class SummaryDetailTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.jobs = Path(self.temporary.name) / "jobs"
        self.jobs.mkdir()
        self.enterContext(mock.patch.object(bridge, "JOBS", self.jobs))

    def test_summary_is_small_and_excludes_operations(self):
        manifest = _manifest("a" * 32, "succeeded")
        directory = self.jobs / manifest["job_id"]
        directory.mkdir()
        bridge.write_json(directory / "job.json", copy.deepcopy(manifest))
        summary = bridge.get_job(manifest["job_id"], detail="summary")
        self.assertEqual(summary["detail"], "summary")
        self.assertNotIn("operations", summary)
        self.assertNotIn("operations", summary["result"])
        self.assertEqual(summary["result"]["volume_mm3"], 6000.0)
        self.assertEqual(summary["result"]["bounding_box_mm"]["max"], [10, 20, 30])
        self.assertIn("saved_file_reloaded_and_verified", summary["result"])
        self.assertLessEqual(
            len(json.dumps(summary, ensure_ascii=False).encode("utf-8")),
            len(
                json.dumps(
                    bridge.get_job(manifest["job_id"], detail="poll"), ensure_ascii=False
                ).encode("utf-8")
            ),
        )

    def test_summary_rejects_sections_and_cursor(self):
        manifest = _manifest("b" * 32, "failed")
        directory = self.jobs / manifest["job_id"]
        directory.mkdir()
        bridge.write_json(directory / "job.json", copy.deepcopy(manifest))
        with self.assertRaises(ValueError):
            bridge.get_job(manifest["job_id"], detail="summary", sections=["operations"])
        with self.assertRaises(ValueError):
            bridge.get_job(manifest["job_id"], detail="summary", cursor="opaque")

    def test_summary_does_not_fabricate_saved_reload_on_readonly_job(self):
        manifest = {
            "job_id": "f" * 32,
            "kind": "inspect",
            "model_id": "c" * 32,
            "status": "succeeded",
            "readonly": True,
            "result": {
                "success": True,
                "inspection_summary": {"volume_mm3": 120.0},
            },
        }
        directory = self.jobs / manifest["job_id"]
        directory.mkdir()
        bridge.write_json(directory / "job.json", manifest)
        summary = bridge.get_job(manifest["job_id"], detail="summary")
        self.assertEqual(summary["result"]["volume_mm3"], 120.0)
        self.assertNotIn("saved_file_reloaded_and_verified", summary["result"])


class CompactComponentBoundsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.enterContext(mock.patch.object(bridge, "ROOT", self.root))

    def test_component_bounds_is_an_explicit_compact_section(self):
        state = {
            "healthy": True,
            "component_bounds": {
                "component_count": 2,
                "measured_component_count": 2,
                "items": [
                    {"feature_id": 1, "bounding_box_mm": {"min": [0, 0, 0], "max": [1, 1, 1]}},
                    {"feature_id": 2, "bounding_box_mm": {"min": [1, 0, 0], "max": [2, 1, 1]}},
                ],
            },
            "component_cylindrical_axes": {
                "axis_count": 0,
                "items": [],
            },
        }
        manifest = {
            "job_id": "d" * 32,
            "kind": "generic",
            "status": "succeeded",
            "result": {"success": True, "inspection": state},
        }
        selected = bridge.compact_job(copy.deepcopy(manifest), sections=["component_bounds"])
        self.assertEqual(selected["result"]["component_bounds"]["component_count"], 2)
        self.assertNotIn("component_cylindrical_axes", selected["result"])
        omitted = bridge.compact_job(copy.deepcopy(manifest), sections=["operations"])
        self.assertNotIn("component_bounds", omitted["result"])

    def test_component_bounds_reads_a_split_sidecar(self):
        state = {
            "healthy": True,
            "component_bounds": {"component_count": 1, "items": [{"feature_id": 1}]},
        }
        result = {
            "success": True,
            "inspection_summary": {"healthy": True, "component_bounds": {"component_count": 1}},
            "inspection_ref": inspection_refs.make_ref(state, self.root, "split"),
        }
        manifest = {"job_id": "e" * 32, "status": "succeeded", "result": result}
        compact = bridge.compact_job(manifest, sections=["component_bounds"])
        self.assertEqual(compact["result"]["component_bounds"]["items"][0]["feature_id"], 1)
        polled = bridge.poll_job(manifest, sections=["component_bounds"])
        self.assertEqual(polled["detail"], "poll")
        self.assertEqual(polled["result"]["component_bounds"]["items"][0]["feature_id"], 1)

    def test_component_bounds_keeps_all_24_items_and_trims_only_over_byte_budget(self):
        items_24 = [
            {
                "feature_id": 40 + i * 3,
                "path": [40 + i * 3],
                "bounding_box_mm": {
                    "min": [float(i), 0.0, 0.0],
                    "max": [float(i + 1), 1.0, 1.0],
                },
                "state": "measured",
            }
            for i in range(24)
        ]
        manifest_24 = {
            "job_id": "e" * 32,
            "status": "succeeded",
            "result": {
                "success": True,
                "inspection": {
                    "healthy": True,
                    "component_bounds": {
                        "component_count": 24,
                        "measured_component_count": 24,
                        "items": items_24,
                    },
                },
            },
        }
        compact_24 = bridge.compact_job(manifest_24, sections=["component_bounds"])
        bounds_24 = compact_24["result"]["component_bounds"]
        self.assertIsInstance(bounds_24["items"], list)
        self.assertEqual(len(bounds_24["items"]), 24)
        self.assertFalse(bounds_24.get("truncated", False))

        items_250 = [
            {
                "feature_id": 100 + i,
                "path": [100 + i],
                "bounding_box_mm": {
                    "min": [float(i), 0.0, 0.0],
                    "max": [float(i + 10), 10.0, 10.0],
                },
                "faces": 40,
                "facets": 5000,
                "state": "measured",
            }
            for i in range(250)
        ]
        manifest_250 = {
            "job_id": "f" * 32,
            "status": "succeeded",
            "result": {
                "success": True,
                "inspection": {
                    "healthy": True,
                    "component_bounds": {
                        "component_count": 250,
                        "measured_component_count": 250,
                        "items": items_250,
                    },
                },
            },
        }
        compact_250 = bridge.compact_job(manifest_250, sections=["component_bounds"])
        bounds_250 = compact_250["result"]["component_bounds"]
        self.assertTrue(bounds_250["truncated"])
        self.assertEqual(bounds_250["total_count"], 250)
        self.assertGreater(bounds_250["returned_count"], 20)
        self.assertLess(bounds_250["returned_count"], 250)
        self.assertEqual(len(bounds_250["items"]), bounds_250["returned_count"])

    def test_spline_edges_expose_length_and_curve_endpoints(self):
        inspect_src = read_native("generic_inspection.cpp")
        for token in ("ProEdgeLengthEval", '"curve_start"', '"curve_midpoint"', '"curve_end"'):
            with self.subTest(token=token):
                self.assertIn(token, inspect_src)
        sel_src = read_native("geometry_selectors.cpp")
        self.assertIn('edge.contains("length_mm")', sel_src)


class DiscardNewActionTests(unittest.TestCase):
    def test_action_is_registered(self):
        from creo_mechdog import reconciliation as rec

        self.assertIn("discard_new", rec.ACTIONS)

    def test_new_uncommitted_model_offers_discard_new(self):
        from creo_mechdog import generic_bridge as general
        from creo_mechdog import reconciliation as rec

        temporary = self.enterContext(tempfile.TemporaryDirectory())
        root = Path(temporary)
        self.enterContext(mock.patch.object(bridge, "JOBS", root / "jobs"))
        self.enterContext(mock.patch.object(bridge, "config", return_value={}))
        self.enterContext(mock.patch.object(general, "MODELS", root / "models"))
        self.enterContext(mock.patch.object(rec, "_deployment", return_value="fixture"))
        self.enterContext(
            mock.patch.object(bridge, "build_native", return_value=root / "worker.exe")
        )
        mid = "a" * 32
        job_id = "b" * 32
        model_path = general.model_path(mid)
        (model_path / "output").mkdir(parents=True)
        model = {
            "model_id": mid,
            "model_name": "new_part",
            "revision": 0,
            "model_type": "part",
            "status": "unknown_outcome",
            "aliases": {},
            "inspection": {"healthy": True, "features": [], "volume_mm3": 0},
            "output_directory": str(model_path / "output"),
            "part_file": None,
            "part_sha256": None,
            "last_job": job_id,
            "pending_job": job_id,
        }
        bridge.write_json(model_path / "model.json", model)
        directory = bridge.job_path(job_id)
        directory.mkdir(parents=True)
        bridge.write_json(
            directory / "job.json",
            {
                "job_id": job_id,
                "model_id": mid,
                "kind": "generic",
                "status": "unknown_outcome",
                "created_at": bridge.now(),
                "runner_identity": {"pid": 2147483647, "created": 12},
            },
        )
        bridge.write_json(directory / "request.json", {"model": model, "operations": []})
        bridge.write_json(directory / "native_owner.json", {"pid": 2147483646, "created": 13})
        evidence = rec.inspect(mid)
        actions = evidence["actions"]
        self.assertTrue(actions["abandon_new"]["available"])
        self.assertTrue(actions.get("discard_new", {}).get("available"))
        self.assertEqual(actions["discard_new"].get("same_as"), "abandon_new")


class DocumentationTests(unittest.TestCase):
    def test_reference_capabilities_carry_the_new_recipes(self):
        from creo_mechdog.references import reference_capabilities

        data = reference_capabilities()
        round_entry = data["by_tool"]["creo_round"]
        for key in (
            "full_round_edge_pair",
            "full_round_surface_triplet",
            "full_circle_interrupted",
            "edge_filter_batch",
        ):
            with self.subTest(key=key):
                self.assertIn(key, round_entry)
        self.assertIn("sketch_tolerance_order", data["syntax"])
        self.assertIn("cut_scope_multi_body", data["syntax"])

    def test_reference_syntax_document_mentions_the_new_contracts(self):
        text = _read_reference_syntax(ROOT)
        for token in (
            'surface_type="full_round"',
            'circle_policy:"largest_arc"',
            "input_precision",
            "1–100 个实体 ID",
            "三套容差",
        ):
            with self.subTest(token=token):
                self.assertIn(token, text)


if __name__ == "__main__":
    unittest.main()
