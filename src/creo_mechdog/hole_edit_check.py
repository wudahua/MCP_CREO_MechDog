"""Offline edit evidence for a single native Hole, optionally in one axis pattern."""

from __future__ import annotations

import re
from typing import Any

from ._hole_geometry import EvidenceError, require
from ._z_probe import finite


def _near(a, b):
    return finite(a) and finite(b) and abs(a - b) <= 1e-6


def _zero(value):
    return type(value) is int and value == 0


def _shape(geometry):
    """Ignore ordering and regenerated boundary IDs when checking for a silent no-op."""
    shapes = []
    for row in geometry["rows"]:
        require(
            row["kind"] == "circle"
            and not row["issues"]
            and row["five_line_clearance"] == "PASS"
            and type(row["witnesses"]["empty"]) is int
            and type(row["witnesses"]["solid"]) is int
            and row["witnesses"]["empty"] >= 5
            and row["witnesses"]["solid"] >= 4,
            "MISSING_WITNESSES",
        )
        x, y = row["xy_mm"]
        values = [x, y, row["diameter_mm"]]
        for step in row["steps"]:
            values.extend([step["diameter_mm"], step["depth_mm"], step.get("angle_deg", 0)])
        require(all(map(finite, values)) and row["diameter_mm"] > 0, "INVALID_GEOMETRY")
        shapes.append(tuple(round(v, 6) for v in values))
    require(len({item[:2] for item in shapes}) == len(shapes), "DUPLICATE_GEOMETRY")
    return sorted(shapes)


def _rows(page, section, job):
    rows = page["data"][section]
    snapshot = page["snapshot"]
    require(
        page["model_id"] == job["model_id"]
        and page["part_sha256"] == job["result"]["sha256"]
        and page["last_job"] == job["job_id"]
        and page["status"] == "ready"
        and page["pending_job"] is None
        and snapshot["mutation_pending"] is False
        and snapshot["source"] == "saved_verified"
        and all(
            type(n) is int and n == job["revision"]
            for n in (page["revision"], snapshot["revision"])
        )
        and page["inspection"]["inspection_source"] == "saved_reloaded"
        and page["model_type"] == "part"
        and page["inspection"]["healthy"] is True
        and page["inspection"]["has_solid"] is True
        and page["inspection"]["units"] == "mm"
        and _zero(page["inspection"]["units_query_code"])
        and page["inspection"]["length_unit"]["scale_to_mm_known"] is True
        and _near(page["inspection"]["length_unit"]["scale_to_mm"], 1)
        and _zero(page["inspection"]["length_unit"]["query_code"]),
        "STALE_INSPECTION",
    )
    require(
        isinstance(rows, list)
        and rows
        and page["section"] == section
        and page["detail"] == "full"
        and page["complete"] is True
        and page["next_cursor"] is None
        and type(page["offset"]) is int
        and page["offset"] == 0
        and all(
            type(page[k]) is int and page[k] == len(rows)
            for k in ("returned_count", "page_count", "total_count")
        ),
        "INCOMPLETE_SECTION",
    )
    return rows


