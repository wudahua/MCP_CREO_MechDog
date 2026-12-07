"""FEAT-097 intersection fixture: on_faces locates a through-hole's circular edges.

A 30x20x10 block carries one O10 through-hole. The hole's cylindrical wall meets
the top and bottom planar faces along two circular intersection lines. ``on_faces``
anchored on ``[top, wall]`` (or ``[bottom, wall]``) must find that intersection
line without any point/endpoint anchor, even though the near query's surface
distance (bounding box) can never tell these edges apart.

The run records, for each face pair, whether the shared circular edge is reported
as one edge or as several same-circle arcs, and verifies the round that follows:

``top_intersection``
    on_faces:[top, wall] resolves the top circular edge and rounds it; volume
    drops and saved/reload is verified. If the rim is split into several arcs the
    refusal must list them (a same-circle rim, not a wrong match).

``bottom_intersection``
    on_faces:[bottom, wall] resolves the bottom circular edge the same way, on a
    fresh model so the two rounds never share a feature label or a modified rim.
"""

import argparse
import asyncio
import hashlib
import json
import math
import platform
import sys
import time
import uuid
from pathlib import Path

_SOURCE_ROOT = Path(__file__).resolve().parents[2]
if str(_SOURCE_ROOT) not in sys.path:
    sys.path.insert(0, str(_SOURCE_ROOT))

from tools.sheetmetal_live import LiveRunner, require_manual_start, unique_name  # noqa: E402
from tools.test_feedback0270_same_circle import (  # noqa: E402
    HANG_BUDGET_SECONDS,
    ROOT,
    message_text,
    revision_of,
    saved_reload,
)

TASK = "FEAT-097 intersection fixture (through-hole circular edges)"
BLOCK = {"x": 30.0, "y": 20.0, "depth": 10.0}
HOLE = {"center": [15.0, 10.0], "radius": 5.0}
ROUND_SIZE = 2.0
TOLERANCE_MM = 0.01
BLOCK_VOLUME_MM3 = BLOCK["x"] * BLOCK["y"] * BLOCK["depth"]
HOLE_VOLUME_MM3 = math.pi * HOLE["radius"] ** 2 * BLOCK["depth"]
BASE_VOLUME_MM3 = BLOCK_VOLUME_MM3 - HOLE_VOLUME_MM3


def block_with_hole_plan() -> list:
    return [
        {
            "op": "sketch",
            "label": "block_profile",
            "plane": "XY",
            "entities": [
                {
                    "type": "rectangle",
                    "name": "block",
                    "min": [0.0, 0.0],
                    "max": [BLOCK["x"], BLOCK["y"]],
                }
            ],
        },
        {
            "op": "extrude",
            "label": "block",
            "sketch": "block_profile",
            "depth": BLOCK["depth"],
            "mode": "add",
            "direction": "positive",
        },
        {
            "op": "sketch",
            "label": "hole_profile",
            "plane": "XY",
            "entities": [
                {
                    "type": "circle",
                    "name": "hole",
                    "center": list(HOLE["center"]),
                    "radius": HOLE["radius"],
                }
            ],
        },
        {
            "op": "extrude",
            "label": "hole",
            "sketch": "hole_profile",
            "mode": "cut",
            "direction": "positive",
            "depth_type": "through_all",
        },
    ]


def find_plane(
    surfaces: list, axis: int, origin_value: float, tolerance: float = 0.5
) -> dict | None:
    for surface in surfaces if isinstance(surfaces, list) else []:
        normal = surface.get("normal") if isinstance(surface, dict) else None
        origin = surface.get("origin") if isinstance(surface, dict) else None
        if not isinstance(normal, list) or len(normal) != 3:
            continue
        if not isinstance(origin, list) or len(origin) != 3:
            continue
        if abs(abs(normal[axis]) - 1.0) > 0.01:
            continue
        if abs(origin[axis] - origin_value) > tolerance:
            continue
        return surface
    return None


def find_cylinder(surfaces: list, radius: float, tolerance: float = 0.5) -> dict | None:
    for surface in surfaces if isinstance(surfaces, list) else []:
        if not isinstance(surface, dict):
            continue
        measured = surface.get("radius")
        if isinstance(measured, (int, float)) and abs(measured - radius) <= tolerance:
            return surface
    return None


def on_faces_selector(first: int, second: int) -> dict:
    return {
        "kind": "geometry_selector",
        "target": "edge",
        "on_faces": [{"kind": "surface", "id": first}, {"kind": "surface", "id": second}],
        "tolerance_mm": TOLERANCE_MM,
    }


def round_plan(selector: dict, label: str) -> list:
    return [
        {
            "op": "round",
            "label": label,
            "size": ROUND_SIZE,
            "references": [{"edge": selector}],
        }
    ]


async def job_evidence(runner: LiveRunner, job_id: str, terminal: dict) -> dict:
    """Pick the view that still carries outcome evidence for this job.

    A block-with-hole manifest exceeds the 32 KiB full-detail budget, so
    ``creo_get_job`` pages it and the page has no top-level ``result``.
    ``detail="compact"`` always keeps saved/reload and failure evidence, so it
    is read only when the full view was paged.
    """
    if isinstance(terminal.get("result"), dict):
        return terminal
    compact = await runner.call("creo_get_job", {"job_id": job_id, "detail": "compact"})
    return compact if isinstance(compact.get("result"), dict) else terminal


