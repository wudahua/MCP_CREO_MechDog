"""FEAT-232: Profile 1.0.0 clean-room C1 fixtures and regression cases."""

import unittest
from unittest.mock import AsyncMock, patch

from creo_mechdog.crosscad import CrossCADCompilationError, compile_sw_graph, validate_profile
from creo_mechdog.crosscad.compiler import _CORE_COMPILED_NODES
from creo_mechdog.crosscad.profile import load_mapping_matrix


def graph(kind):
    def section(label, z, primitive):
        return dict(
            id=label,
            type="sketch",
            frame=dict(origin=[0, 0, z], xdir=[1, 0, 0], ydir=[0, 1, 0]),
            profile=[primitive],
        )

    if kind == "surface_loft":
        line = dict(kind="line", x1=0, y1=0, x2=0.04, y2=0)
        nodes = [
            section("start", 0, line),
            section("finish", 0.02, line.copy()),
            dict(id="patch", type=kind, profiles=["start", "finish"]),
        ]
    elif kind == "trim_surface":
        nodes = [
            section(
                "outline", 0, dict(kind="rectangle", cx=0.02, cy=0.01, width=0.04, height=0.02)
            ),
            dict(id="face", type="surface_planar", sketch="outline"),
            dict(
                id="patch",
                type=kind,
                surface_bodies=["face"],
                trim_tool=dict(datum="right", offset=0.01),
                keep=True,
                pick_points=[[0.03, 0.01, 0]],
            ),
        ]
    elif kind == "sketch_3d":
        nodes = [
            dict(
                id="segment",
                type=kind,
                profile=[dict(kind="line", x1=0, y1=0, z1=0, x2=0.03, y2=0.04, z2=0.012)],
            )
        ]
    else:
        raise ValueError(kind)
    return dict(schema_version="0.8.0-mechdog-draft", units="meters", nodes=nodes)


def solid_probe(kind):
    g = graph(kind)
    if kind == "surface_loft":
        g["nodes"].append(
            dict(id="wall", type="thicken", surface="patch", thickness=0.001, side="both")
        )
    return g


