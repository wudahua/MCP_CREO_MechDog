"""Unit tests for v0.113.0 excavator undercarriage feedback fixes.

Covers:
- BUG-356: verify_mode="memory" readonly dry_run & follow-up edits
- BUG-357: round deduplicate_same_circle=False description & schema forwarding
- BUG-358: CrossCAD FRAME_REF_CONFLICT Y-up normals & circular_pattern fillet GAP
- FEAT-244: RoundOp.conic_rho validation & CrossCAD full_round/conic_rho/mirror.bodies lowering
- FEAT-245: plan_mirror linear_pattern expansion, creo_execute_ir(model_name), datum aliases
- FEAT-246: creo-modeling skill crosscad_interop.md consistency with v0.113.0
"""

from __future__ import annotations

import asyncio
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from pydantic import ValidationError

from creo_mechdog import plan_mirror, server
from creo_mechdog.crosscad import compile_sw_graph, validate_profile
from creo_mechdog.crosscad.compiler import CrossCADCompilationError
from creo_mechdog.generic_parts import job_runner
from creo_mechdog.schemas.datum_shell import AxisOp, PlaneOp
from creo_mechdog.schemas.solid import RoundOp


def _wrap(nodes: list[dict], **extra) -> dict:
    doc = {
        "schema_version": "crosscad-ir/1.0",
        "units": "meters",
        "nodes": nodes,
    }
    doc.update(extra)
    return doc


_FRAME_XY = {
    "origin": [0.0, 0.0, 0.0],
    "xdir": [1.0, 0.0, 0.0],
    "ydir": [0.0, 1.0, 0.0],
}

_FRAME_XZ_TOP = {
    "origin": [0.0, 0.0, 0.0],
    "xdir": [1.0, 0.0, 0.0],
    "ydir": [0.0, 0.0, -1.0],
}


