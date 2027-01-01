"""FEAT-271 Task 3.1 offline tests: N-edge topology, Schema, Fail-Closed gates and G0/G1/G2 judges.

Pure offline unit tests: no Creo connection, no Toolkit call, no job submission.
"""

from __future__ import annotations

import asyncio
import math
import unittest
from unittest.mock import patch

from creo_mechdog.boundary_fill_probe import (
    CONTINUITY_UNAVAILABLE_CODE,
    analyze_boundary_fill_chain,
    arc_side_geometry,
    five_edge_nonplanar_benchmark,
    four_edge_nonplanar_benchmark,
    judge_g0_position,
    judge_g1_normal,
    judge_g2_curvature,
    three_edge_nonplanar_benchmark,
)
from creo_mechdog.capabilities import UNAVAILABLE_OPERATIONS, require_available
from creo_mechdog.schema import validate_operations
from creo_mechdog.surface_ops import SurfaceBoundaryFillOp
from creo_mechdog.surface_ops import analyze_boundary_fill_chain as reexported_analyze


class ReexportTests(unittest.TestCase):
    def test_surface_ops_reexports_analyzer(self):
        self.assertIs(reexported_analyze, analyze_boundary_fill_chain)


class LiveDriverOfflineContractTests(unittest.TestCase):
    def test_native_4_curve_executor_guard_unmodified(self):
        from pathlib import Path

        root = Path(__file__).resolve().parents[2]
        text = (root / "native" / "surface_boundary_fill.cpp").read_text(encoding="utf-8")
        self.assertIn("needs exactly 4", text)
        self.assertIn("size() != 4", text)
        self.assertIn("boundary_patch::layout(curves, tolerance_native)", text)

    def test_driver_no_arg_mode_runs_from_temp_cwd_without_server_or_bridge_imports(self):
        import json
        import os
        import subprocess
        import sys
        import tempfile
        from pathlib import Path

        root = Path(__file__).resolve().parents[2]
        script = root / "tools" / "live_tests" / "test_feat271_task31_nonplanar_fill_live.py"
        wrapper = (
            "import runpy, sys\n"
            f"sys.argv = [{str(script)!r}]\n"
            "try:\n"
            f"    runpy.run_path({str(script)!r}, run_name='__main__')\n"
            "except SystemExit as exc:\n"
            "    rc = exc.code or 0\n"
            "    forbidden = [m for m in ('server', 'creo_mechdog.server', 'creo_mechdog.bridge', 'creo_mechdog.generic_bridge') if m in sys.modules]\n"
            "    sys.stderr.write('FORBIDDEN_IMPORTS=' + repr(forbidden) + '\\n')\n"
            "    sys.exit(99 if forbidden else int(rc))\n"
        )
        env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
        with tempfile.TemporaryDirectory(prefix="t31-driver-offline-") as tmp:
            proc = subprocess.run(
                [sys.executable, "-c", wrapper],
                cwd=tmp,
                env=env,
                capture_output=True,
                text=True,
                timeout=120,
            )
        self.assertEqual(
            proc.returncode, 0, f"stdout={proc.stdout[-1500:]}\nstderr={proc.stderr[-1500:]}"
        )
        payload = json.loads(proc.stdout)
        self.assertTrue(payload["offline_ok"])
        self.assertGreaterEqual(payload["checks_total"], 45)
        self.assertEqual(payload["failures"], [])

    def test_driver_live_flag_without_confirmation_exits_nonzero_offline(self):
        import os
        import subprocess
        import sys
        import tempfile
        from pathlib import Path

        root = Path(__file__).resolve().parents[2]
        script = root / "tools" / "live_tests" / "test_feat271_task31_nonplanar_fill_live.py"
        env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
        with tempfile.TemporaryDirectory(prefix="t31-driver-guard-") as tmp:
            proc = subprocess.run(
                [sys.executable, str(script), "--live"],
                cwd=tmp,
                env=env,
                capture_output=True,
                text=True,
                timeout=60,
            )
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("--confirm-session-usable", proc.stderr)


def fill_op(n=4, **overrides):
    op = {
        "op": "surface_boundary_fill",
        "label": "t31_fill_test",
        "boundary": [{"kind": "curve", "id": 40 + 3 * i} for i in range(n)],
    }
    op.update(overrides)
    return op


