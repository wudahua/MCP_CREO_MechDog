"""Unit tests for the locked CrossCAD-IR v1.4.6 package verify & DOF audit gates."""

from __future__ import annotations

import hashlib
import json
import tempfile
import unittest
from pathlib import Path

import crosscad_ir


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _write_json(path: Path, payload: dict) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return _sha256_file(path)


def _minimal_part_ir() -> dict:
    return {
        "schema_version": "crosscad-ir/1.2",
        "profile_version": "1.2.0",
        "document_type": "part",
        "source_cad": "creo",
        "units": "meters",
        "extrude_direction_basis": "sketch_frame",
        "require_sketch_frame": True,
        "nodes": [
            {
                "id": "sk1",
                "type": "sketch",
                "ref": {"datum": "front", "offset": 0.0},
                "frame": {
                    "origin": [0.0, 0.0, 0.0],
                    "xdir": [1.0, 0.0, 0.0],
                    "ydir": [0.0, 1.0, 0.0],
                },
                "profile": [
                    {"kind": "line", "x1": -0.01, "y1": -0.01, "x2": 0.01, "y2": -0.01},
                    {"kind": "line", "x1": 0.01, "y1": -0.01, "x2": 0.01, "y2": 0.01},
                    {"kind": "line", "x1": 0.01, "y1": 0.01, "x2": -0.01, "y2": 0.01},
                    {"kind": "line", "x1": -0.01, "y1": 0.01, "x2": -0.01, "y2": -0.01},
                ],
            },
            {
                "id": "ex1",
                "type": "extrude",
                "sketch": "sk1",
                "operation": "boss",
                "end": "blind",
                "depth": 0.02,
                "reversed": False,
            },
        ],
    }


def _minimal_assembly_ir(*, include_mates: bool) -> dict:
    nodes: list[dict] = [
        {
            "id": "n1",
            "type": "component",
            "transform": [1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0],
            "fixed": True,
            "source": {"path": "parts/base.ir.json"},
            "rotation_order": "row_major",
        },
        {
            "id": "n2",
            "type": "component",
            "transform": [1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.02, 1.0],
            "fixed": False,
            "source": {"path": "parts/pin.ir.json"},
            "rotation_order": "row_major",
        },
    ]
    if include_mates:
        nodes.extend(
            [
                {
                    "id": "mate_lock_1",
                    "type": "mate",
                    "mate_type": "lock",
                    "sides": [{"component": "n1", "kind": "component"}],
                },
                {
                    "id": "mate_concentric_2",
                    "type": "mate",
                    "mate_type": "concentric",
                    "sides": [
                        {
                            "component": "n1",
                            "kind": "axis",
                            "anchor": {
                                "kind": "cylinder",
                                "near": [0.0, 0.0, 0.01],
                                "dir": [0.0, 0.0, 1.0],
                                "radius": 0.007,
                            },
                        },
                        {
                            "component": "n2",
                            "kind": "axis",
                            "anchor": {
                                "kind": "cylinder",
                                "near": [0.0, 0.0, 0.02],
                                "dir": [0.0, 0.0, 1.0],
                                "radius": 0.007,
                            },
                        },
                    ],
                },
                {
                    "id": "mate_coincident_3",
                    "type": "mate",
                    "mate_type": "coincident",
                    "sides": [
                        {
                            "component": "n1",
                            "kind": "face",
                            "anchor": {
                                "kind": "plane",
                                "near": [0.0, 0.0, 0.02],
                                "dir": [0.0, 0.0, 1.0],
                            },
                        },
                        {
                            "component": "n2",
                            "kind": "face",
                            "anchor": {
                                "kind": "plane",
                                "near": [0.0, -0.001, 0.0],
                                "dir": [0.0, 0.0, -1.0],
                            },
                        },
                    ],
                    "alignment": "anti_aligned",
                },
            ]
        )
    return {
        "schema_version": "crosscad-ir/1.2",
        "profile_version": "1.2.0",
        "document_type": "assembly",
        "source_cad": "creo",
        "units": "meters",
        "extrude_direction_basis": "sketch_frame",
        "nodes": nodes,
    }