class SurfaceTests(unittest.TestCase):
    def test_unchanged_vocabulary(self):
        self.assertEqual(len(load_mapping_matrix()["by_type"]), 39)
        self.assertTrue({"surface_loft", "trim_surface", "sketch_3d"} <= _CORE_COMPILED_NODES)

    def test_compiled_plans(self):
        for kind in ("surface_loft", "trim_surface", "sketch_3d"):
            g = solid_probe(kind)
            self.assertTrue(validate_profile(g).ok)
            c = compile_sw_graph(g)
            self.assertTrue(all(r["status"] == "compiled" for r in c.compatibility))
            if kind == "sketch_3d":
                self.assertEqual(c.operations[0]["points"], [[0, 0, 0], [30, 40, 12]])
            elif kind == "surface_loft":
                op = c.operations[-2]
                self.assertEqual((op["op"], op["mode"], op["depth"]), ("extrude", "surface", 20))
                self.assertEqual(c.warnings[0]["code"], "TRANSLATED_LOFT_AS_SURFACE_EXTRUDE")
            else:
                self.assertEqual(c.operations[-1]["keep_near_point"], [30, 10, 0])
                self.assertEqual(c.operations[-2]["offset"], 10)
                self.assertEqual(c.node_to_labels["patch"], ["patch_plane", "patch"])

    def assert_gap(self, g):
        with self.assertRaises(CrossCADCompilationError) as caught:
            compile_sw_graph(g)
        error = caught.exception
        self.assertEqual(error.code, "CROSSCAD_GAP_REJECTED")
        self.assertFalse(error.payload["native_called"])
        self.assertTrue(error.gaps[0]["hint"])
        self.assertEqual(error.gaps[0]["code"], "GAP_EXT_PRECONDITION_FAILED")
        self.assertTrue(any(item["status"] == "gap" for item in error.compatibility))

    def test_reversed_section_order(self):
        g = graph("surface_loft")
        g["nodes"][-1]["profiles"].reverse()
        op = compile_sw_graph(g).operations[-1]
        self.assertEqual((op["sketch"], op["direction"], op["depth"]), ("finish", "negative", 20))

    def test_loft_gaps(self):
        for extra in [
            dict(profiles=["start", "start"]),
            dict(profiles=["start", "finish", "start"]),
            dict(guide_curves=["start"]),
            dict(interpolation="smooth"),
            dict(closed=True),
            dict(twist=1),
        ]:
            with self.subTest(extra=extra):
                g = graph("surface_loft")
                g["nodes"][-1].update(extra)
                self.assert_gap(g)
        for change in [dict(x2=0.05), dict(x2=0, x1=0.04), dict(construction=True)]:
            g = graph("surface_loft")
            g["nodes"][1]["profile"][0].update(change)
            self.assert_gap(g)
        g = graph("surface_loft")
        g["nodes"][1]["frame"]["origin"][2] = 0
        self.assert_gap(g)

    def test_reference_order(self):
        for kind, field in [("surface_loft", "profiles"), ("trim_surface", "surface_bodies")]:
            g = graph(kind)
            g["nodes"][-1][field][0] = "unresolved"
            self.assertFalse(validate_profile(g).ok)
            with self.assertRaises(CrossCADCompilationError) as caught:
                compile_sw_graph(g)
            self.assertFalse(caught.exception.payload["native_called"])
            self.assert_gap_external(g)

    def assert_gap_external(self, g):
        with self.assertRaises(CrossCADCompilationError) as caught:
            compile_sw_graph(g, allow_external_refs=True)
        self.assertTrue(caught.exception.gaps)

    def test_trim_gaps(self):
        for extra in [
            dict(mutual=True),
            dict(keep=False),
            dict(keep=1),
            dict(trim_tool=dict(datum="front", offset=0.01)),
            dict(trim_tool=dict(datum="right", offset=0.05)),
            dict(pick_points=[]),
            dict(pick_points=[[0.01, 0.01, 0]]),
            dict(pick_points=[[0.02, 0.01, 0.1]]),
            dict(pick_points=[[0.05, 0.01, 0]]),
            dict(pick_points=[[0.02, 0.01, 0], [0.03, 0.01, 0]]),
            dict(offset=0.001),
            dict(surface_bodies=["face", "face"]),
        ]:
            with self.subTest(extra=extra):
                g = graph("trim_surface")
                g["nodes"][-1].update(extra)
                self.assert_gap(g)
        g = graph("trim_surface")
        g["nodes"].append(
            dict(type="thicken", id="wall", surface="patch", thickness=0.001, side="both")
        )
        compiled = compile_sw_graph(g)
        self.assertEqual(compiled.operations[-1]["op"], "thicken")

    def test_spatial_gaps(self):
        for extra in [
            dict(kind="spline"),
            dict(z1=True),
            dict(z2=None),
            dict(x2=0, y2=0, z2=0),
            dict(construction=True),
        ]:
            g = graph("sketch_3d")
            g["nodes"][0]["profile"][0].update(extra)
            self.assert_gap(g)
        g = graph("sketch_3d")
        g["nodes"][0]["profile"] *= 2
        self.assert_gap(g)

    def test_profile_rejects_non_finite_and_missing_coordinates(self):
        for value in (True, None, float("inf"), "0"):
            g = graph("sketch_3d")
            g["nodes"][0]["profile"][0]["z2"] = value
            self.assertFalse(validate_profile(g).ok)
            self.assert_gap(g)

    def test_generated_plane_avoids_graph_labels(self):
        g = graph("trim_surface")
        g["nodes"][0]["id"] = "patch_plane"
        g["nodes"][1]["sketch"] = "patch_plane"
        ops = compile_sw_graph(g).operations
        self.assertNotEqual(ops[-2]["label"], "patch_plane")
        self.assertEqual(ops[-1]["tool"]["label"], ops[-2]["label"])


class ExecutionTests(unittest.IsolatedAsyncioTestCase):
    async def test_no_submit_on_unsupported_options(self):
        from creo_mechdog.server import creo_execute_ir

        with patch("creo_mechdog.server.invoke", new_callable=AsyncMock) as invoke:
            for kind in ("surface_loft", "trim_surface", "sketch_3d"):
                g = graph(kind)
                g["nodes"][-1]["unsupported_option"] = True
                reply = await creo_execute_ir(ir=g)
                self.assertTrue(reply.is_error)
                self.assertFalse(reply.structured_content["native_called"])
                self.assertTrue(reply.structured_content["gaps"][0]["hint"])
            invoke.assert_not_called()
