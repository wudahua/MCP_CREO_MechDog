"""P2 dual-schema, crosscad-package/1 baseline, circle, and D6/D7 regression tests (MIT)."""

from __future__ import annotations

import json
import math
import tempfile
import unittest
from pathlib import Path

from creo_mechdog.crosscad import CrossCADCompilationError, compile_sw_graph
from creo_mechdog.crosscad.baseline import (
    compare_against_baseline,
    extract_creo_measurement,
    extract_sw_baseline,
    symmetric_eigen_3x3,
)
from creo_mechdog.crosscad.exporter import normalize_creo_ir_source
from creo_mechdog.crosscad.profile import (
    ALLOWED_SCHEMA_VERSIONS,
    load_ir_document,
    validate_profile,
)
from creo_mechdog.schema import validate_operations

_FRAME_XY = {"origin": [0.0, 0.0, 0.0], "xdir": [1.0, 0.0, 0.0], "ydir": [0.0, 1.0, 0.0]}


def _graph(nodes: list[dict], schema: str = "crosscad-ir/1.0") -> dict:
    return {"schema_version": schema, "units": "meters", "nodes": nodes}


def _matmul(a, b):
    return [[sum(a[i][k] * b[k][j] for k in range(3)) for j in range(3)] for i in range(3)]


class SchemaAndCircleTests(unittest.TestCase):
    def test_allowlist_dual_and_unknown_rejected(self) -> None:
        self.assertEqual(
            ALLOWED_SCHEMA_VERSIONS,
            {
                "0.8.0-mechdog-draft",
                "crosscad-ir/1.0",
                "crosscad-ir/1.1",
                "crosscad-ir/1.2",
                "crosscad-ir/1.3",
                "crosscad-ir/1.4",
                "crosscad-ir/1.5",
            },
        )
        box = {"id": "b1", "type": "box", "width": 0.05, "depth": 0.04, "height": 0.02}
        for sv in ("crosscad-ir/1.0", "0.8.0-mechdog-draft"):
            rep = validate_profile(_graph([box], schema=sv))
            self.assertTrue(rep.ok, msg=str(rep.errors))
            comp = compile_sw_graph(_graph([box], schema=sv))
            self.assertEqual(comp.schema_version, sv)
            self.assertTrue(validate_operations(comp.raw_operations))

    def test_circle_radius_and_diameter_compatible(self) -> None:
        def circle_prim(prim):
            return _graph(
                [
                    {
                        "id": "sk_c",
                        "type": "sketch",
                        "frame": _FRAME_XY,
                        "profile": [{"kind": "circle", "cx": 0.01, "cy": -0.02, **prim}],
                    },
                    {
                        "id": "ex_c",
                        "type": "extrude",
                        "sketch": "sk_c",
                        "depth": 0.01,
                        "operation": "boss",
                    },
                ]
            )

        g_rad = circle_prim({"radius": 0.005})
        self.assertTrue(validate_profile(g_rad).ok)
        comp = compile_sw_graph(g_rad)
        circles = [
            e
            for op in comp.raw_operations
            for e in op.get("entities", [])
            if e.get("type") == "circle"
        ]
        self.assertEqual(len(circles), 1)
        self.assertAlmostEqual(circles[0]["radius"], 5.0)
        self.assertEqual(circles[0]["center"], [10.0, -20.0])

        g_dia = circle_prim({"diameter": 0.02})
        self.assertTrue(validate_profile(g_dia).ok)
        comp_dia = compile_sw_graph(g_dia)
        circles_d = [
            e
            for op in comp_dia.raw_operations
            for e in op.get("entities", [])
            if e.get("type") == "circle"
        ]
        self.assertAlmostEqual(circles_d[0]["radius"], 10.0)

        # Diameter takes precedence when both are present (same rule as source normalize).
        g_both = circle_prim({"diameter": 0.02, "radius": 0.005})
        self.assertTrue(validate_profile(g_both).ok)
        comp_both = compile_sw_graph(g_both)
        circles_b = [
            e
            for op in comp_both.raw_operations
            for e in op.get("entities", [])
            if e.get("type") == "circle"
        ]
        self.assertAlmostEqual(circles_b[0]["radius"], 10.0)

        for bad in (
            {},
            {"radius": 0.0},
            {"radius": -0.01},
            {"diameter": 0.0},
            {"diameter": -1.0, "radius": 0.005},
        ):
            rep = validate_profile(circle_prim(bad))
            self.assertFalse(rep.ok, msg=f"expected rejection for {bad}")
            self.assertIn("INVALID_PROFILE_PRIMITIVE", [e["code"] for e in rep.errors])


