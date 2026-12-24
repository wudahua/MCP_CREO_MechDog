"""Offline unit tests for P3 cross-CAD orchestration pure helpers and subprocess contracts.

Never touches localhost:5001, SolidWorks, or Creo MCP. All network/subprocess calls in
infrastructure helper tests are mocked with unittest.mock.patch.
"""

from __future__ import annotations

import asyncio
import copy
import json
import math
import subprocess
import tempfile
import unittest
import urllib.request
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from creo_mechdog.crosscad import compile_assembly_fixed, compile_sw_graph
from creo_mechdog.crosscad.baseline import ToleranceProfile
from creo_mechdog.crosscad.exporter import normalize_creo_ir_source
from tools import crosscad_p3_live_interop as p3
from tools import crosscad_p3_sw_worker as sww


def _gb(
    *,
    volume: float = 0.001,
    area: float = 0.02,
    cg: list[float] | None = None,
    pm: list[float] | None = None,
    axes: list[list[float]] | None = None,
    bbox_min: list[float] | None = None,
    bbox_max: list[float] | None = None,
) -> p3.GeometricBaseline:
    return p3.GeometricBaseline(
        source="unit_test",
        volume_m3=volume,
        surface_area_m2=area,
        cg_m=list(cg or [0.0, 0.0, 0.0]),
        bbox_min_m=list(bbox_min or [-0.01, -0.01, -0.01]),
        bbox_max_m=list(bbox_max or [0.01, 0.01, 0.01]),
        bbox_size_m=[0.02, 0.02, 0.02],
        bbox_basis="extreme_point",
        inertia_tensor_m5=None,
        principal_moments_m5=list(pm or [3e-6, 2e-6, 1e-6]),
        principal_axes=axes or [[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]],
    )


def _synthetic_creo_asm_ir_source() -> dict:
    ident = [[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]]

    def comp(
        fid: int, name: str, mtype: str, tx: float, tz: float, sub: dict | None = None
    ) -> dict:
        d = {
            "feature_id": fid,
            "model_name": name,
            "model_type": mtype,
            "rotation_matrix_row_major": ident,
            "translation_mm": [tx, 0.0, tz],
            "fixed": True,
        }
        if sub is not None:
            d["subassembly"] = sub
        return d

    sub = {
        "model_name": "p3asm_sub",
        "components": [
            comp(21, "p3asm_pin", "part", -20.0, 0.0),
            comp(22, "p3asm_pin", "part", 20.0, 0.0),
        ],
    }
    return {
        "model_type": "assembly",
        "model_name": "p3asm_top",
        "components": [
            comp(10, "p3asm_base", "part", 0.0, 0.0),
            comp(20, "p3asm_sub", "assembly", 0.0, 12.0, sub),
            comp(30, "p3asm_pin", "part", 45.0, 12.0),
            comp(40, "p3asm_cap", "part", 0.0, 52.0),
        ],
        "features": [],
    }


class TestWorkerImportPurity(unittest.TestCase):
    def test_worker_module_does_not_import_sw_server_at_load(self) -> None:
        # Importing tools.crosscad_p3_sw_worker must leave lazy SW globals None.
        self.assertIsNone(sww._SERVER)
        self.assertIsNone(sww._EXEC)
        self.assertIsNone(sww._PKG)
        self.assertFalse(sww._COM_READY_DONE)


