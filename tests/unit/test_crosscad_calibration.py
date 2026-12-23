"""Offline tests for §8.4 calibration metadata, freezing formula and Mode B adapter (MIT)."""

from __future__ import annotations

import unittest

from creo_mechdog.crosscad.baseline import (
    CALIBRATION_METADATA,
    DEFAULT_CORE_TOLERANCES,
    SECTION_8_2_CORE_TOLERANCES,
    ToleranceProfile,
    build_sw_mode_b_baseline,
    compute_frozen_core_tolerances,
    symmetric_eigen_3x3,
)


class CalibrationFreezeTests(unittest.TestCase):
    def test_section_8_2_reference_unchanged(self) -> None:
        self.assertEqual(SECTION_8_2_CORE_TOLERANCES.volume_rel, 1e-4)
        self.assertEqual(SECTION_8_2_CORE_TOLERANCES.bbox_abs_m, 1e-5)
        self.assertEqual(SECTION_8_2_CORE_TOLERANCES.principal_axis_deg, 0.01)

    def test_compute_frozen_uses_max_of_defaults_and_3x_noise(self) -> None:
        noise = {
            "volume_rel": 1e-6,  # below §8.2 1e-4 -> stays 1e-4
            "surface_area_rel": 8e-4,  # 3x = 2.4e-3 > 1e-4
            "bbox_abs_m": 2e-6,  # below §8.2 1e-5
            "cg_dist_m": 4e-6,  # 3x = 1.2e-5
            "principal_inertia_rel": 1e-5,
            "principal_axis_deg": 0.004,  # 3x = 0.012 > 0.01
        }
        frozen = compute_frozen_core_tolerances(noise)
        self.assertEqual(frozen.name, "core_strict")
        self.assertAlmostEqual(frozen.volume_rel, 1e-4, places=15)
        self.assertAlmostEqual(frozen.surface_area_rel, 2.4e-3, places=12)
        self.assertAlmostEqual(frozen.bbox_abs_m, 1e-5, places=15)
        self.assertAlmostEqual(frozen.cg_dist_m, 1.2e-5, places=12)
        self.assertAlmostEqual(frozen.principal_inertia_rel, 1e-4, places=15)
        self.assertAlmostEqual(frozen.principal_axis_deg, 0.012, places=12)
        self.assertEqual(frozen.principal_degeneracy_rel, 1e-3)

    def test_compute_frozen_rejects_bad_noise(self) -> None:
        base = {
            "volume_rel": 0.0,
            "surface_area_rel": 0.0,
            "bbox_abs_m": 0.0,
            "cg_dist_m": 0.0,
            "principal_inertia_rel": 0.0,
            "principal_axis_deg": 0.0,
        }
        for bad in (None, float("nan"), -1.0):
            vals = dict(base, volume_rel=bad)
            with self.assertRaises(ValueError):
                compute_frozen_core_tolerances(vals)

    def test_calibration_metadata_contract(self) -> None:
        for key in (
            "status",
            "sw_version",
            "creo_version",
            "multiplier",
            "noise_floor",
            "frozen_strict_tolerances",
        ):
            self.assertIn(key, CALIBRATION_METADATA)
        if CALIBRATION_METADATA["status"] == "calibrated_sw2026_creo10":
            self.assertIsNotNone(CALIBRATION_METADATA["sw_version"])
            self.assertIsNotNone(CALIBRATION_METADATA["creo_version"])
            noise = {
                k: v for k, v in CALIBRATION_METADATA["noise_floor"].items()
            }
            expected = compute_frozen_core_tolerances(
                noise, multiplier=float(CALIBRATION_METADATA["multiplier"])
            ).to_dict()
            self.assertEqual(CALIBRATION_METADATA["frozen_strict_tolerances"], expected)
            self.assertEqual(DEFAULT_CORE_TOLERANCES.to_dict(), expected)
        else:
            self.assertIsNone(CALIBRATION_METADATA["frozen_strict_tolerances"])


class ModeBBaselineAdapterTests(unittest.TestCase):
    def test_mode_b_baseline_fields_and_inertia_sign(self) -> None:
        # Physics inertia tensor with nonzero off-diagonals (unit density m^5).
        # off-diagonals: Ixy_T = -∫xy dV = -0.0002, Ixz_T = 0.0003, Iyz_T = 0.0001
        tensor_m5 = [[0.004, -0.0002, 0.0003], [-0.0002, 0.005, 0.0001], [0.0003, 0.0001, 0.006]]
        exp_m5 = symmetric_eigen_3x3(tensor_m5)[0]
        rho = 1000.0
        creo_b = {
            "source_cad": "creo",
            "source_sha256": "abc",
            "source_model_name": "demo",
            "volume_m3": 1e-4,
            "surface_area_m2": 5e-3,
            "cg_m": [0.01, -0.02, 0.03],
            "bounding_box": {"min": [-0.04, -0.03, 0.0], "max": [0.04, 0.03, 0.05]},
            "inertia_com_kg_m2": {
                "Ixx": 0.004,
                "Iyy": 0.005,
                "Izz": 0.006,
                "Ixy": -0.0002,
                "Ixz": 0.0003,
                "Iyz": 0.0001,
            },
            "inertia_product_sign": "physics_iso",
            "topology": {"solid_bodies": 1, "faces": 10},
        }
        out = build_sw_mode_b_baseline(
            creo_b, sw_density_kg_m3=rho, tolerances=DEFAULT_CORE_TOLERANCES
        )
        self.assertEqual(out["mass_properties"]["center_of_mass_m"], [0.01, -0.02, 0.03])
        self.assertEqual(out["tight_bbox_m"]["min"], [-0.04, -0.03, 0.0])
        exp_in = out["mass_properties"]["inertia_com_kg_m2"]
        self.assertEqual(exp_in["inertia_product_sign"], "solidworks_engineering")
        # Simulate SW _principal_inertia_3x3: physics matrix off-diagonals = -Ixy_engineering
        s = -1.0
        phys_back = [
            [exp_in["Ixx"] / rho, s * exp_in["Ixy"] / rho, s * exp_in["Ixz"] / rho],
            [s * exp_in["Ixy"] / rho, exp_in["Iyy"] / rho, s * exp_in["Iyz"] / rho],
            [s * exp_in["Ixz"] / rho, s * exp_in["Iyz"] / rho, exp_in["Izz"] / rho],
        ]
        got_m5 = symmetric_eigen_3x3(phys_back)[0]
        for a, b in zip(got_m5, exp_m5):
            self.assertAlmostEqual(a, b, places=12)
        self.assertAlmostEqual(exp_in["Ixy"], 0.2, places=12)
        self.assertEqual(out["acceptance_thresholds"]["bbox_m_max"], 1e-5)

    def test_invalid_density_rejected(self) -> None:
        with self.assertRaises(ValueError):
            build_sw_mode_b_baseline({}, sw_density_kg_m3=0.0)

    def test_tolerance_profile_roundtrip(self) -> None:
        t = compute_frozen_core_tolerances(
            {
                "volume_rel": 1e-5,
                "surface_area_rel": 1e-5,
                "bbox_abs_m": 1e-6,
                "cg_dist_m": 1e-6,
                "principal_inertia_rel": 1e-5,
                "principal_axis_deg": 1e-3,
            }
        )
        self.assertIsInstance(ToleranceProfile(**t.to_dict()), ToleranceProfile)


if __name__ == "__main__":
    unittest.main()
