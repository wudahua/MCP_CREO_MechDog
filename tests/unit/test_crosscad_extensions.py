"""Unit tests for CrossCAD-IR M2: Profile 1.2 (CR-05), Extensions (CR-03), Exporter Self-Check (CR-04), and Server Info (CR-07)."""

from __future__ import annotations

import asyncio
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import creo_mechdog.server as server
from creo_mechdog.crosscad import (
    CrossCADCompilationError,
    compile_sw_graph,
    crosscad_ir_contract_version,
    normalize_creo_ir_source,
    validate_profile,
)
from creo_mechdog.crosscad.__main__ import main as crosscad_cli_main
from creo_mechdog.crosscad.exporter import (
    DEFAULT_SCHEMA_VERSION,
    _finalize_exported_extensions,
    _self_check_exported_graph,
)


def _v12_extrude_graph(**extra: object) -> dict:
    base = {
        "schema_version": "crosscad-ir/1.2",
        "extrude_direction_basis": "sketch_frame",
        "units": "meters",
        "nodes": [
            {
                "id": "sk1",
                "type": "sketch",
                "frame": {
                    "origin": [0.0, 0.0, 0.0],
                    "xdir": [1.0, 0.0, 0.0],
                    "ydir": [0.0, 1.0, 0.0],
                },
                "profile": [{"kind": "rectangle", "width": 0.05, "height": 0.03}],
            },
            {
                "id": "ext1",
                "type": "extrude",
                "sketch": "sk1",
                "operation": "boss",
                "depth": 0.02,
            },
        ],
    }
    base.update(extra)
    return base


def _minimal_raw_creo_part(*, with_omitted: bool = False) -> dict:
    features: list[dict] = [
        {
            "feat_id": 40,
            "feat_name": "EXTRUDE_1",
            "feat_type_name": "PRO_FEAT_PROTRUSION",
            "suppressed": False,
            "std_direction": 1,
            "section": {
                "frame": {
                    "origin_mm": [0.0, 0.0, 0.0],
                    "xdir": [1.0, 0.0, 0.0],
                    "ydir": [0.0, 1.0, 0.0],
                    "zdir": [0.0, 0.0, 1.0],
                },
                "entities": [
                    {"id": 1, "kind": "line", "end1_2d_mm": [0.0, 0.0], "end2_2d_mm": [50.0, 0.0]},
                    {
                        "id": 2,
                        "kind": "line",
                        "end1_2d_mm": [50.0, 0.0],
                        "end2_2d_mm": [50.0, 30.0],
                    },
                    {
                        "id": 3,
                        "kind": "line",
                        "end1_2d_mm": [50.0, 30.0],
                        "end2_2d_mm": [0.0, 30.0],
                    },
                    {"id": 4, "kind": "line", "end1_2d_mm": [0.0, 30.0], "end2_2d_mm": [0.0, 0.0]},
                ],
            },
            "extrude": {
                "is_cut": False,
                "depth_to_value_mm": 20.0,
                "depth_to_type": 1 << 18,
                "std_direction": 1,
            },
        }
    ]
    if with_omitted:
        features.append(
            {
                "feat_id": 55,
                "feat_name": "SUPPRESSED_ROUND",
                "feat_type_name": "PRO_FEAT_ROUND",
                "suppressed": True,
            }
        )
    return {
        "source_model_name": "m2_plate",
        "model_type": "part",
        "units": "mm",
        "features": features,
        "baseline": {
            "volume_mm3": 30000.0,
            "surface_area_mm2": 6200.0,
            "center_of_volume_mm": [25.0, 15.0, 10.0],
            "bbox_mm": {"min_mm": [0.0, 0.0, 0.0], "max_mm": [50.0, 30.0, 20.0]},
        },
    }


def _minimal_raw_creo_assembly() -> dict:
    return {
        "model_type": "assembly",
        "source_model_name": "m2_asm",
        "units": "mm",
        "components": [
            {
                "feature_id": 11,
                "model_name": "m2_plate",
                "model_type": "part",
                "suppressed": False,
                "rotation_matrix_row_major": [
                    [1.0, 0.0, 0.0],
                    [0.0, 1.0, 0.0],
                    [0.0, 0.0, 1.0],
                ],
                "translation_mm": [0.0, 0.0, 0.0],
            }
        ],
    }