class TestPairwiseMetricDiffs(unittest.TestCase):
    def test_identical_baselines_pass_and_zero_diffs(self) -> None:
        a = _gb()
        b = copy.deepcopy(a)
        for inp_a, inp_b in ((a, b), (a.to_dict(), b.to_dict())):
            res = p3.pairwise_metric_diffs(inp_a, inp_b)
            self.assertEqual(res["status"], "ok")
            self.assertEqual(res["volume_rel"], 0.0)
            self.assertEqual(res["surface_area_rel"], 0.0)
            self.assertEqual(res["bbox_abs_m"], 0.0)
            self.assertEqual(res["cg_dist_m"], 0.0)
            self.assertEqual(res["principal_inertia_rel"], 0.0)
            self.assertEqual(res["principal_axis_deg"], 0.0)
            self.assertTrue(res["all_within_tolerances"])

    def test_known_metric_values_and_tolerances(self) -> None:
        a = _gb(volume=0.001, area=0.02, cg=[0.0, 0.0, 0.0], pm=[3e-6, 2e-6, 1e-6])
        theta = math.radians(0.5)
        # Columns of rotation matrix (eigenvectors) for 0.5 deg around Z.
        axes = [
            [math.cos(theta), math.sin(theta), 0.0],
            [-math.sin(theta), math.cos(theta), 0.0],
            [0.0, 0.0, 1.0],
        ]
        b = _gb(
            volume=0.001 * 1.002,
            area=0.02 * 0.998,
            cg=[0.001, 0.002, 0.002],
            pm=[3e-6 * 1.0005, 2e-6, 1e-6],
            axes=axes,
            bbox_min=[-0.010001, -0.01, -0.01],
            bbox_max=[0.010002, 0.01, 0.01],
        )
        res = p3.pairwise_metric_diffs(a, b)
        self.assertAlmostEqual(res["volume_rel"], 0.002, places=12)
        self.assertAlmostEqual(res["surface_area_rel"], 0.002, places=12)
        self.assertAlmostEqual(res["bbox_abs_m"], 0.000002, places=12)
        self.assertAlmostEqual(
            res["cg_dist_m"], math.sqrt(0.001**2 + 0.002**2 + 0.002**2), places=12
        )
        self.assertAlmostEqual(res["principal_inertia_rel"], 0.0005, places=12)
        self.assertAlmostEqual(res["principal_axis_deg"], 0.5, places=6)
        self.assertFalse(res["all_within_tolerances"])
        self.assertEqual(res["metrics"]["volume"]["status"], "FAIL")
        self.assertEqual(res["metrics"]["principal_axis"]["status"], "FAIL")

    def test_sorted_principal_moments_reorder_matching_axes(self) -> None:
        # Same physical tensor with permuted (moment, eigenvector) pairs must give axis deg = 0.
        a = _gb(pm=[3e-6, 2e-6, 1e-6], axes=[[1, 0, 0], [0, 1, 0], [0, 0, 1]])
        b = _gb(pm=[1e-6, 3e-6, 2e-6], axes=[[0, 0, 1], [1, 0, 0], [0, 1, 0]])
        res = p3.pairwise_metric_diffs(a, b)
        self.assertAlmostEqual(res["principal_inertia_rel"], 0.0, places=12)
        self.assertAlmostEqual(res["principal_axis_deg"], 0.0, places=9)
        self.assertTrue(res["all_within_tolerances"])

    def test_degenerate_axes_skipped_like_baseline(self) -> None:
        a = _gb(pm=[2e-6, 2e-6, 1e-6], axes=[[1, 0, 0], [0, 1, 0], [0, 0, 1]])
        b = _gb(pm=[2e-6, 2e-6, 1e-6], axes=[[0, 1, 0], [1, 0, 0], [0, 0, 1]])
        res = p3.pairwise_metric_diffs(a, b)
        self.assertGreaterEqual(res["metrics"]["principal_axis"]["skipped_degenerate_count"], 1)
        self.assertEqual(res["metrics"]["principal_axis"]["status"], "PASS")

    def test_dict_with_center_of_mass_m_key_and_none_inputs(self) -> None:
        a = {
            "volume_m3": 1.0,
            "surface_area_m2": 2.0,
            "center_of_mass_m": [0.0, 0.0, 0.0],
            "bbox_min": [0.0, 0.0, 0.0],
            "bbox_max": [1.0, 1.0, 1.0],
            "principal_moments_m5": [3.0, 2.0, 1.0],
            "principal_axes": [[1, 0, 0], [0, 1, 0], [0, 0, 1]],
        }
        b = dict(a, center_of_mass_m=[0.0, 0.0, 0.003])
        res = p3.pairwise_metric_diffs(a, b)
        self.assertAlmostEqual(res["cg_dist_m"], 0.003, places=12)

        empty = p3.pairwise_metric_diffs(None, b)
        self.assertEqual(empty["status"], "unavailable")
        self.assertIsNone(empty["volume_rel"])
        self.assertFalse(empty["all_within_tolerances"])

    def test_tolerances_read_at_call_time_not_import_snapshot(self) -> None:
        loose = ToleranceProfile(
            name="patched_loose",
            volume_rel=0.5,
            surface_area_rel=0.5,
            bbox_abs_m=0.1,
            cg_dist_m=0.1,
            principal_inertia_rel=0.5,
            principal_axis_deg=10.0,
        )
        a = _gb(volume=0.001)
        b = _gb(volume=0.0012)
        strict_res = p3.pairwise_metric_diffs(a, b)
        self.assertFalse(strict_res["metrics"]["volume"]["status"] == "PASS")
        with patch.object(p3._baseline_mod, "DEFAULT_CORE_TOLERANCES", loose):
            patched_res = p3.pairwise_metric_diffs(a, b)
        self.assertEqual(patched_res["tolerances"]["name"], "patched_loose")
        self.assertEqual(patched_res["metrics"]["volume"]["status"], "PASS")


class TestModeBParsing(unittest.TestCase):
    def test_from_json_report_and_string_fallback(self) -> None:
        rep = {
            "mode": "B",
            "verdict": "PASS",
            "crosscad_verdict": "strict_topology_pass",
            "summary": {"PASS": 12},
            "metrics": [
                {"metric": "volume", "status": "PASS"},
                {"metric": "surface_area", "status": "PASS"},
            ],
        }
        s = "mode=B | verdict=PASS | crosscad_verdict=strict_topology_pass"
        r = p3.parse_mode_b_result(rep, s)
        self.assertEqual(r["verdict"], "PASS")
        self.assertEqual(r["crosscad_verdict"], "strict_topology_pass")
        self.assertTrue(r["geometry_equivalent_or_better"])
        self.assertTrue(r["sw_mode_b_pass"])

        # JSON report missing crosscad_verdict -> fallback to summary string.
        rep2 = {"mode": "B", "verdict": "PASS"}
        s2 = "mode=B | verdict=PASS | crosscad_verdict=geometry_equivalent"
        r2 = p3.parse_mode_b_result(rep2, s2)
        self.assertEqual(r2["verdict"], "PASS")
        self.assertEqual(r2["crosscad_verdict"], "geometry_equivalent")
        self.assertTrue(r2["geometry_equivalent_or_better"])

        # Space-separated summary without pipes -> regex fallback must not grab crosscad_verdict.
        s3 = "mode=B verdict=PASS crosscad_verdict=geometry_equivalent"
        r3 = p3.parse_mode_b_result(None, s3)
        self.assertEqual(r3["verdict"], "PASS")
        self.assertEqual(r3["crosscad_verdict"], "geometry_equivalent")
        self.assertTrue(r3["geometry_equivalent_or_better"])

    def test_approximated_and_fail_never_count_as_equivalent(self) -> None:
        rep = {"mode": "B", "verdict": "PASS", "crosscad_verdict": "approximated_geometry"}
        r = p3.parse_mode_b_result(rep, None)
        self.assertFalse(r["geometry_equivalent_or_better"])
        self.assertEqual(r["effective_tier_verdict"], "approximated_geometry")

        rep_fail = {
            "mode": "B",
            "verdict": "FAIL",
            "crosscad_verdict": "failed",
            "metrics": [{"metric": "bbox", "status": "FAIL"}],
        }
        rf = p3.parse_mode_b_result(rep_fail, "verdict=FAIL | crosscad_verdict=failed")
        self.assertFalse(rf["geometry_equivalent_or_better"])
        self.assertFalse(rf["sw_mode_b_pass"])
        self.assertEqual(rf["failed_metrics"], ["bbox"])


