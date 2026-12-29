"""FEAT-268 / IR-T4 offline regression tests for Pilot #2 Bent Pipe surface chain.

Covers:
  - GAP 1: ``surface_sweep`` with a single centered circular section along an
    ``arc_3point`` or coplanar open ``line``/``arc``/``arc_3point`` path chain
    (omitting ``profile_frame`` per BUG-366).
  - GAP 2: ``trim_surface`` whose ``trim_tool`` references an earlier
    ``surface_planar`` or ``surface_fill`` node (native associative
    ``quilt_feature`` tool, avoiding ``TRIM_TOOL_AS_DATUM`` decoupling).
  - Fail-closed negative cases (zero Creo calls, ``native_called=False``).
  - Official ``D:\\my\\CrossCAD-IR\\trials\\pilot_02_bent_pipe`` fixtures
    (gracefully skipped via ``BUG-352`` when the sibling repo is absent).
"""

from __future__ import annotations

import copy
import hashlib
import json
import math
import unittest
from pathlib import Path
from typing import Any

from creo_mechdog.crosscad import CrossCADCompilationError, compile_sw_graph, validate_profile
from creo_mechdog.schema import validate_operations
from creo_mechdog.static_preflight import run_static_preflight

CROSSCAD_PILOT02_DIR = Path(r"D:\my\CrossCAD-IR\trials\pilot_02_bent_pipe")
PICK_30DEG_OUTER_M = [0.0606217782649107, 0.034999999999999996, 0.0]
ON_60DEG_PLANE_M = [0.03, 0.05196152422706631, 0.0]


def _sha256_lf(path: Path) -> str:
    raw = path.read_bytes().replace(b"\r\n", b"\n").replace(b"\r", b"\n")
    return hashlib.sha256(raw).hexdigest()


def _bent_pipe_stage1() -> dict[str, Any]:
    return {
        "schema_version": "crosscad-ir/1.3",
        "profile_version": "1.3.0",
        "units": "meters",
        "extrude_direction_basis": "sketch_frame",
        "nodes": [
            {
                "id": "sk_path",
                "type": "sketch",
                "ref": {"datum": "front", "offset": 0.0},
                "frame": {
                    "origin": [0.0, 0.0, 0.0],
                    "xdir": [1.0, 0.0, 0.0],
                    "ydir": [0.0, 1.0, 0.0],
                },
                "profile": [
                    {
                        "kind": "arc_3point",
                        "x1": 0.06,
                        "y1": 0.0,
                        "xm": 0.042426406871192854,
                        "ym": 0.042426406871192854,
                        "x2": 0.0,
                        "y2": 0.06,
                    }
                ],
            },
            {
                "id": "sk_section",
                "type": "sketch",
                "frame": {
                    "origin": [0.06, 0.0, 0.0],
                    "xdir": [0.0, 0.0, 1.0],
                    "ydir": [1.0, 0.0, 0.0],
                },
                "profile": [{"kind": "circle", "cx": 0.0, "cy": 0.0, "diameter": 0.02}],
            },
            {
                "id": "surf_pipe",
                "type": "surface_sweep",
                "sketch": "sk_section",
                "path": "sk_path",
            },
        ],
    }


def _bent_pipe_stage2() -> dict[str, Any]:
    g = _bent_pipe_stage1()
    g["nodes"].extend(
        [
            {
                "id": "sk_trim_plane",
                "type": "sketch",
                "frame": {
                    "origin": [0.0, 0.0, 0.0],
                    "xdir": [0.5, 0.8660254037844386, 0.0],
                    "ydir": [0.0, 0.0, 1.0],
                },
                "profile": [
                    {
                        "kind": "rectangle",
                        "cx": 0.065,
                        "cy": 0.0,
                        "width": 0.09,
                        "height": 0.06,
                    }
                ],
            },
            {
                "id": "surf_trim_plane",
                "type": "surface_planar",
                "sketch": "sk_trim_plane",
            },
            {
                "id": "surf_pipe_trimmed",
                "type": "trim_surface",
                "surface_bodies": ["surf_pipe"],
                "trim_tool": "surf_trim_plane",
                "keep": True,
                "keep_or_remove": "keep",
                "mutual": False,
                "pick_points": [list(PICK_30DEG_OUTER_M)],
            },
        ]
    )
    return g


