"""FEAT-265. Check clearance at known locations, separately from hole recognition."""

import unittest
from copy import deepcopy

from creo_mechdog.axial_check import check_boss_height_z, check_through_hole_z


def row(x, y, *spans):
    offsets = [[a + 1, b + 1] for a, b in spans]
    return {
        "point_mm": [x, y, -1],
        "interval_origin_mm": [x, y, -1],
        "on_boundary": False,
        "ray_hits_mm": [t for pair in offsets for t in pair],
        "material_intervals_mm": offsets,
        "material_intervals_world_mm": [
            {"start_mm": [x, y, a], "end_mm": [x, y, b]} for a, b in spans
        ],
    }


def probe():
    return {
        "status": "measured",
        "query_code": 0,
        "units": "mm",
        "scale_to_mm": 1,
        "direction": [0, 0, 1],
        "active_solid_surface_count": 20,
        "model_id": "plate",
        "revision": 2,
        "results": [
            row(4, 3),
            row(6, 3),
            row(2, 3),
            row(4, 5),
            row(4, 1),
            row(38, 0, (0, 15)),
            row(16, 3, (0, 35)),
        ],
    }


def clearance(data, **changes):
    spec = dict(model_id="plate", revision=2, xy_mm=(4, 3), offset_mm=2, base_z_mm=0, top_z_mm=15)
    return check_through_hole_z(data, **(spec | changes))


def height(data, **changes):
    spec = dict(
        model_id="plate",
        revision=2,
        plate_xy_mm=(38, 0),
        boss_xy_mm=(16, 3),
        base_z_mm=0,
        top_z_mm=15,
        height_mm=20,
        tolerance_mm=0.01,
    )
    return check_boss_height_z(data, **(spec | changes))


class AxialCheckTests(unittest.TestCase):
    def test_order_independent_and_read_only(self):
        data = probe()
        data["results"].reverse()
        before = deepcopy(data)
        result = clearance(data)
        self.assertEqual((result["status"], result["code"]), ("PASS", "PATHS_CLEAR"))
        self.assertEqual(len(result["lines"]), 5)
        self.assertEqual(height(data)["actual_height_mm"], 20)
        self.assertEqual(height(data)["status"], "PASS")
        self.assertEqual(data, before)

    def test_localize_full_block_thin_and_center_plugs(self):
        for a, b in [(0, 15), (4.5, 5.5), (4.95, 5.05), (14.5, 15.5)]:
            with self.subTest(a=a, b=b):
                data = probe()
                for i in range(5):
                    data["results"][i] = row(*data["results"][i]["point_mm"][:2], (a, b))
                result = clearance(data, top_z_mm=35)
                self.assertEqual(result["code"], "PATH_BLOCKED")
                for line in result["lines"]:
                    self.assertEqual(line["blocked_z_mm"], [[a, b]])

    def test_offset_only_failure_wins_over_missing_line(self):
        data = probe()
        data["results"][4] = row(4, 1, (-1, 2), (14, 16))
        del data["results"][2]
        result = clearance(data)
        self.assertEqual(result["status"], "FAIL")
        self.assertIsNone(result["lines"][2]["blocked_z_mm"])
        self.assertEqual(result["lines"][4]["blocked_z_mm"], [[0, 2], [14, 15]])
        self.assertEqual(result["lines"][4]["xy_mm"], [4, 1])

    def test_end_contact_is_not_blockage(self):
        data = probe()
        data["results"][0] = row(4, 3, (-5, 0), (15, 19))
        self.assertEqual(clearance(data)["status"], "PASS")

    def test_missing_duplicate_and_failed_are_unknown(self):
        for replacement in [
            [],
            [row(4, 3)] * 2,
            [row(4, 3) | {"direction_query_code": -1}],
            [row(4, 3) | {"ray_hits_mm": [1]}],
        ]:
            data = probe()
            data["results"][:1] = replacement
            self.assertEqual(clearance(data)["status"], "UNKNOWN")

    def test_no_solid_or_wrong_revision_cannot_pass(self):
        for change in (
            {"revision": 3},
            {"model_id": "other"},
            {"direction": [0, 0, -1]},
            {"active_solid_surface_count": 0},
            {"active_solid_surface_count": True},
            {"active_solid_surface_count": None},
        ):
            for check in (clearance, height):
                self.assertEqual(check(probe() | change)["status"], "UNKNOWN")

    def test_contradictory_inside_and_collapsed_world_spans(self):
        data = probe()
        data["results"][0]["inside_solid"] = True
        self.assertEqual(clearance(data)["status"], "UNKNOWN")
        tiny = row(4, 3, (1, 1.00000001))
        tiny["material_intervals_world_mm"][0]["end_mm"][2] = 1
        data["results"][0] = tiny
        self.assertEqual(clearance(data)["status"], "UNKNOWN")

    def test_exposed_height_uses_measured_plate(self):
        data = probe()
        data["results"][-1] = row(16, 3, (0, 30))
        result = height(data)
        self.assertEqual(result["actual_height_mm"], 15)
        self.assertEqual(result["code"], "BOSS_HEIGHT_MISMATCH")
        data["results"][-2] = row(38, 0, (0, 10))
        self.assertEqual(height(data)["code"], "PLATE_TOP_MISMATCH")

    def test_interrupted_missing_and_shifted_columns(self):
        for spans in [[], [(0, 5), (10, 35)], [(2, 35)]]:
            data = probe()
            data["results"][-1] = row(16, 3, *spans)
            self.assertEqual(height(data)["code"], "COLUMN_MISMATCH")
        data = probe()
        data["results"].pop()
        self.assertEqual(height(data)["status"], "UNKNOWN")

    def test_bad_specs(self):
        for spec in [
            {"offset_mm": 0},
            {"offset_mm": 1e-8},
            {"base_z_mm": 15},
            {"xy_mm": (0, True)},
            {"revision": False},
        ]:
            with self.assertRaises(ValueError):
                clearance(probe(), **spec)
        for spec in [{"boss_xy_mm": (38, 0)}, {"height_mm": 0}, {"tolerance_mm": float("nan")}]:
            with self.assertRaises(ValueError):
                height(probe(), **spec)
