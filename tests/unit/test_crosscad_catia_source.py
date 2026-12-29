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
        for src in ("catia", "solidworks", "creo"):
            op = compile_sw_graph(dict(graph, source_cad=src)).operations[-1]
            self.assertEqual(op["depth_type"], "through_all")
            self.assertTrue(op["both_sides"])

    def test_single_slot_sketch_uses_autodim_for_l4_width_edit(self):
        graph = {
            "schema_version": "crosscad-ir/1.3",
            "profile_version": "1.3.0",
            "units": "meters",
            "extrude_direction_basis": "sketch_frame",
            "nodes": [
                {
                    "id": "sk_base",
                    "type": "sketch",
                    "ref": {"datum": "front", "offset": 0.0},
                    "frame": {
                        "origin": [0.0, 0.0, 0.0],
                        "xdir": [1.0, 0.0, 0.0],
                        "ydir": [0.0, 1.0, 0.0],
                    },
                    "profile": [
                        {"kind": "rectangle", "cx": 0.0, "cy": 0.0, "width": 0.1, "height": 0.06}
                    ],
                },
                {
                    "id": "pad_base",
                    "type": "extrude",
                    "sketch": "sk_base",
                    "operation": "boss",
                    "end": "blind",
                    "depth": 0.012,
                },
                {
                    "id": "sk_slot",
                    "type": "sketch",
                    "ref": {"datum": "front", "offset": 0.0},
                    "frame": {
                        "origin": [0.0, 0.0, 0.0],
                        "xdir": [1.0, 0.0, 0.0],
                        "ydir": [0.0, 1.0, 0.0],
                    },
                    "profile": [
                        {
                            "kind": "slot",
                            "x1": -0.02,
                            "y1": 0.0,
                            "x2": 0.02,
                            "y2": 0.0,
                            "width": 0.012,
                        }
                    ],
                },
                {
                    "id": "cut_slot",
                    "type": "extrude",
                    "sketch": "sk_slot",
                    "operation": "cut",
                    "end": "through_all",
                },
            ],
        }
        sk_slot = next(
            op for op in compile_sw_graph(graph).operations if op.get("label") == "sk_slot"
        )
        self.assertEqual(sk_slot["dimensioning"], "autodim")

    def test_catia_vertical_rib_lowers_to_thin_extrude_and_from_side_stays_rib(self):
        base = flipped_graph()
        base["nodes"].append(
            {
                "id": "sk_rib",
                "type": "sketch",
                "ref": {"datum": "front", "offset": 0.012},
                "frame": {
                    "origin": [0.0, 0.0, 0.012],
                    "xdir": [1.0, 0.0, 0.0],
                    "ydir": [0.0, 1.0, 0.0],
                },
                "profile": [{"kind": "line", "x1": 0.0, "y1": -0.017, "x2": 0.0, "y2": 0.017}],
            }
        )
        catia_rib = {
            "id": "rib_3",
            "type": "rib",
            "sketch": "sk_rib",
            "thickness": 0.003,
            "symmetric": True,
        }
        g_norm = dict(base, nodes=[*base["nodes"], catia_rib])
        op = compile_sw_graph(g_norm).operations[-1]
        self.assertEqual(op["op"], "extrude")
        self.assertEqual(op["depth_type"], "to_next")
        self.assertEqual(op["direction"], "negative")
        self.assertAlmostEqual(op["thin"], 3.0)
        self.assertEqual(op["thin_side"], "both")

        g_side = dict(base, nodes=[*base["nodes"], dict(catia_rib, mode="from_side")])
        op_side = compile_sw_graph(g_side).operations[-1]
        self.assertEqual(op_side["op"], "rib")
        self.assertEqual(op_side["side"], "symmetric")
        self.assertAlmostEqual(op_side["thickness"], 3.0)
