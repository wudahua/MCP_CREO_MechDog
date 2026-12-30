"""Creo 10 panel evidence only. Never replay trail text or deploy a callback."""

import argparse
import asyncio
import hashlib
import json
import math
import re
from pathlib import Path

from creo_mechdog import panel_profiles
from creo_mechdog.surface_ops import SurfaceLoftOp


def sessions(path: Path):
    """Keep verbatim UI records and line numbers. Done is an action, not success."""
    raw = path.read_bytes()
    commands = panel_profiles.certified_profile(release_numeric=42).commands
    opening = commands["open_macro"].rstrip(";")
    done = commands["done_macro"].rstrip(";")
    known = {
        opening,
        done,
        *(s.rstrip(";") for s in commands["second_direction_macro"].splitlines()),
    }
    digest = hashlib.sha256(raw).hexdigest()
    block = None
    for number, line in enumerate(raw.decode("utf-8", errors="replace").splitlines(), 1):
        key = line.strip().rstrip(";")
        controls = key == "~ Activate `main_dlg_cur` `chkbn.bbl_ctrl.0` 1"
        if key == opening or (controls and block is None):
            if block is not None:
                yield block
            block = dict(file=str(path), sha256=digest, start=number, ui=[], review=[], done=False)
        if block is None:
            continue
        if controls:
            block["controls"] = True
        if key.startswith("~"):
            block["ui"].append([number, line])
            if key not in known and not re.fullmatch(
                r"~ Command `MechDogPanel_[0-9a-f]+_[0-9a-f]+`", key
            ):
                block["review"].append(number)
        if key == done:
            block["done"] = True
        if key.startswith("!ODUI session finished"):
            block["end"] = number
            yield block
            block = None
    if block is not None:
        yield block


def verified_pair(job_id):
    """Read two saved/reloaded Creo 10 inspections in original input order."""
    from creo_mechdog import server

    job = asyncio.run(server.creo_get_job(job_id=job_id, detail="compact", limit=50))
    if job["status"] != "succeeded" or job["kind"] != "adoption_file" or len(job["items"]) != 2:
        raise ValueError("Expected a completed two-item file adoption")
    pair = []
    for index, item in enumerate(job["items"]):
        result = item["result"]
        if (
            item["index"] != index
            or item["status"] != "succeeded"
            or result["saved_file_reloaded_and_verified"] is not True
            or result["creo_release_numeric"] != 42
            or result["source_unchanged"] is not True
        ):
            raise ValueError("Missing verified Creo 10 copy")
        ref = result["inspection_ref"]
        raw = Path(ref["file"]).read_bytes()
        if hashlib.sha256(raw).hexdigest() != ref["sha256"]:
            raise ValueError("Inspection digest mismatch")
        pair.append(json.loads(raw))
    return pair


def compare(free, paired):
    """Judge the recorded two-section fixture, not arbitrary lofts."""

    def measure(model, parents):
        if model["healthy"] is not True or len(model["quilts"]) != 1:
            raise ValueError("Expected one healthy quilt")
        features = {f["id"]: f for f in model["features"]}
        if set(features[55]["parent_ids"]) != parents:
            raise ValueError("Unexpected boundary blend dependencies")
        for point, section, t in ((67, 40, 0.79), (69, 48, 0.5)):
            f = features[point]
            if (
                f["parent_ids"] != [section]
                or [g["type"] for g in f["geometry_items"]] != [66]
                or [d["value"] for d in f["dimensions"]] != [t]
            ):
                raise ValueError("Point owner or ratio mismatch")
        area = model["quilts"][0]["area_mm2"]
        if not math.isfinite(area) or area <= 0:
            raise ValueError("Invalid quilt area")
        return area

    before = measure(free, {40, 48})
    after = measure(paired, {40, 48, 67, 69})
    if abs(before - after) < 1e-3:
        raise ValueError("No measurable area change")
    return {"free_mm2": before, "paired_mm2": after, "delta_mm2": after - before}


def check_cancel(original, cancelled):
    def signature(m):
        return sorted(
            (f["id"], f["type"], f["status"], f["incomplete"], sorted(f["parent_ids"]))
            for f in m["features"]
        )

    if not (
        original["healthy"]
        and cancelled["healthy"]
        and signature(original) == signature(cancelled)
        and len(original["quilts"]) == len(cancelled["quilts"]) == 1
        and math.isclose(
            original["quilts"][0]["area_mm2"],
            cancelled["quilts"][0]["area_mm2"],
            rel_tol=0,
            abs_tol=1e-6,
        )
    ):
        raise ValueError("Cancellation changed the feature graph or quilt")


