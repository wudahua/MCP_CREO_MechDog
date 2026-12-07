"""FEAT-097: a geometry_selector that anchors on the shared edge of two faces.

An extruded rectangular block has a top face (normal along Z) and a front face
(normal along Y). Their shared edge is the long horizontal rim the customer wants
to round. The selector ``on_faces:[{kind:'surface',id:top},{kind:'surface',id:front}]``
must resolve that intersection line without any point or endpoint anchor.

The live run records:

``unique_intersection``
    The two-face selector resolves the single shared edge and rounds it; the
    volume drops and the saved/reloaded verification is true.

``length_filter``
    The same selector with ``length_range_mm`` narrows or rejects the edge by its
    measured length.

``stale_faces``
    Two face ids that no longer exist (or do not share an edge) are refused with
    zero matches instead of selecting something wrong.

The face ids are read from the saved inspection (by measured normal + origin),
never assumed, so the fixture proves nothing unless the block actually reports a
top and front plane.
"""

import argparse
import asyncio
import hashlib
import json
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

TASK = "FEAT-097 on_faces shared-edge selector"
BLOCK = {"x": 30.0, "y": 20.0, "depth": 10.0}
BLOCK_VOLUME_MM3 = BLOCK["x"] * BLOCK["y"] * BLOCK["depth"]
ROUND_SIZE = 2.0
TOLERANCE_MM = 0.01


def block_plan() -> list:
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
    ]


def find_plane(
    surfaces: list, axis: int, origin_value: float, tolerance: float = 0.5
) -> dict | None:
    """A planar face whose normal is along `axis` and origin sits at `origin_value`."""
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


def on_faces_selector(first: int, second: int, **extra) -> dict:
    selector = {
        "kind": "geometry_selector",
        "target": "edge",
        "on_faces": [{"kind": "surface", "id": first}, {"kind": "surface", "id": second}],
        "tolerance_mm": TOLERANCE_MM,
    }
    selector.update(extra)
    return selector


def round_plan(selector: dict, label: str = "round_shared") -> list:
    return [
        {
            "op": "round",
            "label": label,
            "size": ROUND_SIZE,
            "references": [{"edge": selector}],
        }
    ]


async def create_block(runner: LiveRunner, key: str) -> dict:
    name = unique_name("of_block")
    created = await runner.submit(
        f"{key}:base",
        "creo_execute_plan",
        {"model_name": name, "model_type": "part", "operations": block_plan()},
    )
    terminal = await runner.wait_job(created["job_id"], budget=HANG_BUDGET_SECONDS)
    snapshot = await runner.snapshot(created["model_id"])
    inspection = runner.inspection(snapshot)
    revision = revision_of(terminal, snapshot)
    if not isinstance(revision, int):
        raise RuntimeError(f"no revision for model {created['model_id']}; cannot edit without one")
    top = find_plane(inspection.get("surfaces"), 2, BLOCK["depth"])
    front = find_plane(inspection.get("surfaces"), 1, BLOCK["y"])
    return {
        "model_name": name,
        "model_id": created["model_id"],
        "base_job_id": created["job_id"],
        "base_status": terminal.get("status"),
        "base_saved_reload": saved_reload(terminal),
        "revision": revision,
        "volume_mm3": runner.volume(snapshot),
        "top_face_id": top.get("id") if top else None,
        "front_face_id": front.get("id") if front else None,
    }


async def round_on(runner: LiveRunner, key: str, base: dict, selector: dict) -> dict:
    expected_revision = base["revision"]
    response = await runner.submit(
        f"{key}:round",
        "creo_execute_plan",
        {
            "model_id": base["model_id"],
            "expected_revision": expected_revision,
            "operations": round_plan(selector, f"round_{key}"),
        },
    )
    terminal = await runner.wait_job(response["job_id"], budget=HANG_BUDGET_SECONDS)
    snapshot = await runner.snapshot(base["model_id"])
    revision = revision_of(terminal, snapshot)
    if isinstance(revision, int):
        base["revision"] = revision
    return {
        "job_id": response["job_id"],
        "job_status": terminal.get("status"),
        "message": message_text(terminal),
        "saved_reload": saved_reload(terminal),
        "revision": revision,
        "volume_mm3": runner.volume(snapshot),
    }


def block_evidence(base: dict) -> dict:
    return {
        "model_name": base["model_name"],
        "model_id": base["model_id"],
        "base_job_id": base["base_job_id"],
        "base_status": base["base_status"],
        "base_saved_reload": base["base_saved_reload"],
        "base_revision": base["revision"],
        "base_volume_mm3": base["volume_mm3"],
        "expected_block_volume_mm3": BLOCK_VOLUME_MM3,
        "top_face_id": base["top_face_id"],
        "front_face_id": base["front_face_id"],
    }


def not_verified(runner: LiveRunner, case: str, base: dict, reason: str) -> dict:
    entry = {"case": case, **block_evidence(base), "problems": [reason], "passed": False}
    entry["verified"] = False
    return runner.case(entry)