async def create_base(runner: LiveRunner, key: str) -> dict:
    name = unique_name("of_hole")
    created = await runner.submit(
        f"{key}:base",
        "creo_execute_plan",
        {"model_name": name, "model_type": "part", "operations": block_with_hole_plan()},
    )
    terminal = await runner.wait_job(created["job_id"], budget=HANG_BUDGET_SECONDS)
    evidence_terminal = await job_evidence(runner, created["job_id"], terminal)
    snapshot = await runner.snapshot(created["model_id"])
    inspection = runner.inspection(snapshot)
    revision = revision_of(terminal, snapshot)
    if not isinstance(revision, int):
        raise RuntimeError(f"no revision for model {created['model_id']}; cannot edit without one")
    top = find_plane(inspection.get("surfaces"), 2, BLOCK["depth"])
    bottom = find_plane(inspection.get("surfaces"), 2, 0.0)
    wall = find_cylinder(inspection.get("surfaces"), HOLE["radius"])
    return {
        "model_name": name,
        "model_id": created["model_id"],
        "base_job_id": created["job_id"],
        "base_status": terminal.get("status"),
        "base_saved_reload": saved_reload(evidence_terminal),
        "revision": revision,
        "volume_mm3": runner.volume(snapshot),
        "top_face_id": top.get("id") if top else None,
        "bottom_face_id": bottom.get("id") if bottom else None,
        "wall_face_id": wall.get("id") if wall else None,
    }


async def round_on(runner: LiveRunner, key: str, base: dict, selector: dict) -> dict:
    response = await runner.submit(
        f"{key}:round",
        "creo_execute_plan",
        {
            "model_id": base["model_id"],
            "expected_revision": base["revision"],
            "operations": round_plan(selector, f"round_{key}"),
        },
    )
    terminal = await runner.wait_job(response["job_id"], budget=HANG_BUDGET_SECONDS)
    evidence_terminal = await job_evidence(runner, response["job_id"], terminal)
    snapshot = await runner.snapshot(base["model_id"])
    revision = revision_of(terminal, snapshot)
    if isinstance(revision, int):
        base["revision"] = revision
    return {
        "job_id": response["job_id"],
        "job_status": terminal.get("status"),
        "message": message_text(evidence_terminal),
        "saved_reload": saved_reload(evidence_terminal),
        "revision": revision,
        "volume_mm3": runner.volume(snapshot),
    }


def evidence(base: dict) -> dict:
    return {
        "model_name": base["model_name"],
        "model_id": base["model_id"],
        "base_job_id": base["base_job_id"],
        "base_status": base["base_status"],
        "base_saved_reload": base["base_saved_reload"],
        "base_revision": base["revision"],
        "base_volume_mm3": base["volume_mm3"],
        "expected_base_volume_mm3": BASE_VOLUME_MM3,
        "top_face_id": base["top_face_id"],
        "bottom_face_id": base["bottom_face_id"],
        "wall_face_id": base["wall_face_id"],
    }


def not_verified(runner: LiveRunner, case: str, base: dict, reason: str) -> dict:
    entry = {"case": case, **evidence(base), "problems": [reason], "passed": False}
    entry["verified"] = False
    return runner.case(entry)


async def run_intersection(runner: LiveRunner, case: str, base: dict, face_id: int | None) -> dict:
    selector = on_faces_selector(face_id, base["wall_face_id"])
    outcome = await round_on(runner, case, base, selector)
    entry = {"case": case, **evidence(base), "selector": selector, **outcome}
    problems = []
    text = entry["message"]
    if entry["job_status"] == "succeeded":
        if entry["saved_reload"] is not True:
            problems.append("the round succeeded without saved_file_reloaded_and_verified")
        volume = entry["volume_mm3"]
        if volume is None:
            problems.append("volume not measurable after the round")
        elif volume >= base["volume_mm3"]:
            problems.append(f"volume {volume!r} did not drop below {base['volume_mm3']!r}")
    elif entry["job_status"] == "failed":
        # A same-circle rim reported as several arcs must be refused with the
        # on_faces wording, not a wrong-match error; either way the on_faces
        # selector did locate the shared edge.
        if "on_faces matched" not in text:
            problems.append(f"the refusal is not an on_faces refusal: {text[:200]!r}")
        if entry["saved_reload"] is True:
            problems.append("a refused round reported a saved reload")
        if entry["volume_mm3"] != base["volume_mm3"]:
            problems.append("the refused round changed the model volume")
    else:
        problems.append(f"unexpected job status {entry['job_status']!r}")
    entry["problems"] = problems
    entry["passed"] = not problems
    return runner.case(entry)