def witness():
    ops = []
    for i, (y, x) in enumerate(((0, 10), (20, 30))):
        ops.append(
            {
                "op": "sketch",
                "label": f"cp_line{i}",
                "plane": "XY",
                "entities": [{"type": "line", "name": f"seg{i}", "start": [0, y], "end": [40, y]}],
            }
        )
        ops.append(
            {
                "op": "datum_points",
                "label": f"cp_mark{i}",
                "points": [{"name": f"mark{i}", "position": [x, y, 0]}],
            }
        )
    return ops


def panel():
    return dict(
        op="surface_loft",
        label="panel_base",
        creation_route="resident_panel",
        sections=[dict(label=f"cp_line{i}", open_confirmed=True) for i in range(2)],
    )


def check_boundary():
    SurfaceLoftOp(**panel())
    # Restricted public control_points is open for resident_panel (2 sections, no guides, 1-2 sets).
    # Legacy element_tree xyz payloads or out-of-bounds resident_panel payloads must still fail closed.
    points = [[dict(section=i, t=x / 40, xyz=[x, 20 * i, 0]) for i, x in enumerate((10, 30))]]
    try:
        SurfaceLoftOp(**panel(), control_points=points)
    except ValueError as exc:
        if "LOFT_CP_FORMAT" not in str(exc):
            raise
        return "LOFT_CP_FORMAT"
    raise RuntimeError("Reassess control point admission before running this probe")


def live():
    from creo_mechdog import bridge, generic_bridge, server
    from tools.live_tests.test_feat271_loft_control_points import wait

    check_boundary()
    if panel_profiles.host_release(bridge.surface_loft_admission_identity()) != 42:
        raise RuntimeError("Requires ready Creo 10")
    cb = asyncio.run(server.creo_callback_status())
    print(
        json.dumps(
            {
                k: cb.get(k)
                for k in (
                    "readiness",
                    "reason",
                    "protocol",
                    "loader_abi",
                    "dll_sha256",
                    "loader_sha256",
                )
            }
        ),
        flush=True,
    )
    if cb.get("readiness") not in ("ready", "version_mismatch", "not_loaded"):
        raise RuntimeError("Callback state unconfirmed")
    base = wait(generic_bridge.submit(witness()))
    if (
        base["status"] != "succeeded"
        or base["result"]["saved_file_reloaded_and_verified"] is not True
    ):
        raise RuntimeError(base["message"])
    model = base["model_id"]
    before = generic_bridge.model_info(model)
    print("witness", model, before["revision"], "saved_file_reloaded_and_verified=true", flush=True)
    try:
        job = generic_bridge.submit([panel()], model_id=model, expected_revision=before["revision"])
    except ValueError as exc:
        if "BLEND_CALLBACK_SETUP_REQUIRED" not in str(exc) or cb["readiness"] == "ready":
            raise
        after = generic_bridge.model_info(model)
        if after.get("pending_job") or any(
            before[k] != after[k] for k in ("revision", "part_sha256", "last_job")
        ):
            raise RuntimeError("Unexpected model change") from exc
        print("BLEND_CALLBACK_SETUP_REQUIRED before job, unchanged checkpoint")
        return
    baseline = wait(job)
    if (
        baseline["status"] != "succeeded"
        or baseline["result"]["saved_file_reloaded_and_verified"] is not True
    ):
        raise RuntimeError(baseline["message"])
    print("Ordinary panel baseline only, saved_file_reloaded_and_verified=true")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--trail", type=Path, action="append", default=[], help="trail.txt.N or its directory"
    )
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--confirm-session-usable", action="store_true")
    parser.add_argument(
        "--compare",
        nargs=3,
        metavar=("ENDPOINTS", "INTERIOR", "CANCEL"),
        help="Three local adoption job IDs",
    )
    args = parser.parse_args()
    if args.compare:
        (_, endpoints), (free, paired), (cancel1, cancel2) = map(verified_pair, args.compare)
        check_cancel(endpoints, cancel1)
        check_cancel(paired, cancel2)
        print(json.dumps(compare(free, paired)), "cancellations_verified=2")
    print(check_boundary(), "callback_control_points_verified=false")
    for source in args.trail:
        files = sorted(source.glob("trail.txt.*")) if source.is_dir() else [source]
        if not files:
            parser.error(f"No trails in {source}")
        for file in files:
            for record in sessions(file):
                print(json.dumps(record, ensure_ascii=False))
    if args.live:
        if not args.confirm_session_usable:
            parser.error("Confirm the session before using --live")
        live()
