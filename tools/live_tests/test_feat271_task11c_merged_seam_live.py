"""FEAT-271 Task 1.1C. Default is offline. No registration or shared client changes."""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import math
import os
import shutil
import sys
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]
from creo_mechdog import bridge, schema
from creo_mechdog import generic_bridge as g
from creo_mechdog.file_adoption import adopt_file

SOURCE = ROOT.parent / "feat-271-ps5-v1/build/ps5_v1/ai_part_c20f7118dc46.prt.4"
PLANE = {"origin": [0, 0, 0], "normal": [1, 0, 0]}


def alias(a):
    return {"kind": "quilt_alias", "alias": a}


def steps(case):
    line = dict(type="line", start=[0, 0], end=[20, 10])
    curve = dict(
        type="b_spline",
        degree=3,
        control_points=[[0, 0], [6, 0], [12, 3], [20, 7]],
        knots=[0, 0, 0, 0, 1, 1, 1, 1],
    )
    arc = dict(type="arc", center=[0, 20], start=[0, 0], end=[20, 20], dir=1)

    def half(label, entity):
        return [
            dict(
                op="sketch",
                plane="XY",
                label=label + "_sk",
                entities=[dict(entity, name="profile")],
            ),
            dict(
                op="extrude",
                mode="surface",
                label=label,
                sketch=label + "_sk",
                depth=20,
                as_quilt=label + "_q",
            ),
        ]

    right = half("right", {"fold": line, "smooth": curve, "jump": arc}[case])
    left = (
        half("left", dict(type="line", start=[-20, 0], end=[0, 0]))
        if case == "jump"
        else [
            dict(
                op="mirror",
                label="mirror_left",
                references=[alias("right_q")],
                plane=dict(kind="datum_plane", axis="x"),
                as_quilt="left_q",
            )
        ]
    )
    return [
        right,
        left,
        [
            dict(
                op="quilt_merge",
                label="join_seam",
                target=alias("right_q"),
                tool=alias("left_q"),
                as_quilt="outer_q",
            )
        ],
    ]


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


