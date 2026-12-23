"""Unit tests for CrossCAD C3-lite baseline comparison and real SW envelope loading."""

from __future__ import annotations

import json
import math
import tempfile
import unittest
from pathlib import Path

from creo_mechdog.crosscad.baseline import (
    DEFAULT_CORE_TOLERANCES,
    compare_against_baseline,
    extract_creo_measurement,
    extract_sw_baseline,
    symmetric_eigen_3x3,
)
from creo_mechdog.crosscad.profile import load_ir_document, load_ir_with_envelope
from creo_mechdog.crosscad.refs_map import (
    DATUM_TO_CREO_PLANE,
    DATUM_TO_NORMAL_VEC,
    WORLD_AXIS_TO_DATUMS,
    sw_datum_to_analytic_plane,
)


def _sample_sw_doc(
    *,
    bbox_basis: str | None = "extreme_point",
    inertia_sign: str | None = "solidworks_engineering",
    include_cg: bool = True,
    approximated: bool = False,
    off_diag: tuple[float, float, float] = (0.002, -0.001, 0.0005),
) -> dict:
    # Real asymmetric physics tensor (kg*m^2 at density=1000 kg/m^3).
    # For solidworks_engineering, off-diagonals are stored negated (+integral(xy dm)).
    ixy_phys, ixz_phys, iyz_phys = off_diag
    sign = -1.0 if inertia_sign == "solidworks_engineering" else 1.0
    mass_props: dict = {
        "volume_m3": 1.0e-4,
        "surface_area_m2": 2.0e-2,
        "mass_kg": 0.1,
        "density_kg_m3": 1000.0,
        "inertia_com_kg_m2": {
            "Ixx": 0.05,
            "Iyy": 0.08,
            "Izz": 0.12,
            "Ixy": sign * ixy_phys,
            "Ixz": sign * ixz_phys,
            "Iyz": sign * iyz_phys,
        },
    }
    if include_cg:
        mass_props["cg"] = {"x": 0.01, "y": 0.02, "z": 0.03}
    if inertia_sign is not None:
        mass_props["inertia_product_sign"] = inertia_sign

    bbox: dict = {
        "min_x": 0.0,
        "min_y": 0.0,
        "min_z": 0.0,
        "max_x": 0.1,
        "max_y": 0.05,
        "max_z": 0.02,
        "dx": 0.1,
        "dy": 0.05,
        "dz": 0.02,
    }
    if bbox_basis is not None:
        bbox["basis"] = bbox_basis

    return {
        "identity": {
            "source_filename": "sample.SLDPRT",
            "source_hash": "sha256:abc123",
        },
        "recipe": {
            "mass_properties": mass_props,
            "geometry": {"bodies": 1, "faces": 6, "edges": 12, "vertices": 8},
            "bbox": bbox,
        },
        "ir": {
            "ir_schema_version": "0.8.0-mechdog-draft",
            "graph": {
                "schema_version": "0.8.0-mechdog-draft",
                "units": "meters",
                "nodes": [
                    {
                        "id": "b1",
                        "type": "box",
                        "width": 0.1,
                        "depth": 0.05,
                        "height": 0.02,
                        **({"approximated": True} if approximated else {}),
                    }
                ],
            },
        },
    }


def _matching_creo_inputs(
    *,
    volume_mm3: float = 1.0e5,
    surface_area_mm2: float = 2.0e4,
    cg_mm: list[float] | None = None,
    bbox_max_mm: list[float] | None = None,
    off_diag_phys: tuple[float, float, float] = (0.002, -0.001, 0.0005),
    faces: int = 6,
    edges: int = 12,
    vertices: int = 8,
) -> tuple[dict, dict]:
    ixy_p, ixz_p, iyz_p = off_diag_phys
    # Convert physics tensor at density=1000 kg/m^3 -> unit density m^5 -> mm^5 (* 1e15)
    scale = 1e15 / 1000.0
    tensor_mm5 = [
        [0.05 * scale, ixy_p * scale, ixz_p * scale],
        [ixy_p * scale, 0.08 * scale, iyz_p * scale],
        [ixz_p * scale, iyz_p * scale, 0.12 * scale],
    ]
    evals, evecs = symmetric_eigen_3x3(tensor_mm5)
    # Creo ProMassProperty.principal_axes is column-major (col i = eigenvector i).
    pa_cols = [[evecs[c][r] for c in range(3)] for r in range(3)]
    mp = {
        "volume_mm3": volume_mm3,
        "surface_area_mm2": surface_area_mm2,
        "center_of_volume_mm": cg_mm if cg_mm is not None else [10.0, 20.0, 30.0],
        "inertia": {
            "unit": "mm^5",
            "about_cg": {"tensor": tensor_mm5},
            "principal_moments": evals,
            "principal_axes": pa_cols,
        },
    }
    bmax = bbox_max_mm if bbox_max_mm is not None else [100.0, 50.0, 20.0]
    insp = {
        "bodies": [{"id": 1}],
        "surfaces": [{}] * faces,
        "edges": [{}] * edges,
        "vertex_count": vertices,
        "bounding_box_mm": {
            "min": [0.0, 0.0, 0.0],
            "max": bmax,
            "size": bmax,
        },
        "bounding_box_status": {"basis": "tessellated_solid_union"},
    }
    return mp, insp


