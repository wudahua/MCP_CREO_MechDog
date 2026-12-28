import unittest

from creo_mechdog.surface_ops import SurfaceLoftOp


class PanelFeatureIds(unittest.TestCase):
    def make(self, *refs):
        return SurfaceLoftOp(
            op="surface_loft",
            label="skin",
            creation_route="resident_panel",
            sections=[dict(open_confirmed=True, **ref) for ref in refs],
        )

    def test_explicit_and_legacy(self):
        for ref in ({"label": 97}, {"label": "097"}, {"feature_id": 97}):
            self.assertEqual(self.make(ref, {"label": "sk"}).sections[0]["label"], "97")

    def test_invalid_or_ambiguous(self):
        for ref in (
            {"feature_id": True},
            {"feature_id": 2**31},
            {"feature_id": -1},
            {"feature_id": 1, "model_id": "other"},
            {"kind": "curve", "id": 5},
            {"label": "097"},
            {"label": 97},
            {"label": "a", "feature_id": 8},
        ):
            with self.subTest(ref=ref), self.assertRaises(ValueError):
                self.make(ref, {"feature_id": 97})