def make_seg(sid, a, b, bulge=(0.0, 0.0, 0.0), samples=17):
    poly = []
    if samples >= 2:
        for k in range(samples):
            t = k / (samples - 1)
            s = math.sin(math.pi * t)
            poly.append(
                [
                    a[0] + (b[0] - a[0]) * t + bulge[0] * s,
                    a[1] + (b[1] - a[1]) * t + bulge[1] * s,
                    a[2] + (b[2] - a[2]) * t + bulge[2] * s,
                ]
            )
        poly[0] = list(a)
        poly[-1] = list(b)
    return {"id": sid, "start": list(a), "end": list(b), "polyline": poly}


def pentagon_segs():
    p = [
        (0.0, 0.0, 0.0),
        (50.0, 0.0, 4.0),
        (34.0, 40.0, 16.0),
        (-12.0, 36.0, -6.0),
        (-8.0, 8.0, 12.0),
    ]
    b = [(0, -9, 8), (8, 0, -9), (0, 6, 11), (-7, 0, -8), (5, -4, 9)]
    return [make_seg(101 + i, p[i], p[(i + 1) % 5], b[i]) for i in range(5)]


def assert_order_continuous(testcase, segs, report, tol=0.01):
    order = report["order"]
    testcase.assertEqual(len(order), len(segs))
    testcase.assertEqual(sorted(lk["input_index"] for lk in order), list(range(len(segs))))
    testcase.assertEqual(order[0]["input_index"], 0)
    testcase.assertFalse(order[0]["reversed"])
    max_gap = 0.0
    for k, lk in enumerate(order):
        prev = order[(k - 1) % len(order)]
        s = segs[lk["input_index"]]
        ps = segs[prev["input_index"]]
        in_here = s["end"] if lk["reversed"] else s["start"]
        out_prev = ps["start"] if prev["reversed"] else ps["end"]
        gap = math.dist(in_here, out_prev)
        testcase.assertAlmostEqual(lk["join_gap_mm"], gap, places=9)
        testcase.assertLessEqual(gap, tol)
        max_gap = max(max_gap, gap)
    testcase.assertAlmostEqual(report["max_gap_mm"], max_gap, places=9)


def base_seam(**overrides):
    seam = {
        "status": {
            "scale_to_mm_known": True,
            "available": True,
            "gap_available": True,
            "angle_available": True,
        },
        "max_gap_mm": 0.002,
        "max_normal_angle_deg": 0.1,
        "tolerance_mm": 0.01,
        "angle_tolerance_deg": 0.5,
        "curvature_tolerance_per_mm": 0.005,
        "paired_samples": 66,
        "evaluated_samples": 66,
        "angle_samples": 66,
        "samples_per_edge": 33,
        "edge_ids": [11, 22],
        "coverage": [
            {"edge_id": 11, "paired_samples": 33, "evaluated_samples": 33},
            {"edge_id": 22, "paired_samples": 33, "evaluated_samples": 33},
        ],
        "sampled_g1": {"status": "passed", "reasons": []},
        "sampled_g2": {
            "status": "passed",
            "g1_status": "passed",
            "max_abs_curvature_diff_per_mm": 0.0008,
            "reasons": [],
        },
    }
    seam.update(overrides)
    return seam


