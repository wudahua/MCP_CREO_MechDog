"""FEAT-282 query, pair, preview and V5.2 receipt contracts."""

import unittest

from creo_mechdog.preview import compact_preview
from creo_mechdog.schema import validate_operations
from creo_mechdog.schemas.assembly import ClearancePair
from creo_mechdog.schemas.export_import import JpegOptions
from creo_mechdog.surface_ops import SurfaceQuery
from examples.ps5_dualsense import v52_fit_check as fit


class FitTests(unittest.TestCase):
    def test_query_modes(self):
        ray = dict(origin=[0, 0, 10], direction=[0, 0, -1])
        queries = [ray, dict(target_point=[3, 2, 1], quilt_id=4)]
        operation = validate_operations([dict(op="surface_quality_inspect", queries=queries)])[0]
        self.assertEqual(len(operation["queries"]), 2)
        for q in (
            {},
            dict(origin=[0, 0, 0]),
            dict(ray, target_point=[0, 0, 0]),
            dict(ray, direction=[0] * 3),
            dict(ray, origin=[False, 2, 3]),
            dict(target_point=[float("nan"), 2, 3]),
        ):
            with self.assertRaises(ValueError):
                SurfaceQuery(**q)

    def test_pair_limits(self):
        ClearancePair(a="left", b=[40, 55], min_ok_mm=0.1, max_ok_mm=0.6)
        for args in (
            dict(b="left"),
            dict(b=[]),
            dict(b=[0]),
            dict(min_ok_mm=0.1),
            dict(max_ok_mm=0.6),
            dict(min_ok_mm=0.9, max_ok_mm=0.6),
        ):
            with self.assertRaises(ValueError):
                ClearancePair(**{"a": "left", "b": "right", **args})

    def test_focus(self):
        box = [[0, 0, 0], [1, 2, 3]]
        self.assertNotIn("focus_box_mm", JpegOptions().model_dump())
        for value in (0, 0.08, 1):
            JpegOptions(focus_box_mm=box, padding_ratio=value)
        for kwargs in (
            dict(padding_ratio=-0.01),
            dict(padding_ratio=1.1),
            dict(target_mm=box[0]),
            dict(zoom=2),
            dict(focus_box_mm=box[::-1]),
            dict(focus_box_mm=[[0] * 3, [0] * 3]),
            dict(focus_box_mm=[[0, 0, 0], [1, 2, float("inf")]]),
        ):
            with self.assertRaises(ValueError):
                JpegOptions(**{"focus_box_mm": box, **kwargs})
        receipt = dict(focus_applied=True, focus_box_mm=box, view_restored=True, padding_ratio=0.08)
        self.assertEqual(
            compact_preview({"operations": [{"op": "export", "preview": receipt}]}), receipt
        )

    def test_matrix_fails_closed(self):
        matrix = dict(
            method="pro_fit_exact",
            interference_count=0,
            clearances=[
                dict(
                    p,
                    clearance_status="ok",
                    min_distance_mm=0.3,
                    point_a_mm=[0] * 3,
                    point_b_mm=[0.3, 0, 0],
                )
                for p in fit.pairs
            ],
        )
        fit.verify(matrix)
        for patch in (
            dict(method="aabb_proxy_only"),
            dict(interference_count=1),
            dict(clearances=[]),
        ):
            with self.assertRaises(ValueError):
                fit.verify(dict(matrix, **patch))
        matrix["clearances"][0]["point_b_mm"] = [0] * 3
        with self.assertRaises(ValueError):
            fit.verify(matrix)