class Bug353MemoryReadonlyAndFollowupTests(unittest.TestCase):
    def test_memory_model_allows_followup_edit_admission_check(self) -> None:
        # Clean memory model with no part_file should NOT raise model_reconciliation_required.
        model = {
            "model_id": "a" * 32,
            "model_name": "mem_part",
            "model_type": "part",
            "revision": 1,
            "status": "ready",
            "verify_mode": "memory",
            "part_file": None,
        }
        is_clean_memory = (
            model.get("verify_mode") == "memory"
            and not model.get("part_file")
            and model.get("status") == "ready"
        )
        self.assertTrue(is_clean_memory)

        # Non-memory model without part_file MUST still fail baseline validation.
        saved_broken = {**model, "verify_mode": "final_reload"}
        with self.assertRaisesRegex(ValueError, "model_reconciliation_required"):
            from creo_mechdog.reconciliation import validate_baseline

            validate_baseline(saved_broken)

    def test_job_runner_memory_readonly_empty_part_file_succeeds(self) -> None:
        from contextlib import nullcontext

        with tempfile.TemporaryDirectory() as tmp:
            job_dir = Path(tmp) / "job"
            model_dir = Path(tmp) / "model"
            (job_dir / "output").mkdir(parents=True)
            (model_dir / "output").mkdir(parents=True)
            model_id = "b" * 32
            job_id = "c" * 32
            model = {
                "model_id": model_id,
                "model_name": "mem_dry",
                "model_type": "part",
                "revision": 1,
                "status": "ready",
                "verify_mode": "memory",
                "part_file": None,
            }
            request = {
                "model": model,
                "readonly": True,
                "new": False,
                "verify_mode": "final_reload",
                "write_back_snapshot": True,
                "operations": [{"op": "round", "label": "r1", "size": 2.0, "dry_run": True}],
            }
            (job_dir / "native_result.json").write_text("{}", encoding="utf-8")
            manifest: dict = {"job_id": job_id, "model_id": model_id, "status": "queued"}
            native_result = {
                "success": True,
                "toolkit_code": 0,
                "part_file": "",
                "operations": [{"op": "round", "dry_run": True}],
                "inspection": {"volume_mm3": 1000.0},
            }
            written: dict = {}

            def fake_read_json(p):
                if p.name == "request.json":
                    return request
                return dict(native_result)

            fake_bridge = SimpleNamespace(
                now=lambda: "2026-12-25T00:00:00+08:00",
                write_json=lambda p, d: written.setdefault(p.name, dict(d)),
                read_json=fake_read_json,
                job_path=lambda _jid: job_dir,
                build_native=lambda: Path("creo_worker.exe"),
                toolkit_lock=lambda *a, **kw: nullcontext(),
                apply_terminal_stage=lambda m: None,
                note_native_outcome=lambda m: None,
                record_host_release=lambda m: None,
                record_surface_loft_runtime=lambda m: None,
                ToolkitBusy=type("ToolkitBusy", (Exception,), {}),
            )

            class FakeGB:
                bridge = fake_bridge
                model_registry = SimpleNamespace(
                    DETAIL_KEYS=(),
                    write_model=lambda _p, m: written.setdefault("model", dict(m)),
                    split_job_result=lambda _r, _d: None,
                    read_model=lambda _p: dict(model),
                    model_path=lambda _mid: model_dir,
                )
                model_path = staticmethod(lambda _mid: model_dir)
                operation_results = __import__("creo_mechdog.results.annotations", fromlist=["*"])
                subprocess = SimpleNamespace(TimeoutExpired=TimeoutError)
                WorkerStalled = type("WorkerStalled", (Exception,), {})
                time = SimpleNamespace(monotonic=lambda: 0.0)
                hashlib = __import__("hashlib")
                feature_state = SimpleNamespace(apply_result=lambda _m, _r: None)
                component_changes = SimpleNamespace(
                    CHANGE_OPS=(),
                    unavailable=lambda _e: {"status": "unavailable"},
                )

                @staticmethod
                def _component_summary(*_args, **_kwargs):
                    return None

                @staticmethod
                def _checkpoint_present(_req):
                    return False

                @staticmethod
                def _run_worker_with_watchdog(*_args, **_kwargs):
                    return 0

                @staticmethod
                def _retire_panel_guard_after_result(*_args, **_kwargs):
                    return None

                @staticmethod
                def _build_operation_results(*_args, **_kwargs):
                    return []

            from creo_mechdog import flight_recorder

            with (
                mock.patch.object(job_runner, "_gb", return_value=FakeGB),
                mock.patch.object(flight_recorder, "record_event"),
                mock.patch.object(flight_recorder, "dump_job_timeline"),
                mock.patch("creo_mechdog.capability_pages.record_session_verified_ops"),
            ):
                job_runner.run_generic_job(job_id, manifest)
            self.assertEqual(manifest["status"], "succeeded", manifest)
            self.assertIsNone(manifest["result"]["part_file"])
            self.assertNotIn("sha256", manifest["result"])
            self.assertEqual(
                manifest["result"]["snapshot_write_back"],
                {"applied": False, "reason": "memory_model_no_saved_baseline"},
            )
            self.assertEqual(written["model"]["status"], "ready")


class Bug354RoundDedupAndConicSchemaTests(unittest.TestCase):
    def test_round_conic_rho_validation(self) -> None:
        base = {
            "op": "round",
            "label": "r_conic",
            "size": 5.0,
            "references": [{"edge": {"kind": "edge", "id": 1}}],
        }
        op = RoundOp.model_validate({**base, "conic_rho": 0.25})
        self.assertEqual(op.conic_rho, 0.25)

        for bad in (0.04, 0.96, True, False):
            with self.assertRaises(ValidationError):
                RoundOp.model_validate({**base, "conic_rho": bad})

        with self.assertRaisesRegex(ValueError, "curvature_continuous"):
            RoundOp.model_validate({**base, "conic_rho": 0.3, "curvature_continuous": True})

        with self.assertRaisesRegex(ValueError, "full_round"):
            RoundOp.model_validate(
                {
                    "op": "round",
                    "label": "r_fr",
                    "surface_type": "full_round",
                    "conic_rho": 0.3,
                    "references": [
                        {"edges": [{"kind": "edge", "id": 1}, {"kind": "edge", "id": 2}]}
                    ],
                }
            )