async def run_unique(runner: LiveRunner, base: dict) -> dict:
    selector = on_faces_selector(base["top_face_id"], base["front_face_id"])
    outcome = await round_on(runner, "unique_intersection", base, selector)
    entry = {"case": "unique_intersection", **block_evidence(base), "selector": selector, **outcome}
    problems = []
    if entry["job_status"] != "succeeded":
        problems.append(f"the two-face selector did not round: {entry['job_status']!r}")
    elif entry["saved_reload"] is not True:
        problems.append("the round succeeded without saved_file_reloaded_and_verified")
    volume = entry["volume_mm3"]
    if volume is None:
        problems.append("volume not measurable after the round")
    elif volume >= base["volume_mm3"]:
        problems.append(
            f"volume {volume!r} did not drop below the unrounded {base['volume_mm3']!r}"
        )
    entry["problems"] = problems
    entry["passed"] = not problems
    return runner.case(entry)


async def run_length_filter(runner: LiveRunner, base: dict) -> dict:
    # The shared edge is 30 mm long; a range that excludes it must reject.
    selector = on_faces_selector(
        base["top_face_id"], base["front_face_id"], length_range_mm=[0.0, 5.0]
    )
    outcome = await round_on(runner, "length_filter", base, selector)
    entry = {"case": "length_filter", **block_evidence(base), "selector": selector, **outcome}
    problems = []
    if entry["job_status"] != "failed":
        problems.append(f"an out-of-range length filter returned {entry['job_status']!r}")
    if entry["saved_reload"] is True:
        problems.append("a refused selection reported a saved reload")
    if entry["volume_mm3"] != base["volume_mm3"]:
        problems.append("the refused selection changed the model volume")
    entry["problems"] = problems
    entry["passed"] = not problems
    return runner.case(entry)


async def run_stale(runner: LiveRunner, base: dict) -> dict:
    # A face id that shares no edge with the top face must produce zero matches.
    selector = on_faces_selector(base["top_face_id"], 999999)
    outcome = await round_on(runner, "stale_faces", base, selector)
    entry = {"case": "stale_faces", **block_evidence(base), "selector": selector, **outcome}
    problems = []
    if entry["job_status"] != "failed":
        problems.append(f"a stale face pair returned {entry['job_status']!r}")
    if "matched none" not in entry["message"]:
        problems.append("the zero-match refusal does not say 'matched none'")
    if entry["volume_mm3"] != base["volume_mm3"]:
        problems.append("the refused selection changed the model volume")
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
            "a two-face selector resolves the shared edge of a block and rounds it",
            run_id,
        )
        try:
            await runner.start()
            runner.report["hang_budget_seconds"] = HANG_BUDGET_SECONDS
            base = await create_block(runner, "block")
            base_problems = []
            if base["base_status"] != "succeeded":
                base_problems.append(f"the block did not build: {base['base_status']!r}")
            if base["base_saved_reload"] is not True:
                base_problems.append("the block was not saved and reloaded")
            volume = base["volume_mm3"]
            if volume is None:
                base_problems.append("the block volume is not measurable")
            elif abs(volume - BLOCK_VOLUME_MM3) > BLOCK_VOLUME_MM3 * 0.01:
                base_problems.append(
                    f"block volume {volume!r} does not match the analytic {BLOCK_VOLUME_MM3!r}"
                )
            if base["top_face_id"] is None or base["front_face_id"] is None:
                base_problems.append("the block did not report a top and front plane")
            runner.case(
                {
                    "case": "base_block",
                    **block_evidence(base),
                    "faces_found": base["top_face_id"] is not None
                    and base["front_face_id"] is not None,
                    "problems": base_problems,
                    "passed": not base_problems,
                    "verified": base["top_face_id"] is not None
                    and base["front_face_id"] is not None,
                }
            )
            if base_problems:
                reason = "the block fixture is unusable, so the two-face cases were not exercised"
                for case in ("unique_intersection", "length_filter", "stale_faces"):
                    not_verified(runner, case, base, reason)
            else:
                # Refused cases first (they leave the model unchanged), then the
                # successful round that changes the block.
                await run_length_filter(runner, base)
                await run_stale(runner, base)
                await run_unique(runner, base)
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
            "plan": f"rectangle {BLOCK['x']}x{BLOCK['y']} on XY, extruded {BLOCK['depth']} mm along +Z",
            "expected_volume_mm3": BLOCK_VOLUME_MM3,
            "shared_edge_length_mm": BLOCK["x"],
            "assumption": (
                "top and front face ids are read from the saved inspection by normal + origin, "
                "never assumed"
            ),
        },
        "unique_intersection": {
            "expectation": (
                "on_faces:[top,front] resolves the single shared edge and rounds it; volume "
                "drops; saved reload verified"
            )
        },
        "length_filter": {
            "expectation": (
                "on_faces + length_range_mm [0,5] excludes the 30 mm edge and is refused before "
                "a feature; volume unchanged"
            )
        },
        "stale_faces": {
            "expectation": (
                "on_faces with a face id that shares no edge reports 'matched none' and is refused; "
                "volume unchanged"
            )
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
    output = args.output or ROOT / "build" / "feat097_on_faces" / run_id / "report.json"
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
            "block_base": block_plan(),
            "round": round_plan(on_faces_selector(1, 2)),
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
