"""FEAT-233 Profile 1.1 clean-room cases, in meters."""

import math
import unittest
from unittest.mock import AsyncMock, patch

from creo_mechdog.crosscad import CrossCADCompilationError, compile_sw_graph, validate_profile
from creo_mechdog.crosscad.profile import NEW_SURFACES, PROFILE_VERSION, load_mapping_matrix


def sketch(key, primitive, path=False):
    return dict(
        type="sketch",
        id=key,
        frame=dict(origin=[0, 0, 0], xdir=[1, 0, 0], ydir=[0, 0, 1] if path else [0, 1, 0]),
        profile=[primitive],
    )


def vertical(x):
    return dict(kind="line", x1=x, y1=0, x2=x, y2=0.03)


def graph(kind, *, measure=False):
    outline = sketch("outline", dict(kind="rectangle", cx=0.02, cy=0.01, width=0.04, height=0.02))
    n = dict(type=kind, id="patch")
    if kind == "surface_revolve":
        n.update(sketch="line", axis=dict(x1=0, y1=0, x2=0, y2=0.03), angle=math.tau)
        nodes = [sketch("line", vertical(0.01)), n]
    elif kind == "surface_sweep":
        n.update(sketch="ring", path="rail")
        nodes = [
            sketch("rail", vertical(0), True),
            sketch("ring", dict(kind="circle", radius=0.01)),
            n,
        ]
    elif kind == "surface_fill":
        n.update(boundaries=["outline"])
        nodes = [outline, n]
    else:
        nodes = [outline, dict(type="surface_planar", id="sheet", sketch="outline")]
        if kind == "surface_offset":
            n.update(surface="sheet", distance=0.005)
        elif kind == "trim_surface":
            nodes.append(sketch("tool", vertical(0.01)))
            n.update(trim_tool="tool", keep_or_remove="keep", pick_points=[[0.025, 0.01, 0]])
        else:
            raise ValueError(kind)
        nodes.append(n)
    if measure and kind != "trim_surface":
        nodes.append(
            dict(type="thicken", id="probe", surface="patch", side="both", thickness=0.001)
        )
    return dict(schema_version="crosscad-ir/1.1", units="meters", nodes=nodes)