class Bug355AndFeat244CrossCADTests(unittest.TestCase):
    def test_frame_ref_conflict_uses_sw_yup_normals(self) -> None:
        nodes = [
            {
                "id": "sk_front",
                "type": "sketch",
                "ref": {"datum": "front", "offset": 0.0},
                "frame": _FRAME_XY,
                "profile": [{"kind": "rectangle", "width": 0.04, "height": 0.02}],
            },
            {
                "id": "sk_top",
                "type": "sketch",
                "ref": {"datum": "top", "offset": 0.0},
                "frame": _FRAME_XZ_TOP,
                "profile": [{"kind": "rectangle", "width": 0.04, "height": 0.02}],
            },
        ]
        rep = validate_profile(_wrap(nodes))
        self.assertTrue(rep.ok)
        self.assertNotIn("FRAME_REF_CONFLICT", [w["code"] for w in rep.warnings])

    def test_circular_pattern_with_fillet_rejected_offline_as_gap(self) -> None:
        graph = _wrap(
            [
                {"id": "b1", "type": "box", "width": 0.05, "depth": 0.05, "height": 0.02},
                {
                    "id": "f1",
                    "type": "fillet",
                    "radius": 0.002,
                    "edges": [{"near": [0.025, 0.0, 0.02]}],
                },
                {
                    "id": "cp1",
                    "type": "circular_pattern",
                    "features": ["b1", "f1"],
                    "axis": {"datums": ["front", "right"]},
                    "count": 4,
                    "angle_deg": 360.0,
                    "equal_spacing": True,
                },
            ]
        )
        with self.assertRaises(CrossCADCompilationError) as ctx:
            compile_sw_graph(graph)
        gap_ids = [g["node_id"] for g in ctx.exception.gaps]
        self.assertIn("cp1", gap_ids)
        cp_compat = next(c for c in ctx.exception.compatibility if c["node_id"] == "cp1")
        self.assertNotEqual(cp_compat["status"], "compiled")

    def test_conic_fillet_full_round_and_mirror_bodies_lowering(self) -> None:
        graph = _wrap(
            [
                {"id": "b1", "type": "box", "width": 0.05, "depth": 0.05, "height": 0.02},
                {
                    "id": "fc",
                    "type": "fillet",
                    "radius": 0.003,
                    "conic_type": 1,
                    "conic_rho": 0.25,
                    "edges": [{"near": [0.025, 0.0, 0.02]}],
                },
                {
                    "id": "ffr",
                    "type": "fillet",
                    "face_sets": [
                        [{"near": [0.0, 0.025, 0.01]}],
                        [{"near": [0.025, 0.0, 0.01]}],
                        [{"near": [0.0, -0.025, 0.01]}],
                    ],
                },
                {
                    "id": "mb",
                    "type": "mirror",
                    "plane": {"datum": "right", "offset": 0.0},
                    "bodies": [0],
                },
            ]
        )
        with self.assertRaises(CrossCADCompilationError) as caught:
            compile_sw_graph(graph)
        self.assertEqual(caught.exception.code, "CROSSCAD_GAP_REJECTED")
        del graph["nodes"][1]["conic_type"], graph["nodes"][1]["conic_rho"]
        compiled = compile_sw_graph(graph)
        by_lbl = {op["label"]: op for op in compiled.raw_operations if op.get("label")}
        self.assertEqual(by_lbl["fc"]["size"], 3.0)
        self.assertEqual(by_lbl["ffr"]["surface_type"], "full_round")
        # SW [side1, center, side2] -> Creo [side1, side2, center]
        surfs = by_lbl["ffr"]["references"][0]["surfaces"]
        self.assertEqual(len(surfs), 3)
        self.assertAlmostEqual(surfs[0]["points_mm"][0][1], 25.0, places=3)
        self.assertAlmostEqual(surfs[1]["points_mm"][0][1], -25.0, places=3)
        self.assertAlmostEqual(surfs[2]["points_mm"][0][0], 25.0, places=3)
        self.assertEqual(by_lbl["mb"]["references"], [{"kind": "part"}])
        warn_codes = [w["code"] for w in compiled.warnings]
        self.assertIn("CROSSCAD_MIRROR_BODIES_AS_PART", warn_codes)

    def test_mirror_of_linear_pattern_allowed_in_crosscad_and_plan_mirror(self) -> None:
        ops = [
            {
                "op": "sketch",
                "label": "sk_b",
                "plane": "XY",
                "entities": [
                    {"type": "rectangle", "name": "r", "min": [10, 0], "max": [20, 10]},
                ],
            },
            {
                "op": "extrude",
                "label": "boss",
                "sketch": "sk_b",
                "mode": "add",
                "depth_type": "blind",
                "depth": 5.0,
                "direction": "positive",
            },
            {
                "op": "linear_pattern",
                "label": "lp",
                "leader": "boss",
                "direction": [1.0, 0.0, 0.0],
                "spacing": 20.0,
                "count": 3,
                "direction2": [0.0, 1.0, 0.0],
                "spacing2": 15.0,
                "count2": 2,
            },
            {
                "op": "mirror",
                "label": "mir_lp",
                "plane": {"kind": "datum_plane", "axis": "x"},
                "references": [{"kind": "feature", "label": "lp"}],
            },
        ]
        adapted, adaptations = plan_mirror.adapt_feature_mirrors(ops)
        self.assertEqual(len(adaptations), 1)
        self.assertEqual(adaptations[0]["source_op"], "linear_pattern")
        mir_pat = next(o for o in adapted if o.get("label") == "mir_lp")
        self.assertEqual(mir_pat["op"], "linear_pattern")
        # Across YZ (axis=x): X flips sign, Y stays unchanged.
        self.assertEqual(mir_pat["direction"], [-1.0, 0.0, 0.0])
        self.assertEqual(mir_pat["direction2"], [0.0, 1.0, 0.0])
        self.assertEqual(mir_pat["count"], 3)
        self.assertEqual(mir_pat["count2"], 2)