def _bent_pipe_full() -> dict[str, Any]:
    g = _bent_pipe_stage2()
    g["nodes"].append(
        {
            "id": "solid_pipe",
            "type": "thicken",
            "surface": "surf_pipe_trimmed",
            "thickness": 0.002,
            "side": "side1",
        }
    )
    return g


class Pilot02BentPipeCompileTests(unittest.TestCase):
    def _assert_clean_plan(self, compiled: Any) -> None:
        validated = validate_operations(compiled.raw_operations)
        report = run_static_preflight(validated)
        self.assertEqual(report.errors, [])
        self.assertEqual(report.warnings, [])

    def _assert_stage1_sweep_op(self, compiled: Any) -> None:
        sweep = next(o for o in compiled.operations if o["op"] == "sweep")
        self.assertEqual(sweep["label"], "surf_pipe")
        self.assertEqual(sweep["mode"], "surface")
        self.assertEqual(sweep["trajectory"], "sk_path")
        self.assertFalse(sweep["capped"])
        self.assertEqual(
            sweep["profile"],
            [
                {
                    "type": "circle",
                    "name": "e1",
                    "center": [0.0, 0.0],
                    "radius": 10.0,
                    "construction": False,
                }
            ],
        )
        # BUG-366: centered circle omits profile_frame & trajectory_start.
        self.assertNotIn("profile_frame", sweep)
        self.assertNotIn("trajectory_start", sweep)
        warn_codes = [w["code"] for w in compiled.warnings]
        self.assertIn("INLINE_SWEEP_SECTION", warn_codes)
        inline_msg = next(
            w["message"] for w in compiled.warnings if w["code"] == "INLINE_SWEEP_SECTION"
        )
        self.assertIn("feature_substitutions", inline_msg)

    def _assert_stage2_trim_ops(self, compiled: Any) -> None:
        fill = next(o for o in compiled.operations if o["op"] == "surface_fill")
        self.assertEqual(fill["label"], "surf_trim_plane")
        self.assertEqual(fill["sketch"], "sk_trim_plane")

        trim = next(o for o in compiled.operations if o["op"] == "surface_trim")
        self.assertEqual(trim["label"], "surf_pipe_trimmed")
        self.assertEqual(trim["target"], {"kind": "quilt_feature", "label": "surf_pipe"})
        self.assertEqual(trim["tool"], {"kind": "quilt_feature", "label": "surf_trim_plane"})
        self.assertEqual(trim["keep_side"], "one")
        self.assertNotIn("keep_near_point", trim)
        warn_codes = [w["code"] for w in compiled.warnings]
        self.assertNotIn("TRIM_TOOL_AS_DATUM", warn_codes)
        self.assertNotIn("TRIM_TOOL_AS_SKETCH_CURTAIN", warn_codes)

    def _assert_full_thicken_op(self, compiled: Any) -> None:
        thicken = next(o for o in compiled.operations if o["op"] == "thicken")
        self.assertEqual(thicken["label"], "solid_pipe")
        self.assertEqual(
            thicken["reference"], {"kind": "quilt_feature", "label": "surf_pipe_trimmed"}
        )
        self.assertAlmostEqual(thicken["thickness"], 2.0, places=6)
        self.assertEqual(thicken["side"], "positive")
        self.assertEqual(thicken["mode"], "add")

    def test_builtin_stage1_sweep_compiles_cleanly(self) -> None:
        g = _bent_pipe_stage1()
        rep = validate_profile(g)
        self.assertTrue(rep.ok, rep.errors)
        self.assertEqual(rep.gaps, [])
        c = compile_sw_graph(g)
        self.assertEqual([o["op"] for o in c.operations], ["sketch", "sketch", "sweep"])
        self._assert_stage1_sweep_op(c)
        self._assert_clean_plan(c)

    def test_builtin_stage2_trim_compiles_cleanly(self) -> None:
        g = _bent_pipe_stage2()
        rep = validate_profile(g)
        self.assertTrue(rep.ok, rep.errors)
        self.assertEqual(rep.gaps, [])
        c = compile_sw_graph(g)
        self.assertEqual(
            [o["op"] for o in c.operations],
            ["sketch", "sketch", "sweep", "sketch", "surface_fill", "surface_trim"],
        )
        self._assert_stage1_sweep_op(c)
        self._assert_stage2_trim_ops(c)
        self._assert_clean_plan(c)

    def test_builtin_full_chain_compiles_cleanly(self) -> None:
        g = _bent_pipe_full()
        rep = validate_profile(g)
        self.assertTrue(rep.ok, rep.errors)
        self.assertEqual(rep.gaps, [])
        c = compile_sw_graph(g)
        self.assertEqual(
            [o["op"] for o in c.operations],
            ["sketch", "sketch", "sweep", "sketch", "surface_fill", "surface_trim", "thicken"],
        )
        self._assert_stage1_sweep_op(c)
        self._assert_stage2_trim_ops(c)
        self._assert_full_thicken_op(c)
        self._assert_clean_plan(c)

    def test_multisegment_line_arc_path_with_circle_section(self) -> None:
        g = _bent_pipe_stage1()
        r = 0.06
        s = math.sqrt(0.5)
        g["nodes"][0]["profile"] = [
            {"kind": "line", "x1": r, "y1": -0.02, "x2": r, "y2": 0.0},
            {
                "kind": "arc",
                "cx": 0.0,
                "cy": 0.0,
                "x1": r,
                "y1": 0.0,
                "x2": 0.0,
                "y2": r,
                "dir": 1,
            },
            {
                "kind": "arc_3point",
                "x1": 0.0,
                "y1": r,
                "xm": -r * s,
                "ym": r * s,
                "x2": -r,
                "y2": 0.0,
            },
        ]
        g["nodes"][1]["frame"]["origin"] = [r, -0.02, 0.0]
        c = compile_sw_graph(g)
        self._assert_stage1_sweep_op(c)
        self._assert_clean_plan(c)

    def test_surface_fill_node_as_trim_tool(self) -> None:
        g = _bent_pipe_stage2()
        # surface_fill requires an XY-plane boundary sketch; trim the pipe by Z=0.
        g["nodes"][3] = {
            "id": "sk_trim_plane",
            "type": "sketch",
            "frame": {
                "origin": [0.0, 0.0, 0.0],
                "xdir": [1.0, 0.0, 0.0],
                "ydir": [0.0, 1.0, 0.0],
            },
            "profile": [
                {
                    "kind": "rectangle",
                    "cx": 0.03,
                    "cy": 0.03,
                    "width": 0.12,
                    "height": 0.12,
                }
            ],
        }
        g["nodes"][4] = {
            "id": "surf_trim_plane",
            "type": "surface_fill",
            "boundaries": ["sk_trim_plane"],
        }
        g["nodes"][5]["pick_points"] = [[0.06, 0.0, 0.01]]
        c = compile_sw_graph(g)
        trim = next(o for o in c.operations if o["op"] == "surface_trim")
        self.assertEqual(trim["target"], {"kind": "quilt_feature", "label": "surf_pipe"})
        self.assertEqual(trim["tool"], {"kind": "quilt_feature", "label": "surf_trim_plane"})
        self.assertEqual(trim["keep_side"], "one")
        self.assertNotIn("keep_near_point", trim)
        # Opposite pick point (negative side of tool_normal) selects keep_side="two".
        g_neg = copy.deepcopy(g)
        g_neg["nodes"][5]["pick_points"] = [[0.06, 0.0, -0.01]]
        c_neg = compile_sw_graph(g_neg)
        trim_neg = next(o for o in c_neg.operations if o["op"] == "surface_trim")
        self.assertEqual(trim_neg["keep_side"], "two")
        # Single-arc sk_path uses autodim so Creo emits an editable PRO_TK_DIM_RAD.
        sk_path = next(o for o in c.operations if o.get("label") == "sk_path")
        self.assertEqual(sk_path["dimensioning"], "autodim")
        warn_codes = [w["code"] for w in c.warnings]
        self.assertNotIn("TRIM_TOOL_AS_DATUM", warn_codes)
        self.assertNotIn("TRIM_TOOL_AS_SKETCH_CURTAIN", warn_codes)
        self._assert_clean_plan(c)

    def _assert_rejected(
        self, g: dict[str, Any], *, code: str, msg_substr: str | None = None
    ) -> CrossCADCompilationError:
        with self.assertRaises(CrossCADCompilationError) as ctx:
            compile_sw_graph(g)
        err = ctx.exception
        self.assertFalse(err.payload["native_called"])
        self.assertEqual(err.code, code)
        if msg_substr is not None:
            haystack = " | ".join(str(item.get("message", "")) for item in (*err.errors, *err.gaps))
            self.assertIn(msg_substr, haystack)
        return err

    def test_rejects_non_perpendicular_circle_section_xy_and_tilted(self) -> None:
        g_xy = _bent_pipe_stage1()
        g_xy["nodes"][1]["frame"] = {
            "origin": [0.06, 0.0, 0.0],
            "xdir": [1.0, 0.0, 0.0],
            "ydir": [0.0, 1.0, 0.0],
        }
        self._assert_rejected(
            g_xy,
            code="CROSSCAD_GAP_REJECTED",
            msg_substr="Circular section plane is not normal to the path start tangent",
        )

        ang = math.radians(5.0)
        g_tilt = _bent_pipe_stage1()
        g_tilt["nodes"][1]["frame"] = {
            "origin": [0.06, 0.0, 0.0],
            "xdir": [0.0, math.sin(ang), math.cos(ang)],
            "ydir": [1.0, 0.0, 0.0],
        }
        self._assert_rejected(
            g_tilt,
            code="CROSSCAD_GAP_REJECTED",
            msg_substr="Circular section plane is not normal to the path start tangent",
        )

    def test_rejects_offset_circle_center_and_shifted_origin(self) -> None:
        g_cx = _bent_pipe_stage1()
        g_cx["nodes"][1]["profile"][0]["cx"] = 0.005
        self._assert_rejected(
            g_cx,
            code="CROSSCAD_GAP_REJECTED",
            msg_substr="Circular section center is not aligned with the sweep path start",
        )

        g_orig = _bent_pipe_stage1()
        g_orig["nodes"][1]["frame"]["origin"] = [0.062, 0.0, 0.0]
        self._assert_rejected(
            g_orig,
            code="CROSSCAD_GAP_REJECTED",
            msg_substr="Circular section center is not aligned with the sweep path start",
        )

    def test_rejects_collinear_arc_closed_and_disconnected_paths(self) -> None:
        g_collinear = _bent_pipe_stage1()
        g_collinear["nodes"][0]["profile"] = [
            {
                "kind": "arc_3point",
                "x1": 0.0,
                "y1": 0.0,
                "xm": 0.03,
                "ym": 0.0,
                "x2": 0.06,
                "y2": 0.0,
            }
        ]
        self._assert_rejected(
            g_collinear,
            code="CROSSCAD_GAP_REJECTED",
            msg_substr="Collinear or degenerate arc_3point",
        )

        g_closed = _bent_pipe_stage1()
        g_closed["nodes"][0]["profile"] = [
            {"kind": "line", "x1": 0.0, "y1": 0.0, "x2": 0.06, "y2": 0.0},
            {"kind": "line", "x1": 0.06, "y1": 0.0, "x2": 0.06, "y2": 0.06},
            {"kind": "line", "x1": 0.06, "y1": 0.06, "x2": 0.0, "y2": 0.0},
        ]
        self._assert_rejected(
            g_closed, code="CROSSCAD_GAP_REJECTED", msg_substr="Closed path chain"
        )

        g_disc = _bent_pipe_stage1()
        g_disc["nodes"][0]["profile"].append(
            {"kind": "line", "x1": 0.2, "y1": 0.2, "x2": 0.25, "y2": 0.2}
        )
        self._assert_rejected(
            g_disc, code="CROSSCAD_GAP_REJECTED", msg_substr="Disconnected path chain"
        )

    def test_rejects_invalid_trim_tools_and_ambiguous_pick_or_target(self) -> None:
        g_missing = _bent_pipe_stage2()
        g_missing["nodes"][-1]["trim_tool"] = "does_not_exist"
        self._assert_rejected(g_missing, code="CROSSCAD_PROFILE_INVALID")

        g_solid = _bent_pipe_stage2()
        g_solid["nodes"].insert(
            5,
            {
                "id": "solid_tool",
                "type": "extrude",
                "operation": "boss",
                "sketch": "sk_trim_plane",
                "end": "blind",
                "depth": 0.01,
            },
        )
        g_solid["nodes"][-1]["trim_tool"] = "solid_tool"
        self._assert_rejected(g_solid, code="CROSSCAD_PROFILE_INVALID")

        g_non_planar = _bent_pipe_stage2()
        g_non_planar["nodes"].insert(
            5,
            {
                "id": "surf_tool_sweep",
                "type": "surface_sweep",
                "sketch": "sk_section",
                "path": "sk_path",
            },
        )
        g_non_planar["nodes"][-1]["trim_tool"] = "surf_tool_sweep"
        self._assert_rejected(
            g_non_planar, code="CROSSCAD_GAP_REJECTED", msg_substr="Unsupported trim tool"
        )

        g_self = _bent_pipe_stage2()
        g_self["nodes"][-1]["trim_tool"] = "surf_pipe"
        self._assert_rejected(
            g_self, code="CROSSCAD_GAP_REJECTED", msg_substr="target and tool must be distinct"
        )

        g_on_plane = _bent_pipe_stage2()
        g_on_plane["nodes"][-1]["pick_points"] = [list(ON_60DEG_PLANE_M)]
        self._assert_rejected(
            g_on_plane, code="CROSSCAD_GAP_REJECTED", msg_substr="lies on the trimming plane"
        )

        g_ambig = copy.deepcopy(_bent_pipe_stage2())
        g_ambig["nodes"][-1].pop("surface_bodies")
        self._assert_rejected(
            g_ambig, code="CROSSCAD_GAP_REJECTED", msg_substr="Trim target sheet is not unique"
        )


