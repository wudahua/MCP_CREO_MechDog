"""Unit tests for M3 fixed-pose assembly mapping and pose comparison (MIT)."""

from __future__ import annotations

import math
import unittest

from creo_mechdog.crosscad.assembly_map import (
    AssemblyCompilationError,
    AssemblyTransformError,
    compare_assembly_poses,
    compile_assembly_fixed,
    derive_part_key,
    extract_creo_assembly_bbox,
    extract_creo_assembly_poses,
    parse_component_transform,
    validate_part_key,
)


def _rot_xyz(rx_deg: float, ry_deg: float, rz_deg: float) -> list[list[float]]:
    """Return column-vector rotation matrix R = Rz * Ry * Rx."""
    ax, ay, az = math.radians(rx_deg), math.radians(ry_deg), math.radians(rz_deg)
    cx, sx = math.cos(ax), math.sin(ax)
    cy, sy = math.cos(ay), math.sin(ay)
    cz, sz = math.cos(az), math.sin(az)
    return [
        [cz * cy, cz * sy * sx - sz * cx, cz * sy * cx + sz * sx],
        [sz * cy, sz * sy * sx + cz * cx, sz * sy * cx - cz * sx],
        [-sy, cy * sx, cy * cx],
    ]


def _t13(r: list[list[float]], t_m: list[float], scale: float = 1.0) -> list[float]:
    return [
        r[0][0],
        r[0][1],
        r[0][2],
        r[1][0],
        r[1][1],
        r[1][2],
        r[2][0],
        r[2][1],
        r[2][2],
        t_m[0],
        t_m[1],
        t_m[2],
        scale,
    ]


class TestPartKeys(unittest.TestCase):
    def test_validate_and_derive_unicode_and_collisions(self) -> None:
        self.assertEqual(validate_part_key("base_plate_1"), "base_plate_1")
        with self.assertRaises(ValueError):
            validate_part_key("Bad-Name")
        with self.assertRaises(ValueError):
            validate_part_key("a" * 32)

        seen: set[str] = set()
        self.assertEqual(derive_part_key("GövdeTutucusuXYZ.SLDPRT", seen), "govdetutucusuxyz")
        self.assertEqual(
            derive_part_key("GövdeTutucusuXYZ_rebuild.SLDPRT", seen), "govdetutucusuxyz_2"
        )
        long_key = derive_part_key("A" * 50 + ".SLDPRT", seen)
        self.assertLessEqual(len(long_key), 31)
        self.assertEqual(validate_part_key(long_key), long_key)


class TestTransformParsing(unittest.TestCase):
    def test_asymmetric_rotation_and_legacy_column_major(self) -> None:
        r = _rot_xyz(19.0, -23.0, 37.0)
        parsed = parse_component_transform(_t13(r, [0.042, -0.018, 0.031]))
        self.assertAlmostEqual(parsed.determinant, 1.0, places=12)
        self.assertLess(parsed.orthogonality_residual, 1e-12)
        self.assertFalse(parsed.needs_orthonormalize)
        self.assertEqual(parsed.translation_mm, [42.0, -18.0, 31.0])
        for i in range(3):
            for j in range(3):
                self.assertAlmostEqual(parsed.rotation_matrix_col_vec[i][j], r[i][j], places=12)

        # Legacy column_major transposes input once
        r_t = [[r[j][i] for j in range(3)] for i in range(3)]
        parsed_col = parse_component_transform(
            _t13(r_t, [0.01, 0.02, 0.03]),
            rotation_order="column_major",
        )
        for i in range(3):
            for j in range(3):
                self.assertAlmostEqual(parsed_col.rotation_matrix_col_vec[i][j], r[i][j], places=12)

    def test_chiral_mirror_transform_rejected_never_repaired(self) -> None:
        refl = [[-1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]]
        with self.assertRaises(AssemblyTransformError) as ctx:
            parse_component_transform(_t13(refl, [0.0, 0.0, 0.0]))
        self.assertEqual(ctx.exception.code, "CHIRAL_MIRROR_TRANSFORM")

    def test_invalid_scale_non_ortho_and_rounded_orthonormalize(self) -> None:
        r = _rot_xyz(0.0, 0.0, 0.0)
        with self.assertRaises(AssemblyTransformError):
            parse_component_transform(_t13(r, [0.0, 0.0, 0.0], scale=2.0))

        bad = [[1.1, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]]
        with self.assertRaises(AssemblyTransformError):
            parse_component_transform(_t13(bad, [0.0, 0.0, 0.0]))

        # Slightly rounded orthogonal matrix (residual ~2e-6 <= 1e-5) triggers orthonormalize flag
        r_round = [[round(x, 6) for x in row] for row in _rot_xyz(19.0, -23.0, 37.0)]
        parsed_r = parse_component_transform(_t13(r_round, [0.0, 0.0, 0.0]))
        self.assertTrue(parsed_r.needs_orthonormalize)