class PackageBaselineTests(unittest.TestCase):
    @staticmethod
    def _package_baseline(
        basis: str | None = "solidworks_GetExtremePoint_tight (faces<=300)", **extra
    ) -> dict:
        bbox = {
            "min": [0.0, 0.0, 0.0],
            "max": [0.1, 0.05, 0.02],
            "size": [0.1, 0.05, 0.02],
        }
        if basis is not None:
            bbox["basis"] = basis
        out = {
            "units": "SI (meters, kg, kg*m^2)",
            "source_cad": "solidworks",
            "source_sha256": "ab" * 32,
            "material_density_kg_m3": 1000.0,
            "topology": {"bodies": 1, "surface_bodies": 0, "faces": 6, "edges": 12, "vertices": 8},
            "mass_properties": {
                "volume_m3": 1.0e-4,
                "surface_area_m2": 2.0e-2,
                "center_of_mass_m": [0.01, 0.02, 0.03],
                "inertia_com_kg_m2": {
                    "Ixx": 50.0,
                    "Iyy": 80.0,
                    "Izz": 120.0,
                    "Ixy": -2.0,
                    "Ixz": 1.0,
                    "Iyz": -0.5,
                    "inertia_product_sign": "solidworks_engineering",
                },
            },
            "tight_bbox_m": bbox,
            "per_body_volumes_m3_sorted": [1.0e-4],
        }
        out.update(extra)
        return out

    @staticmethod
    def _matching_creo():
        # Physical (physics_iso) tensor in m^5; solidworks_engineering off-diagonals above are -density*T_off.
        t_m5 = [[0.05, 0.002, -0.001], [0.002, 0.08, 0.0005], [-0.001, 0.0005, 0.12]]
        evals, evecs = symmetric_eigen_3x3(t_m5)
        tensor_mm5 = [[v * 1e15 for v in row] for row in t_m5]
        pa_cols = [[evecs[c][r] for c in range(3)] for r in range(3)]
        mp = {
            "volume_mm3": 1.0e5,
            "surface_area_mm2": 2.0e4,
            "center_of_volume_mm": [10.0, 20.0, 30.0],
            "density_g_cm3": 1.0,
            "inertia": {
                "unit": "mm^5",
                "about_cg": {"tensor": tensor_mm5},
                "principal_moments": [e * 1e15 for e in evals],
                "principal_axes": pa_cols,
            },
        }
        insp = {
            "bodies": [{"id": 1}],
            "surfaces": [{}] * 6,
            "edges": [{}] * 12,
            "vertex_count": 8,
            "bounding_box_mm": {
                "min": [0.0, 0.0, 0.0],
                "max": [100.0, 50.0, 20.0],
                "size": [100.0, 50.0, 20.0],
            },
            "bounding_box_status": {"basis": "tessellated_solid_union"},
        }
        return extract_creo_measurement(mp, insp)

    def test_tight_bbox_basis_variants_pass_and_conservative_blocked(self) -> None:
        creo = self._matching_creo()
        for basis in (
            "solidworks_GetExtremePoint_tight (faces<=300)",
            "extreme_point_tight",
            "extreme_point",
        ):
            bl = extract_sw_baseline(self._package_baseline(basis=basis))
            self.assertEqual(bl.bbox_basis, "extreme_point", msg=basis)
            self.assertEqual(bl.cg_m, [0.01, 0.02, 0.03])
            self.assertEqual(bl.topology["bodies"], 1)
            self.assertEqual(bl.per_body_volumes_m3_sorted, [1.0e-4])
            res = compare_against_baseline(bl, creo, native_executed=True, saved_reloaded=True)
            self.assertIn(
                res["verdict"], ("geometry_equivalent", "strict_topology_pass"), msg=str(res)
            )

        # v0.17.4 bbox_method / bbox_is_conservative naming without basis string.
        bl_v0174 = extract_sw_baseline(
            self._package_baseline(
                basis=None, bbox_method="extreme_point_tight", bbox_is_conservative=False
            )
        )
        self.assertEqual(bl_v0174.bbox_basis, "extreme_point")
        res = compare_against_baseline(bl_v0174, creo, native_executed=True, saved_reloaded=True)
        self.assertIn(res["verdict"], ("geometry_equivalent", "strict_topology_pass"), msg=str(res))

        # Conservative body_box envelopes must stay cross-basis protected (UNKNOWN, never PASS).
        for bl_doc in (
            self._package_baseline(basis="solidworks_GetBodyBox (faces>300)"),
            self._package_baseline(basis="body_box"),
            self._package_baseline(
                basis=None, bbox_method="body_box_conservative", bbox_is_conservative=True
            ),
            self._package_baseline(basis="extreme_point", bbox_is_conservative=True),
            # Even if tight basis text lingers, explicit conservative flags win.
            self._package_baseline(
                basis="solidworks_GetExtremePoint_tight (faces<=300)",
                bbox_method="body_box_conservative",
                bbox_is_conservative=True,
            ),
        ):
            bl_bad = extract_sw_baseline(bl_doc)
            self.assertNotIn(bl_bad.bbox_basis, (None, "extreme_point"))
            res_bad = compare_against_baseline(
                bl_bad, creo, native_executed=True, saved_reloaded=True
            )
            self.assertEqual(res_bad["verdict"], "failed")
            self.assertEqual(res_bad["reason_code"], "METRIC_UNKNOWN")

    def test_execute_ir_file_crosscad_package_routes_crosscad(self) -> None:
        import asyncio
        from unittest.mock import patch

        from creo_mechdog import server

        graph = _graph([{"id": "b1", "type": "box", "width": 0.02, "depth": 0.03, "height": 0.01}])
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "parts").mkdir()
            ir_p = root / "parts" / "box_a.ir.json"
            ir_p.write_text(json.dumps(graph), encoding="utf-8")
            (root / "parts" / "box_a.baseline.json").write_text(
                json.dumps(self._package_baseline()), encoding="utf-8"
            )
            with (
                patch.object(server.startup, "require_ready", return_value=None),
                patch.object(
                    server.general, "submit", return_value={"job_id": "j_p2", "model_id": "m_p2"}
                ) as mock_submit,
            ):
                res = asyncio.run(server.creo_execute_ir(ir_file=str(ir_p)))
            mock_submit.assert_called_once()
            self.assertEqual(res["ir_compilation"]["compiler"], "crosscad")
            self.assertEqual(res["ir_compilation"]["schema_version"], "crosscad-ir/1.0")
            self.assertTrue(str(res["ir_file"]["baseline_path"]).endswith("box_a.baseline.json"))

    def test_package_dir_ir_file_and_extract_baseline_from_paths(self) -> None:
        graph = _graph(
            [
                {
                    "id": "sk_box",
                    "type": "sketch",
                    "frame": _FRAME_XY,
                    "profile": [{"kind": "circle", "radius": 0.01}],
                },
                {
                    "id": "ex_box",
                    "type": "extrude",
                    "sketch": "sk_box",
                    "depth": 0.02,
                    "operation": "boss",
                },
            ]
        )
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "parts").mkdir()
            (root / "manifest.json").write_text(
                json.dumps(
                    {
                        "package_schema": "crosscad-package/1",
                        "ir_schema": "crosscad-ir/1.0",
                        "parts": [],
                    }
                ),
                encoding="utf-8",
            )
            ir_p = root / "parts" / "p_cyl.ir.json"
            bl_p = root / "parts" / "p_cyl.baseline.json"
            ir_p.write_text(json.dumps(graph), encoding="utf-8")
            bl_p.write_text(json.dumps(self._package_baseline()), encoding="utf-8")

            loaded, rec = load_ir_document(ir_p, require_absolute=True)
            self.assertEqual(loaded["schema_version"], "crosscad-ir/1.0")
            self.assertEqual(rec["package_schema"], "crosscad-package/1")
            self.assertEqual(rec["baseline_path"], str(bl_p.resolve()))
            comp = compile_sw_graph(loaded)
            self.assertTrue(comp.raw_operations)

            for bl in (
                extract_sw_baseline(ir_p),
                extract_sw_baseline(bl_p),
                extract_sw_baseline(
                    loaded, baseline_doc=json.loads(bl_p.read_text(encoding="utf-8"))
                ),
            ):
                self.assertAlmostEqual(bl.volume_m3 or 0.0, 1.0e-4)
                self.assertEqual(bl.bbox_basis, "extreme_point")