class TestGraphEnvelopeAndPathRewrite(unittest.TestCase):
    def test_mechdog_envelope_variants(self) -> None:
        g = {"schema_version": "0.8.0-mechdog-draft", "nodes": [{"id": "n1", "type": "sketch"}]}
        cases = [
            ({"ir": {"graph": g, "rebuild_requirements": {}}}, "ir.graph"),
            ({"ir": g, "schema": "mechdog.ir"}, "ir_inline"),
            (g, "bare_graph"),
            ({"graph": g}, "graph_key"),
            ({"artifact": {"ir": {"graph": g}}}, "artifact.ir.graph"),
        ]
        for doc, expected_kind in cases:
            got, kind = p3.extract_graph_from_envelope(doc)
            self.assertIs(got, g)
            self.assertEqual(kind, expected_kind)
            self.assertIs(p3.extract_mechdog_graph(doc), g)

        for bad in (None, {}, {"ir": None}, {"ir": {"graph": None}}, "not_a_dict", 42):
            got, _kind = p3.extract_graph_from_envelope(bad)
            self.assertIsNone(got)
            self.assertIsNone(p3.extract_mechdog_graph(bad))

    def test_rewrite_assembly_paths_non_mutating_and_recursive(self) -> None:
        graph = {
            "schema_version": "crosscad-ir/1.0",
            "nodes": [
                {
                    "id": "c1",
                    "type": "component",
                    "source": {"path": "part_a.SLDPRT"},
                    "transform": [1.0] * 12 + [1.0],
                },
                {
                    "id": "c_sub",
                    "type": "component",
                    "subassembly_graph": {
                        "schema_version": "crosscad-ir/1.0",
                        "nodes": [
                            {
                                "id": "s1",
                                "type": "component",
                                "source": {"path": "sub/part_b.SLDPRT"},
                            },
                            {
                                "id": "s2",
                                "type": "component",
                                "source": {"path": "part_b.SLDPRT"},
                            },
                        ],
                    },
                },
                {
                    "id": "c_missing",
                    "type": "component",
                    "source": {"path": "missing_part.SLDPRT"},
                },
            ],
        }
        before_json = json.dumps(graph, sort_keys=True)
        path_map = {
            "part_a.SLDPRT": r"D:\work\parts\part_a.SLDPRT",
            "part_b": r"D:\work\parts\part_b.SLDPRT",
        }
        out, stats = p3.rewrite_assembly_component_paths(
            graph,
            path_map,
            subasm_save_dir=r"D:\work\subasms",
            set_fixed=True,
        )
        self.assertEqual(json.dumps(graph, sort_keys=True), before_json, "input graph mutated!")

        self.assertEqual(out["nodes"][0]["source"]["path"], r"D:\work\parts\part_a.SLDPRT")
        sub_g = out["nodes"][1]["subassembly_graph"]
        self.assertEqual(sub_g["nodes"][0]["source"]["path"], r"D:\work\parts\part_b.SLDPRT")
        self.assertEqual(sub_g["nodes"][1]["source"]["path"], r"D:\work\parts\part_b.SLDPRT")
        self.assertTrue(out["nodes"][0]["fixed"])
        self.assertTrue(sub_g["nodes"][0]["fixed"])
        self.assertTrue(out["nodes"][1]["fixed"])
        self.assertNotIn("source", out["nodes"][1])
        self.assertIn("save_as", out["nodes"][1])
        self.assertTrue(out["nodes"][1]["save_as"].endswith(".SLDASM"))
        self.assertIn(r"D:\work\subasms", out["nodes"][1]["save_as"])

        self.assertEqual(stats["rewritten_count"], 3)
        self.assertEqual(stats["unresolved_count"], 1)
        self.assertEqual(stats["unresolved_paths"], ["missing_part.SLDPRT"])
        self.assertEqual(stats["subassembly_node_count"], 1)
        self.assertEqual(out.get("document_type"), "assembly")

    def test_creo_normalize_stem_mapping_and_rewrite_on_real_normalizer(self) -> None:
        raw = _synthetic_creo_asm_ir_source()
        exp = normalize_creo_ir_source(raw, source_sha256="a" * 64)
        self.assertEqual(p3.creo_relative_source_name("p3asm_pin", "part"), "p3asm_pin.SLDPRT")

        stems = p3.collect_leaf_source_stems(exp.graph)
        self.assertEqual(stems, ["p3asm_base", "p3asm_cap", "p3asm_pin"])

        leaf_cands = [
            {
                "model_name": nm,
                "candidate_names": [nm],
                "graph": {"nodes": []},
                "source_path": f"C:/fake_creo/{nm}.prt",
            }
            for nm in ("p3asm_base", "p3asm_pin", "p3asm_cap")
        ]
        mapping = p3.map_leaf_exports_to_stems(exp.graph, leaf_cands)
        self.assertTrue(mapping["ok"], mapping)
        self.assertEqual(mapping["unmatched_stems"], [])

        target_paths = {st: rf"D:\work\sw_parts\{st}.SLDPRT" for st in mapping["mapped_stems"]}
        out, info = p3.rewrite_assembly_component_paths(
            exp.graph, target_paths, subasm_save_dir=r"D:\work\sub", set_fixed=True
        )
        # 5 leaf occurrences total: base + 2 pins inside subassembly + top pin + cap = 5.
        self.assertEqual(info["rewritten_count"], 5)
        self.assertEqual(info["unresolved_count"], 0)
        self.assertEqual(info["subassembly_node_count"], 1)
        counts = p3.count_assembly_instances(exp.graph)
        self.assertEqual(counts["top_level_component_count"], 4)
        self.assertEqual(counts["leaf_instance_count"], 5)

        # Also confirm map_leaf_exports_to_stems reports honest unmatched stems.
        bad_map = p3.map_leaf_exports_to_stems(exp.graph, leaf_cands[:1])
        self.assertFalse(bad_map["ok"])
        self.assertEqual(len(bad_map["unmatched_stems"]), 2)