def _snapshot(data):
    job = data["job"]
    result = job["result"]
    geometry = data["geometry"]
    require(
        job["status"] == "succeeded"
        and job["readonly"] is False
        and job["verify_mode"] == "final_reload"
        and isinstance(job["model_id"], str)
        and job["model_id"].strip()
        and isinstance(job["job_id"], str)
        and job["job_id"].strip()
        and re.fullmatch("[0-9a-f]{64}", result["sha256"])
        and type(result["toolkit_code"]) is int
        and result["toolkit_code"] == 0
        and type(job["revision"]) is int
        and job["revision"] > 0
        and result["verify_mode"] == "final_reload"
        and result["saved_file_reloaded_and_verified"] is True
        and result["success"] is True
        and result["delivery_complete"] is True,
        "UNVERIFIED_RELOAD",
    )
    stages = [v["name"] for v in result["verify_stages"]]
    required = [
        "verify_model_" + s
        for s in ("save", "erase", "reload", "reload_regenerate", "reload_inspect", "compare")
    ]
    require([s for s in stages if s in required] == required, "INCOMPLETE_RELOAD")
    require(
        geometry["model_id"] == job["model_id"]
        and type(geometry["revision"]) is int
        and geometry["revision"] == job["revision"]
        and geometry["part_sha256"] == result["sha256"]
        and geometry["status"] in ("PASS", "FAIL")
        and (geometry["status"] == "FAIL" or geometry["extra_indices"] == [])
        and isinstance(geometry["probe_job_id"], str)
        and geometry["probe_job_id"].strip()
        and geometry["probe_job_id"] != job["job_id"],
        "UNVERIFIED_GEOMETRY",
    )
    features = _rows(data["features"], "features", job)
    dimensions = _rows(data["dimensions"], "dimensions", job)
    counts = data["features"]["inspection"]["counts"]
    ids = {f["id"] for f in features}
    require(
        type(counts["features"]) is int
        and type(counts["pattern_instances"]) is int
        and type(counts["bodies"]) is int
        and counts["bodies"] == 1
        and len(features) == len(ids) == counts["features"]
        and data["features"]["snapshot"]["saved_at"] == data["dimensions"]["snapshot"]["saved_at"]
        and data["features"]["inspection"] == data["dimensions"]["inspection"]
        and all(type(i) is int and i > 0 for i in ids)
        and all(type(f["type"]) is int for f in features),
        "FEATURE_COUNT_CONFLICT",
    )
    holes = [f for f in features if f["type"] == 911]
    patterns = [f for f in features if f["type"] == 1232]
    members = [f for f in holes if f["pattern_status"] == 2]
    leaders = [f for f in holes if f["pattern_status"] in (0, 1)]
    require(
        len(leaders) == 1
        and len(patterns) == int(bool(members))
        and len(holes) == len(members) + 1
        and counts["pattern_instances"] == len(members)
        and len(holes) == len(geometry["rows"]),
        "UNSUPPORTED_HOLE_TREE",
    )
    leader = leaders[0]
    require(
        all(f["type_name"] == "hole" for f in holes)
        and all(
            type(f["pattern_status"]) is int and _zero(f["pattern_query_code"])
            for f in holes + patterns
        ),
        "INACTIVE_FEATURE",
    )
    require(
        leader["pattern_status"] == int(bool(members))
        and all(
            leader["id"] in f["parent_ids"]
            and f["id"] in leader["child_ids"]
            and _zero(f["parents_query_code"])
            and _zero(leader["children_query_code"])
            for f in members
        ),
        "BROKEN_PATTERN",
    )
    owners = {leader["id"]: leader["name"]}
    if patterns:
        pat = patterns[0]
        require(
            pat["pattern_status"] == 3
            and _zero(pat["parents_query_code"])
            and any(
                f["type"] == 926
                and f["id"] in pat["parent_ids"]
                and _zero(f["status"])
                and pat["id"] in f["child_ids"]
                for f in features
            ),
            "MISSING_PATTERN_AXIS",
        )
        owners[pat["id"]] = pat["name"]
    member_ids = {f["id"] for f in members}
    # A count edit may create or remove members. Preserve every other feature
    # and its parents, including the axis, base sketch and solid.
    tree = {}
    for f in features:
        require(
            _zero(f["status"])
            and f["incomplete"] is False
            and _zero(f["parents_query_code"])
            and _zero(f["children_query_code"])
            and all(type(i) is int and i in ids for i in f["parent_ids"] + f["child_ids"]),
            "UNVERIFIED_FEATURE",
        )
        if f["id"] not in member_ids:
            tree[f["id"]] = (f["type"], f["name"], sorted(f["parent_ids"]))
    dims = _dimensions(dimensions, features, member_ids, leader["id"])
    require(set(owners) <= {d["owner_feature_id"] for d in dims.values()}, "MISSING_DIMENSIONS")
    return (leader["id"], patterns[0]["id"] if patterns else None), dims, len(holes), tree