class D6D7SemanticsTests(unittest.TestCase):
    def test_d6_thicken_both_doubles_total_thickness(self) -> None:
        base_nodes = [
            {
                "id": "sk_s",
                "type": "sketch",
                "frame": _FRAME_XY,
                "profile": [{"kind": "rectangle", "width": 0.04, "height": 0.04}],
            },
            {"id": "se_1", "type": "surface_extrude", "sketch": "sk_s", "depth": 0.01},
        ]
        for sw_side, exp_creo_side, exp_mm in (
            ("both", "symmetric", 4.0),
            ("side1", "positive", 2.0),
            ("side2", "negative", 2.0),
        ):
            g = _graph(
                base_nodes
                + [
                    {
                        "id": "th_1",
                        "type": "thicken",
                        "surface": "se_1",
                        "thickness": 0.002,
                        "side": sw_side,
                    }
                ]
            )
            comp = compile_sw_graph(g)
            th_ops = [op for op in comp.raw_operations if op["op"] == "thicken"]
            self.assertEqual(len(th_ops), 1)
            self.assertAlmostEqual(th_ops[0]["thickness"], exp_mm)
            self.assertEqual(th_ops[0]["side"], exp_creo_side)
            self.assertTrue(validate_operations(comp.raw_operations))

    def test_d7_move_copy_body_translation_and_rotation_guard(self) -> None:
        # Euler correspondence: IR rotate=[rx,ry,rz] (rad) -> degrees [rx_d,ry_d,rz_d];
        # sequential XROT, YROT, ZROT about fixed CSYS axes gives R = Rz(z) @ Ry(y) @ Rx(x).
        rx, ry, rz = (math.radians(a) for a in (15.0, 25.0, -40.0))
        cx, sx, cy, sy, cz, sz = (
            math.cos(rx),
            math.sin(rx),
            math.cos(ry),
            math.sin(ry),
            math.cos(rz),
            math.sin(rz),
        )
        r_expected = [
            [cz * cy, cz * sy * sx - sz * cx, cz * sy * cx + sz * sx],
            [sz * cy, sz * sy * sx + cz * cx, sz * sy * cx - cz * sx],
            [-sy, cy * sx, cy * cx],
        ]
        m_x = [[1, 0, 0], [0, cx, -sx], [0, sx, cx]]
        m_y = [[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]]
        m_z = [[cz, -sz, 0], [sz, cz, 0], [0, 0, 1]]
        r_sequential = _matmul(m_z, _matmul(m_y, m_x))
        for row_a, row_b in zip(r_expected, r_sequential):
            for va, vb in zip(row_a, row_b):
                self.assertAlmostEqual(va, vb, places=12)
        degs = [round(math.degrees(a), 6) for a in (rx, ry, rz)]
        self.assertEqual(degs, [15.0, 25.0, -40.0])

        base_box = {"id": "b1", "type": "box", "width": 0.02, "depth": 0.02, "height": 0.02}
        g_trans = _graph(
            [
                base_box,
                {
                    "id": "mv_t",
                    "type": "move_copy_body",
                    "bodies": ["b1"],
                    "translate": [0.03, -0.01, 0.005],
                    "rotate": [0.0, 0.0, 0.0],
                    "copy": True,
                    "num_copies": 2,
                },
            ]
        )
        comp = compile_sw_graph(g_trans)
        gt_ops = [op for op in comp.raw_operations if op["op"] == "geometry_transform"]
        self.assertEqual(len(gt_ops), 2)
        self.assertEqual(gt_ops[0]["rotation"], [0.0, 0.0, 0.0])
        self.assertEqual(gt_ops[0]["translation"], [30.0, -10.0, 5.0])
        self.assertEqual(gt_ops[1]["translation"], [60.0, -20.0, 10.0])
        self.assertTrue(validate_operations(comp.raw_operations))

        # FEAT-237: a single-axis rotation is admitted (Euler order cannot matter) and compiles to
        # geometry_transform rotation in degrees.
        g_rot = _graph(
            [
                base_box,
                {
                    "id": "mv_r",
                    "type": "move_copy_body",
                    "bodies": ["b1"],
                    "translate": [0.03, 0.0, 0.0],
                    "rotate": [0.1, 0.0, 0.0],
                },
            ]
        )
        comp_rot = compile_sw_graph(g_rot)
        gt_rot = [op for op in comp_rot.raw_operations if op["op"] == "geometry_transform"]
        self.assertEqual(len(gt_rot), 1)
        self.assertAlmostEqual(gt_rot[0]["rotation"][0], 5.729577951308232, places=9)
        self.assertEqual(gt_rot[0]["translation"], [30.0, 0.0, 0.0])

        # Multi-axis rotation still stays fail-closed offline (D7 Euler order uncalibrated).
        g_rot2 = _graph(
            [
                base_box,
                {
                    "id": "mv_r2",
                    "type": "move_copy_body",
                    "bodies": ["b1"],
                    "translate": [0.03, 0.0, 0.0],
                    "rotate": [0.1, 0.05, 0.0],
                },
            ]
        )
        with self.assertRaises(CrossCADCompilationError) as ctx:
            compile_sw_graph(g_rot2)
        self.assertFalse(ctx.exception.payload["native_called"])
        self.assertIn("GAP_EXT_PRECONDITION_FAILED", [g["code"] for g in ctx.exception.gaps])