class TestCorePassRateAndAssemblyPackaging(unittest.TestCase):
    def test_core_pass_rate_counts_and_denominator(self) -> None:
        records = [
            {"verdict": "strict_topology_pass"},
            {"verdict": "strict_topology_pass"},
            {"verdict": "geometry_equivalent"},
            {"verdict": "geometry_equivalent"},
            {"verdict": "geometry_equivalent"},
            {"verdict": "approximated_geometry"},
            {"verdict": "approximated_geometry"},
            {"verdict": "gap_blocked"},
            {"verdict": "failed"},
            {"verdict": "failed"},
        ]
        s = p3.compute_core_pass_rate(records)
        self.assertEqual(s["total_core"], 10)
        self.assertEqual(s["strict_topology_pass_count"], 2)
        self.assertEqual(s["geometry_equivalent_count"], 3)
        self.assertEqual(s["geometry_equivalent_or_better_count"], 5)
        self.assertEqual(s["approximated_geometry_count"], 2)
        self.assertAlmostEqual(s["core_geometry_equivalent_or_better_rate"], 0.5, places=12)
        self.assertAlmostEqual(s["core_pass_rate"], 0.5, places=12)
        self.assertEqual(s["gap_blocked_count"], 1)
        self.assertEqual(s["failed_count"], 2)
        self.assertEqual(s["other_or_missing_verdict_count"], 0)

        only_approx = p3.compute_core_pass_rate([{"verdict": "approximated_geometry"}])
        self.assertEqual(only_approx["geometry_equivalent_or_better_count"], 0)
        self.assertEqual(only_approx["core_pass_rate"], 0.0)

        empty = p3.compute_core_pass_rate([])
        self.assertEqual(empty["total_core"], 0)
        self.assertEqual(empty["core_pass_rate"], 0.0)

    def test_build_orchestrator_manifest_topological_order_non_mutating(self) -> None:
        spec = p3.build_sw_to_creo_assembly_graphs()
        manifest = {
            "package_schema": "crosscad-package/1",
            "parts": [
                {
                    "part_key": pk,
                    "source_name": f"{pk}.SLDPRT",
                    "ir_path": f"parts/{pk}.ir.json",
                    "baseline_path": f"parts/{pk}.baseline.json",
                }
                for pk in spec["part_keys"]
            ],
            # Intentionally put parent assembly BEFORE subassembly to test topological sort.
            "assemblies": [
                {
                    "asm_key": "asm_unit_top",
                    "source_name": "asm_unit_top",
                    "ir_path": "assemblies/asm_unit_top.ir.json",
                    "baseline_path": "assemblies/asm_unit_top.baseline.json",
                },
                {
                    "asm_key": "asm_pin_sub",
                    "source_name": "asm_pin_sub",
                    "ir_path": "assemblies/asm_pin_sub.ir.json",
                    "baseline_path": "assemblies/asm_pin_sub.baseline.json",
                },
            ],
            "build_order": [
                *spec["part_keys"],
                "asm_unit_top",
                "asm_pin_sub",
            ],
        }
        snapshot = copy.deepcopy(manifest)
        graphs = {"asm_unit_top": spec["top_ir"], "asm_pin_sub": spec["sub_ir"]}
        out = p3.build_orchestrator_manifest(manifest, graphs)
        self.assertEqual(manifest, snapshot, "input manifest was mutated!")

        for p in out["parts"]:
            self.assertEqual(p["file"], p["ir_path"])
        for a in out["assemblies"]:
            self.assertEqual(a["file"], a["ir_path"])
        order = [(s["kind"], s["key"]) for s in out["build_order"]]
        self.assertTrue(all(k == "part" for k, _ in order[:4]))
        self.assertEqual(
            order[4:],
            [("assembly", "asm_pin_sub"), ("assembly", "asm_unit_top")],
        )

    def test_generated_assembly_graphs_compile_in_creo_pure_compilers(self) -> None:
        # Pure offline compilers: no Creo process or CAD calls.
        spec = p3.build_sw_to_creo_assembly_graphs()
        for pk, g in spec["part_graphs"].items():
            compiled = compile_sw_graph(g)
            self.assertGreater(len(compiled.operations), 0, pk)
        reg = {
            "asm_base": {"model_id": "a" * 32, "model_type": "part"},
            "asm_pin": {"model_id": "b" * 32, "model_type": "part"},
            "asm_cap": {"model_id": "c" * 32, "model_type": "part"},
            "asm_side": {"model_id": "d" * 32, "model_type": "part"},
            "asm_pin_sub": {"model_id": "e" * 32, "model_type": "assembly"},
        }
        sub_c = compile_assembly_fixed(spec["sub_ir"], reg)
        self.assertEqual(len(sub_c.component_plan), 2)
        top_c = compile_assembly_fixed(spec["top_ir"], reg)
        self.assertEqual(len(top_c.component_plan), 4)
        counts = p3.count_assembly_instances(spec["top_ir"], spec["sub_graphs_by_key"])
        self.assertEqual(counts["top_level_component_count"], 4)
        self.assertEqual(counts["top_level_part_instances"], 3)
        self.assertEqual(counts["top_level_subassembly_instances"], 1)
        self.assertEqual(counts["leaf_instance_count"], 5)