class CrossCadM2Profile12AndExtensionsTests(unittest.TestCase):
    # --- CR-05: Profile 1.2 strict rules ---

    def test_v12_missing_extrude_direction_basis_rejected_without_silent_default(self) -> None:
        graph = _v12_extrude_graph()
        graph.pop("extrude_direction_basis")
        report = validate_profile(graph, infer_missing_datum_frames=False)
        self.assertFalse(report.ok)
        self.assertIn("MISSING_EXTRUDE_DIRECTION_BASIS", [e["code"] for e in report.errors])
        self.assertNotIn("extrude_direction_basis", graph)

    def test_v12_surface_only_missing_extrude_direction_basis_also_rejected(self) -> None:
        graph = {
            "schema_version": "crosscad-ir/1.2",
            "units": "meters",
            "nodes": [
                {
                    "id": "sk1",
                    "type": "sketch",
                    "frame": {
                        "origin": [0.0, 0.0, 0.0],
                        "xdir": [1.0, 0.0, 0.0],
                        "ydir": [0.0, 1.0, 0.0],
                    },
                    "profile": [{"kind": "rectangle", "width": 0.04, "height": 0.03}],
                },
                {"id": "q1", "type": "surface_planar", "sketch": "sk1"},
            ],
        }
        report = validate_profile(graph, infer_missing_datum_frames=False)
        self.assertFalse(report.ok)
        self.assertIn("MISSING_EXTRUDE_DIRECTION_BASIS", [e["code"] for e in report.errors])

    def test_topology_index_keys_rejected_as_topology_index_in_exchange(self) -> None:
        for bad_key, bad_val in (
            ("face_index", 0),
            ("edge_index", 0),
            ("edge_indices", [0, 1]),
            ("edge_conditions", {"kind": "all"}),
            ("select_all_edges", True),
        ):
            with self.subTest(bad_key=bad_key):
                graph = _v12_extrude_graph()
                graph["nodes"][1][bad_key] = bad_val
                report = validate_profile(graph, infer_missing_datum_frames=False)
                self.assertFalse(report.ok)
                self.assertIn("TOPOLOGY_INDEX_IN_EXCHANGE", [e["code"] for e in report.errors])

    # --- CR-03: extensions_used / extensions_required ---

    def test_v12_undeclared_extension_rejected(self) -> None:
        graph = _v12_extrude_graph(extensions={"solidworks": {"config": "Default"}})
        report = validate_profile(graph, infer_missing_datum_frames=False)
        self.assertFalse(report.ok)
        self.assertIn("EXTENSION_UNDECLARED", [e["code"] for e in report.errors])

    def test_extension_required_not_in_used_rejected(self) -> None:
        graph = _v12_extrude_graph(
            extensions_used=[],
            extensions_required=["creo"],
            extensions={"creo": {"conic_rho": 0.5}},
        )
        report = validate_profile(graph, infer_missing_datum_frames=False)
        self.assertFalse(report.ok)
        self.assertIn("EXTENSION_UNDECLARED", [e["code"] for e in report.errors])

    def test_foreign_extension_in_used_only_warns_and_compiles(self) -> None:
        graph = _v12_extrude_graph(
            extensions_used=["catia"],
            extensions_required=[],
            extensions={"catia": {"part_body": "PartBody"}},
        )
        graph["nodes"][1]["extensions"] = {"catia": {"pad_id": "Pad.1"}}
        compiled = compile_sw_graph(graph)
        self.assertEqual(compiled.schema_version, "crosscad-ir/1.2")
        ignored = [w for w in compiled.warnings if w.get("code") == "EXTENSION_IGNORED:catia"]
        self.assertEqual(len(ignored), 1)
        self.assertEqual(
            ignored[0]["paths"],
            ["$.extensions.catia.part_body", "$.nodes[1].extensions.catia.pad_id"],
        )

        # Verify creo_execute_ir dry_run surfaces warning in both compact and full modes.
        for detail in ("compact", "full"):
            res = asyncio.run(
                server.creo_execute_ir(
                    ir=graph,
                    dry_run=True,
                    response_detail=detail,
                )
            )
            self.assertIsInstance(res, dict)
            self.assertEqual(res["status"], "dry_run")
            self.assertIs(res["native_called"], False)
            codes = [w.get("code") for w in res.get("warnings") or ()]
            self.assertIn("EXTENSION_IGNORED:catia", codes)

    def test_foreign_extension_in_required_rejected_offline_with_paths(self) -> None:
        graph = _v12_extrude_graph(
            extensions_used=["solidworks"],
            extensions_required=["solidworks"],
            extensions={"solidworks": {"draft_mode": "stepped"}},
        )
        graph["nodes"][1]["extensions"] = {"solidworks": {"contour_id": 7}}
        with self.assertRaises(CrossCADCompilationError) as ctx:
            compile_sw_graph(graph)
        self.assertEqual(ctx.exception.code, "EXTENSION_REQUIRED_UNSUPPORTED")
        self.assertIs(ctx.exception.payload["native_called"], False)
        err = next(
            e
            for e in ctx.exception.payload["errors"]
            if e["code"] == "EXTENSION_REQUIRED_UNSUPPORTED"
        )
        self.assertEqual(err["namespace"], "solidworks")
        self.assertEqual(
            err["paths"],
            ["$.extensions.solidworks.draft_mode", "$.nodes[1].extensions.solidworks.contour_id"],
        )

        # Verify creo_execute_ir compact & full offline rejection preserves code and paths.
        for detail in ("compact", "full"):
            res = asyncio.run(
                server.creo_execute_ir(
                    ir=graph,
                    dry_run=True,
                    response_detail=detail,
                )
            )
            self.assertTrue(res.is_error)
            payload = res.structured_content
            self.assertIs(payload["native_called"], False)
            self.assertEqual(payload["error_code"], "EXTENSION_REQUIRED_UNSUPPORTED")
            if detail == "compact":
                self.assertEqual(payload["error_summary"]["EXTENSION_REQUIRED_UNSUPPORTED"], 1)

    def test_creo_namespace_in_used_and_required_is_accepted_without_warning(self) -> None:
        graph = _v12_extrude_graph(
            extensions_used=["creo"],
            extensions_required=["creo"],
            extensions={"creo": {"conic_rho": 0.65}},
        )
        compiled = compile_sw_graph(graph)
        self.assertEqual(compiled.schema_version, "crosscad-ir/1.2")
        ignored = [w for w in compiled.warnings if str(w.get("code", "")).startswith("EXTENSION_")]
        self.assertEqual(ignored, [])

    # --- CR-04: Exporter extension declarations, self-check, and version gate ---

    def test_exporter_default_version_gate_is_1_0(self) -> None:
        self.assertEqual(DEFAULT_SCHEMA_VERSION, "crosscad-ir/1.0")
        exported = normalize_creo_ir_source(_minimal_raw_creo_part(with_omitted=False))
        self.assertTrue(exported.ok, exported.gaps)
        self.assertEqual(exported.graph["schema_version"], "crosscad-ir/1.0")
        self.assertNotIn("extensions", exported.graph)
        self.assertNotIn("extensions_used", exported.graph)
        self.assertNotIn("extensions_required", exported.graph)

    def test_exporter_declares_extensions_used_only_when_creo_ext_present(self) -> None:
        exported = normalize_creo_ir_source(
            _minimal_raw_creo_part(with_omitted=True),
            schema_version="crosscad-ir/1.2",
        )
        self.assertTrue(exported.ok, exported.gaps)
        self.assertEqual(exported.graph["schema_version"], "crosscad-ir/1.2")
        self.assertEqual(exported.graph["extrude_direction_basis"], "sketch_frame")
        self.assertEqual(exported.graph["extensions_used"], ["creo"])
        self.assertNotIn("extensions_required", exported.graph)

    def test_exporter_assembly_v12_writes_direction_basis_and_passes_self_check(self) -> None:
        exported = normalize_creo_ir_source(
            _minimal_raw_creo_assembly(),
            schema_version="crosscad-ir/1.2",
        )
        self.assertTrue(exported.ok, exported.gaps)
        self.assertEqual(exported.graph["extrude_direction_basis"], "sketch_frame")
        self.assertNotIn("extensions_used", exported.graph)

    def test_finalize_exported_extensions_marks_geometry_affecting_required(self) -> None:
        graph = _v12_extrude_graph(extensions={"creo": {"conic_rho": 0.55}})
        _finalize_exported_extensions(graph)
        self.assertEqual(graph["extensions_used"], ["creo"])
        self.assertEqual(graph["extensions_required"], ["creo"])

    def test_prewrite_self_check_blocks_invalid_layer1_graph_from_disk(self) -> None:
        bad_graph = _v12_extrude_graph()
        bad_graph["nodes"][1]["edge_indices"] = [0]
        gaps: list[dict] = []
        _self_check_exported_graph(
            bad_graph,
            gaps,
            source_summary={"source_roots": [], "exported_roots": [], "accounted_gap_roots": []},
        )
        self.assertEqual(len(gaps), 1)
        self.assertEqual(gaps[0]["code"], "GAP_EXPORT_CONTRACT_INVALID")
        self.assertEqual(gaps[0]["contract_error_code"], "TOPOLOGY_INDEX_IN_EXCHANGE")

        # Verify normalize-creo CLI refuses to write output when self-check fails.
        with tempfile.TemporaryDirectory() as tmp:
            raw_path = Path(tmp) / "raw.json"
            out_path = Path(tmp) / "out.json"
            raw_path.write_text(
                json.dumps(_minimal_raw_creo_part(with_omitted=False)), encoding="utf-8"
            )
            fake_verify = {
                "ok": False,
                "code": "L0_EXPORT_INVALID:TOPOLOGY_INDEX_IN_EXCHANGE",
                "validation": {
                    "ok": False,
                    "errors": [
                        {
                            "code": "TOPOLOGY_INDEX_IN_EXCHANGE",
                            "path": "$.nodes[1].edge_indices",
                            "node_id": "n2",
                            "message": "forbidden selector",
                        }
                    ],
                    "gaps": [],
                    "warnings": [],
                },
                "intent_audit": {"silent_drop_sketch_ids": []},
                "root_coverage": {"ok": True, "unaccounted_roots": []},
                "errors": [
                    "[TOPOLOGY_INDEX_IN_EXCHANGE] $.nodes[1].edge_indices: forbidden selector"
                ],
                "warnings": [],
            }
            with mock.patch("crosscad_ir.verify_export", return_value=fake_verify):
                rc = crosscad_cli_main(["normalize-creo", str(raw_path), "--out", str(out_path)])
            self.assertEqual(rc, 1)
            self.assertFalse(out_path.exists())

    # --- CR-07: creo_server_info crosscad capability block ---

    def test_conformance_adapter_handles_v12_foreign_extensions(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            used_in = Path(tmp) / "used.json"
            used_out = Path(tmp) / "used_out.json"
            used_graph = _v12_extrude_graph(
                extensions_used=["catia"],
                extensions_required=[],
                extensions={"catia": {"part_body": "PartBody"}},
            )
            used_in.write_text(json.dumps(used_graph), encoding="utf-8")
            rc1 = crosscad_cli_main(
                [
                    "conformance-adapter",
                    "--level",
                    "L2",
                    "--in",
                    str(used_in),
                    "--out",
                    str(used_out),
                ]
            )
            self.assertEqual(rc1, 0)
            res1 = json.loads(used_out.read_text(encoding="utf-8"))
            self.assertIs(res1["native_called"], False)
            self.assertTrue(res1["accepted"])
            self.assertTrue(res1["compiled"])
            self.assertIn(
                "EXTENSION_IGNORED:catia",
                [w.get("code") for w in res1.get("warnings") or ()],
            )

            req_in = Path(tmp) / "req.json"
            req_out = Path(tmp) / "req_out.json"
            req_graph = _v12_extrude_graph(
                extensions_used=["catia"],
                extensions_required=["catia"],
                extensions={"catia": {"part_body": "PartBody"}},
            )
            req_in.write_text(json.dumps(req_graph), encoding="utf-8")
            rc2 = crosscad_cli_main(
                [
                    "conformance-adapter",
                    "--level",
                    "L1",
                    "--in",
                    str(req_in),
                    "--out",
                    str(req_out),
                ]
            )
            self.assertEqual(rc2, 0)
            res2 = json.loads(req_out.read_text(encoding="utf-8"))
            self.assertIs(res2["native_called"], False)
            self.assertFalse(res2["accepted"])
            self.assertFalse(res2["compiled"])
            self.assertIn("EXTENSION_REQUIRED_UNSUPPORTED", res2["codes"])

    def test_creo_server_info_declares_crosscad_l2_capabilities(self) -> None:
        info = asyncio.run(server.creo_server_info())
        self.assertIn("crosscad", info)
        cc = info["crosscad"]
        self.assertEqual(cc["package_version"], crosscad_ir_contract_version())
        self.assertEqual(cc["package_version"], "1.5.1")
        self.assertEqual(cc["profiles_supported"], ["1.5", "1.4", "1.3", "1.2", "1.1", "1.0"])
        self.assertEqual(cc["export_default"], "1.0")
        self.assertEqual(cc["extensions_namespace"], "creo")
        self.assertEqual(cc["conformance_level"], "L2")
        self.assertNotEqual(cc["conformance_level"], "L3")


if __name__ == "__main__":
    unittest.main()