class Run:
    def __init__(self, args):
        self.args = args
        self.events = []
        self.report = dict(success=False, events=self.events)
        self.tag = uuid.uuid4().hex[:10]

    def record(self, case, **data):
        entry = dict(case=case, **data)
        self.events.append(entry)
        self.args.report.write_text(
            json.dumps(self.report, indent=2, ensure_ascii=False), encoding="utf8"
        )
        print(case, str(data)[:260], flush=True)

    def wait(self, job):
        jid = job["job_id"]
        print("accepted", jid, flush=True)
        deadline = time.monotonic() + 240
        while True:
            state = bridge.get_job(jid, detail="compact", wait_seconds=10)
            if state["status"] not in ("queued", "running", "pending", "accepted", "submitted"):
                break
            if time.monotonic() > deadline:
                raise TimeoutError(jid)
            time.sleep(0.2)
        if state["status"] not in ("succeeded", "failed"):
            raise RuntimeError(state)
        return bridge.read_json(bridge.job_path(jid) / "job.json")

    def write(self, case, ops, mid=None):
        j = self.wait(
            g.submit(
                ops,
                model_id=mid,
                expected_revision=g.model_info(mid)["revision"] if mid else None,
                verify_mode="final_reload",
            )
        )
        r = j.get("result") or {}
        self.record(
            case,
            job_id=j["job_id"],
            model_id=j["model_id"],
            revision=j.get("revision"),
            saved=r.get("saved_file_reloaded_and_verified"),
            status=j["status"],
            message=j.get("message"),
        )
        if j["status"] != "succeeded" or r.get("saved_file_reloaded_and_verified") is not True:
            raise RuntimeError(j.get("message"))
        return j["model_id"]

    def read(self, case, mid, op, reject=False):
        rev = g.model_info(mid)["revision"]
        if not reject and op["op"] == "surface_quality_inspect":
            from creo_mechdog import server

            params = {k: v for k, v in op.items() if k != "op"}
            view = asyncio.run(server.creo_inspect_surface_quality(mid, **params))
            if not isinstance(view, dict) or not view.get("readonly"):
                raise RuntimeError(str(view))
            j = self.wait(view)
            compact = bridge.get_job(view["job_id"], detail="compact")["result"]["operations"][0][
                "seam"
            ]
            for key in (
                "sampled_g1",
                "sampled_g2",
                "position_samples",
                "angle_samples",
                "curvature_samples",
                "side_a_valid_samples",
                "side_b_valid_samples",
            ):
                assert (
                    compact[key] == view["seam"][key] == j["result"]["operations"][0]["seam"][key]
                )
        else:
            j = self.wait(g.submit([op], model_id=mid, readonly=True))
        after = g.model_info(mid)["revision"]
        r = ((j.get("result") or {}).get("operations") or [{}])[0]
        s = r.get("seam", {})
        self.record(
            case,
            job_id=j["job_id"],
            model_id=mid,
            before=rev,
            after=after,
            status=j["status"],
            message=j.get("message"),
            seam={k: v for k, v in s.items() if k != "samples"},
        )
        assert j["readonly"] and after == rev
        if reject:
            assert j["status"] == "failed" and "shared_edge" in str(j.get("message"))
        else:
            if j["status"] != "succeeded":
                raise RuntimeError(j.get("message"))
        return r

    def plane(self, case, mid, **kwargs):
        return self.read(
            case,
            mid,
            dict(op="surface_quality_inspect", angle_tolerance_deg=0.1, seam_plane=PLANE, **kwargs),
        )["seam"]

    def adopt(self):
        copy = ROOT / "build" / ("t11c_" + self.tag + ".prt.4")
        shutil.copyfile(self.args.source, copy)
        digest = sha(copy)
        inspect = adopt_file(str(copy))
        if inspect.get("status") != "succeeded" or inspect["items"][0]["status"] == "refused":
            raise RuntimeError(str(inspect)[:1400])
        job = adopt_file(str(copy), "apply", inspect["evidence_token"], "task11c-" + self.tag)
        deadline = time.monotonic() + 240
        while job["status"] in ("queued", "running"):
            if time.monotonic() > deadline:
                raise TimeoutError(job["job_id"])
            time.sleep(0.4)
            job = bridge.get_job(job["job_id"], detail="compact", wait_seconds=5)
        item = job["items"][0]
        self.record(
            "adopt",
            job_id=job["job_id"],
            model_id=item.get("model_id"),
            source_sha256=digest,
            saved=item.get("result", {}).get("saved_file_reloaded_and_verified"),
        )
        assert (
            item["status"] == "succeeded"
            and item["result"]["saved_file_reloaded_and_verified"]
            and item["result"]["source_unchanged"]
        )
        mid = item["model_id"]
        quilts = g.model_registry.inspection_of(g.model_info(mid))["quilts"]
        (target,) = [
            q for q in quilts if q.get("area_mm2") is not None and abs(q["area_mm2"] - 1600) < 1e-5
        ]
        ref = dict(kind="quilt", id=target["id"])
        s = self.plane("fused", mid, seam_quilt=ref)
        self.check("fused", s)
        assert (
            s["max_normal_angle_deg"] == 0 and s["sampled_g2"]["max_abs_curvature_diff_per_mm"] == 0
        )
        self.check(
            "fused",
            self.plane(
                "explicit_face",
                mid,
                seam_faces=[{"kind": "surface", "id": sid} for sid in target["surface_ids"]],
            ),
        )
        missing = self.read(
            "no_cut",
            mid,
            dict(
                op="surface_quality_inspect",
                seam_plane=dict(PLANE, origin=[90, 0, 0]),
                seam_quilt=ref,
            ),
        )["seam"]
        assert missing["sampled_g1"]["status"] == missing["sampled_g2"]["status"] == "incomplete"
        assert sha(self.args.source) == sha(copy) == digest

    def check(self, case, s):
        assert all(
            s[k] == 33
            for k in (
                "position_samples",
                "angle_samples",
                "side_a_valid_samples",
                "side_b_valid_samples",
            )
        ), str(s)[:500]
        g1, g2 = s["sampled_g1"]["status"], s["sampled_g2"]
        jump = g2["max_abs_curvature_diff_per_mm"]
        if case == "fold":
            assert (
                g1 == g2["status"] == "failed"
                and jump is None
                and abs(s["max_normal_angle_deg"] - math.degrees(2 * math.atan(0.5))) < 1e-4
            )
        else:
            assert (
                g1 == "passed" and s["max_normal_angle_deg"] < 0.1 and s["curvature_samples"] == 33
            )
            assert g2["status"] == ("failed" if case == "jump" else "passed")
            assert abs(jump - (0.05 if case == "jump" else 0)) < 1e-6

    def specimen(self, case):
        right, left, join = steps(case)
        mid = self.write(case + "_right", right)
        if case == "fold":
            single = self.plane("one_side", mid, seam_quilt=alias("right_q"))
            assert single["sampled_g1"]["status"] == single["sampled_g2"]["status"] == "incomplete"
            group = self.read(
                "boundary", mid, dict(op="surface_group_measure", references=[alias("right_q")])
            )["group"]
            first = group["open_edge_records"][0]
            self.read(
                "open_refused",
                mid,
                dict(
                    op="surface_quality_inspect", shared_edge=dict(kind="edge", id=first["edge_id"])
                ),
                True,
            )
        self.write(case + "_left", left, mid)
        self.write(case + "_join", join, mid)
        s = self.plane(case + "_plane", mid, seam_quilt=alias("outer_q"))
        self.check(case, s)
        (eid,) = s["edge_ids"]
        r = self.read(
            case + "_shared",
            mid,
            dict(
                op="surface_quality_inspect",
                shared_edge=dict(kind="edge", id=eid),
                angle_tolerance_deg=0.1,
            ),
        )
        self.check(case, r["seam"])

    def live(self):
        from creo_mechdog import server

        assert ROOT == bridge.ROOT.resolve()
        for folder in ("jobs", "models"):
            (ROOT / folder).mkdir(exist_ok=True)
        status = asyncio.run(server.creo_session_status())
        self.report["worker_sha256"] = sha(ROOT / "build/creo_worker.exe")
        self.record(
            "session",
            release=status.get("release_numeric"),
            connected=status.get("connected"),
            dialogs=status.get("blocking_dialogs"),
            probe=status.get("live_probe"),
        )
        assert (
            status["connected"]
            and status["release_numeric"] == 42
            and status["live_probe"]["busy"] is False
            and status["blocking_dialogs"]["blocking"] is False
        )
        assert status["worker_build_identity"]["worker_sha256"] == self.report["worker_sha256"]
        self.report["cases"] = self.args.cases
        for case in self.args.cases:
            if case == "fused":
                self.adopt()
            else:
                self.specimen(case)
        self.report["success"] = True
        self.record("finished")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--confirm-session-usable", action="store_true")
    parser.add_argument("--report", type=Path, default=ROOT / "build/t11c-live10.json")
    parser.add_argument("--source", type=Path, default=SOURCE)
    parser.add_argument(
        "--cases",
        nargs="+",
        choices=["fused", "smooth", "fold", "jump"],
        default=["fused", "smooth", "fold", "jump"],
    )
    args = parser.parse_args()
    for case in ("smooth", "fold", "jump"):
        for ops in steps(case):
            schema.validate_operations(ops)
    schema.validate_operations(
        [
            dict(op="surface_quality_inspect", seam_plane=PLANE, seam_quilt=alias("outer_q")),
            dict(op="surface_quality_inspect", shared_edge=dict(kind="edge", id=1)),
        ]
    )
    if args.live:
        if not __debug__:
            raise RuntimeError("acceptance requires assertions enabled")
        if (
            not args.confirm_session_usable
            or not (ROOT / "build").resolve() in args.report.resolve().parents
        ):
            parser.error("confirm session and use a report under build/")
        os.environ["CREO_MCP_TOOL_PROFILE"] = "full"
        Run(args).live()
    else:
        print("offline operation validation passed")


if __name__ == "__main__":
    main()