class TestKeyAndPathSafetyPureHelpers(unittest.TestCase):
    def test_sanitize_package_part_key(self) -> None:
        k = sww.sanitize_package_part_key("01_extrude_boss_cut_midplane")
        self.assertRegex(k, r"^[a-z][a-z0-9_]{0,30}$")
        self.assertLessEqual(len(k), 31)
        used: set[str] = set()
        k1 = sww.sanitize_package_part_key("Base Part", used_keys=used)
        k2 = sww.sanitize_package_part_key("Base Part", used_keys=used)
        self.assertNotEqual(k1, k2)
        self.assertIn(k1, used)
        self.assertIn(k2, used)


class TestMockedNetworkAndSubprocessContracts(unittest.TestCase):
    def test_probe_sw_health_uses_proxy_disabled_opener(self) -> None:
        fake_resp = unittest.mock.MagicMock()
        fake_resp.status = 200
        fake_resp.read.return_value = b'{"status":"ok","comAttached":false}'
        fake_resp.__enter__ = unittest.mock.MagicMock(return_value=fake_resp)
        fake_resp.__exit__ = unittest.mock.MagicMock(return_value=False)
        fake_opener = unittest.mock.MagicMock()
        fake_opener.open.return_value = fake_resp

        with patch("urllib.request.build_opener", return_value=fake_opener) as mock_build:
            res = p3._probe_sw_health("http://localhost:5001/health", timeout_s=2.0)

        self.assertTrue(res["ok"])
        self.assertEqual(res["http_status"], 200)
        self.assertEqual(res["json"]["comAttached"], False)
        self.assertEqual(mock_build.call_count, 1)
        args, _ = mock_build.call_args
        self.assertTrue(args)
        self.assertTrue(
            any(isinstance(h, urllib.request.ProxyHandler) and h.proxies == {} for h in args)
        )
        fake_opener.open.assert_called_once_with("http://localhost:5001/health", timeout=2.0)

    def test_run_sw_batch_uses_dash_b_temp_cwd_and_parses_marker(self) -> None:
        payload = {"batch_status": "completed", "sw_version": "34.0.1.0", "results": []}
        fake_completed = subprocess.CompletedProcess(
            args=["fake"],
            returncode=0,
            stdout=f"some banner\n{sww.MARKER}\n{json.dumps(payload)}\n",
            stderr="",
        )
        sw_repo = Path(r"D:\fake_sw_repo")
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            with patch("subprocess.run", return_value=fake_completed) as mock_run:
                out = p3._run_sw_batch(
                    r"D:\fake_sw_repo\.venv\Scripts\python.exe",
                    sw_repo,
                    r"D:\fake_sw_runtime\sw_exec.exe",
                    [{"action": "ensure_ready"}],
                    work_root=tmp_path / "work",
                    report_dir=tmp_path / "report",
                    timeout_s=10.0,
                    tag="unit_test_mock",
                )
            self.assertEqual(out["batch_status"], "completed")
            self.assertEqual(out["sw_version"], "34.0.1.0")
            self.assertEqual(mock_run.call_count, 1)
            _args, kwargs = mock_run.call_args
            cmd_list = _args[0]
            self.assertIn("-B", cmd_list)
            cwd_str = str(kwargs["cwd"])
            self.assertNotIn(str(sw_repo), cwd_str)
            self.assertIn(str(tmp_path.resolve()), cwd_str)
            self.assertEqual(kwargs["env"].get("PYTHONDONTWRITEBYTECODE"), "1")
            self.assertIn(str(tmp_path.resolve()), kwargs["env"].get("P3_SW_WORK_DIR", ""))

    def test_sw_batch_infrastructure_failure_synthesizes_all_items_no_dropped_denominator(
        self,
    ) -> None:
        cmds = [
            {
                "action": "build_graph_and_mode_b",
                "items": [{"case_name": "c1"}, {"case_name": "c2"}, {"case_name": "c3"}],
            }
        ]
        with patch.object(
            p3, "_run_sw_batch", side_effect=p3.SwWorkerInfrastructureError("simulated timeout")
        ):
            out, ready = p3._ensure_sw_ready_in_batch(
                "sw_py",
                r"D:\fake_sw_repo",
                None,
                cmds,
                work_root="D:\\tmp\\p3_unit_nonexistent_cwd",
                report_dir="D:\\tmp\\p3_unit_nonexistent_report",
            )
        self.assertEqual(out["batch_status"], "infrastructure_error")
        self.assertIsNotNone(ready)
        self.assertEqual(ready.get("status"), "error")
        cr = out["command_results"][0]
        self.assertEqual(len(cr["items"]), 3)
        for it in cr["items"]:
            self.assertEqual(it["status"], "error")
            self.assertFalse(it["native_executed"])
            self.assertFalse(it["saved_reloaded"])


