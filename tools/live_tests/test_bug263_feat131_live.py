"""Live Creo 10 verification for the 2026-12-09 v0.62.1 feedback batch.

Verifies on a 120x60x20 plate with four corner holes:
1. BUG-263: an exact edge_filter expected_count mismatch fails with per-edge
   summaries instead of bare ids; closest mode picks the four top hole rims by
   near_point_mm.
2. BUG-265: reference_mode="batch" is accepted as a single_feature alias at
   the MCP boundary.
3. BUG-266: inspect edges report length_mm, and circular edges also report
   curve_radius_mm, in millimetres.
4. BUG-264: sequential round whose first reference cannot hold the radius
   fails with a full reference probe (removable candidates + skip_failed hint).
5. FEAT-130: the same op rerun with on_reference_failure="skip_failed"
   succeeds degraded (degraded=true, skipped_reference_count=1) and the
   saved file reloads clean.
6. FEAT-131: inspection summary carries round_chamfer_inventory with
   per-feature radius/distance and by-size aggregates (rounds R2/R3,
   chamfer 2.54x45deg).
7. DEV-121: the references capabilities section returns its whole catalog in
   one request under the enlarged page budget (offline check).
"""

from __future__ import annotations

import json
import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from creo_mechdog import generic_bridge as gb  # noqa: E402
from tools.test_feedback0358_pattern_scope import wait_job  # noqa: E501

HOLES = [(20.0, 20.0), (100.0, 20.0), (20.0, 40.0), (100.0, 40.0)]
HOLE_RADIUS = 8.0
CLOSE_BOTTOM = [100.0, 40.0, 0.0]  # nearest two bottom rims are unambiguous (d=0 / 20mm)


def edge_page(mid: str) -> list[dict]:
    page = gb.inspect_model(mid, detail="full", section="edges", limit=200)
    return page.get("data", {}).get("edges", [])