class Pilot02OfficialFixturesTests(unittest.TestCase):
    def _load_fixture(self, name: str) -> tuple[dict[str, Any], dict[str, Any]]:
        if not CROSSCAD_PILOT02_DIR.is_dir():
            self.skipTest(f"External CrossCAD-IR fixtures missing: {CROSSCAD_PILOT02_DIR}")
        spec = json.loads((CROSSCAD_PILOT02_DIR / "spec.json").read_text(encoding="utf-8-sig"))
        meta = spec["fixtures"][name]
        fix_path = CROSSCAD_PILOT02_DIR.parents[1] / meta["path"]
        if not fix_path.is_file():
            self.skipTest(f"Fixture file missing: {fix_path}")
        actual_sha = _sha256_lf(fix_path)
        self.assertEqual(actual_sha, meta["sha256_lf"], f"SHA-256 mismatch for {name}")
        graph = json.loads(fix_path.read_text(encoding="utf-8-sig"))
        return spec, graph

    def test_official_stage1_sweep_fixture(self) -> None:
        _spec, g = self._load_fixture("bent_pipe_stage1_sweep")
        self.assertTrue(validate_profile(g).ok)
        c = compile_sw_graph(g)
        self.assertEqual([o["op"] for o in c.operations], ["sketch", "sketch", "sweep"])
        Pilot02BentPipeCompileTests()._assert_stage1_sweep_op(c)
        Pilot02BentPipeCompileTests()._assert_clean_plan(c)

    def test_official_stage2_trim_fixture(self) -> None:
        _spec, g = self._load_fixture("bent_pipe_stage2_trim")
        self.assertTrue(validate_profile(g).ok)
        c = compile_sw_graph(g)
        self.assertEqual(
            [o["op"] for o in c.operations],
            ["sketch", "sketch", "sweep", "sketch", "surface_fill", "surface_trim"],
        )
        Pilot02BentPipeCompileTests()._assert_stage1_sweep_op(c)
        Pilot02BentPipeCompileTests()._assert_stage2_trim_ops(c)
        Pilot02BentPipeCompileTests()._assert_clean_plan(c)

    def test_official_full_fixture(self) -> None:
        _spec, g = self._load_fixture("bent_pipe_full")
        self.assertTrue(validate_profile(g).ok)
        c = compile_sw_graph(g)
        self.assertEqual(
            [o["op"] for o in c.operations],
            ["sketch", "sketch", "sweep", "sketch", "surface_fill", "surface_trim", "thicken"],
        )
        Pilot02BentPipeCompileTests()._assert_stage1_sweep_op(c)
        Pilot02BentPipeCompileTests()._assert_stage2_trim_ops(c)
        Pilot02BentPipeCompileTests()._assert_full_thicken_op(c)
        Pilot02BentPipeCompileTests()._assert_clean_plan(c)


if __name__ == "__main__":
    unittest.main()