async def main_live(output: Path, run_id: str) -> int:
    require_manual_start(ROOT / "config.json")
    from mcp import Client
    from mcp.client.stdio import StdioServerParameters

    params = StdioServerParameters(command=sys.executable, args=[str(ROOT / "server.py")], cwd=ROOT)
    async with Client(params, read_timeout_seconds=300) as client:
        runner = LiveRunner(
            client,
            output,
            TASK,
            "on_faces locates the circular intersection line of a through-hole",
            run_id,
        )
        try:
            await runner.start()
            runner.report["hang_budget_seconds"] = HANG_BUDGET_SECONDS
            base = await create_base(runner, "top")
            base_problems = []
            if base["base_status"] != "succeeded":
                base_problems.append(f"the block did not build: {base['base_status']!r}")
            if base["base_saved_reload"] is not True:
                base_problems.append("the block was not saved and reloaded")
            volume = base["volume_mm3"]
            if volume is None:
                base_problems.append("the block volume is not measurable")
            elif abs(volume - BASE_VOLUME_MM3) > BASE_VOLUME_MM3 * 0.01:
                base_problems.append(
                    f"block volume {volume!r} does not match analytic {BASE_VOLUME_MM3!r}"
                )
            if (
                base["top_face_id"] is None
                or base["bottom_face_id"] is None
                or base["wall_face_id"] is None
            ):
                base_problems.append("the block did not report top/bottom planes and the hole wall")
            runner.case(
                {
                    "case": "base_block_hole",
                    **evidence(base),
                    "faces_found": base["top_face_id"] is not None
                    and base["bottom_face_id"] is not None
                    and base["wall_face_id"] is not None,
                    "problems": base_problems,
                    "passed": not base_problems,
                    "verified": base["top_face_id"] is not None
                    and base["bottom_face_id"] is not None
                    and base["wall_face_id"] is not None,
                }
            )
            if base_problems:
                reason = "the block-with-hole fixture is unusable, so the intersection cases were not exercised"
                for case in ("top_intersection", "bottom_intersection"):
                    not_verified(runner, case, base, reason)
            else:
                await run_intersection(runner, "top_intersection", base, base["top_face_id"])
                # A fresh model so the bottom round never shares a feature or a
                # modified rim with the top round.
                base2 = await create_base(runner, "bottom")
                if base2["bottom_face_id"] is None or base2["wall_face_id"] is None:
                    not_verified(
                        runner, "bottom_intersection", base2, "the second fixture is unusable"
                    )
                else:
                    await run_intersection(
                        runner, "bottom_intersection", base2, base2["bottom_face_id"]
                    )
        except BaseException as error:
            runner.report["stopped"] = f"{type(error).__name__}: {error}"
            runner.finish()
            raise
    summary = runner.finish()
    print(json.dumps(summary, ensure_ascii=False))
    rows = [
        {
            key: case.get(key)
            for key in ("case", "job_status", "volume_mm3", "verified", "problems", "passed")
        }
        for case in runner.report["cases"]
    ]
    print(json.dumps({"passed": runner.report["passed"], "cases": rows}, ensure_ascii=False))
    return 0 if runner.report["passed"] else 1


def contract() -> dict:
    return {
        "fixture": {
            "plan": "rectangle 30x20 extruded 10 mm, one O10 through-hole at (15,10)",
            "expected_volume_mm3": BASE_VOLUME_MM3,
            "assumption": "top/bottom planes and the hole wall are read by normal/origin/radius, never assumed",
        },
        "top_intersection": {
            "expectation": (
                "on_faces:[top,wall] resolves the top circular edge; a single edge rounds with "
                "volume drop + saved reload, a same-circle split rim is refused by the on_faces wording"
            )
        },
        "bottom_intersection": {
            "expectation": "on_faces:[bottom,wall] behaves the same on a fresh model"
        },
    }


def provenance() -> dict:
    from version import VERSION

    return {
        "version": VERSION,
        "environment": {
            "system": platform.system(),
            "machine": platform.machine(),
            "python": platform.python_version(),
        },
        "auto_start_creo": False,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--confirm-session-usable", action="store_true")
    parser.add_argument("--output", type=Path, default=None)
    args = parser.parse_args(argv)
    run_id = f"{time.strftime('%Y%m%dT%H%M%S')}_{uuid.uuid4().hex[:8]}"
    output = args.output or ROOT / "build" / "feat097_intersection" / run_id / "report.json"
    if output.exists():
        raise SystemExit(f"refusing to overwrite {output}")
    if args.live:
        if not args.confirm_session_usable:
            print("live runs require --confirm-session-usable", file=sys.stderr)
            return 2
        return asyncio.run(main_live(output, run_id))
    report = {
        "task": TASK,
        "mode": "offline",
        "native_acceptance": "not_run",
        "contract": contract(),
        "plans": {
            "block_with_hole": block_with_hole_plan(),
            "round": round_plan(on_faces_selector(1, 2), "round_top"),
        },
        "provenance": provenance(),
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    digest = hashlib.sha256(output.read_bytes()).hexdigest()
    output.with_name("report.sha256").write_text(f"{digest}  {output.name}\n", encoding="utf-8")
    print(json.dumps({"report": str(output), "contract": report["contract"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