def _build_assembly_package(root: Path, *, include_mates: bool) -> Path:
    base_sha = _write_json(root / "parts/base.ir.json", _minimal_part_ir())
    pin_sha = _write_json(root / "parts/pin.ir.json", _minimal_part_ir())
    asm_ir = _minimal_assembly_ir(include_mates=include_mates)
    asm_sha = _write_json(root / "assemblies/asm.ir.json", asm_ir)
    bl_sha = _write_json(
        root / "baseline.json",
        {
            "volume_m3": 8.0e-6,
            "surface_area_m2": 2.4e-3,
            "bounding_box_m": [[-0.01, -0.01, 0.0], [0.01, 0.01, 0.02]],
        },
    )
    mate_count = sum(1 for n in asm_ir["nodes"] if n["type"] == "mate")
    _write_json(
        root / "manifest.json",
        {
            "package_version": "crosscad-package/1",
            "package_schema": "crosscad-package/1",
            "kind": "assembly",
            "schema_version": "crosscad-ir/1.2",
            "source_cad": "creo",
            "entry": "assemblies/asm.ir.json",
            "entry_sha256": asm_sha,
            "assemblies": [{"path": "assemblies/asm.ir.json", "sha256": asm_sha}],
            "parts": [
                {"path": "parts/base.ir.json", "sha256": base_sha},
                {"path": "parts/pin.ir.json", "sha256": pin_sha},
            ],
            "baseline_file": "baseline.json",
            "baseline_sha256": bl_sha,
            "component_count": 2,
            "mate_count": mate_count,
            "gaps": [],
        },
    )
    return root


class TestCrossCadV146PackageGate(unittest.TestCase):
    def test_locked_version_is_146(self) -> None:
        self.assertEqual(crosscad_ir.__version__, "1.5.1")

    def test_verify_package_and_dof_audit_pass(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            pkg_dir = _build_assembly_package(Path(tmp) / "asm_ok", include_mates=True)
            pkg_report = crosscad_ir.verify_package(
                pkg_dir,
                strict_export=True,
                strict_intent=True,
                strict_fields=True,
                check_dof=True,
            )
            self.assertTrue(pkg_report.ok, msg=f"errors={pkg_report.errors}")
            self.assertEqual(pkg_report.errors, [])

            dof_report = crosscad_ir.audit_assembly_dof(pkg_dir)
            self.assertTrue(dof_report.ok, msg=f"dof={dof_report}")
            self.assertEqual(dof_report.coupled_mechanism_dof, 0)
            self.assertEqual(dof_report.isolated_axial_spin_dof, 1)

    def test_verify_package_rejects_sha256_mismatch(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            pkg_dir = _build_assembly_package(Path(tmp) / "asm_tampered", include_mates=True)
            part_path = pkg_dir / "parts/base.ir.json"
            data = json.loads(part_path.read_text(encoding="utf-8"))
            data["nodes"][1]["depth"] = 0.03
            part_path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")

            report = crosscad_ir.verify_package(
                pkg_dir,
                strict_export=True,
                strict_intent=True,
                strict_fields=True,
                check_dof=True,
            )
            self.assertFalse(report.ok)
            codes = {err["code"] for err in report.errors}
            self.assertIn("PACKAGE_SHA256_MISMATCH", codes)

    def test_dof_audit_reports_free_mechanism_without_mates(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            pkg_dir = _build_assembly_package(Path(tmp) / "asm_unmated", include_mates=False)
            dof_report = crosscad_ir.audit_assembly_dof(pkg_dir)
            self.assertGreater(dof_report.system_dof, 0)
            self.assertIn("n2", dof_report.floating_components)


if __name__ == "__main__":
    unittest.main()