class TestEnvelopeAndDatums(unittest.TestCase):
    def test_load_real_analysis_and_ir_package_envelopes(self) -> None:
        graph = {"schema_version": "0.8.0-mechdog-draft", "units": "meters", "nodes": []}
        with tempfile.TemporaryDirectory() as td:
            p_analysis = Path(td) / "real.analysis.json"
            p_analysis.write_text(
                json.dumps(
                    {
                        "identity": {"source_hash": "sha256:00"},
                        "recipe": {"mass_properties": {}},
                        "ir": {"ir_schema_version": "0.8.0-mechdog-draft", "graph": graph},
                    }
                ),
                encoding="utf-8",
            )
            g, env, rec = load_ir_with_envelope(p_analysis)
            self.assertEqual(g, graph)
            self.assertIn("recipe", env)
            self.assertEqual(rec["source_format"], "analysis_json")

            p_pkg = Path(td) / "part.ir.json"
            p_pkg.write_text(
                json.dumps({"schema": "mechdog-ir-package/1", "ir": {"graph": graph}}),
                encoding="utf-8",
            )
            g2, rec2 = load_ir_document(p_pkg)
            self.assertEqual(g2, graph)
            self.assertEqual(rec2["source_format"], "ir_package_json")

            p_legacy = Path(td) / "legacy.json"
            p_legacy.write_text(json.dumps({"artifact": {"ir": graph}}), encoding="utf-8")
            g3, rec3 = load_ir_document(p_legacy)
            self.assertEqual(g3, graph)
            self.assertEqual(rec3["source_format"], "analysis_json")

            p_null = Path(td) / "null.analysis.json"
            p_null.write_text(json.dumps({"recipe": {}, "ir": None}), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "ir=null"):
                load_ir_document(p_null)

            p_failed = Path(td) / "failed.analysis.json"
            p_failed.write_text(
                json.dumps(
                    {
                        "recipe": {},
                        "ir": {
                            "graph": None,
                            "verification": {
                                "status": "failed",
                                "detail": {"reason": "unsupported_sweep"},
                            },
                        },
                    }
                ),
                encoding="utf-8",
            )
            with self.assertRaisesRegex(ValueError, "unsupported_sweep"):
                load_ir_document(p_failed)

    def test_sw_yup_canonical_datum_mapping(self) -> None:
        self.assertEqual(DATUM_TO_CREO_PLANE["front"], "XY")
        self.assertEqual(DATUM_TO_CREO_PLANE["top"], "XZ")
        self.assertEqual(DATUM_TO_CREO_PLANE["right"], "YZ")
        self.assertEqual(DATUM_TO_NORMAL_VEC["front"], [0.0, 0.0, 1.0])
        self.assertEqual(DATUM_TO_NORMAL_VEC["top"], [0.0, 1.0, 0.0])
        self.assertEqual(DATUM_TO_NORMAL_VEC["right"], [1.0, 0.0, 0.0])
        self.assertEqual(WORLD_AXIS_TO_DATUMS["X"], ("front", "top"))
        self.assertEqual(WORLD_AXIS_TO_DATUMS["Y"], ("front", "right"))
        self.assertEqual(WORLD_AXIS_TO_DATUMS["Z"], ("top", "right"))
        top_plane = sw_datum_to_analytic_plane("top", 0.01)
        self.assertEqual(top_plane["origin"], [0.0, 10.0, 0.0])
        self.assertEqual(top_plane["u_axis"], [1.0, 0.0, 0.0])
        self.assertEqual(top_plane["v_axis"], [0.0, 0.0, -1.0])