class SurfaceExchangeTests(unittest.TestCase):
    def test_matrix(self):
        matrix = load_mapping_matrix()
        self.assertEqual(matrix["matrix_version"], PROFILE_VERSION)
        self.assertEqual(matrix["profile_version"], "1.2.0")
        self.assertEqual(
            set(matrix["by_type"])
            - NEW_SURFACES
            - {"surface_cut", "var_fillet", "cosmetic_thread"},
            {n["node_type"] for n in matrix["nodes"] if n["index"] <= 32},
        )
        self.assertEqual([n["index"] for n in matrix["nodes"]], list(range(1, 40)))

    def test_plans(self):
        for kind, op in [
            ("surface_revolve", "revolve"),
            ("surface_sweep", "sweep"),
            ("surface_offset", "surface_fill"),
            ("surface_fill", "surface_fill"),
            ("trim_surface", "surface_trim"),
        ]:
            with self.subTest(kind=kind):
                g = graph(kind, measure=True)
                self.assertTrue(validate_profile(g).ok)
                c = compile_sw_graph(g)
                self.assertEqual(c.profile_version, "1.2.0")
                patch_op = next(o for o in c.operations if o.get("label") == "patch")
                self.assertEqual(patch_op["op"], op)
                if op in ("revolve", "sweep"):
                    self.assertEqual(patch_op["mode"], "surface")
                if op == "revolve":
                    self.assertEqual(patch_op["angle"], 360)
                    self.assertEqual(patch_op["axis"]["end_mm"], [0, 30])
                if op == "sweep":
                    self.assertEqual(patch_op["profile"][0]["radius"], 10)
                if op == "surface_trim":
                    self.assertEqual(patch_op["keep_near_point"], [25, 10, 0])

    def reject(self, g, code="CROSSCAD_GAP_REJECTED"):
        with self.assertRaises(CrossCADCompilationError) as ctx:
            compile_sw_graph(g)
        e = ctx.exception
        self.assertFalse(e.payload["native_called"])
        self.assertEqual(e.code, code)
        if code == "CROSSCAD_GAP_REJECTED":
            self.assertTrue(e.gaps[0]["hint"])
            self.assertTrue(any(row["status"] == "gap" for row in e.compatibility))

    def test_version_selection(self):
        from creo_mechdog.crosscad import normalize_creo_ir_source

        for schema in ("0.8.0-mechdog-draft", "crosscad-ir/1.0"):
            g = graph("surface_fill")
            g["schema_version"] = schema
            self.reject(g)
            self.assertEqual(validate_profile(g).profile_version, "1.0.0")
            g["profile_version"] = "1.1.0"
            self.assertEqual(compile_sw_graph(g).profile_version, "1.1.0")
            for doc in (
                {"model_type": "part", "features": []},
                {"model_type": "assembly", "components": []},
            ):
                self.assertEqual(
                    normalize_creo_ir_source(doc, schema_version=schema).graph["profile_version"],
                    "1.0.0",
                )
                self.assertEqual(
                    normalize_creo_ir_source(doc, schema_version="crosscad-ir/1.1").graph[
                        "profile_version"
                    ],
                    "1.2.0",
                )
        for v in ("1.0.0", "1.3.0", True, None):
            g = graph("surface_revolve")
            g["profile_version"] = v
            self.reject(g, "CROSSCAD_PROFILE_INVALID")

    def test_invalid_references(self):
        for malformed in ([], {}, ["surface_fill"]):
            g = graph("surface_fill")
            g["nodes"][-1]["type"] = malformed
            self.assertEqual(validate_profile(g).errors[0]["code"], "UNKNOWN_NODE_TYPE")
            self.reject(g, "CROSSCAD_PROFILE_INVALID")
        for kind, fields in [
            ("surface_fill", dict(boundaries=["missing"])),
            ("surface_offset", dict(surface="outline")),
            ("surface_revolve", dict(sketch="patch")),
            ("surface_sweep", dict(path="missing")),
            ("trim_surface", dict(trim_tool="patch")),
        ]:
            with self.subTest(kind=kind):
                g = graph(kind)
                g["nodes"][-1].update(fields)
                self.assertFalse(validate_profile(g).ok)
                self.reject(g, "CROSSCAD_PROFILE_INVALID")

    def test_invalid_contract_values(self):
        for kind, fields in [
            ("surface_revolve", dict(angle=True)),
            ("surface_revolve", dict(angle=360)),
            ("surface_revolve", dict(axis={})),
            ("surface_offset", dict(distance=float("nan"))),
            ("surface_offset", dict(reversed=1)),
            ("surface_sweep", dict(path="ring")),
            ("surface_fill", dict(boundaries=[])),
            ("trim_surface", dict(pick_points=[[1, 2, True]])),
        ]:
            with self.subTest(kind=kind, fields=fields):
                g = graph(kind)
                g["nodes"][-1].update(fields)
                self.assertFalse(validate_profile(g).ok)
                self.reject(g)

    def test_advanced_options(self):
        for kind, fields in [
            ("surface_revolve", dict(angle=math.pi)),
            ("surface_revolve", dict(reversed=True)),
            ("surface_sweep", dict(guide_curves=["rail"])),
            ("surface_sweep", dict(twist=1)),
            ("surface_offset", dict(distance=0)),
            ("surface_offset", dict(face_indices=[0])),
            ("surface_fill", dict(merge_result=True)),
            ("surface_fill", dict(try_to_form_solid=True)),
            ("surface_fill", dict(boundaries=["outline", "outline"])),
            ("surface_fill", dict(constraint_curves=["outline"])),
            ("trim_surface", dict(mutual=True)),
            ("trim_surface", dict(keep_or_remove="remove")),
            ("trim_surface", dict(sew_surface=True)),
            ("trim_surface", dict(pick_points=[])),
        ]:
            with self.subTest(kind=kind, fields=fields):
                g = graph(kind)
                g["nodes"][-1].update(fields)
                self.reject(g)

    def test_geometric_ambiguities(self):
        for kind, key, value in [
            ("surface_revolve", "x1", 0),
            ("surface_sweep", "y1", 0.001),
            ("surface_fill", "construction", True),
            ("surface_offset", "construction", True),
        ]:
            g = graph(kind)
            g["nodes"][0]["profile"][0][key] = value
            self.reject(g)
        g = graph("trim_surface")
        g["nodes"].insert(2, dict(type="surface_planar", id="second", sketch="outline"))
        self.reject(g)
        g = graph("trim_surface")
        g["nodes"].append(
            dict(id="wall", type="thicken", surface="patch", thickness=0.001, side="both")
        )
        compiled = compile_sw_graph(g)
        self.assertEqual(compiled.operations[-1]["op"], "thicken")
        g = graph("surface_fill")
        g["nodes"].append(dict(type="combine", id="bad", main_body="patch", tool_bodies=["patch"]))
        with self.assertRaises(CrossCADCompilationError):
            compile_sw_graph(g)

    def test_signed_offset_label_collision(self):
        g = graph("surface_offset")
        g["nodes"][0]["id"] = "patch_section"
        g["nodes"][1]["sketch"] = "patch_section"
        for reverse, z in [(True, -5), (False, 5)]:
            g["nodes"][-1]["reversed"] = reverse
            c = compile_sw_graph(g)
            sk = c.operations[-2]
            self.assertNotEqual(sk["label"], "patch_section")
            self.assertEqual(sk["plane"]["origin"], [0, 0, z])
            self.assertEqual(sk["label"], c.operations[-1]["sketch"])
            self.assertEqual(c.warnings[0]["code"], "RELATION_LINKED_PLANAR_OFFSET")
            # FEAT-270: the offset fill is slaved to the source sketch.
            self.assertTrue(c.operations[-1]["follow_sketch"])
            self.assertNotEqual(c.operations[-1]["follow_sketch"], c.operations[-1]["sketch"])

    def test_real_sw_exported_surface_and_movecopy_shapes(self):
        # Real SW v0.26.0 exports sketch.ref, construction centerlines, 4-line rectangles,
        # Right-plane sweep paths, surface_fill resolution/optimize_surface, and pure-rotation
        # move_copy_body without translate.
        four_line_rect = [
            dict(kind="line", x1=0.0, y1=0.0, x2=0.04, y2=0.0),
            dict(kind="line", x1=0.0, y1=0.0, x2=0.0, y2=0.02),
            dict(kind="line", x1=0.0, y1=0.02, x2=0.04, y2=0.02),
            dict(kind="line", x1=0.04, y1=0.0, x2=0.04, y2=0.02),
        ]
        # 1. surface_revolve with sketch.ref + construction centerline
        g_rev = graph("surface_revolve", measure=True)
        g_rev["nodes"][0]["ref"] = dict(datum="front")
        g_rev["nodes"][0]["profile"].append(
            dict(kind="line", x1=0.0, y1=0.0, x2=0.0, y2=0.03, construction=True)
        )
        self.assertEqual(
            [o["op"] for o in compile_sw_graph(g_rev).operations], ["sketch", "revolve", "thicken"]
        )
        # 2. surface_sweep with SW Right-plane path along -Z
        g_swp = dict(
            schema_version="crosscad-ir/1.1",
            units="meters",
            nodes=[
                dict(
                    id="n1",
                    type="sketch",
                    ref=dict(datum="front"),
                    frame=dict(origin=[0.0, 0.0, 0.0], xdir=[1.0, 0.0, 0.0], ydir=[0.0, 1.0, 0.0]),
                    profile=[dict(kind="circle", cx=0.0, cy=0.0, diameter=0.02)],
                ),
                dict(
                    id="n2",
                    type="sketch",
                    ref=dict(datum="right"),
                    frame=dict(origin=[0.0, 0.0, 0.0], xdir=[0.0, 0.0, -1.0], ydir=[0.0, 1.0, 0.0]),
                    profile=[dict(kind="line", x1=0.0, y1=0.0, x2=0.03, y2=0.0)],
                ),
                dict(id="n3", type="surface_sweep", sketch="n1", path="n2"),
                dict(id="n4", type="thicken", surface="n3", thickness=0.001, side="both"),
            ],
        )
        self.assertEqual(
            [o["op"] for o in compile_sw_graph(g_swp).operations],
            ["sketch", "sketch", "sweep", "thicken"],
        )
        # 3. surface_offset & surface_fill with 4-line rectangle + SW fill metadata
        g_off = graph("surface_offset", measure=True)
        g_off["nodes"][0]["ref"] = dict(datum="front")
        g_off["nodes"][0]["profile"] = four_line_rect
        self.assertEqual(
            [o["op"] for o in compile_sw_graph(g_off).operations],
            ["sketch", "surface_fill", "sketch", "surface_fill", "thicken"],
        )
        g_fill = graph("surface_fill", measure=True)
        g_fill["nodes"][0]["ref"] = dict(datum="front")
        g_fill["nodes"][0]["profile"] = four_line_rect
        g_fill["nodes"][1].update(resolution=3, optimize_surface=True)
        with self.assertRaises(CrossCADCompilationError) as caught:
            compile_sw_graph(g_fill)
        self.assertEqual(caught.exception.code, "CROSSCAD_GAP_REJECTED")
        del g_fill["nodes"][1]["resolution"], g_fill["nodes"][1]["optimize_surface"]
        self.assertEqual(
            [o["op"] for o in compile_sw_graph(g_fill).operations],
            ["sketch", "surface_fill", "thicken"],
        )
        # 4. pure-rotation move_copy_body omitting translate
        g_rot = dict(
            schema_version="0.8.0-mechdog-draft",
            units="meters",
            nodes=[
                dict(
                    id="n1",
                    type="sketch",
                    ref=dict(datum="front"),
                    frame=dict(origin=[0.0, 0.0, 0.0], xdir=[1.0, 0.0, 0.0], ydir=[0.0, 1.0, 0.0]),
                    profile=four_line_rect,
                ),
                dict(
                    id="n2",
                    type="extrude",
                    sketch="n1",
                    operation="boss",
                    end="blind",
                    depth=0.01,
                    reversed=False,
                ),
                dict(
                    id="n3",
                    type="move_copy_body",
                    bodies=["n2"],
                    copy=False,
                    num_copies=1,
                    rotate=[0.06108652382, 0.0, 0.0],
                    rot_origin=[0.0, 0.0, 0.0],
                ),
            ],
        )
        c_rot = compile_sw_graph(g_rot)
        self.assertEqual(c_rot.operations[-1]["op"], "geometry_transform")
        self.assertEqual(c_rot.operations[-1]["translation"], [0.0, 0.0, 0.0])
        # Missing both translate and rotate still fails closed
        g_rot_zero = dict(
            g_rot,
            nodes=g_rot["nodes"][:-1]
            + [dict(id="n3", type="move_copy_body", bodies=["n2"], copy=False, num_copies=1)],
        )
        self.reject(g_rot_zero)


class AdmissionTests(unittest.IsolatedAsyncioTestCase):
    async def test_no_invocation(self):
        from creo_mechdog.server import creo_execute_ir

        with patch("creo_mechdog.server.invoke", new_callable=AsyncMock) as invoke:
            for kind in sorted(NEW_SURFACES | {"trim_surface"}):
                g = graph(kind)
                g["nodes"][-1]["unknown_option"] = True
                reply = await creo_execute_ir(ir=g)
                self.assertTrue(reply.is_error)
                self.assertFalse(reply.structured_content["native_called"])
                self.assertTrue(reply.structured_content["gaps"][0]["hint"])
            invoke.assert_not_called()