def _rect_section_lines() -> list[dict]:
    hw, hh = 25.0, 20.0
    pts = [(-hw, -hh), (hw, -hh), (hw, hh), (-hw, hh), (-hw, -hh)]
    return [
        {
            "id": i + 1,
            "kind": "line",
            "is_construction": False,
            "is_projection": False,
            "end1_2d_mm": list(pts[i]),
            "end2_2d_mm": list(pts[i + 1]),
        }
        for i in range(4)
    ]


def _sample_creo_raw() -> dict:
    return {
        "source_model_name": "p2_box",
        "creo_release_numeric": 42,
        "baseline": {
            "volume_mm3": 60000.0,
            "surface_area_mm2": 9400.0,
            "center_of_volume_mm": [0.0, 0.0, 12.5],
            "bbox_mm": {
                "min_mm": [-25.0, -20.0, 0.0],
                "max_mm": [25.0, 20.0, 25.0],
                "basis": "tessellated_solid_union",
            },
            "inertia": {
                "unit": "mm^5",
                "about_cg": {
                    "ixx": 1.0e7,
                    "iyy": 2.0e7,
                    "izz": 2.5e7,
                    "ixy": 0.0,
                    "ixz": 0.0,
                    "iyz": 0.0,
                },
                "principal_moments": [1.0e7, 2.0e7, 2.5e7],
            },
            "topology": {"solid_bodies": 1, "faces": 6, "edges": 12, "vertices": 8},
        },
        "features": [
            {
                "feat_id": 10,
                "feat_name": "EXT_BASE",
                "feat_type_name": "PRO_FEAT_PROTRUSION",
                "suppressed": False,
                "section": {
                    "frame": {
                        "origin_mm": [0, 0, 0],
                        "xdir": [1.0, 0, 0],
                        "ydir": [0, 1.0, 0],
                        "zdir": [0, 0, 1.0],
                    },
                    "entities": [
                        {
                            "id": 1,
                            "kind": "coord_sys",
                            "is_construction": False,
                            "is_projection": False,
                            "pnt_2d_mm": [0.0, 0.0],
                        },
                        *_rect_section_lines(),
                    ],
                },
                "extrude": {
                    "depth_to_type": 1 << 18,
                    "depth_to_value_mm": 25.0,
                    "is_surface": False,
                    "is_cut": False,
                },
            }
        ],
    }