class TestCompileAssemblyFixed(unittest.TestCase):
    def _registry(self) -> dict[str, dict[str, str]]:
        return {
            "base_plate": {"model_id": "a" * 32},
            "l_bracket": {"model_id": "b" * 32},
        }

    def test_compiles_valid_fixed_ops_and_defers_mates(self) -> None:
        r = _rot_xyz(15.0, -20.0, 30.0)
        graph = {
            "schema_version": "0.8.0-mechdog-draft",
            "units": "meters",
            "nodes": [
                {
                    "id": "c_base",
                    "type": "component",
                    "source": {"part_key": "base_plate"},
                    "transform": _t13(_rot_xyz(0, 0, 0), [0.0, 0.0, 0.0]),
                },
                {
                    "id": "c_brkt",
                    "type": "component",
                    "source": {"path": "parts/GövdeTutucusuXYZ.SLDPRT"},
                    "transform": _t13(r, [0.02, -0.01, 0.005]),
                },
                {
                    "id": "m_1",
                    "type": "mate",
                    "mate_type": "coincident",
                    "sides": [],
                },
            ],
        }
        compiled = compile_assembly_fixed(
            graph,
            self._registry(),
            source_to_part_key={"GövdeTutucusuXYZ.SLDPRT": "l_bracket"},
            assembly_name="test_asm",
        )
        self.assertEqual(len(compiled.raw_operations), 2)
        self.assertEqual(compiled.raw_operations[0]["placement"], "fixed")
        self.assertEqual(compiled.raw_operations[1]["rotation_convention"], "column")
        self.assertEqual(len(compiled.deferred_mates), 1)
        self.assertEqual(compiled.deferred_mates[0]["reason"], "M3_FIXED_ONLY_DEFERRED")

    def test_rejects_mixed_vocab_comp_after_mate_unregistered_and_chiral(self) -> None:
        g_mixed = {
            "schema_version": "0.8.0-mechdog-draft",
            "units": "meters",
            "nodes": [
                {"id": "b1", "type": "box", "width": 0.1, "depth": 0.1, "height": 0.1},
                {
                    "id": "c1",
                    "type": "component",
                    "source": {"part_key": "base_plate"},
                    "transform": _t13(_rot_xyz(0, 0, 0), [0, 0, 0]),
                },
            ],
        }
        with self.assertRaises(AssemblyCompilationError) as ctx1:
            compile_assembly_fixed(g_mixed, self._registry())
        self.assertTrue(any(e["code"] == "MIXED_VOCABULARY" for e in ctx1.exception.errors))

        g_order = {
            "schema_version": "0.8.0-mechdog-draft",
            "units": "meters",
            "nodes": [
                {"id": "m1", "type": "mate", "mate_type": "coincident", "sides": []},
                {
                    "id": "c1",
                    "type": "component",
                    "source": {"part_key": "base_plate"},
                    "transform": _t13(_rot_xyz(0, 0, 0), [0, 0, 0]),
                },
            ],
        }
        with self.assertRaises(AssemblyCompilationError) as ctx2:
            compile_assembly_fixed(g_order, self._registry())
        self.assertTrue(any(e["code"] == "COMPONENT_AFTER_MATE" for e in ctx2.exception.errors))

        g_unreg = {
            "schema_version": "0.8.0-mechdog-draft",
            "units": "meters",
            "nodes": [
                {
                    "id": "c1",
                    "type": "component",
                    "source": {"part_key": "missing_part"},
                    "transform": _t13(_rot_xyz(0, 0, 0), [0, 0, 0]),
                }
            ],
        }
        with self.assertRaises(AssemblyCompilationError) as ctx3:
            compile_assembly_fixed(g_unreg, self._registry())
        self.assertTrue(any(g["code"] == "MISSING_PART_REGISTRATION" for g in ctx3.exception.gaps))