def _dimensions(rows, features, members, leader):
    """Separate canonical dimensions from repeated readbacks on array members."""
    names = {f["id"]: f["name"] for f in features}
    dims = {}
    copies = {member: {} for member in members}
    for d in rows:
        owner, feature, key = d["owner_feature_id"], d["feature_id"], d["id"]
        require(
            type(owner) is int
            and type(feature) is int
            and type(key) is int
            and key >= 0
            and owner in names
            and d["owner_feature_name"] == names[owner]
            and _zero(d["owner_query_code"])
            and _zero(d["relation_query_code"])
            and type(d["type"]) is int
            and type(d["editable"]) is bool
            and type(d["relation_driven"]) is bool
            and finite(d["value"])
            and isinstance(d["symbol"], str)
            and d["symbol"].strip(),
            "INVALID_DIMENSION",
        )
        if feature in members:
            require(owner == leader, "WRONG_MEMBER_OWNER")
            target = copies[feature]
        else:
            require(owner == feature, "INVALID_DIMENSION_OWNER")
            target = dims
        require(key not in target, "DUPLICATE_DIMENSION")
        target[key] = d

    leader_ids = {k for k, d in dims.items() if d["owner_feature_id"] == leader}
    for aliases in copies.values():
        require(aliases.keys() == leader_ids, "INCOMPLETE_MEMBER_DIMENSIONS")
        for key, alias in aliases.items():
            master = dims[key]
            require(
                all(
                    alias[k] == master[k] for k in ("type", "symbol", "editable", "relation_driven")
                )
                and _near(alias["value"], master["value"]),
                "MEMBER_DIMENSION_CONFLICT",
            )
    return dims


def _profile_tracks_edit(before, after, dim_type, old, target):
    """Require the same diameter or cone field to follow the edit in every hole."""

    def fields(row):
        values = {}
        if dim_type == 4:
            values[-1] = row["diameter_mm"]
        key = "diameter_mm" if dim_type == 4 else "angle_deg"
        values.update({i: step[key] for i, step in enumerate(row["steps"]) if key in step})
        return values

    matches = None
    for geometry, value in ((before, old), (after, target)):
        for row in geometry["rows"]:
            indices = {i for i, actual in fields(row).items() if _near(actual, value)}
            matches = indices if matches is None else matches & indices
    return bool(matches)