class TestSummarizersAndChainSeriality(unittest.TestCase):
    def test_summarize_sw_to_creo_assembly_orch_flags(self) -> None:
        spec = p3.build_sw_to_creo_assembly_graphs()
        parts = [
            {
                "part_key": pk,
                "status": "succeeded",
                "model_id": "m" * 32,
                "saved_file_reloaded_and_verified": True,
            }
            for pk in ("asm_base", "asm_pin", "asm_cap", "asm_side")
        ]
        asms = [
            {
                "asm_key": "asm_pin_sub",
                "status": "assembly_fixed_pass",
                "saved_file_reloaded_and_verified": True,
            },
            {
                "asm_key": "asm_unit_top",
                "status": "assembly_fixed_pass",
                "saved_file_reloaded_and_verified": True,
                "pose_comparison": {
                    "verdict": "assembly_fixed_pass",
                    "instance_count_expected": 4,
                    "instance_count_actual": 4,
                    "max_trans_err_mm": 0.01,
                },
            },
        ]
        good = p3._summarize_sw_to_creo_assembly_orch(
            spec, {"overall_status": "pass", "parts": parts, "assemblies": asms}, {}
        )
        self.assertTrue(good["native_executed"])
        self.assertTrue(good["saved_reloaded"])
        self.assertTrue(good["instance_count_match"])
        self.assertEqual(good["verdict"], "assembly_fixed_pass")
        self.assertEqual(good["expected_instance_counts"]["leaf_instance_count"], 5)

        bad_reload = copy.deepcopy(asms)
        bad_reload[1]["saved_file_reloaded_and_verified"] = False
        bad = p3._summarize_sw_to_creo_assembly_orch(
            spec, {"overall_status": "pass", "parts": parts, "assemblies": bad_reload}, {}
        )
        self.assertTrue(bad["native_executed"])
        self.assertFalse(bad["saved_reloaded"])
        self.assertEqual(bad["verdict"], "failed")

    def test_merge_mode_b_case_results_preserves_denominator(self) -> None:
        prepared = [
            {
                "case_name": "c_ok",
                "fixture": "c_ok.json",
                "creo_build_ok": True,
                "export_ir_source_ok": True,
                "source_sha256_unchanged": True,
                "_baseline_dict": {"volume_m3": 0.001},
                "_approximated": False,
            },
            {
                "case_name": "c_bad_creo",
                "fixture": "c_bad_creo.json",
                "creo_build_ok": False,
                "export_ir_source_ok": False,
            },
        ]
        sw_by_case = {
            "c_ok": {
                "status": "ok",
                "native_executed": True,
                "saved_reloaded": True,
                "reloaded_analysis_doc": {},
                "mode_b_report": {"verdict": "PASS", "metrics": {"volume": {"status": "PASS"}}},
                "mode_b_summary": "verdict=PASS | crosscad_verdict=geometry_equivalent",
            }
        }
        prepared[0].update(creo_source_saved_reloaded=True, creo_source_native_executed=True)
        with (
            patch.object(p3, "extract_sw_baseline", return_value=_gb()),
            patch.object(p3, "creo_baseline_to_geometric", return_value=_gb()),
            patch.object(
                p3,
                "_compare_sw_gb_to_creo_gb",
                return_value={"verdict": "geometry_equivalent", "metrics": {}},
            ),
        ):
            cases = p3._merge_mode_b_case_results(
                prepared, {"c_bad_creo": "creo failed"}, sw_by_case
            )
        self.assertEqual(len(cases), 2)
        by_name = {c["case_name"]: c for c in cases}
        self.assertEqual(by_name["c_ok"]["verdict"], "geometry_equivalent")
        self.assertTrue(by_name["c_ok"]["native_executed"])
        self.assertEqual(by_name["c_bad_creo"]["verdict"], "failed")
        self.assertFalse(by_name["c_bad_creo"]["native_executed"])
        self.assertFalse(by_name["c_bad_creo"]["saved_reloaded"])

    def _run_chain_a_scenario(self, hop2_reload: bool) -> tuple[dict, list[str]]:
        events: list[str] = []
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            fp = tmp_path / "01_core.ir.json"
            fp.write_text('{"nodes": []}', encoding="utf-8")

            def fake_sw_batch(commands, *, timeout_s, tag, subdir):
                events.append("SW")
                is_hop0 = "hop0" in tag
                if is_hop0:
                    p_sldprt = (
                        tmp_path / "roundtrip" / fp.stem / "chain_a" / f"{fp.stem}_hop0_sw.SLDPRT"
                    )
                    p_sldprt.parent.mkdir(parents=True, exist_ok=True)
                    p_sldprt.write_bytes(b"mock_sw_hop0_sldprt_bytes")
                item = {
                    "key": fp.stem,
                    "status": "ok",
                    "native_executed": True,
                    "saved_reloaded": True if is_hop0 else hop2_reload,
                    "part_ir_path": str(tmp_path / "pkg" / "01.ir.json"),
                    "analysis_doc": {"hop": 0},
                    "reloaded_analysis_doc": {"hop": 2},
                    "sw_version": "SW-2026-mock",
                    "elapsed_s": 1.0,
                }
                return (
                    {
                        "batch_status": "completed",
                        "ready_result": {"status": "ok", "sw_version": "SW-2026-mock"},
                        "command_results": [{"items": [item]}],
                        "sw_version": "SW-2026-mock",
                    },
                    {"status": "ok", "sw_version": "SW-2026-mock"},
                )

            fake_client = SimpleNamespace()
            fake_cfg = SimpleNamespace(
                work_root=tmp_path,
                sketch_mode="frozen",
                sw_batch=fake_sw_batch,
            )

            async def mock_build_creo(client, **kwargs):
                events.append("CREO_BUILD")
                return {
                    "ok": True,
                    "status_ok": True,
                    "native_executed": True,
                    "saved_reloaded": True,
                    "model_id": "m" * 32,
                    "elapsed_s": 1.0,
                    "job_status": "succeeded",
                    "job_id": "job1",
                    "error": None,
                }

            async def mock_measure_creo(client, model_id):
                events.append("CREO_MEASURE")
                return {}, {}

            async def mock_export_creo(client, model_id, label, out_dir):
                events.append("CREO_EXPORT")
                return {
                    "ok": True,
                    "source_sha256_unchanged": True,
                    "elapsed_s": 0.5,
                    "graph_path": str(Path(out_dir) / "g.json"),
                    "exported": SimpleNamespace(
                        graph={"schema_version": "crosscad-ir/1.0", "nodes": []},
                        baseline={"volume_m3": 0.001},
                        approximated=False,
                    ),
                }

            infra_errors: list[str] = []
            source_checks: list[bool] = []
            with (
                patch.object(p3, "_build_creo_from_ir", side_effect=mock_build_creo),
                patch.object(p3, "_measure_creo_part", side_effect=mock_measure_creo),
                patch.object(p3, "_export_creo_ir_source", side_effect=mock_export_creo),
                patch.object(p3, "extract_sw_baseline", side_effect=lambda d: _gb()),
                patch.object(p3, "extract_creo_measurement", return_value=_gb()),
            ):
                rec = asyncio.run(
                    p3._roundtrip_chain_a(fake_client, fake_cfg, fp, infra_errors, source_checks)
                )
            self.assertEqual(infra_errors, [])
            self.assertTrue(source_checks)
            self.assertTrue(all(source_checks))
        return rec, events

    def test_roundtrip_chain_a_strict_serial_and_full_pass(self) -> None:
        rec, events = self._run_chain_a_scenario(hop2_reload=True)
        self.assertEqual(events, ["SW", "CREO_BUILD", "CREO_MEASURE", "CREO_EXPORT", "SW"])
        self.assertTrue(rec["native_executed"])
        self.assertTrue(rec["saved_reloaded"])
        self.assertTrue(rec["full_two_hop_completed"])
        self.assertEqual(rec["status"], "ok")
        self.assertEqual(rec["sw_version"], "SW-2026-mock")

    def test_roundtrip_chain_a_flags_never_hardcoded_when_hop2_not_reloaded(self) -> None:
        rec, events = self._run_chain_a_scenario(hop2_reload=False)
        self.assertEqual(events, ["SW", "CREO_BUILD", "CREO_MEASURE", "CREO_EXPORT", "SW"])
        self.assertTrue(rec["native_executed"])
        self.assertFalse(rec["saved_reloaded"])
        self.assertFalse(rec["full_two_hop_completed"])
        self.assertEqual(rec["status"], "partial_or_failed")