class BoundaryFillSchemaTests(unittest.TestCase):
    def test_accepts_n_in_3_4_5_8_200(self):
        for n in (3, 4, 5, 8, 200):
            with self.subTest(n=n):
                v = validate_operations([fill_op(n)])
                self.assertEqual(v[0]["op"], "surface_boundary_fill")
                self.assertEqual(v[0]["boundary"], fill_op(n)["boundary"])
                self.assertTrue(v[0]["closed"])
                self.assertEqual(v[0]["closure_tolerance_mm"], 0.01)
                self.assertEqual(v[0]["direction_mode"], "submitted")
                self.assertNotIn("boundary_conditions", v[0])

    def test_explicit_nondefault_fields_survive(self):
        v = validate_operations(
            [
                fill_op(
                    5,
                    closure_tolerance_mm=0.05,
                    direction_mode="reorder",
                    boundary_conditions=[{"side": 0, "type": "free"}, {"side": 4, "type": "free"}],
                )
            ]
        )
        self.assertEqual(v[0]["closure_tolerance_mm"], 0.05)
        self.assertEqual(v[0]["direction_mode"], "reorder")
        self.assertEqual(
            v[0]["boundary_conditions"], [{"side": 0, "type": "free"}, {"side": 4, "type": "free"}]
        )

    def test_rejects_counts_outside_3_to_200(self):
        for count in (0, 1, 2, 201, 250):
            with (
                self.subTest(count=count),
                self.assertRaisesRegex(ValueError, "ordered perimeter curves"),
            ):
                validate_operations([fill_op(count)])

    def test_rejects_open_chain_and_non_strict_closed(self):
        with self.assertRaisesRegex(ValueError, "open chain"):
            validate_operations([fill_op(closed=False)])
        for bad in (0, 1, "true"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                validate_operations([fill_op(closed=bad)])

    def test_closure_tolerance_validation(self):
        for bad in (0, -0.1, 10.1, float("nan"), float("inf"), True, "0.01"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                validate_operations([fill_op(closure_tolerance_mm=bad)])
        for good in (0.001, 0.01, 10.0):
            with self.subTest(good=good):
                v = validate_operations([fill_op(closure_tolerance_mm=good)])
                self.assertEqual(v[0]["closure_tolerance_mm"], good)

    def test_direction_mode_and_extra_fields(self):
        for bad in ("auto", "", 1, None, True):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                validate_operations([fill_op(direction_mode=bad)])
        for extra in ("holes", "loops", "continue_type", "g2"):
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                validate_operations([fill_op(**{extra: [1]})])

    def test_curve_reference_rules_stay_strict(self):
        bad_items = (
            {"kind": "edge", "id": 70},
            {"kind": "quilt", "id": 70},
            {"kind": "surface", "id": 70},
            {"kind": "body", "id": 1},
            {"kind": "curve", "label": "sk0"},
            {"kind": "curve", "id": 40, "reverse": True},
            {"kind": "curve", "id": 40, "loop": 1},
        )
        for item in bad_items:
            with self.subTest(item=item), self.assertRaises(ValueError):
                validate_operations(
                    [
                        fill_op(
                            5,
                            boundary=[
                                {"kind": "curve", "id": 40},
                                {"kind": "curve", "id": 43},
                                item,
                                {"kind": "curve", "id": 49},
                                {"kind": "curve", "id": 52},
                            ],
                        )
                    ]
                )
        for bad_id in (-1, True, 2**31, "44", 4.0):
            with self.subTest(bad_id=bad_id), self.assertRaises(ValueError):
                b = fill_op()["boundary"]
                b[2] = {"kind": "curve", "id": bad_id}
                validate_operations([fill_op(boundary=b)])
        b = fill_op()["boundary"]
        b[3] = dict(b[0])
        with self.assertRaisesRegex(ValueError, "repeated curve"):
            validate_operations([fill_op(boundary=b)])

    def test_continuity_tangent_curvature_normal_fail_closed(self):
        for ctype in ("tangent", "curvature", "normal"):
            for side in (0, 2):
                payload = [{"side": side, "type": ctype}]
                with self.subTest(ctype=ctype, side=side):
                    with self.assertRaises(ValueError) as ctx:
                        validate_operations([fill_op(3, boundary_conditions=payload)])
                    msg = str(ctx.exception)
                    self.assertIn(CONTINUITY_UNAVAILABLE_CODE, msg)
                    self.assertIn(ctype, msg)
                    self.assertIn("surface_boundary_fill", msg)
                    with self.assertRaises(ValueError) as ctx2:
                        SurfaceBoundaryFillOp(**fill_op(3, boundary_conditions=payload))
                    self.assertIn(CONTINUITY_UNAVAILABLE_CODE, str(ctx2.exception))

    def test_boundary_condition_shape_guards(self):
        with self.assertRaises(ValueError):
            validate_operations([fill_op(3, boundary_conditions=[{"side": 3, "type": "free"}])])
        with self.assertRaises(ValueError):
            validate_operations([fill_op(3, boundary_conditions=[{"side": -1, "type": "free"}])])
        for bad_side in (True, "0", 0.0, 0.5):
            with self.subTest(bad_side=bad_side), self.assertRaises(ValueError):
                validate_operations(
                    [fill_op(3, boundary_conditions=[{"side": bad_side, "type": "free"}])]
                )
        with self.assertRaisesRegex(ValueError, "duplicate boundary_conditions side"):
            validate_operations(
                [
                    fill_op(
                        3,
                        boundary_conditions=[
                            {"side": 1, "type": "free"},
                            {"side": 1, "type": "free"},
                        ],
                    )
                ]
            )
        with self.assertRaises(ValueError):
            validate_operations(
                [fill_op(3, boundary_conditions=[{"side": 0, "type": "free", "weight": 2}])]
            )
        for bad_type in ("g3", "G1", "position", "", None):
            with self.subTest(bad_type=bad_type), self.assertRaises(ValueError):
                validate_operations(
                    [fill_op(3, boundary_conditions=[{"side": 0, "type": bad_type}])]
                )
        v = validate_operations([fill_op(3, boundary_conditions=[])])
        self.assertEqual(v[0]["boundary_conditions"], [])


class BoundaryFillGateTests(unittest.TestCase):
    def test_require_available_still_refuses_all_n(self):
        self.assertIn("surface_boundary_fill", UNAVAILABLE_OPERATIONS)
        for n in (3, 4, 5, 8):
            validated = validate_operations([fill_op(n)])
            with self.subTest(n=n), self.assertRaisesRegex(ValueError, "surface_boundary_fill"):
                require_available(validated)

    def test_generic_bridge_submit_refuses_before_touching_toolkit_channel(self):
        from creo_mechdog import bridge, generic_bridge

        plan = validate_operations([fill_op(5)])
        with patch.object(bridge, "toolkit_lock") as lock_mock:
            with self.assertRaisesRegex(ValueError, "surface_boundary_fill"):
                generic_bridge.submit(
                    plan, model_name="t31_gate_never_created", verify_mode="final_reload"
                )
            lock_mock.assert_not_called()

    def test_generic_bridge_continuity_refusal_precedes_channel_lock(self):
        from creo_mechdog import bridge, generic_bridge

        plan = [
            {
                "op": "surface_boundary_fill",
                "label": "t31_c0",
                "boundary": [
                    {"kind": "curve", "id": 10},
                    {"kind": "curve", "id": 11},
                    {"kind": "curve", "id": 12},
                ],
                "boundary_conditions": [{"side": 0, "type": "curvature"}],
            }
        ]
        with patch.object(bridge, "toolkit_lock") as lock_mock:
            with self.assertRaisesRegex(ValueError, CONTINUITY_UNAVAILABLE_CODE):
                generic_bridge.submit(plan, model_name="t31_gate_never_created")
            lock_mock.assert_not_called()

    def test_public_mcp_tool_stays_unpublished(self):
        from creo_mechdog import server

        tools = {t.name for t in asyncio.run(server.mcp.list_tools())}
        self.assertNotIn("creo_surface_boundary_fill", tools)
        self.assertEqual(len(tools), 131)


class BoundaryFillTopologyMirrorTests(unittest.TestCase):
    def test_nonplanar_3_4_5_8_valid(self):
        for fn in (
            three_edge_nonplanar_benchmark,
            four_edge_nonplanar_benchmark,
            five_edge_nonplanar_benchmark,
        ):
            b = fn()
            with self.subTest(name=b["name"]):
                r = analyze_boundary_fill_chain(b["segments"], 0.01, require_nonplanar=True)
                self.assertTrue(r["ok"], r["reason"])
                self.assertEqual(r["reason_code"], "ok")
                self.assertTrue(r["closed_within_tolerance"])
                self.assertFalse(r["self_intersects"])
                self.assertFalse(r["is_planar"])
                self.assertIsNotNone(r["planarity_max_dev_mm"])
                self.assertGreater(r["planarity_max_dev_mm"], 5.0)
                self.assertTrue(r["max_gap_known"])
                assert_order_continuous(self, b["segments"], r, 0.01)

    def test_shuffled_and_reversed_order_recovers_directed_cycle(self):
        base = pentagon_segs()
        perm = [base[3], base[0], base[4], base[1], base[2]]
        for i in (0, 2, 4):
            perm[i] = dict(perm[i])
            perm[i]["start"], perm[i]["end"] = list(perm[i]["end"]), list(perm[i]["start"])
            perm[i]["polyline"] = list(reversed(perm[i]["polyline"]))
        r = analyze_boundary_fill_chain(perm, 0.01, require_nonplanar=True)
        self.assertTrue(r["ok"], r["reason"])
        assert_order_continuous(self, perm, r, 0.01)
        self.assertTrue(any(lk["reversed"] for lk in r["order"]))
        self.assertEqual(analyze_boundary_fill_chain(perm, 0.01, True), r)

    def test_closure_gap_tolerance_exact_measurements(self):
        close_ok = pentagon_segs()
        close_ok[1] = dict(close_ok[1])
        close_ok[1]["start"] = [
            close_ok[1]["start"][0] + 0.008,
            close_ok[1]["start"][1],
            close_ok[1]["start"][2],
        ]
        r_ok = analyze_boundary_fill_chain(close_ok, 0.01, True)
        self.assertTrue(r_ok["ok"], r_ok["reason"])
        self.assertAlmostEqual(r_ok["max_gap_mm"], 0.008, places=9)

        too_far = pentagon_segs()
        st = list(too_far[1]["start"])
        st[0] += 0.015
        too_far[1] = dict(too_far[1], start=st)
        r_bad = analyze_boundary_fill_chain(too_far, 0.01, True)
        self.assertFalse(r_bad["ok"])
        self.assertEqual(r_bad["reason_code"], "open_chain")
        self.assertFalse(r_bad["closed_within_tolerance"])
        self.assertTrue(r_bad["max_gap_known"])
        self.assertAlmostEqual(r_bad["max_gap_mm"], 0.015, places=9)
        self.assertIsNone(r_bad["planarity_max_dev_mm"])
        self.assertIsNone(r_bad["is_planar"])

    def test_missing_side_and_disconnected_loops(self):
        r = analyze_boundary_fill_chain(pentagon_segs()[:4], 0.01)
        self.assertEqual(r["reason_code"], "open_chain")
        self.assertTrue(r["max_gap_known"])
        self.assertGreater(r["max_gap_mm"], 0.01)

        two_tris = [
            make_seg(1, (0, 0, 0), (10, 0, 0)),
            make_seg(2, (10, 0, 0), (0, 10, 0)),
            make_seg(3, (0, 10, 0), (0, 0, 0)),
            make_seg(4, (100, 0, 0), (110, 0, 0)),
            make_seg(5, (110, 0, 0), (100, 10, 0)),
            make_seg(6, (100, 10, 0), (100, 0, 0)),
        ]
        r2 = analyze_boundary_fill_chain(two_tris, 0.01)
        self.assertEqual(r2["reason_code"], "open_chain")
        self.assertTrue(r2["max_gap_known"])
        self.assertGreater(r2["max_gap_mm"], 50.0)

    def test_branching_star_and_closed_single_curve(self):
        star = [
            make_seg(1, (0, 0, 0), (10, 0, 0)),
            make_seg(2, (0, 0, 0), (0, 10, 0)),
            make_seg(3, (0, 0, 0), (-10, 0, 0)),
        ]
        self.assertEqual(analyze_boundary_fill_chain(star, 0.01)["reason_code"], "branching_vertex")
        star.append(make_seg(4, (0, 0, 0), (0, -10, 0)))
        self.assertEqual(analyze_boundary_fill_chain(star, 0.01)["reason_code"], "branching_vertex")

        circle = []
        for k in range(17):
            a = 2 * math.pi * k / 16
            circle.append([10 * math.cos(a), 10 * math.sin(a), 0.0])
        self_closed = {"id": 9, "start": [0, 0, 0], "end": [0, 0, 0], "polyline": circle}
        others = [
            make_seg(10, (20, 0, 0), (30, 0, 0)),
            make_seg(11, (30, 0, 0), (20, 10, 0)),
        ]
        r = analyze_boundary_fill_chain([self_closed, *others], 0.01)
        self.assertEqual(r["reason_code"], "branching_vertex")
        self.assertFalse(r["max_gap_known"])
        self.assertIsNone(r["max_gap_mm"])

    def test_invalid_inputs_structured_reason_codes(self):
        pent = pentagon_segs()
        dup = [dict(s) for s in pent]
        dup[2] = dict(dup[2], id=dup[0]["id"])
        self.assertEqual(analyze_boundary_fill_chain(dup)["reason_code"], "duplicate_edge")

        nan_s = [dict(s) for s in pent]
        nan_s[0] = dict(nan_s[0], start=[float("nan"), 0.0, 0.0])
        self.assertEqual(analyze_boundary_fill_chain(nan_s)["reason_code"], "non_finite_endpoint")
        inf_p = [dict(s) for s in pent]
        poly = [list(p) for p in inf_p[1]["polyline"]]
        poly[4][2] = float("inf")
        inf_p[1] = dict(inf_p[1], polyline=poly)
        self.assertEqual(analyze_boundary_fill_chain(inf_p)["reason_code"], "non_finite_endpoint")

        tiny = {"id": 77, "start": [0, 0, 0], "end": [0, 0, 0]}
        r_short = analyze_boundary_fill_chain([tiny, pent[0], pent[1]])
        self.assertEqual(r_short["reason_code"], "short_edge")

        for bad_tol in (0.0, -1.0, float("nan"), float("inf"), 10.1, True, "0.01"):
            with self.subTest(bad_tol=bad_tol):
                self.assertEqual(
                    analyze_boundary_fill_chain(pent, bad_tol)["reason_code"], "invalid_tolerance"
                )
        self.assertEqual(analyze_boundary_fill_chain(pent[:2])["reason_code"], "too_few_curves")
        self.assertEqual(
            analyze_boundary_fill_chain(pent, 0.01, False, 2, 200)["reason_code"], "invalid_bounds"
        )

        ring201 = []
        for i in range(201):
            a0 = 2 * math.pi * i / 200
            a1 = 2 * math.pi * (i + 1) / 200
            ring201.append(
                make_seg(
                    500 + i,
                    (100 * math.cos(a0), 100 * math.sin(a0), 0.0),
                    (100 * math.cos(a1), 100 * math.sin(a1), 0.0),
                    samples=2,
                )
            )
        self.assertEqual(analyze_boundary_fill_chain(ring201)["reason_code"], "too_many_curves")
        self.assertTrue(analyze_boundary_fill_chain(ring201[:200])["ok"])

    def test_self_intersection_and_adjacent_overlap_and_planarity_precedence(self):
        bowtie = [
            make_seg(1, (0, 0, 0), (40, 0, 0)),
            make_seg(2, (40, 0, 0), (0, 40, 0)),
            make_seg(3, (0, 40, 0), (40, 40, 0)),
            make_seg(4, (40, 40, 0), (0, 0, 0)),
        ]
        r1 = analyze_boundary_fill_chain(bowtie, 0.01, False)
        self.assertEqual(r1["reason_code"], "self_intersection")
        self.assertTrue(r1["self_intersects"])
        self.assertTrue(r1["closed_within_tolerance"])
        self.assertEqual(len(r1["order"]), 4)
        self.assertEqual(
            analyze_boundary_fill_chain(bowtie, 0.01, True)["reason_code"], "self_intersection"
        )

        fold = [
            make_seg(1, (0, 0, 0), (20, 0, 0)),
            make_seg(2, (20, 0, 0), (5, 0, 0)),
            make_seg(3, (5, 0, 0), (0, 0, 0), (0.0, 0.0, 8.0)),
        ]
        rf = analyze_boundary_fill_chain(fold, 0.01, False)
        self.assertEqual(rf["reason_code"], "adjacent_overlap")
        self.assertTrue(rf["self_intersects"])

        planar = [
            make_seg(1, (0, 0, 0), (40, 0, 0)),
            make_seg(2, (40, 0, 0), (20, 30, 0)),
            make_seg(3, (20, 30, 0), (0, 0, 0)),
        ]
        self.assertTrue(analyze_boundary_fill_chain(planar, 0.01, False)["ok"])
        rp = analyze_boundary_fill_chain(planar, 0.01, True)
        self.assertEqual(rp["reason_code"], "loop_is_planar")
        self.assertTrue(rp["is_planar"])
        self.assertTrue(rp["closed_within_tolerance"])


class BenchmarkGeometryTests(unittest.TestCase):
    def test_arc_side_local_to_3d_exact_and_circle_geometry(self):
        v0, v1, on = [0.0, 0.0, 0.0], [50.0, 0.0, 4.0], [25.0, -11.0, 7.0]
        s = arc_side_geometry(
            "t31_arc_s",
            v0,
            v1,
            on,
            curve_label="t31_arc_c",
            extrude_label="t31_arc_w",
            loop_centroid=[20.0, 20.0, 0.0],
        )
        origin, u, w = (
            s["sketch"]["plane"]["origin"],
            s["sketch"]["plane"]["u_axis"],
            s["sketch"]["plane"]["v_axis"],
        )
        self.assertAlmostEqual(sum(x * x for x in u), 1.0, places=12)
        self.assertAlmostEqual(sum(x * x for x in w), 1.0, places=12)
        self.assertAlmostEqual(sum(a * b for a, b in zip(u, w)), 0.0, places=12)
        for axis, expected in zip(
            s["normal"],
            (
                u[1] * w[2] - u[2] * w[1],
                u[2] * w[0] - u[0] * w[2],
                u[0] * w[1] - u[1] * w[0],
            ),
        ):
            self.assertAlmostEqual(axis, expected, places=12)

        tp = s["sketch"]["entities"][0]["three_points"]
        self.assertEqual(set(s["sketch"]["entities"][0]), {"type", "name", "three_points"})
        mapped = []
        for u_loc, v_loc in tp:
            mapped.append([origin[k] + u_loc * u[k] + v_loc * w[k] for k in range(3)])
        for got, exp in zip(mapped, (v0, on, v1)):
            self.assertLess(math.dist(got, exp), 1e-9)
        for p in (v0, on, v1):
            self.assertAlmostEqual(math.dist(s["center"], p), s["radius_mm"], places=9)
        for p in s["polyline"]:
            self.assertAlmostEqual(math.dist(s["center"], p), s["radius_mm"], places=9)
        self.assertLess(math.dist(s["start"], v0), 1e-12)
        self.assertLess(math.dist(s["end"], v1), 1e-12)
        self.assertGreater(s["arc_length_mm"], math.dist(v0, v1))

    def test_benchmarks_validate_and_extrude_outward(self):
        for fn in (
            three_edge_nonplanar_benchmark,
            four_edge_nonplanar_benchmark,
            five_edge_nonplanar_benchmark,
        ):
            b = fn()
            with self.subTest(name=b["name"]):
                v = validate_operations(b["plan"])
                self.assertEqual(len(v), 3 * b["n_sides"])
                v2 = validate_operations(v)
                self.assertEqual(len(v2), 3 * b["n_sides"])
                labels = [op["label"] for op in b["plan"]]
                self.assertEqual(len(labels), len(set(labels)))
                c = b["loop_centroid"]
                for side in b["sides"]:
                    n_vec = side["normal"]
                    sign = 1.0 if side["extrude"]["direction"] == "positive" else -1.0
                    d = side["extrude"]["depth"]
                    far = [side["midpoint"][k] + sign * d * n_vec[k] for k in range(3)]
                    self.assertGreater(math.dist(far, c), math.dist(side["midpoint"], c))

                # Shuffled + flipped segment copy also forms one closed nonplanar cycle.
                shuffled = []
                for i, seg in enumerate(reversed(b["segments"])):
                    item = dict(seg)
                    if i % 2 == 1:
                        item["start"], item["end"] = list(seg["end"]), list(seg["start"])
                        item["polyline"] = list(reversed(seg["polyline"]))
                    shuffled.append(item)
                r = analyze_boundary_fill_chain(shuffled, b["tolerance_mm"], require_nonplanar=True)
                self.assertTrue(r["ok"], r["reason"])
                assert_order_continuous(self, shuffled, r, b["tolerance_mm"])


class SeamQualityJudgeTests(unittest.TestCase):
    def test_all_pass_and_receipt_unwrap(self):
        seam = base_seam()
        g0 = judge_g0_position(seam, 0.01)
        g1 = judge_g1_normal(seam, 0.01, 0.5)
        g2 = judge_g2_curvature(seam, 0.01, 0.5, 0.005)
        self.assertEqual(g0["status"], "passed")
        self.assertEqual(g0["measured"], 0.002)
        self.assertEqual(g1["status"], "passed")
        self.assertEqual(g1["measured"], 0.1)
        self.assertEqual(g2["status"], "passed")
        self.assertAlmostEqual(g2["measured"], 0.0008)
        self.assertEqual((g0["unit"], g1["unit"], g2["unit"]), ("mm", "deg", "1/mm"))
        wrapped = {"seam": seam}
        self.assertEqual(judge_g0_position(wrapped), g0)
        self.assertEqual(judge_g1_normal(wrapped), g1)
        self.assertEqual(judge_g2_curvature(wrapped), g2)

    def test_plane_vs_r20_cylinder_g2_only_fails(self):
        seam = base_seam(
            max_gap_mm=0.001,
            max_normal_angle_deg=0.05,
            sampled_g2={
                "status": "failed",
                "g1_status": "passed",
                "max_abs_curvature_diff_per_mm": 0.05,
                "reasons": ["curvature_jump_exceeds_tolerance"],
            },
        )
        self.assertEqual(judge_g0_position(seam)["status"], "passed")
        self.assertEqual(judge_g1_normal(seam)["status"], "passed")
        g2 = judge_g2_curvature(seam)
        self.assertEqual(g2["status"], "failed")
        self.assertAlmostEqual(g2["measured"], 0.05)
        self.assertIn("curvature_jump_exceeds_tolerance", g2["reasons"])

    def test_perpendicular_planes_g1_and_g2_fail_without_faked_curvature(self):
        seam = base_seam(
            max_gap_mm=0.0005,
            max_normal_angle_deg=89.8,
            sampled_g2={
                "status": "failed",
                "g1_status": "failed",
                "max_abs_curvature_diff_per_mm": None,
                "reasons": ["g1_failed"],
            },
        )
        self.assertEqual(judge_g0_position(seam)["status"], "passed")
        g1 = judge_g1_normal(seam)
        self.assertEqual(g1["status"], "failed")
        self.assertAlmostEqual(g1["measured"], 89.8)
        g2 = judge_g2_curvature(seam)
        self.assertEqual(g2["status"], "failed")
        self.assertIsNone(g2["measured"])
        self.assertIn("g1_failed", g2["reasons"])

    def test_missing_telemetry_stays_incomplete_never_zero(self):
        no_gap = base_seam(
            max_gap_mm=None,
            status={
                "scale_to_mm_known": True,
                "available": False,
                "gap_available": False,
                "angle_available": False,
            },
        )
        for fn in (judge_g0_position, judge_g1_normal, judge_g2_curvature):
            res = fn(no_gap)
            self.assertEqual(res["status"], "incomplete")
            self.assertIsNone(res["measured"])

        missing_g2 = base_seam(sampled_g2=None)
        g2 = judge_g2_curvature(missing_g2)
        self.assertEqual(g2["status"], "incomplete")
        self.assertIsNone(g2["measured"])

        null_diff = base_seam(
            sampled_g2={
                "status": "incomplete",
                "max_abs_curvature_diff_per_mm": None,
                "reasons": ["missing_curvature_evidence"],
            }
        )
        g2b = judge_g2_curvature(null_diff)
        self.assertEqual(g2b["status"], "incomplete")
        self.assertIsNone(g2b["measured"])

        unknown_scale = base_seam(
            status={"scale_to_mm_known": False, "gap_available": False, "angle_available": False},
            max_gap_mm=0.001,
        )
        self.assertEqual(judge_g0_position(unknown_scale)["status"], "incomplete")

    def test_tolerance_equality_and_gap_fail_propagation(self):
        edge = base_seam(
            max_gap_mm=0.01,
            max_normal_angle_deg=0.5,
            sampled_g2={
                "status": "passed",
                "g1_status": "passed",
                "max_abs_curvature_diff_per_mm": 0.005,
                "reasons": [],
            },
        )
        self.assertEqual(judge_g0_position(edge, 0.01)["status"], "passed")
        self.assertEqual(judge_g1_normal(edge, 0.01, 0.5)["status"], "passed")
        self.assertEqual(judge_g2_curvature(edge, 0.01, 0.5, 0.005)["status"], "passed")

        bad_gap = base_seam(max_gap_mm=0.02)
        self.assertEqual(judge_g0_position(bad_gap, 0.01)["status"], "failed")
        g1 = judge_g1_normal(bad_gap, 0.01, 0.5)
        self.assertEqual(g1["status"], "failed")
        self.assertIn("g0_failed", g1["reasons"])
        g2 = judge_g2_curvature(bad_gap, 0.01, 0.5, 0.005)
        self.assertEqual(g2["status"], "failed")
        self.assertIsNone(g2["measured"])

    def test_unpaired_samples_fail_g0(self):
        r1 = judge_g0_position(base_seam(paired_samples=50, evaluated_samples=66))
        self.assertEqual(r1["status"], "failed")
        self.assertIn("unpaired_evaluated_stations", r1["reasons"])
        r2 = judge_g0_position(base_seam(paired_samples=0))
        self.assertEqual(r2["status"], "failed")
        self.assertIn("no_paired_samples", r2["reasons"])


if __name__ == "__main__":
    unittest.main()