def check_native_hole_edit(
    before: dict, after: dict, *, expected_values: dict[int, float]
) -> dict[str, Any]:
    """Check one guarded set_dimensions transaction between consecutive snapshots.

    Each snapshot contains a job, complete single-page features and dimensions,
    and the matching check_flange_holes verdict against an independent design.
    Expected values are keyed by native dimension ID, in mm, degrees or members.
    Supply the original full job and unmodified check_flange_holes output for
    each revision. Callers must independently verify the saved PRT files and
    both designs. This checks only observed feature parents, dimensions and
    measured geometry, not all modelling dependencies or future editability.
    Only an isolated native hole or a single native hole pattern is supported.
    """
    if (
        not isinstance(expected_values, dict)
        or not expected_values
        or any(type(i) is not int or i < 0 or not finite(v) for i, v in expected_values.items())
    ):
        raise ValueError("Supply dimension IDs with finite design targets")
    try:
        old, a, n, tree = _snapshot(before)
        new, b, m, edited_tree = _snapshot(after)
        first = before["job"]
        job = after["job"]
        require(
            first["model_id"] == job["model_id"]
            and len(
                {
                    first["job_id"],
                    job["job_id"],
                    before["geometry"]["probe_job_id"],
                    after["geometry"]["probe_job_id"],
                }
            )
            == 4
            and job["revision"] == first["revision"] + 1
            and first["result"]["sha256"] != job["result"]["sha256"],
            "UNRELATED_REVISIONS",
        )
        require(old == new and tree == edited_tree and set(a) == set(b), "CHANGED_FEATURE_IDENTITY")
        (op,) = job["operations"]
        (receipt,) = job["result"]["operations"]
        require(
            op["op"] == receipt["op"] == "set_dimensions"
            and receipt["execution_status"] == "succeeded"
            and receipt["succeeded"] is True
            and receipt["effect_status"] == "committed",
            "UNVERIFIED_EDIT",
        )
        pins = {p["id"]: p for p in op["values"]}
        require(
            len(pins) == len(op["values"])
            and pins.keys() == expected_values.keys()
            and pins.keys() <= a.keys()
            and all(a[i]["owner_feature_id"] in old for i in pins),
            "EDIT_SCOPE_MISMATCH",
        )
        changed = []
        issues = []
        count_pins = [i for i in pins if a[i]["owner_feature_id"] == old[1] and a[i]["type"] == -1]
        require(
            len(count_pins) == int(n != m)
            and all(a[i]["value"] == n and expected_values[i] == m for i in count_pins),
            "UNVERIFIED_PATTERN_COUNT",
        )
        for i, d in sorted(a.items()):
            e = b[i]
            require(
                all(
                    d[k] == e[k]
                    for k in ("owner_feature_id", "owner_feature_name", "symbol", "type")
                ),
                "CHANGED_DIMENSION_IDENTITY",
            )
            if i not in pins:
                if (
                    not _near(d["value"], e["value"])
                    or d["editable"] != e["editable"]
                    or d["relation_driven"] != e["relation_driven"]
                ):
                    issues.append(dict(id=i, code="UNEXPECTED_CHANGE"))
                continue
            p = pins[i]
            require(
                type(p["id"]) is int
                and type(p["expected_owner"]) is int
                and p["expected_owner"] == d["owner_feature_id"]
                and p["expected_symbol"] == d["symbol"]
                and _near(p["expected_value"], d["value"])
                and _near(p["value"], expected_values[i])
                and not _near(p["value"], d["value"]),
                "INVALID_EDIT_PIN",
            )
            if not all(x["editable"] is True and x["relation_driven"] is False for x in (d, e)):
                issues.append(dict(id=i, code="NOT_EDITABLE"))
            if not _near(e["value"], expected_values[i]):
                issues.append(dict(id=i, code="READBACK_MISMATCH"))
            changed.append(
                dict(
                    id=i,
                    symbol=d["symbol"],
                    owner=d["owner_feature_id"],
                    before=d["value"],
                    target=expected_values[i],
                    actual=e["value"],
                )
            )
        if before["geometry"]["status"] != "PASS" or after["geometry"]["status"] != "PASS":
            issues.append(dict(code="GEOMETRY_MISMATCH"))
        elif _shape(before["geometry"]) == _shape(after["geometry"]):
            issues.append(dict(code="NO_GEOMETRIC_CHANGE"))
        else:
            for i in pins:
                d = a[i]
                if d["owner_feature_id"] == old[0] and d["type"] in (4, 21):
                    if not _profile_tracks_edit(
                        before["geometry"],
                        after["geometry"],
                        d["type"],
                        d["value"],
                        expected_values[i],
                    ):
                        issues.append(dict(id=i, code="PROFILE_TARGET_MISMATCH"))
        return dict(
            status="FAIL" if issues else "PASS",
            model_id=job["model_id"],
            revision=job["revision"],
            hole_id=new[0],
            pattern_id=new[1],
            counts=[n, m],
            changed=changed,
            issues=issues,
        )
    except EvidenceError as exc:
        return dict(status="UNKNOWN", reason=str(exc))
    except (KeyError, IndexError, TypeError, ValueError, AttributeError, ArithmeticError):
        return dict(status="UNKNOWN", reason="MALFORMED_EVIDENCE")