class ExporterDualSchemaTests(unittest.TestCase):
    def test_c4_default_crosscad_ir_and_fallback(self) -> None:
        exp_default = normalize_creo_ir_source(_sample_creo_raw())
        self.assertTrue(exp_default.ok)
        self.assertEqual(exp_default.graph["schema_version"], "crosscad-ir/1.0")
        self.assertTrue(validate_profile(exp_default.graph).ok)
        # Recompile exported default graph through C1.
        comp = compile_sw_graph(exp_default.graph)
        self.assertTrue(comp.raw_operations)

        exp_legacy = normalize_creo_ir_source(
            _sample_creo_raw(), schema_version="0.8.0-mechdog-draft"
        )
        self.assertEqual(exp_legacy.graph["schema_version"], "0.8.0-mechdog-draft")
        self.assertTrue(validate_profile(exp_legacy.graph).ok)

        with self.assertRaises(ValueError):
            normalize_creo_ir_source(_sample_creo_raw(), schema_version="creo-ir/1.0")

    def test_c4_assembly_default_crosscad_ir(self) -> None:
        eye = [[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]]
        raw = {
            "model_type": "assembly",
            "source_model_name": "p2_asm",
            "creo_release_numeric": 42,
            "baseline": _sample_creo_raw()["baseline"],
            "components": [
                {
                    "feature_id": 1,
                    "feat_name": "C1",
                    "model_name": "part_a",
                    "model_type": "part",
                    "fixed": True,
                    "rotation_matrix_row_major": eye,
                    "translation_mm": [0, 0, 0],
                    "constraints": [{"type": 0, "type_name": "fix"}],
                },
                {
                    "feature_id": 2,
                    "feat_name": "C2",
                    "model_name": "part_b",
                    "model_type": "part",
                    "fixed": False,
                    "rotation_matrix_row_major": eye,
                    "translation_mm": [0, 0, 20],
                    "constraints": [],
                },
            ],
        }
        exp = normalize_creo_ir_source(raw)
        self.assertTrue(exp.ok)
        self.assertEqual(exp.graph["schema_version"], "crosscad-ir/1.0")


if __name__ == "__main__":
    unittest.main()
