import unittest

from creo_mechdog.schemas.entities import Polyline


class ClosedProfiles(unittest.TestCase):
    def test_single_seam(self):
        points = [[0, 0], [2, 0], [1, 3]]
        for supplied in (points, points + points[:1]):
            model = Polyline(type="spline", name="rim", points=supplied, closed=True)
            self.assertEqual(model.points, points)
        with self.assertRaises(ValueError):
            Polyline(type="spline", name="rim", points=points[:2] + points[:1], closed=True)

    def test_open_keeps_endpoint(self):
        points = [[0, 0], [2, 0], [1, 3], [0, 0]]
        self.assertEqual(Polyline(type="spline", name="rim", points=points).points, points)
