"""Unit tests for tools/cleanup_local_artifacts.py."""

from __future__ import annotations

import datetime as dt
import importlib.util
import json
import pathlib
import sys
import tempfile
import unittest

_SCRIPT_PATH = pathlib.Path(__file__).resolve().parents[2] / "tools" / "cleanup_local_artifacts.py"
_SPEC = importlib.util.spec_from_file_location("cleanup_local_artifacts", _SCRIPT_PATH)
assert _SPEC and _SPEC.loader
cleanup_mod = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = cleanup_mod
_SPEC.loader.exec_module(cleanup_mod)


class CleanupLocalArtifactsTest(unittest.TestCase):
    def test_classify_model_name_protects_named_user_models(self):
        self.assertEqual(cleanup_mod.classify_model_name("ai_part_001338cad15b"), "ai_anonymous")
        self.assertEqual(cleanup_mod.classify_model_name("ai_asm_abcdef123456"), "ai_anonymous")
        self.assertEqual(cleanup_mod.classify_model_name("test_flange_outside"), "explicit_test")
        self.assertEqual(cleanup_mod.classify_model_name("bug246_repro_wall"), "explicit_test")
        self.assertEqual(cleanup_mod.classify_model_name("flange_live"), "explicit_test")
        self.assertEqual(cleanup_mod.classify_model_name("frigate"), "protected_named")
        self.assertEqual(cleanup_mod.classify_model_name("hexapod_final_asm"), "protected_named")
        self.assertEqual(cleanup_mod.classify_model_name(""), "protected_named")

    def test_build_cleanup_preserves_runtime_binaries_and_selects_temp_dirs(self):
        with tempfile.TemporaryDirectory() as tmp:
            build = pathlib.Path(tmp) / "build"
            build.mkdir()
            (build / "creo_worker.exe").write_bytes(b"exe")
            (build / "creo_blend_loader.dll").write_bytes(b"dll")
            (build / "worker.obj").write_bytes(b"obj")
            (build / "constants.json").write_text("{}", encoding="utf-8")
            (build / "unit_test_report.json").write_text("{}", encoding="utf-8")
            (build / "dev049_t04").mkdir()
            (build / "dev049_t04" / "a.bin").write_bytes(b"1234")
            (build / "surface_quality_core_test").mkdir()
            (build / "release-0.61.0").mkdir()
            (build / "feat020-mcp.json").write_text("{}", encoding="utf-8")

            entries = cleanup_mod.find_cleanable_build_entries(build)
            names = [e.name for e in entries]
            self.assertEqual(
                names,
                [
                    "dev049_t04",
                    "feat020-mcp.json",
                    "release-0.61.0",
                    "surface_quality_core_test",
                ],
            )

    def test_models_audit_and_apply_never_delete_protected_or_whitelisted_models(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            models = root / "models"
            models.mkdir()
            now = dt.datetime.now(dt.timezone.utc)
            old_ts = (now - dt.timedelta(days=20)).isoformat()
            new_ts = (now - dt.timedelta(hours=2)).isoformat()

            def _mk_model(mid: str, name: str, created: str):
                d = models / mid
                d.mkdir()
                (d / "model.json").write_text(
                    json.dumps({"model_id": mid, "model_name": name, "created_at": created}),
                    encoding="utf-8",
                )
                (d / "payload.bin").write_bytes(b"x" * 100)

            _mk_model("m_user", "frigate", old_ts)
            _mk_model("m_test_old", "bug246_flange", old_ts)
            _mk_model("m_test_keep", "test_keep_me", old_ts)
            _mk_model("m_anon_new", "ai_part_001338cad15b", new_ts)

            audited = cleanup_mod.audit_models(
                models,
                protect_patterns=("*keep_me*",),
                now=now,
            )
            by_id = {e.model_id: e for e in audited}
            self.assertTrue(by_id["m_user"].protected)
            self.assertFalse(by_id["m_test_old"].protected)
            self.assertTrue(by_id["m_test_keep"].protected)
            self.assertFalse(by_id["m_anon_new"].protected)

            selected = cleanup_mod.select_cleanable_models(audited, older_than_days=5.0)
            self.assertEqual([e.model_id for e in selected], ["m_test_old"])

            # Dry-run deletes nothing
            rc = cleanup_mod.main(
                [
                    "--root",
                    str(root),
                    "--clean-models",
                    "--protect",
                    "*keep_me*",
                    "--older-than-days",
                    "5",
                ]
            )
            self.assertEqual(rc, 0)
            self.assertTrue((models / "m_test_old").exists())

            # Apply deletes only unprotected old test model
            rc = cleanup_mod.main(
                [
                    "--root",
                    str(root),
                    "--clean-models",
                    "--protect",
                    "*keep_me*",
                    "--older-than-days",
                    "5",
                    "--apply",
                ]
            )
            self.assertEqual(rc, 0)
            self.assertFalse((models / "m_test_old").exists())
            self.assertTrue((models / "m_user").exists())
            self.assertTrue((models / "m_test_keep").exists())
            self.assertTrue((models / "m_anon_new").exists())


if __name__ == "__main__":
    unittest.main()
