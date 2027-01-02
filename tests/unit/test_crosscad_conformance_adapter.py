"""Unit tests for CrossCAD-IR v1.3.0 contract integration and conformance adapter (CR-02/CR-06)."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

from creo_mechdog.crosscad import crosscad_ir_contract_version, validate_profile
from creo_mechdog.crosscad.__main__ import main as crosscad_cli_main

ROOT = Path(__file__).resolve().parents[2]
TOOLS_DIR = ROOT / "tools"
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import crosscad_parity_check  # noqa: E402


def _valid_extrude_graph() -> dict:
    return {
        "schema_version": "crosscad-ir/1.0",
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


def _surface_revolve_gap_graph() -> dict:
    return {
        "schema_version": "crosscad-ir/1.1",
        "profile_version": "1.1.0",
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
                "profile": [{"kind": "line", "x1": 0.01, "y1": 0.0, "x2": 0.01, "y2": 0.03}],
            },
            {
                "id": "srev1",
                "type": "surface_revolve",
                "sketch": "sk1",
                "angle": 3.141592653589793,
            },
        ],
    }


class CrossCadIrContractAndConformanceTests(unittest.TestCase):
    def test_extrude_termination_alias_by_profile(self) -> None:
        invalid = "CROSSCAD_PROFILE_INVALID"
        for version in ("1.0", "1.1", "1.2", "1.3"):
            banned = [invalid] if version == "1.3" else []
            for end, alias, expected in (
                ("blind", None, []),
                (None, "blind", banned),
                ("blind", "blind", banned),
                (None, "invalid", [*banned, "INVALID_ENUM"]),
                ("blind", "through_all", [*banned, invalid]),
            ):
                with self.subTest(version=version, end=end, alias=alias):
                    graph = _valid_extrude_graph()
                    graph.update(
                        schema_version=f"crosscad-ir/{version}",
                        profile_version=f"{version}.0",
                        extrude_direction_basis="sketch_frame",
                    )
                    node = graph["nodes"][1]
                    if end is not None:
                        node["end"] = end
                    if alias is not None:
                        node["end_condition"] = alias
                    report = validate_profile(graph)
                    self.assertEqual(
                        [(e["code"], e["path"]) for e in report.errors],
                        [(code, "$.nodes[1].end_condition") for code in expected],
                    )
                    self.assertFalse(report.gaps)

    def test_profile_13_requires_explicit_revolve_axis(self) -> None:
        graph = _surface_revolve_gap_graph()
        graph.update(
            schema_version="crosscad-ir/1.3",
            profile_version="1.3.0",
            extrude_direction_basis="sketch_frame",
        )
        self.assertIn(
            ("CROSSCAD_PROFILE_INVALID", "$.nodes[1].axis"),
            [(e["code"], e["path"]) for e in validate_profile(graph).errors],
        )

    def test_unresolved_node_and_nested_anchor(self) -> None:
        graph = _valid_extrude_graph()
        graph.update(
            schema_version="crosscad-ir/1.3",
            profile_version="1.3.0",
            extrude_direction_basis="sketch_frame",
        )
        graph["nodes"][1]["anchor_unresolved"] = True
        graph["nodes"].append(
            dict(
                id="r",
                type="fillet",
                radius=0.001,
                edges=[dict(near=[0.01, 0, 0], anchor_unresolved=True)],
            )
        )
        report = validate_profile(graph)
        self.assertEqual(
            {e["path"] for e in report.gaps if e["code"] == "ANCHOR_UNRESOLVED"},
            {"$.nodes[1]", "$.nodes[2].edges[0]"},
        )

    def test_contract_version_is_pinned_v1_3_0(self) -> None:
        self.assertEqual(crosscad_ir_contract_version(), "1.4.5")

    def test_validate_profile_delegates_topology_index_rejection_to_crosscad_ir(self) -> None:
        graph = _valid_extrude_graph()
        graph["nodes"][1]["edge_indices"] = [0]
        report = validate_profile(graph, infer_missing_datum_frames=False)
        self.assertFalse(report.ok)
        codes = [e["code"] for e in report.errors]
        self.assertIn("TOPOLOGY_INDEX_IN_EXCHANGE", codes)

    def test_conformance_adapter_l1_accepts_valid_without_compiling(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            in_path = Path(tmp) / "in.json"
            out_path = Path(tmp) / "out.json"
            in_path.write_text(json.dumps(_valid_extrude_graph()), encoding="utf-8")
            rc = crosscad_cli_main(
                [
                    "conformance-adapter",
                    "--level",
                    "L1",
                    "--in",
                    str(in_path),
                    "--out",
                    str(out_path),
                ]
            )
            self.assertEqual(rc, 0)
            res = json.loads(out_path.read_text(encoding="utf-8"))
            self.assertIs(res["native_called"], False)
            self.assertEqual(res["level"], "L1")
            self.assertTrue(res["accepted"])
            self.assertFalse(res["compiled"])
            self.assertEqual(res["codes"], [])
            self.assertEqual(res["crosscad_ir"], crosscad_ir_contract_version())

    def test_conformance_adapter_l2_compiles_valid_graph(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            in_path = Path(tmp) / "in.json"
            out_path = Path(tmp) / "out.json"
            in_path.write_text(json.dumps(_valid_extrude_graph()), encoding="utf-8")
            rc = crosscad_cli_main(
                [
                    "conformance-adapter",
                    "--level",
                    "L2",
                    "--in",
                    str(in_path),
                    "--out",
                    str(out_path),
                ]
            )
            self.assertEqual(rc, 0)
            res = json.loads(out_path.read_text(encoding="utf-8"))
            self.assertIs(res["native_called"], False)
            self.assertEqual(res["level"], "L2")
            self.assertTrue(res["accepted"])
            self.assertTrue(res["compiled"])
            self.assertEqual(res["gaps"], [])

    def test_conformance_adapter_l1_accepts_but_l2_reports_gap_for_surface_revolve_precondition(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            in_path = Path(tmp) / "in.json"
            out_l1 = Path(tmp) / "l1.json"
            out_l2 = Path(tmp) / "l2.json"
            in_path.write_text(json.dumps(_surface_revolve_gap_graph()), encoding="utf-8")

            rc1 = crosscad_cli_main(
                ["conformance-adapter", "--level", "L1", "--in", str(in_path), "--out", str(out_l1)]
            )
            self.assertEqual(rc1, 0)
            res1 = json.loads(out_l1.read_text(encoding="utf-8"))
            self.assertIs(res1["native_called"], False)
            self.assertTrue(res1["accepted"])
            self.assertFalse(res1["compiled"])

            rc2 = crosscad_cli_main(
                ["conformance-adapter", "--level", "L2", "--in", str(in_path), "--out", str(out_l2)]
            )
            self.assertEqual(rc2, 0)
            res2 = json.loads(out_l2.read_text(encoding="utf-8"))
            self.assertIs(res2["native_called"], False)
            self.assertTrue(res2["accepted"])
            self.assertFalse(res2["compiled"])
            gap_codes = [g["code"] for g in res2["gaps"]]
            self.assertIn("GAP_EXT_PRECONDITION_FAILED", gap_codes)

    def test_conformance_adapter_rejects_removed_creo_ir_1_0_without_normalizing(self) -> None:
        bad = _valid_extrude_graph()
        bad["schema_version"] = "creo-ir/1.0"
        with tempfile.TemporaryDirectory() as tmp:
            in_path = Path(tmp) / "bad.json"
            out_path = Path(tmp) / "out.json"
            in_path.write_text(json.dumps(bad), encoding="utf-8")
            rc = crosscad_cli_main(
                [
                    "conformance-adapter",
                    "--level",
                    "L1",
                    "--in",
                    str(in_path),
                    "--out",
                    str(out_path),
                ]
            )
            self.assertEqual(rc, 0)
            res = json.loads(out_path.read_text(encoding="utf-8"))
            self.assertIs(res["native_called"], False)
            self.assertFalse(res["accepted"])
            self.assertFalse(res["compiled"])
            self.assertIn("IR_SCHEMA_VERSION_REMOVED", res["codes"])

    def test_builtin_parity_check_passes_with_zero_discrepancies(self) -> None:
        report = crosscad_parity_check.run_parity_check()
        self.assertTrue(report["ok"], report)
        self.assertEqual(report["discrepancy_count"], 0)
        self.assertGreaterEqual(report["builtin_checked"], 5)

    def test_conformance_adapter_l2_compiles_non_adjacent_sweep_bug388(self) -> None:
        graph = {
            "schema_version": "crosscad-ir/1.0",
            "units": "meters",
            "nodes": [
                {
                    "id": "profile_sk",
                    "type": "sketch",
                    "frame": {
                        "origin": [0.0, 0.0, 0.0],
                        "xdir": [1.0, 0.0, 0.0],
                        "ydir": [0.0, 1.0, 0.0],
                    },
                    "profile": [{"kind": "circle", "cx": 0.0, "cy": 0.0, "diameter": 0.01}],
                },
                {
                    "id": "path_sk",
                    "type": "sketch",
                    "frame": {
                        "origin": [0.0, 0.0, 0.0],
                        "xdir": [1.0, 0.0, 0.0],
                        "ydir": [0.0, 0.0, 1.0],
                    },
                    "profile": [{"kind": "line", "x1": 0.0, "y1": 0.0, "x2": 0.0, "y2": 0.05}],
                },
                {
                    "id": "sw1",
                    "type": "sweep",
                    "sketch": "profile_sk",
                    "path": "path_sk",
                    "operation": "boss",
                },
            ],
        }
        with tempfile.TemporaryDirectory() as tmp:
            in_path = Path(tmp) / "sweep.json"
            out_path = Path(tmp) / "out.json"
            in_path.write_text(json.dumps(graph), encoding="utf-8")
            rc = crosscad_cli_main(
                [
                    "conformance-adapter",
                    "--level",
                    "L2",
                    "--in",
                    str(in_path),
                    "--out",
                    str(out_path),
                ]
            )
            self.assertEqual(rc, 0)
            res = json.loads(out_path.read_text(encoding="utf-8"))
            self.assertIs(res["native_called"], False)
            self.assertTrue(res["accepted"])
            self.assertTrue(res["compiled"])
            self.assertEqual(res["gaps"], [])

    def test_conformance_adapter_l1_l2_compiles_fixed_assembly_dev145(self) -> None:
        graph = {
            "schema_version": "crosscad-ir/1.2",
            "units": "meters",
            "source_cad": "catia",
            "extrude_direction_basis": "sketch_frame",
            "extensions_used": ["catia"],
            "extensions_required": [],
            "nodes": [
                {
                    "id": "comp_bracket_1",
                    "type": "component",
                    "source": {"path": "parts/bracket.ir.json"},
                    "placement": "fixed",
                    "transform": [
                        0.0,
                        -1.0,
                        0.0,
                        1.0,
                        0.0,
                        0.0,
                        0.0,
                        0.0,
                        1.0,
                        0.12,
                        0.05,
                        0.0,
                        1.0,
                    ],
                    "extensions": {"catia": {"part_number_override": "BRK-001"}},
                }
            ],
        }
        with tempfile.TemporaryDirectory() as tmp:
            in_path = Path(tmp) / "asm.json"
            out_l1 = Path(tmp) / "l1.json"
            out_l2 = Path(tmp) / "l2.json"
            in_path.write_text(json.dumps(graph), encoding="utf-8")
            rc1 = crosscad_cli_main(
                ["conformance-adapter", "--level", "L1", "--in", str(in_path), "--out", str(out_l1)]
            )
            rc2 = crosscad_cli_main(
                ["conformance-adapter", "--level", "L2", "--in", str(in_path), "--out", str(out_l2)]
            )
            self.assertEqual(rc1, 0)
            self.assertEqual(rc2, 0)
            r1 = json.loads(out_l1.read_text(encoding="utf-8"))
            r2 = json.loads(out_l2.read_text(encoding="utf-8"))
            self.assertIs(r1["native_called"], False)
            self.assertTrue(r1["accepted"])
            self.assertFalse(r1["compiled"])
            self.assertIs(r2["native_called"], False)
            self.assertTrue(r2["accepted"])
            self.assertTrue(r2["compiled"])
            self.assertEqual(r2["gaps"], [])


if __name__ == "__main__":
    unittest.main()