def main() -> int:
    suffix = uuid.uuid4().hex[:6]

    # 1. Plate with four through holes.
    hole_entities = [
        {"type": "circle", "name": f"h{index}", "center": [x, y], "radius": HOLE_RADIUS}
        for index, (x, y) in enumerate(HOLES)
    ]
    c0 = gb.submit(
        [
            {
                "op": "sketch",
                "label": "sk_plate",
                "plane": "XY",
                "entities": [
                    {"type": "rectangle", "name": "plate", "min": [0, 0], "max": [120, 60]}
                ],
            },
            {
                "op": "extrude",
                "label": "plate",
                "sketch": "sk_plate",
                "depth": 20.0,
                "mode": "add",
                "direction": "positive",
            },
            {"op": "sketch", "label": "sk_holes", "plane": "XY", "entities": hole_entities},
            {
                "op": "extrude",
                "label": "holes",
                "sketch": "sk_holes",
                "depth": 20.0,
                "mode": "cut",
                "direction": "positive",
            },
        ],
        model_name=f"live_b263_f131_{suffix}",
        model_type="part",
    )
    j0 = wait_job(c0["job_id"])
    assert j0["status"] == "succeeded", j0
    mid = c0["model_id"]
    rev = j0["revision"]
    assert j0["result"].get("saved_file_reloaded_and_verified") is True
    print(f"1. PLATE READY: model_id={mid} rev={rev}", flush=True)

    # 2. BUG-263 exact mismatch -> failure with per-edge summaries.
    f1 = gb.submit(
        [
            {
                "op": "round",
                "label": "r_mismatch",
                "radius": 2.0,
                "reference_mode": "batch",
                "references": [
                    {
                        "edge": {
                            "kind": "edge_filter",
                            "curve_type": "circle",
                            "expected_count": 99,
                        }
                    }
                ],
            }
        ],
        model_id=mid,
        expected_revision=rev,
    )
    j1 = wait_job(f1["job_id"])
    assert j1["status"] == "failed", j1["status"]
    err1 = str(j1.get("message") or "")
    assert "matched" in err1 and "closest" in err1, err1[:400]
    rev = gb.model_info(mid)["revision"]  # rollback-failed jobs carry no revision
    print(f"2. BUG-263 MISMATCH: err={err1[:260]}...", flush=True)

    # 3. BUG-263 closest + BUG-265 batch alias: round the four top rims R2.
    s1 = gb.submit(
        [
            {
                "op": "round",
                "label": "r_top_rims",
                "radius": 2.0,
                "reference_mode": "batch",
                "references": [
                    {
                        "edge": {
                            "kind": "edge_filter",
                            "curve_type": "circle",
                            "expected_count": 4,
                            "expected_count_mode": "closest",
                            "near_point_mm": [60.0, 30.0, 20.0],
                        }
                    }
                ],
            }
        ],
        model_id=mid,
        expected_revision=rev,
    )
    j2 = wait_job(s1["job_id"])
    assert j2["status"] == "succeeded", j2
    op2 = j2["result"]["operations"][0]
    assert op2.get("degraded") is not True, op2
    rev = j2["revision"]
    assert j2["result"].get("saved_file_reloaded_and_verified") is True
    filter_keys = sorted(k for k in op2 if "filter" in k)
    print(f"3. BUG-263 CLOSEST R2 OK: rev={rev} filter_receipt_keys={filter_keys}", flush=True)

    # 4. BUG-266: edges report length_mm; circles also curve_radius_mm.
    edges = edge_page(mid)
    circles = [e for e in edges if e.get("arc")]
    circ_ok = [
        e
        for e in circles
        if e.get("curve_radius_mm") is not None and abs(e["curve_radius_mm"] - HOLE_RADIUS) < 0.05
    ]
    assert circ_ok, json.dumps(circles[:2])[:400]
    # Creo reports full circles as two semicircular arcs; BUG-266 length_mm must
    # match the arc's own sweep (radius_mm * |end_angle - start_angle|).
    arc0 = circ_ok[0]["arc"]
    expected_len = circ_ok[0]["curve_radius_mm"] * abs(arc0["end_angle"] - arc0["start_angle"])
    assert abs(circ_ok[0]["length_mm"] - expected_len) < 0.5, circ_ok[0]
    line_edge = next(
        e
        for e in edges
        if not e.get("arc") and e.get("length_mm") is not None and abs(e["length_mm"] - 120.0) < 0.2
    )
    assert "curve_radius_mm" not in line_edge, sorted(line_edge.keys())
    print(
        f"4. BUG-266 EDGES: circle len={circ_ok[0]['length_mm']:.2f} "
        f"r={circ_ok[0]['curve_radius_mm']:.2f}; line len={line_edge['length_mm']:.2f}",
        flush=True,
    )

    # 5. BUG-264 probe: the first reference sits on the seam between the hole
    # cylinder and the 2 mm wide R2 fillet band (circle r=8 at z=18), so R3
    # cannot regenerate there; the second reference (bottom rims) succeeds.
    seam_circle = next(
        e
        for e in circles
        if e.get("curve_radius_mm") is not None
        and abs(e["curve_radius_mm"] - HOLE_RADIUS) < 0.05
        and 17.5 < e["arc"]["origin"][2] < 18.5
    )
    f2 = gb.submit(
        [
            {
                "op": "round",
                "label": "r_skip_probe",
                "radius": 3.0,
                "reference_mode": "sequential",
                "references": [
                    {"edge": {"kind": "edge", "id": seam_circle["id"]}},
                    {
                        "edge": {
                            "kind": "edge_filter",
                            "curve_type": "circle",
                            "expected_count": 2,
                            "expected_count_mode": "closest",
                            "near_point_mm": CLOSE_BOTTOM,
                        }
                    },
                ],
            }
        ],
        model_id=mid,
        expected_revision=rev,
    )
    j3 = wait_job(f2["job_id"])
    assert j3["status"] == "failed", j3["status"]
    err3 = str(j3.get("message") or "")
    assert "reference_index=0 of 3" in err3, err3[:400]  # 1 explicit + 2 filtered bottom rims
    assert "individual probes confirm this is the only failing reference" in err3, err3[:400]
    assert "keep the other 2 edges" in err3 and "skip_failed" in err3, err3[:400]
    rev = gb.model_info(mid)["revision"]  # rollback-failed jobs carry no revision
    print(f"5. BUG-264 PROBE: err={err3[:240]}...", flush=True)

    # 6. FEAT-130: rerun with skip_failed -> degraded success.
    s2 = gb.submit(
        [
            {
                "op": "round",
                "label": "r_skip_ok",
                "radius": 3.0,
                "reference_mode": "sequential",
                "on_reference_failure": "skip_failed",
                "references": [
                    {"edge": {"kind": "edge", "id": seam_circle["id"]}},
                    {
                        "edge": {
                            "kind": "edge_filter",
                            "curve_type": "circle",
                            "expected_count": 2,
                            "expected_count_mode": "closest",
                            "near_point_mm": CLOSE_BOTTOM,
                        }
                    },
                ],
            }
        ],
        model_id=mid,
        expected_revision=rev,
    )
    j4 = wait_job(s2["job_id"])
    assert j4["status"] == "succeeded", j4
    op4 = j4["result"]["operations"][0]
    assert op4.get("degraded") is True, {k: op4.get(k) for k in ("degraded", "failed_references")}
    assert op4.get("skipped_reference_count") == 1, op4.get("skipped_reference_count")
    assert len(op4.get("failed_references") or []) == 1
    rev = j4["revision"]
    assert j4["result"].get("saved_file_reloaded_and_verified") is True
    print(
        f"6. FEAT-130 SKIP_FAILED: degraded=true skipped={op4['skipped_reference_count']} rev={rev}",
        flush=True,
    )

    # 7. Chamfer 2.54 x 45 deg on the two vertical edges of the x=0 wall
    # (angle_reference must be adjacent to each chamfered edge).
    face_page = gb.inspect_model(mid, detail="full", section="surfaces", limit=200)
    step_wall = next(
        s
        for s in face_page.get("data", {}).get("surfaces", [])
        if s.get("type") == 34
        and abs(s.get("area_mm2", 0) - 1200.0) < 12.0
        and s.get("bbox", [[9e9] * 3])[0][0] < 1.0
    )
    s3 = gb.submit(
        [
            {
                "op": "chamfer",
                "label": "c_step",
                "size": 2.54,
                "chamfer_type": "distance_angle",
                "angle_deg": 45.0,
                "angle_reference": {"kind": "surface", "id": step_wall["id"]},
                "references": [
                    {
                        "edge": {
                            "kind": "edge_filter",
                            "curve_type": "line",
                            "length_range_mm": [19.9, 20.1],
                            "expected_count": 2,
                            "expected_count_mode": "closest",
                            "near_point_mm": [0.0, 30.0, 10.0],
                        }
                    }
                ],
            }
        ],
        model_id=mid,
        expected_revision=rev,
    )
    j5 = wait_job(s3["job_id"])
    assert j5["status"] == "succeeded", j5
    rev = j5["revision"]
    assert j5["result"].get("saved_file_reloaded_and_verified") is True
    print(f"7. CHAMFER 2.54x45 OK: wall={step_wall['id']} rev={rev}", flush=True)

    # 8. FEAT-131: inventory in the inspection summary (compact pages carry it
    # under "inspection"; oversized models page their full detail without it).
    insp = gb.inspect_model(mid)
    summary = insp.get("inspection") or {}
    inventory = summary.get("round_chamfer_inventory")
    assert inventory, sorted(summary.keys())
    assert inventory["feature_count"] == 4, inventory["feature_count"]  # 1xR2 + 2xR3 + 1 chamfer
    agg = {
        (e["kind"], e.get("size_mm"), e.get("angle_deg")): e
        for e in inventory["aggregate_by_size_mm"]
    }
    assert agg[("round", 2.0, None)]["feature_count"] == 1, agg
    assert agg[("round", 3.0, None)]["feature_count"] == 2, agg
    chamfer_entries = [e for e in inventory["aggregate_by_size_mm"] if e["kind"] == "chamfer"]
    assert chamfer_entries and chamfer_entries[0]["size_mm"] == 2.54, chamfer_entries
    assert chamfer_entries[0]["angle_deg"] == 45.0, chamfer_entries
    kinds = [item["kind"] for item in inventory["items"]]
    assert kinds.count("round") == 3 and kinds.count("chamfer") == 1, kinds
    assert all(item["status"] == "active" for item in inventory["items"]), inventory["items"]
    print(
        f"8. FEAT-131 INVENTORY: {json.dumps(inventory['aggregate_by_size_mm'], ensure_ascii=False)}",
        flush=True,
    )

    # 9. DEV-121 (offline): references catalog fits one request.
    import creo_mechdog.server as server  # noqa: E402
    from creo_mechdog.capability_pages import (  # noqa: E402
        SECTION_PAGE_BYTES,
        capabilities_response,
    )

    payload = server._capabilities_payload([])
    page = capabilities_response(lambda: payload, detail="full", section="references", limit=200)
    assert page["complete"] is True, page["returned"]
    assert page["page_bytes"] == SECTION_PAGE_BYTES["references"]
    assert page["returned"] == page["total"], (page["returned"], page["total"])
    print(
        f"9. DEV-121 REFERENCES: one page, {page['returned']}/{page['total']} entries, "
        f"page_bytes={page['page_bytes']}",
        flush=True,
    )

    print("ALL LIVE CHECKS PASSED!", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
