"""FEAT-271 V3 offline checks over normalized Creo receipts."""

import math

from creo_mechdog.schema import validate_operations


def validate_v3_chain(part_plans):
    def walk(node):
        if isinstance(node, dict):
            if {"edge_id", "quilt_id", "edge_ids", "quilt_ids"} & node.keys() or (
                node.get("kind") in ("edge", "quilt") and "id" in node
            ):
                raise ValueError("hard-coded topology")
            for child in node.values():
                walk(child)
        elif isinstance(node, list):
            for child in node:
                walk(child)

    if not part_plans:
        raise ValueError("empty plan")
    walk(part_plans)
    for stages in part_plans.values():
        if not stages or not all(stages):
            raise ValueError("empty part")
        for stage in stages:
            validate_operations(stage)
    return True


def _num(x):
    return type(x) in (int, float) and math.isfinite(x)


def _near(a, b, tol):
    return _num(a) and abs(a - b) <= tol + 1e-10


def _points(actual, expected, tol):
    return len(actual) == len(expected) and all(
        len(a) == 3 and all(_near(x, y, tol) for x, y in zip(a, b, strict=True))
        for a, b in zip(actual, expected, strict=True)
    )


def _edits(plan, e):
    seen = set()
    revisions = {}
    for name, driver in plan["drivers"].items():
        model = e["parts"][driver["model"]]
        mid = model["model_id"]
        rows = e["edits"][name]
        old = driver["nominal"]
        if len(rows) != len(driver["sequence"]) or driver["sequence"][-1] != old:
            return False
        previous = {}
        for row, target in zip(rows, driver["sequence"]):
            rev = revisions.get(mid, model["revision"])
            if not (
                row["job_id"]
                and row["job_id"] not in seen
                and row["model_id"] == mid
                and row["expected_revision"] == rev
                and row["revision"] == rev + 1
                and row["target"] == target
                and _near(row["measured"], target, driver["tolerance"])
                and row["downstream_valid"] is True
                and row["saved_file_reloaded_and_verified"] is True
                and row["values"]
                and all(
                    _num(v["expected_value"])
                    and _num(v["value"])
                    and v["expected_symbol"]
                    and type(v["expected_owner"]) is int
                    for v in row["values"]
                )
            ):
                return False
            current = {
                (v["expected_owner"], v["expected_symbol"]): v["value"] for v in row["values"]
            }
            if len(current) != len(row["values"]) or (
                previous and previous.keys() != current.keys()
            ):
                return False
            for v in row["values"]:
                ident = (v["expected_owner"], v["expected_symbol"])
                if v["value"] == v["expected_value"] or (
                    previous and not _near(v["expected_value"], previous[ident], 1e-6)
                ):
                    return False
            previous = current
            if name == "wall_thickness_mm" and not row["probe_job_id"]:
                return False
            if name.startswith("joystick"):
                if not (
                    all(_near(x, 27, 0.5) for x in row["outer_mm"])
                    and len(row["outer_mm"]) == 2
                    and row["concentric"] is True
                    and len(row["bores_mm"]) == 2
                    and all(
                        _near(x, target if "diameter" in name else 19, 0.2) for x in row["bores_mm"]
                    )
                ):
                    return False
            revisions[mid] = row["revision"]
            seen.add(row["job_id"])
    return len(plan["drivers"]) == 7


def complete_v3(plan, evidence):
    """Reject missing structure, partial DFM, proxy checks and incomplete restores."""
    try:
        e = evidence
        validate_v3_chain(plan["part_plans"])
        if type(e["hardcoded_topology_ids"]) is not int or e["hardcoded_topology_ids"] != 0:
            return False
        parts = [e["parts"][name] for name in plan["part_plans"]]
        if len({p["model_id"] for p in parts}) != 6 or not all(
            p["model_id"]
            and type(p["revision"]) is int
            and p["revision"] > 0
            and p["saved_file_reloaded_and_verified"] is True
            and p["healthy"] is True
            and _num(p["volume"])
            and p["volume"] > 0
            for p in parts
        ):
            return False
        t = plan["position_tol_mm"]
        g = e["geometry"]
        for key in ("joysticks", "buttons", "cross"):
            if not _points(g[key], plan[key], t):
                return False
        for key, target, n, tol in (
            ("bores_mm", 19, 2, t),
            ("outer_mm", 27, 2, 0.5),
            ("button_diameters", 7, 4, t),
        ):
            if len(g[key]) != n or not all(_near(x, target, tol) for x in g[key]):
                return False
        if not (
            g["concentric"] is True
            and g["independent_cuts"] is True
            and _near(g["spacing_mm"], 42, t)
            and _near(g["parting_gap_mm"], 0.4, 0.05)
        ):
            return False
        for side, direction in plan["dfm"].items():
            d = e["dfm"][side]
            if not (
                d["pull"] == direction
                and d["all_faces_complete"] is True
                and d["covered"] == d["faces"] > 0
                and d["samples"] >= d["faces"]
                and all(
                    type(d[k]) is int for k in ("covered", "faces", "samples", "negative", "below")
                )
                and 0 <= d["negative"] <= d["below"] <= d["samples"]
                and _num(d["min"])
                and _num(d["max"])
                and -90 <= d["min"] <= d["max"] <= 90
                and len(d["worst"]) == 3
                and all(map(_num, d["worst"]))
            ):
                return False
        a = e["assembly"]
        return (
            a["saved_file_reloaded_and_verified"] is True
            and a["asm_complete"] is True
            and a["colored"] is True
            and a["method"] == "pro_fit_exact"
            and a["exact"] is True
            and type(a["unexpected_interference_pairs"]) is int
            and a["unexpected_interference_pairs"] == 0
            and type(a["step_bytes"]) is int
            and a["step_bytes"] > 0
            and a["step_valid"] is True
            and len(a["step_volumes"]) == plan["step_solids"]
            and all(
                _near(x, y, y * plan["volume_relative_tol"])
                for x, y in zip(sorted(a["step_volumes"]), sorted(p["volume"] for p in parts[:4]))
            )
            and all(a["jpeg_reviewed"][v] is True for v in plan["views"])
            and _edits(plan, e)
        )
    except (KeyError, TypeError, ValueError, AttributeError, OverflowError, IndexError):
        return False