class TestPoseComparison(unittest.TestCase):
    def test_extract_and_compare_poses_and_guards(self) -> None:
        r = _rot_xyz(19.0, -23.0, 37.0)
        # Creo stores 4x4 row-vector matrix (transpose of column-vector R)
        creo_mat = [
            [r[0][0], r[1][0], r[2][0], 0.0],
            [r[0][1], r[1][1], r[2][1], 0.0],
            [r[0][2], r[1][2], r[2][2], 0.0],
            [42.0, -18.0, 31.0, 1.0],
        ]
        inspect_data = {
            "data": {
                "components": [
                    {
                        "feature_id": 10,
                        "model_name": "L_BRACKET",
                        "model_type": "part",
                        "transform": creo_mat,
                    }
                ],
                "bounding_box_mm": {"min": [0.0, 0.0, 0.0], "max": [10.0, 20.0, 30.0]},
                "bounding_box_status": {"basis": "tessellated_solid_union"},
            }
        }
        poses = extract_creo_assembly_poses(inspect_data)
        bbox = extract_creo_assembly_bbox(inspect_data)
        expected = [
            {
                "node_id": "c1",
                "part_key": "l_bracket",
                "rotation_matrix_col_vec": r,
                "translation_mm": [42.0, -18.0, 31.0],
            }
        ]
        res_ok = compare_assembly_poses(
            expected,
            poses,
            expected_bbox_mm={"min": [0.0, 0.0, 0.0], "max": [10.0, 20.0, 30.0], "basis": "tight"},
            creo_bbox=bbox,
            native_executed=True,
            saved_reloaded=True,
        )
        self.assertEqual(res_ok["verdict"], "assembly_fixed_pass")
        self.assertLess(res_ok["max_rot_err"], 1e-12)
        self.assertLess(res_ok["max_trans_err_mm"], 1e-12)

        # Instance count mismatch
        res_cnt = compare_assembly_poses(
            expected * 2, poses, native_executed=True, saved_reloaded=True
        )
        self.assertEqual(res_cnt["reason_code"], "INSTANCE_COUNT_MISMATCH")

        # Anti-fake-PASS saved_reloaded=False
        res_unsaved = compare_assembly_poses(
            expected, poses, native_executed=True, saved_reloaded=False
        )
        self.assertEqual(res_unsaved["reason_code"], "NOT_SAVED_RELOADED")

        # Translation drift
        expected_bad_t = [{**expected[0], "translation_mm": [42.5, -18.0, 31.0]}]
        res_t = compare_assembly_poses(
            expected_bad_t, poses, native_executed=True, saved_reloaded=True
        )
        self.assertEqual(res_t["reason_code"], "COMPONENT_POSE_OUT_OF_TOLERANCE")

        # BBox mismatch
        res_b = compare_assembly_poses(
            expected,
            poses,
            expected_bbox_mm={"min": [0.0, 0.0, 0.0], "max": [11.0, 20.0, 30.0], "basis": "tight"},
            creo_bbox=bbox,
            native_executed=True,
            saved_reloaded=True,
        )
        self.assertEqual(res_b["reason_code"], "ASSEMBLY_BBOX_MISMATCH")


if __name__ == "__main__":
    unittest.main()