class P3LiveBugfixRegressionTests(unittest.TestCase):
    def test_sketch_datum_normalization_fixes_mismatched_frame_plane(self) -> None:
        g = {
            "nodes": [
                {
                    "id": "sk_shaft",
                    "type": "sketch",
                    "ref": {"datum": "front", "offset": 0.0},
                    "frame": {
                        "origin": [0.0, 0.0, 0.0],
                        "xdir": [1.0, 0.0, 0.0],
                        "ydir": [0.0, 0.0, 1.0],
                    },
                    "profile": [{"kind": "line", "x1": 0.015, "y1": 0.0, "x2": 0.015, "y2": 0.06}],
                }
            ]
        }
        orig = copy.deepcopy(g)
        norm, fixes = sww.normalize_sketch_datum_for_frame(g)
        self.assertEqual(g, orig)  # non-mutating
        self.assertEqual(len(fixes), 1)
        self.assertEqual(norm["nodes"][0]["ref"]["datum"], "top")
        self.assertAlmostEqual(norm["nodes"][0]["ref"]["offset"], 0.0)
        # Frame itself is untouched so 2D->3D coordinates are preserved.
        self.assertEqual(norm["nodes"][0]["frame"], g["nodes"][0]["frame"])

        # Consistent SW front frame (x=X, y=Y -> normal +Z) is left untouched.
        ok_g = copy.deepcopy(g)
        ok_g["nodes"][0]["frame"]["ydir"] = [0.0, 1.0, 0.0]
        ok_norm, ok_fixes = sww.normalize_sketch_datum_for_frame(ok_g)
        self.assertEqual(ok_fixes, [])
        self.assertEqual(ok_norm["nodes"][0]["ref"]["datum"], "front")

    def test_mode_b_topology_prefix_workaround_keeps_raw_and_gates_extra_checks(self) -> None:
        extra_ok = {
            "inertia_diag_ok": True,
            "inertia_prod_ok": True,
            "principal_moments_ok": True,
            "principal_axes_ok": True,
            "body_volumes_ok": True,
        }
        metrics = [
            {"metric": "mass.volume_m3", "status": "PASS"},
            {"metric": "mass.surface_area_m2", "status": "PASS"},
            *({"metric": f"mass.cg.{ax}", "status": "PASS"} for ax in "xyz"),
            *(
                {"metric": f"bbox.{side}_{ax}", "status": "PASS"}
                for side in ("min", "max")
                for ax in "xyz"
            ),
            {"metric": "topology.bodies", "status": "PASS"},
            {"metric": "topology.faces", "status": "FAIL"},
            {"metric": "topology.edges", "status": "FAIL"},
        ]
        rep = {
            "mode": "spec",
            "verdict": "FAIL",
            "crosscad_verdict": "failed",
            "metrics": metrics,
            "crosscad_extra_checks": dict(extra_ok),
        }
        r = p3.parse_mode_b_result(rep, "verdict=FAIL | crosscad_verdict=failed")
        for incomplete in ([], metrics[1:], [{"metric": "volume", "status": "SKIPPED"}]):
            bad = p3.parse_mode_b_result(dict(rep, metrics=incomplete), None)
            self.assertFalse(bad["geometry_equivalent_or_better"])
        # Raw SW verdict fields untouched.
        self.assertEqual(r["verdict"], "FAIL")
        self.assertEqual(r["crosscad_verdict"], "failed")
        self.assertFalse(r["sw_mode_b_pass"])
        self.assertTrue(r["sw_bug_topology_name_prefix_workaround"])
        self.assertEqual(r["effective_tier_verdict"], "geometry_equivalent")
        self.assertTrue(r["geometry_equivalent_or_better"])

        # Non-topology failure (e.g. volume) must never be recomputed to a pass.
        rep_bad = copy.deepcopy(rep)
        rep_bad["metrics"][0]["status"] = "FAIL"
        rb = p3.parse_mode_b_result(rep_bad, None)
        self.assertEqual(rb["effective_tier_verdict"], "failed")
        self.assertFalse(rb["geometry_equivalent_or_better"])

        # Failed extra physical check (inertia/principal axis) must never pass.
        rep_extra = copy.deepcopy(rep)
        rep_extra["crosscad_extra_checks"]["principal_axes_ok"] = False
        re_ = p3.parse_mode_b_result(rep_extra, None)
        self.assertEqual(re_["effective_tier_verdict"], "failed")
        self.assertFalse(re_["geometry_equivalent_or_better"])

    def test_map_stems_via_ir_source_labels_handles_multi_instance_and_subasm(self) -> None:
        raw = {
            "components": [
                {"feat_name": "BASE_1", "model_name": "C_AAAA_0", "model_type": "part"},
                {
                    "feat_name": "SUB_1",
                    "model_name": "C_AAAA_1",
                    "model_type": "assembly",
                    "subassembly": {
                        "components": [
                            {
                                "feat_name": "PIN_LEFT",
                                "model_name": "C_BBBB_0",
                                "model_type": "part",
                            },
                            {
                                "feat_name": "PIN_RIGHT",
                                "model_name": "C_BBBB_1",
                                "model_type": "part",
                            },
                        ]
                    },
                },
                {"feat_name": "PIN_EXTRA", "model_name": "C_AAAA_2", "model_type": "part"},
            ]
        }
        g = {
            "nodes": [
                {"id": "n1", "type": "component", "source": {"path": "c_aaaa_0.SLDPRT"}},
                {
                    "id": "n2",
                    "type": "component",
                    "subassembly_graph": {
                        "nodes": [
                            {
                                "id": "n1",
                                "type": "component",
                                "source": {"path": "c_bbbb_0.SLDPRT"},
                            },
                            {
                                "id": "n2",
                                "type": "component",
                                "source": {"path": "c_bbbb_1.SLDPRT"},
                            },
                        ]
                    },
                },
                {"id": "n3", "type": "component", "source": {"path": "c_aaaa_2.SLDPRT"}},
            ]
        }
        label_map = {"base_1": "base", "pin_left": "pin", "pin_right": "pin", "pin_extra": "pin"}
        graphs = {"base": {"graph": {"g": "base"}}, "pin": {"graph": {"g": "pin"}}}
        m = p3.map_stems_via_ir_source_labels(raw, g, label_map, graphs)
        self.assertTrue(m["ok"])
        self.assertEqual(len(m["stem_to_part"]), 4)
        self.assertEqual(m["unmatched_stems"], [])
        self.assertEqual(m["stem_to_part"]["c_bbbb_1"]["graph"], {"g": "pin"})
        self.assertEqual(m["stem_to_part"]["c_aaaa_0"]["graph"], {"g": "base"})

    def test_through_all_cut_uses_into_material_even_with_explicit_reversed(self) -> None:
        sk = {
            "id": "n3",
            "type": "sketch",
            "ref": {"datum": "front", "offset": 0.015},
            "frame": {
                "origin": [0.0, 0.0, 0.015],
                "xdir": [1.0, 0.0, 0.0],
                "ydir": [0.0, 1.0, 0.0],
            },
            "profile": [{"kind": "circle", "cx": -0.02, "cy": 0.0, "diameter": 0.01}],
        }
        cut = {
            "id": "n4",
            "type": "extrude",
            "operation": "cut",
            "end": "through_all",
            "reversed": False,
            "sketch": "n3",
        }
        boss = {
            "id": "n2",
            "type": "extrude",
            "operation": "boss",
            "end": "blind",
            "depth": 0.015,
            "sketch": "n3",
        }
        # Use a base sketch + boss then the through_all cut (same topology as 09_hole_plate).
        sk0 = dict(
            sk,
            id="n1",
            ref={"datum": "front"},
            frame={"origin": [0.0, 0.0, 0.0], "xdir": [1.0, 0.0, 0.0], "ydir": [0.0, 1.0, 0.0]},
            profile=[{"kind": "rectangle", "cx": 0.0, "cy": 0.0, "width": 0.08, "height": 0.05}],
        )
        boss["sketch"] = "n1"
        g = {
            "schema_version": "crosscad-ir/1.0",
            "units": "meters",
            "auto_generated": True,
            "nodes": [sk0, boss, sk, cut],
        }
        compiled = compile_sw_graph(g)
        cut_op = next(op for op in compiled.raw_operations if op.get("label") == "n4")
        self.assertEqual(cut_op["depth_type"], "through_all")
        self.assertTrue(cut_op.get("into_material"))
        self.assertNotIn("direction", cut_op)


if __name__ == "__main__":
    unittest.main()