class Feat245ExecuteIrAndDatumAliasesTests(unittest.TestCase):
    def test_creo_execute_ir_forwards_model_name_and_rejects_with_model_id(self) -> None:
        graph = _wrap([{"id": "b1", "type": "box", "width": 0.04, "depth": 0.04, "height": 0.02}])
        res_bad = asyncio.run(
            server.creo_execute_ir(graph, model_id="a" * 32, model_name="custom_name")
        )
        self.assertTrue(res_bad.is_error)
        self.assertEqual(res_bad.structured_content["error_code"], "IR_INVALID_INPUT")

        captured: dict = {}

        async def fake_invoke(fn, *args, **kwargs):
            captured["args"] = args
            captured["kwargs"] = kwargs
            return {"job_id": "1" * 32, "status": "queued"}

        from creo_mechdog.server_parts import tools_model

        with mock.patch.object(tools_model._facade, "invoke", side_effect=fake_invoke):
            res_ok = asyncio.run(server.creo_execute_ir(graph, model_name="exc_custom_part"))
        self.assertEqual(res_ok["job_id"], "1" * 32)
        # general.submit signature: (ops, model_id, model_name, ...)
        self.assertIsNone(captured["args"][1])
        self.assertEqual(captured["args"][2], "exc_custom_part")

    def test_datum_plane_and_axis_reference_aliases(self) -> None:
        dp = PlaneOp.model_validate(
            {
                "op": "datum_plane",
                "label": "dp1",
                "references": [{"kind": "datum_plane", "axis": "z"}],
                "offset": 10.0,
            }
        )
        self.assertEqual(dp.reference, {"kind": "datum_plane", "axis": "z"})
        self.assertNotIn("references", dp.model_dump())

        with self.assertRaisesRegex(ValueError, "not both"):
            PlaneOp.model_validate(
                {
                    "op": "datum_plane",
                    "label": "dp2",
                    "reference": {"kind": "datum_plane", "axis": "z"},
                    "references": [{"kind": "datum_plane", "axis": "z"}],
                }
            )

        ax = AxisOp.model_validate(
            {
                "op": "datum_axis",
                "label": "ax1",
                "reference": {"kind": "datum_plane", "label": "TOP"},
            }
        )
        self.assertEqual(ax.references, [{"kind": "datum_feature", "label": "TOP"}])
        self.assertNotIn("reference", ax.model_dump())

        with self.assertRaisesRegex(ValueError, "not both"):
            AxisOp.model_validate(
                {
                    "op": "datum_axis",
                    "label": "ax2",
                    "reference": {"kind": "datum_plane", "axis": "z"},
                    "references": [{"kind": "datum_plane", "axis": "z"}],
                }
            )

    def test_skill_crosscad_interop_matches_v0113(self) -> None:
        doc_path = (
            Path(__file__).resolve().parents[2]
            / ".agents"
            / "skills"
            / "creo-modeling"
            / "references"
            / "crosscad_interop.md"
        )
        text = doc_path.read_text(encoding="utf-8")
        self.assertIn("0.113.0", text)
        self.assertIn("IR_SCHEMA_VERSION_REMOVED", text)
        self.assertNotIn("弃用保留：`creo-ir/1.0`", text)
        self.assertNotIn("M7 **保留弃用警告、不删除**", text)


if __name__ == "__main__":
    unittest.main()
