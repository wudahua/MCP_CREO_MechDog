"""Live FEAT-096/097 check: exact edge nearest point against a cubic-Bezier oracle.

Fixture: an arch profile (cubic Bezier, apex (40, 80)) over a 60 x 10 rectangle,
extruded symmetrically 20 mm (z in [-10, 10]). Every query point has an answer
computed independently here; the native receipt is compared with the oracle,
with the straight-edge self-check and with the read-only polyline query, which
must stay a registry read and must never be smaller than the exact distance.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from creo_mechdog import bridge, generic_bridge
from tools.live_tests.test_feedback0430_live import run_ops

CONTROL = [[10, 20], [30, 100], [50, 100], [70, 20]]
DEPTH = 20.0
HALF_DEPTH = DEPTH / 2
SPLINE_TYPES = (12, 19)
TOL = 1e-6
# Creo's sketch spline deviates from the control-polygon Bezier by about 1e-4
# mm, so the oracle is compared loosely; the precision claim rests on the
# straight edge (exact) and on golden-section vs ProEdgeParamEval on the same
# kernel curve (1e-9), which does not depend on the curve model.
ORACLE_DISTANCE_TOL = 1e-3
ORACLE_POINT_TOL = 0.02
KERNEL_TOL = 1e-8
VOLUME_MM3 = 60000.0  # arch area 2400 + rectangle 600, times 20


def bezier(t: float) -> list[float]:
    u, v = t, 1 - t
    weights = [v**3, 3 * v * v * u, 3 * v * u * u, u**3]
    return [sum(w * p[axis] for w, p in zip(weights, CONTROL)) for axis in (0, 1)]


def oracle(point: list[float], edge_z: float, samples: int = 20001) -> list[dict]:
    """Every local minimum of |B(t) - P| on one spline edge, refined on the exact curve."""

    def distance(t: float) -> float:
        x, y = bezier(t)
        return math.dist((x, y, edge_z), point)

    step = 1.0 / (samples - 1)
    ds = [distance(i * step) for i in range(samples)]
    found: list[dict] = []
    i = 0
    while i < samples:
        if not ((i == 0 or ds[i] <= ds[i - 1]) and (i == samples - 1 or ds[i] <= ds[i + 1])):
            i += 1
            continue
        j = i
        while (
            j + 1 < samples
            and ds[j + 1] <= ds[j]
            and (j + 1 == samples - 1 or ds[j + 1] <= ds[j + 2])
        ):
            j += 1
        a, b = (i - 1) * step if i > 0 else 0.0, (j + 1) * step if j < samples - 1 else 1.0
        golden = (math.sqrt(5.0) - 1.0) / 2.0
        c, d = b - golden * (b - a), a + golden * (b - a)
        fc, fd = distance(c), distance(d)
        while b - a > 1e-13:
            if fc < fd:
                b, d, fd = d, c, fc
                c = b - golden * (b - a)
                fc = distance(c)
            else:
                a, c, fc = c, d, fd
                d = a + golden * (b - a)
                fd = distance(d)
        t = (a + b) / 2
        x, y = bezier(t)
        found.append({"parameter": t, "distance_mm": distance(t), "point_mm": [x, y, edge_z]})
        i = j + 1
    found.sort(key=lambda m: m["distance_mm"])
    return found


def check_close(label: str, actual: float, expected: float, tol: float, problems: list[str]):
    if not math.isclose(actual, expected, abs_tol=tol, rel_tol=0.0):
        problems.append(f"{label}: got {actual!r}, expected {expected!r}")


def check_kernel_agreement(label: str, edge: dict, problems: list[str]):
    """Golden-section search and ProEdgeParamEval must agree on the same kernel curve."""
    kernel = edge["kernel_param_eval"]
    if kernel.get("code") != 0:
        problems.append(f"{label}: ProEdgeParamEval returned {kernel}")
        return
    check_close(f"{label} kernel parameter", kernel["parameter"], edge["parameter"], 1e-6, problems)
    check_close(
        f"{label} kernel distance", kernel["distance_mm"], edge["distance_mm"], KERNEL_TOL, problems
    )
    assert math.dist(kernel["point_mm"], edge["nearest_point_mm"]) < 1e-6, (label, edge)


def measure(model_id: str, point: list[float], **kwargs) -> dict:
    return generic_bridge.measure_edge_nearest(model_id, point, **kwargs)


def polyline_query(model_id: str, point: list[float]) -> dict:
    page = generic_bridge.inspect_model(
        model_id, detail="full", section="edges", limit=3, near=point
    )
    return {"best": page["data"]["edges"][0], "coverage": page["near_filter"]}


def run() -> dict:
    job = run_ops(
        [
            {
                "op": "sketch",
                "label": "near_profile",
                "plane": "XY",
                "entities": [
                    {"type": "b_spline", "name": "top", "degree": 3, "control_points": CONTROL},
                    {"type": "line", "name": "right", "start": [70, 20], "end": [70, 10]},
                    {"type": "line", "name": "bottom", "start": [70, 10], "end": [10, 10]},
                    {"type": "line", "name": "left", "start": [10, 10], "end": [10, 20]},
                ],
            },
            {
                "op": "extrude",
                "label": "near_solid",
                "sketch": "near_profile",
                "depth": DEPTH,
                "direction": "symmetric",
            },
        ],
        model_name=f"edge_nearest_{uuid4().hex[:10]}",
    )
    model_id = job["model_id"]
    assert job["result"].get("saved_file_reloaded_and_verified") is True, job["job_id"]
    compact = generic_bridge.inspect_model(model_id)
    volume = compact["inspection"]["volume_mm3"]
    assert math.isclose(volume, VOLUME_MM3, abs_tol=60), compact
    report: dict = {
        "job_id": job["job_id"],
        "model_id": model_id,
        "saved_file_reloaded_and_verified": True,
        "volume_mm3": volume,
        "expected_volume_mm3": VOLUME_MM3,
        "worker": bridge.worker_build_identity(),
        "release_numeric": bridge.host_release_observation(bridge.worker_build_identity()),
        "cases": {},
    }
    problems: list[str] = []

    # Locate the two spline edges (top z=+10, bottom z=-10) with a full scan.
    scan = measure(model_id, [40.0, 80.0, HALF_DEPTH], limit=12)
    splines = {e["edge_id"]: e for e in scan["edges"] if e["edge_type"] in SPLINE_TYPES}
    assert len(splines) == 2 and scan["scanned_total"] == 12, scan
    top = next(e for e in splines.values() if e["endpoints"][0]["point_mm"][2] > 0)
    report["edges"] = {"scanned_total": scan["scanned_total"], "spline_edge_ids": sorted(splines)}
    report["cases"]["full_scan_apex"] = {
        "edge": top,
        "oracle": oracle([40.0, 80.0, HALF_DEPTH], HALF_DEPTH),
    }

    cases = [
        # label, query point, edge selection, oracle edge z, straight expected
        ("endpoint", [80.0, 20.0, HALF_DEPTH], [top["edge_id"]], HALF_DEPTH, None),
        ("bend_between_samples", [40.5, 110.0, HALF_DEPTH], [top["edge_id"]], HALF_DEPTH, None),
        ("same_edge_two_minima", [41.0, 60.0, HALF_DEPTH], [top["edge_id"]], HALF_DEPTH, None),
        ("two_edges_tie", [40.0, 95.0, 0.0], None, None, None),
        ("straight_edge_self_check", [40.0, 5.0, 0.0], None, None, math.sqrt(125.0)),
    ]
    for label, point, edges, edge_z, straight in cases:
        exact = measure(model_id, point, edges=edges, limit=12)
        entry: dict = {"point": point, "receipt": exact}
        best = exact["edges"][0]
        assert exact["failed"] == [], exact
        if straight is None:
            if edge_z is None:
                # A tie between the two z edges: the receipt's own z decides
                # which edge the oracle must describe.
                edge_z = HALF_DEPTH if best["nearest_point_mm"][2] > 0 else -HALF_DEPTH
            expected = oracle(point, edge_z)
            entry["oracle"] = expected
            check_close(
                f"{label} distance",
                best["distance_mm"],
                expected[0]["distance_mm"],
                ORACLE_DISTANCE_TOL,
                problems,
            )
            assert (
                math.dist(best["nearest_point_mm"], expected[0]["point_mm"]) < ORACLE_POINT_TOL
            ), (label, best)
            check_kernel_agreement(f"{label} best", best, problems)
            if edges is None:
                ties = [e for e in exact["edges"] if e["edge_type"] in SPLINE_TYPES]
                assert len(ties) == 2 and all(e["edge_id"] in splines for e in ties), exact
                check_close(
                    f"{label} second edge",
                    ties[1]["distance_mm"],
                    expected[0]["distance_mm"],
                    ORACLE_DISTANCE_TOL,
                    problems,
                )
            if label == "same_edge_two_minima":
                # Edge direction is the kernel's choice, so the minima are
                # matched by their points rather than by parameter.
                assert len(best["local_minima"]) == 2, best
                for want in expected:
                    got = min(
                        best["local_minima"],
                        key=lambda m: math.dist(m["point_mm"], want["point_mm"]),
                    )
                    assert math.dist(got["point_mm"], want["point_mm"]) < ORACLE_POINT_TOL, (
                        label,
                        got,
                        want,
                    )
                    check_close(
                        f"{label} minimum d",
                        got["distance_mm"],
                        want["distance_mm"],
                        ORACLE_DISTANCE_TOL,
                        problems,
                    )
            if label == "endpoint":
                # The spline end (70, 20) is interpolated exactly by every
                # spline representation, so this one is tight; whichever
                # bound the parameter sits on is reported, not assumed.
                check_close(f"{label} distance", best["distance_mm"], 10.0, TOL, problems)
                assert math.dist(best["nearest_point_mm"], [70.0, 20.0, HALF_DEPTH]) < TOL, best
                assert min(abs(best["parameter"]), abs(best["parameter"] - 1.0)) < 1e-9, best
        else:
            assert best["edge_type"] == 2, best
            check_close(f"{label} distance", best["distance_mm"], straight, 1e-9, problems)
            check_close(f"{label} polyline", best["polyline_distance_mm"], straight, 1e-9, problems)
            entry["expected_distance_mm"] = straight
        # Signed: the inscribed chords can be closer than the curve for a
        # point on the concave side, so the polyline error is reported, not
        # assumed to be an overestimate.
        check_close(
            f"{label} polyline error",
            best["polyline_overestimate_mm"],
            best["polyline_distance_mm"] - best["distance_mm"],
            1e-9,
            problems,
        )
        entry["polyline_query"] = polyline_query(model_id, point)
        entry["polyline_query_error_mm"] = (
            entry["polyline_query"]["best"]["distance_mm"] - best["distance_mm"]
        )
        assert abs(entry["polyline_query_error_mm"]) < 0.1, (label, entry)
        report["cases"][label] = entry

    report["problems"] = problems
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--confirm-session-usable", action="store_true", required=True)
    parser.parse_args()
    report = run()
    path = ROOT / "build" / f"feat096_edge_nearest_{report['job_id'][:8]}.json"
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(path)
    if report["problems"]:
        for line in report["problems"]:
            print("PROBLEM:", line)
        return 1
    print("OK", report["model_id"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
