"""CATIA source compatibility across Profile versions."""

import unittest

from creo_mechdog.crosscad import CrossCADCompilationError, compile_sw_graph


def flipped_graph(version="1.2", reverse=False):
    graph = {
        "schema_version": f"crosscad-ir/{version}",
        "units": "meters",
        "source_cad": "catia",
        "nodes": [
            {
                "id": "sk",
                "type": "sketch",
                "ref": {"datum": "front"},
                "frame": {"origin": [0, 0, 0], "xdir": [1, 0, 0], "ydir": [0, -1, 0]},
                "profile": [{"kind": "rectangle", "width": 0.06, "height": 0.04}],
            },
            {
                "id": "pad",
                "type": "extrude",
                "operation": "boss",
                "sketch": "sk",
                "depth": 0.02,
                "depth2": 0.007,
                "reversed": reverse,
            },
        ],
    }
    if version == "1.2":
        graph["extrude_direction_basis"] = "sketch_frame"
    return graph


class CatiaSourceTest(unittest.TestCase):
    def test_flipped_asymmetric_depths(self):
        for version in ("1.0", "1.1", "1.2"):
            for reverse in (False, True):
                with self.subTest(version=version, reverse=reverse):
                    graph = flipped_graph(version, reverse)
                    result = compile_sw_graph(graph)
                    self.assertEqual(
                        result.operations,
                        compile_sw_graph(dict(graph, source_cad="creo")).operations,
                    )
                    self.assertNotIn(
                        "CROSSCAD_FLIPPED_FRAME_REVERSED_ALIGNED",
                        [w["code"] for w in result.warnings],
                    )
                    pad = result.operations[-1]
                    self.assertEqual(
                        (pad["depth"], pad["depth2"], pad["direction"]),
                        (20, 7, "negative" if reverse else "positive"),
                    )

    def test_explicit_canonical_overrides_source(self):
        result = compile_sw_graph(dict(flipped_graph(), extrude_direction_basis="canonical_datum"))
        self.assertIn(
            "CROSSCAD_FLIPPED_FRAME_REVERSED_ALIGNED", [w["code"] for w in result.warnings]
        )

    def test_extensions(self):
        graph = dict(
            flipped_graph(), extensions_used=["catia"], extensions={"catia": {"body": "main"}}
        )
        warning = next(
            w for w in compile_sw_graph(graph).warnings if w["code"] == "EXTENSION_IGNORED:catia"
        )
        self.assertEqual(warning["paths"], ["$.extensions.catia.body"])
        with self.assertRaises(CrossCADCompilationError) as raised:
            compile_sw_graph(dict(graph, extensions_required=["catia"]))
        self.assertEqual(raised.exception.code, "EXTENSION_REQUIRED_UNSUPPORTED")
        self.assertIs(raised.exception.payload["native_called"], False)

    def test_catia_point_through_hole_follows_material(self):
        graph = flipped_graph()
        graph["nodes"].append(
            dict(
                id="hole1",
                type="hole",
                point=[0, 0, 0.007],
                axis=[0, 0, -1],
                through=True,
                diameter=0.01,
            )
        )
        self.assertTrue(compile_sw_graph(graph).operations[-1]["into_material"])
        self.assertTrue(
            compile_sw_graph(dict(graph, source_cad="solidworks")).operations[-1]["into_material"]
        )
        self.assertFalse(
            compile_sw_graph(dict(graph, source_cad="creo")).operations[-1]["into_material"]
        )