class TestBaselineComparator(unittest.TestCase):
    def test_jacobi_eigensolver_and_sign_invariance(self) -> None:
        # Compare solidworks_engineering vs physics_iso representing the same physical body.
        sw_eng = extract_sw_baseline(_sample_sw_doc(inertia_sign="solidworks_engineering"))
        sw_phy = extract_sw_baseline(_sample_sw_doc(inertia_sign="physics_iso"))
        self.assertIsNotNone(sw_eng.principal_moments_m5)
        self.assertIsNotNone(sw_phy.principal_moments_m5)
        for a, b in zip(sw_eng.principal_moments_m5, sw_phy.principal_moments_m5):  # type: ignore[arg-type]
            self.assertAlmostEqual(a, b, places=15)
        for va, vb in zip(sw_eng.principal_axes, sw_phy.principal_axes):  # type: ignore[arg-type]
            dot = abs(sum(x * y for x, y in zip(va, vb)))
            self.assertAlmostEqual(dot, 1.0, places=12)

        # Eigenvalues of a known diagonal matrix in scrambled order
        evals, _ = symmetric_eigen_3x3([[5.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 3.0]])
        self.assertEqual([round(x, 12) for x in evals], [1.0, 3.0, 5.0])

    def test_strict_topology_pass_and_geometry_equivalent(self) -> None:
        sw = extract_sw_baseline(_sample_sw_doc())
        mp, insp = _matching_creo_inputs()
        creo = extract_creo_measurement(mp, insp)
        res = compare_against_baseline(sw, creo, native_executed=True, saved_reloaded=True)
        self.assertEqual(res["verdict"], "strict_topology_pass")

        # Different face/edge split count still yields geometry_equivalent
        mp2, insp2 = _matching_creo_inputs(faces=10, edges=20, vertices=12)
        creo2 = extract_creo_measurement(mp2, insp2)
        res2 = compare_against_baseline(sw, creo2, native_executed=True, saved_reloaded=True)
        self.assertEqual(res2["verdict"], "geometry_equivalent")

    def test_anti_fake_pass_guards(self) -> None:
        sw = extract_sw_baseline(_sample_sw_doc())

        # Volume exact, bbox off by 0.1 mm -> FAIL
        mp_bad_box, insp_bad_box = _matching_creo_inputs(bbox_max_mm=[100.1, 50.0, 20.0])
        res_box = compare_against_baseline(
            sw,
            extract_creo_measurement(mp_bad_box, insp_bad_box),
            native_executed=True,
            saved_reloaded=True,
        )
        self.assertEqual(res_box["verdict"], "failed")
        self.assertIn("bbox", res_box["failed_metrics"])

        # Missing CG -> UNKNOWN -> FAIL
        sw_no_cg = extract_sw_baseline(_sample_sw_doc(include_cg=False))
        mp_ok, insp_ok = _matching_creo_inputs()
        res_cg = compare_against_baseline(
            sw_no_cg,
            extract_creo_measurement(mp_ok, insp_ok),
            native_executed=True,
            saved_reloaded=True,
        )
        self.assertEqual(res_cg["verdict"], "failed")
        self.assertEqual(res_cg["reason_code"], "METRIC_UNKNOWN")
        self.assertIn("cg", res_cg["unknown_metrics"])

        # Missing bbox basis or body_box mismatch -> UNKNOWN -> FAIL
        for bad_basis in (None, "body_box"):
            sw_bad_basis = extract_sw_baseline(_sample_sw_doc(bbox_basis=bad_basis))
            res_basis = compare_against_baseline(
                sw_bad_basis,
                extract_creo_measurement(mp_ok, insp_ok),
                native_executed=True,
                saved_reloaded=True,
            )
            self.assertEqual(res_basis["verdict"], "failed")
            self.assertEqual(res_basis["reason_code"], "METRIC_UNKNOWN")
            self.assertIn("bbox", res_basis["unknown_metrics"])

        # Missing inertia_product_sign with non-zero off-diagonals -> UNKNOWN -> FAIL
        sw_no_sign = extract_sw_baseline(_sample_sw_doc(inertia_sign=None))
        res_sign = compare_against_baseline(
            sw_no_sign,
            extract_creo_measurement(mp_ok, insp_ok),
            native_executed=True,
            saved_reloaded=True,
        )
        self.assertEqual(res_sign["verdict"], "failed")
        self.assertEqual(res_sign["reason_code"], "METRIC_UNKNOWN")
        self.assertIn("principal_inertia", res_sign["unknown_metrics"])

        # saved_reloaded=False with 0 error -> FAIL
        res_unsaved = compare_against_baseline(
            sw,
            extract_creo_measurement(mp_ok, insp_ok),
            native_executed=True,
            saved_reloaded=False,
        )
        self.assertEqual(res_unsaved["verdict"], "failed")
        self.assertEqual(res_unsaved["reason_code"], "NOT_SAVED_RELOADED")

        # Approximated node caps verdict at approximated_geometry even with 0 error
        sw_approx = extract_sw_baseline(_sample_sw_doc(approximated=True))
        res_approx = compare_against_baseline(
            sw_approx,
            extract_creo_measurement(mp_ok, insp_ok),
            native_executed=True,
            saved_reloaded=True,
        )
        self.assertEqual(res_approx["verdict"], "approximated_geometry")
        self.assertEqual(res_approx["reason_code"], "APPROXIMATED_CAP")

        # GAP blocked verdict
        res_gap = compare_against_baseline(
            sw,
            None,
            gap_blocked=True,
            gap_reasons=[{"node_id": "n1", "code": "GAP_UNSUPPORTED_NODE_V1"}],
        )
        self.assertEqual(res_gap["verdict"], "gap_blocked")

    def test_degenerate_principal_axes_skipped(self) -> None:
        # Cube: Ixx == Iyy == Izz; rotated axes must not cause false failure
        doc = _sample_sw_doc(off_diag=(0.0, 0.0, 0.0))
        doc["recipe"]["mass_properties"]["inertia_com_kg_m2"] = {
            "Ixx": 0.1,
            "Iyy": 0.1,
            "Izz": 0.1,
            "Ixy": 0.0,
            "Ixz": 0.0,
            "Iyz": 0.0,
        }
        sw = extract_sw_baseline(doc)
        scale = 1e15 / 1000.0
        angle = math.radians(37.0)
        c, s = math.cos(angle), math.sin(angle)
        mp = {
            "volume_mm3": 1.0e5,
            "surface_area_mm2": 2.0e4,
            "center_of_volume_mm": [10.0, 20.0, 30.0],
            "inertia": {
                "unit": "mm^5",
                "principal_moments": [0.1 * scale, 0.1 * scale, 0.1 * scale],
                "principal_axes": [[c, -s, 0.0], [s, c, 0.0], [0.0, 0.0, 1.0]],
            },
        }
        _, insp = _matching_creo_inputs()
        res = compare_against_baseline(
            sw,
            extract_creo_measurement(mp, insp),
            native_executed=True,
            saved_reloaded=True,
            core_tolerances=DEFAULT_CORE_TOLERANCES,
        )
        self.assertEqual(res["verdict"], "strict_topology_pass")
        self.assertTrue(res["metrics"]["principal_inertia"]["axis_skipped_degenerate"])


