"""Read-only +Z section checks, including a buried 6 mm cavity after thickening."""

import unittest

from creo_mechdog.blind_hole_check import check_blind_hole_z


def reading(*spans: tuple[float, float], origin: float = -1) -> dict:
    point = [-12, -25, origin]
    offsets = [[a - origin, b - origin] for a, b in spans]
    return {
        "model_id": "plate",
        "revision": 3,
        "status": "measured",
        "query_code": 0,
        "units": "mm",
        "scale_to_mm": 1,
        "direction": [0, 0, 1],
        "results": [
            {
                "point_mm": point,
                "interval_origin_mm": point,
                "on_boundary": False,
                "ray_hits_mm": [v for pair in offsets for v in pair],
                "material_intervals_mm": offsets,
                "material_intervals_world_mm": [
                    {"start_mm": [-12, -25, a], "end_mm": [-12, -25, b]} for a, b in spans
                ],
            }
        ],
    }


def check(payload: dict, **overrides: float) -> dict:
    args = dict(base_z_mm=0, top_z_mm=15, depth_mm=6, tolerance_mm=0.01)
    return check_blind_hole_z(
        payload, model_id="plate", revision=3, xy_mm=(-12, -25), **(args | overrides)
    )


class BlindHoleCheckTests(unittest.TestCase):
    def test_linked_start_plane_follows_plate(self):
        for top in (7, 10, 15):
            with self.subTest(top=top):
                result = check(reading((0, top - 6), origin=-41), top_z_mm=top)
                self.assertEqual(result["status"], "PASS")
                self.assertEqual(result["actual_z_mm"], [[0, top - 6]])

    def test_buried_cavity_is_not_an_open_hole(self):
        data = reading((0, 4), (10, 15))
        data["results"].insert(0, {"point_mm": [0, 0, -1]})
        result = check(data)
        self.assertEqual(result["status"], "FAIL")
        self.assertEqual(result["code"], "BLIND_CLOSED")
        self.assertEqual(result["cap_mm"], 5)
        self.assertEqual(result["actual_z_mm"], [[0, 4], [10, 15]])
        self.assertEqual(result["expected_z_mm"], [[0, 9]])

    def test_thin_cap_wrong_depth_missing_floor_and_internal_plug(self):
        for spans, code in [
            ([(0, 9), (14.9, 15)], "BLIND_CLOSED"),
            ([(0, 9.02)], "PROFILE_MISMATCH"),
            ([(0, 15)], "PROFILE_MISMATCH"),
            ([], "PROFILE_MISMATCH"),
            ([(0, 9), (11, 12)], "PROFILE_MISMATCH"),
            ([(1, 9)], "PROFILE_MISMATCH"),
        ]:
            with self.subTest(spans=spans):
                result = check(reading(*spans))
                self.assertEqual((result["status"], result["code"]), ("FAIL", code))

    def test_translated_part_uses_absolute_mm_and_tolerance(self):
        data = reading((30, 39.005))
        data.update(units="inch", scale_to_mm=25.4)
        self.assertEqual(check(data, base_z_mm=30, top_z_mm=45)["status"], "PASS")

    def test_unusable_report_is_not_a_geometry_failure(self):
        for field, value in [
            ("revision", 4),
            ("model_id", "other"),
            ("units", None),
            ("scale_to_mm", 0),
            ("status", "failed"),
            ("direction", [0, 0, -1]),
            ("query_code", -1),
            ("query_code", False),
            ("direction", [False, False, True]),
            ("units", " "),
            ("results", []),
            ("results", None),
        ]:
            with self.subTest(field=field):
                self.assertEqual(check(reading((0, 9)) | {field: value})["status"], "UNKNOWN")

    def test_incomplete_inconsistent_or_failed_ray(self):
        for field, value in [
            ("direction_query_code", -1),
            ("ray_query_code", -2),
            ("on_boundary", True),
            ("point_mm", [0, 0, -1]),
            ("interval_origin_mm", [-12, -25, -3]),
            ("ray_hits_mm", [1, 10, 11]),
            ("ray_hits_mm", [1, 11]),
            ("material_intervals_mm", [[1, 9]]),
            ("material_intervals_world_mm", None),
            ("material_intervals_world_mm", [{"start_mm": [0, 0, 0], "end_mm": [0, 0, 9]}]),
        ]:
            with self.subTest(field=field):
                data = reading((0, 9))
                data["results"][0][field] = value
                self.assertEqual(check(data)["status"], "UNKNOWN")

    def test_ambiguous_and_malformed_data(self):
        data = reading((0, 9))
        data["results"] *= 2
        for payload in [
            data,
            reading((0, float("nan"))),
            reading((9, 0)),
            reading((0, 9), (8, 10)),
        ]:
            self.assertEqual(check(payload)["status"], "UNKNOWN")

    def test_reject_impossible_specs(self):
        for spec in [
            {"depth_mm": 15},
            {"depth_mm": 0},
            {"tolerance_mm": -1},
            {"tolerance_mm": 10},
            {"top_z_mm": float("inf")},
        ]:
            with self.assertRaises(ValueError):
                check(reading((0, 9)), **spec)
