"""FEAT-231 offline sheet metal contract."""

import math
import unittest
from unittest.mock import AsyncMock, patch

from creo_mechdog.crosscad import CrossCADCompilationError, compile_sw_graph, validate_profile


def sheet_graph(mode="wall"):
    def sketch(label, z, primitive):
        return dict(
            id=label,
            type="sketch",
            frame=dict(origin=[0, 0, z], xdir=[1, 0, 0], ydir=[0, 1, 0]),
            profile=[primitive],
        )

    nodes = [
        sketch("outline", 0, dict(kind="rectangle", cx=0.1, cy=0.05, width=0.2, height=0.1)),
        dict(id="plate", type="sheet_metal", sketch="outline", thickness=0.001),
    ]
    if mode == "bend":
        nodes.extend(
            [
                sketch("fold", 0.001, dict(kind="line", x1=0.08, y1=0, x2=0.08, y2=0.1)),
                dict(
                    id="bend",
                    type="sketched_bend",
                    sketch="fold",
                    fixed=dict(near=[0.02, 0.05, 0.001]),
                ),
            ]
        )
    elif mode == "flange":
        nodes.append(
            dict(id="lip", type="edge_flange", edge=dict(near=[0.2, 0.05, 0.001]), length=0.025)
        )
    return dict(schema_version="0.8.0-mechdog-draft", units="meters", nodes=nodes)


class SheetTests(unittest.TestCase):
    def test_wall(self):
        c = compile_sw_graph(sheet_graph())
        self.assertEqual(c.model_type, "sheetmetal")
        self.assertEqual(c.template_name, "mmns_part_sheetmetal_abs.prt")
        self.assertEqual(c.node_to_labels["outline"], ["plate_sk"])
        self.assertEqual([o["op"] for o in c.operations], ["sheetmetal_planar_wall"])
        self.assertEqual(c.operations[0]["length"], 200)
        self.assertFalse(c.warnings[0]["flat_length_equivalence_guaranteed"])

    def test_bend(self):
        g = sheet_graph("bend")
        g["nodes"][1].update(k_factor=0.4, bend_radius=0.002)
        for x, side in [(0.02, "one"), (0.15, "two")]:
            g["nodes"][-1]["fixed"]["near"][0] = x
            c = compile_sw_graph(g)
            self.assertEqual([len(s) for s in c.stages], [2, 1])
            bend = c.stages[-1][0]
            self.assertEqual(bend["fixed_side"], side)
            self.assertEqual(bend["angle_deg"], 90)
            self.assertEqual(bend["radius"], 2)
            self.assertAlmostEqual(bend["y_factor"], math.pi / 5)

    def test_flange(self):
        g = sheet_graph("flange")
        n = g["nodes"][-1]
        n["edges"] = [n.pop("edge")]
        op = compile_sw_graph(g).operations[-1]
        self.assertEqual(op["op"], "sheetmetal_flange")
        self.assertEqual(op["height"], 25)
        self.assertEqual(op["edge"]["endpoints_mm"], [[200, 0, 1], [200, 100, 1]])

    def test_gaps(self):
        for mode, extra in [
            ("wall", dict(thickness=True)),
            ("wall", dict(k_factor=0.8)),
            ("wall", dict(relief="rip")),
            ("bend", dict(relief={"type": "obround"})),
            ("bend", dict(angle=45)),
            ("bend", dict(fixed={"near": [0.08, 0.05, 0.001]})),
            ("bend", dict(radius=-1)),
            ("flange", dict(length=False)),
            ("flange", dict(profile=[])),
            ("flange", dict(edges=[])),
            ("flange", dict(edge={"near": [0.2, 0, 0.001]})),
            ("flange", dict(miter=True)),
        ]:
            with self.subTest(mode=mode, extra=extra):
                g = sheet_graph(mode)
                g["nodes"][-1].update(extra)
                self.reject(g)

    def reject(self, g):
        with self.assertRaises(CrossCADCompilationError) as ctx:
            compile_sw_graph(g)
        self.assertFalse(ctx.exception.payload["native_called"])
        self.assertTrue(ctx.exception.gaps[0]["hint"])
        self.assertEqual(ctx.exception.gaps[0]["code"], "GAP_EXT_PRECONDITION_FAILED")

    def test_bad_profiles(self):
        g = sheet_graph("bend")
        g["nodes"][2]["profile"] *= 2
        self.reject(g)
        g = sheet_graph()
        g["nodes"][1]["thickness"] = 0
        self.assertFalse(validate_profile(g).ok)


class SheetExecutionTests(unittest.IsolatedAsyncioTestCase):
    async def test_zero_calls(self):
        from creo_mechdog.server import creo_execute_ir

        g = sheet_graph("bend")
        g["nodes"][-1]["relief"] = "stretch"
        with patch("creo_mechdog.server.invoke", new_callable=AsyncMock) as invoke:
            result = await creo_execute_ir(ir=g)
            self.assertTrue(result.is_error)
            invoke.assert_not_called()

    async def test_saved_sketch_required_before_bend(self):
        from mcp.server.mcpserver.exceptions import ToolError

        from creo_mechdog.server import creo_execute_ir

        first = dict(job_id="j1", model_id="m", status="queued")
        saved = dict(
            job_id="j1",
            model_id="m",
            status="succeeded",
            revision=1,
            result={"saved_file_reloaded_and_verified": False},
        )
        with patch("creo_mechdog.server.invoke", new_callable=AsyncMock) as invoke:
            invoke.side_effect = [first, saved]
            with self.assertRaises(ToolError):
                await creo_execute_ir(ir=sheet_graph("bend"))
            self.assertEqual(invoke.await_count, 2)
            saved["result"]["saved_file_reloaded_and_verified"] = True
            invoke.side_effect = [first, {"status": "running"}, saved, {"job_id": "j2"}]
            result = await creo_execute_ir(ir=sheet_graph("bend"))
            self.assertEqual(result["ir_compilation"]["saved_sketch_stage"]["job_id"], "j1")
            self.assertEqual(invoke.await_args.args[2:5], ("m", None, 1))
            self.assertEqual(invoke.await_args.args[1][0]["op"], "sheetmetal_bend")
            self.assertNotIn("template_name", invoke.await_args.kwargs)

    async def test_busy_not_retried(self):
        from mcp.types import CallToolResult

        from creo_mechdog.server import creo_execute_ir

        busy = CallToolResult(
            is_error=True,
            content=[],
            structured_content={"status": "busy", "blocking_job_id": "other"},
        )
        with patch(
            "creo_mechdog.server.invoke", new_callable=AsyncMock, return_value=busy
        ) as invoke:
            self.assertIs(await creo_execute_ir(ir=sheet_graph("bend")), busy)
            invoke.assert_awaited_once()