class TestNoiseFloorConfig(unittest.TestCase):
    def test_sw_base_url_default_and_python_resolution(self) -> None:
        import os
        import sys
        from unittest import mock

        tools_dir = str(Path(__file__).resolve().parents[2] / "tools")
        if tools_dir not in sys.path:
            sys.path.insert(0, tools_dir)
        import crosscad_noise_floor as nf

        self.assertEqual(nf.DEFAULT_SW_BASE_URL, "http://localhost:5001")

        with tempfile.TemporaryDirectory() as td:
            repo = Path(td)
            fake_dot_venv = repo / ".venv" / "Scripts" / "python.exe"
            fake_dot_venv.parent.mkdir(parents=True)
            fake_dot_venv.write_text("", encoding="utf-8")

            fake_venv = repo / "venv" / "Scripts" / "python.exe"
            fake_venv.parent.mkdir(parents=True)
            fake_venv.write_text("", encoding="utf-8")

            explicit = repo / "custom_python.exe"
            explicit.write_text("", encoding="utf-8")

            with mock.patch.dict(os.environ, {}, clear=False):
                os.environ.pop("SW_PYTHON", None)
                os.environ.pop("SW_VENV_PYTHON", None)
                self.assertEqual(nf._resolve_sw_python(repo, explicit), explicit)
                self.assertEqual(nf._resolve_sw_python(repo), fake_dot_venv)
                fake_dot_venv.unlink()
                self.assertEqual(nf._resolve_sw_python(repo), fake_venv)
                with self.assertRaises(FileNotFoundError):
                    nf._resolve_sw_python(repo, repo / "does_not_exist.exe")


if __name__ == "__main__":
    unittest.main()
