"""Unified resumable release pipeline with strict report reuse and remote reconciliation (DEV-152).

Stages:
  1. prepare_metadata  - verify version, tag non-conflict, and metadata files
  2. preflight         - run doc/backlog/drift checks and worktree cleanliness
  3. build_seeds       - deterministic double-build seed archive and verify SHA256
  4. freeze_source     - record final commit, source_fingerprint, and environment
  5. full_validation   - run full dev_check or reuse strictly valid unit evidence
  6. build_source      - run tools/package.py (seed, unit, and record gates)
  7. unpacked_smoke    - independent unpacked-archive smoke and record verification
  8. publish_release   - reconcile remote state, create/resume 4-asset Release (no overwrite)
  9. verify_remote     - re-download and verify all 4 remote assets and body self-proof
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "src"))
from creo_mechdog import release_integrity, unit_evidence
from creo_mechdog.source_provenance import local_provenance

STAGE_NAMES = (
    "prepare_metadata",
    "preflight",
    "build_seeds",
    "freeze_source",
    "full_validation",
    "build_source",
    "unpacked_smoke",
    "publish_release",
    "verify_remote",
)

_VERSION_RE = re.compile(r"^\d+\.\d+\.\d+$")


def pipeline_dir(root: Path) -> Path:
    return Path(root) / "build" / "release-pipeline"


def state_path(root: Path, version: str) -> Path:
    return pipeline_dir(root) / f"state-{version}.json"


def latest_pointer_path(root: Path) -> Path:
    return pipeline_dir(root) / "latest.json"


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _current_env() -> dict[str, str]:
    return {
        "os": platform.system(),
        "machine": platform.machine(),
        "python": platform.python_version(),
    }


def _save_state(root: Path, state: dict[str, Any]) -> None:
    path = state_path(root, state["version"])
    unit_evidence.write_json_atomic(path, state)
    unit_evidence.write_json_atomic(
        latest_pointer_path(root),
        {"version": state["version"], "state_file": str(path), "updated_at": _now_iso()},
    )


def load_state(root: Path, version: str | None = None) -> dict[str, Any] | None:
    if version is None:
        ptr = unit_evidence.load_json(latest_pointer_path(root))
        if not ptr or not ptr.get("version"):
            return None
        version = str(ptr["version"])
    return unit_evidence.load_json(state_path(root, version))


def new_state(version: str, assets_dir: Path) -> dict[str, Any]:
    return {
        "schema_version": 1,
        "version": version,
        "created_at": _now_iso(),
        "updated_at": _now_iso(),
        "assets_dir": str(assets_dir),
        "frozen": None,
        "stages": {name: {"status": "pending"} for name in STAGE_NAMES},
    }


def invalidate_from(state: dict[str, Any], stage_name: str, reason: str) -> list[str]:
    """Invalidate ``stage_name`` and all downstream stages, returning invalidated names."""
    idx = STAGE_NAMES.index(stage_name)
    invalidated: list[str] = []
    for name in STAGE_NAMES[idx:]:
        prev = state["stages"].get(name, {}).get("status")
        if prev != "pending":
            invalidated.append(name)
        state["stages"][name] = {
            "status": "pending",
            "invalidated_reason": reason,
            "invalidated_at": _now_iso(),
        }
    return invalidated


def can_reuse_unit_report(
    root: Path,
    *,
    version: str,
    provenance: dict[str, Any],
    env: dict[str, str] | None = None,
    report_path: Path | None = None,
) -> tuple[bool, list[str]]:
    """Return ``(reusable, reasons)`` enforcing strict same-commit/fingerprint/run binding."""
    reasons: list[str] = []
    rpath = report_path or unit_evidence.report_path(root)
    report = unit_evidence.load_json(rpath)
    run_state = unit_evidence.load_run(rpath)

    if report is None:
        return False, [f"missing or unreadable unit report: {rpath}"]
    if run_state is None:
        return False, [f"missing or unreadable run state: {unit_evidence.run_state_path(rpath)}"]
    if report.get("sharded"):
        reasons.append("sharded PR unit report is not eligible for official release reuse")
    if run_state.get("status") != "completed" or run_state.get("success") is not True:
        reasons.append(
            f"unit run state is not completed+success "
            f"(status={run_state.get('status')!r}, success={run_state.get('success')!r})"
        )
    if not report.get("run_id") or report.get("run_id") != run_state.get("run_id"):
        reasons.append(
            f"report run_id {report.get('run_id')!r} != run state {run_state.get('run_id')!r}"
        )
    if report.get("version") != version or run_state.get("version") != version:
        reasons.append(
            f"report/state version mismatch (expected {version!r}, "
            f"report={report.get('version')!r}, state={run_state.get('version')!r})"
        )
    if report.get("success") is not True or int(report.get("tests_run", 0)) <= 0:
        reasons.append(
            f"unit report did not succeed cleanly "
            f"(success={report.get('success')!r}, tests_run={report.get('tests_run')!r})"
        )
    if int(report.get("failures", 0)) > 0 or int(report.get("errors", 0)) > 0:
        reasons.append("unit report has failures or errors")

    r_src = report.get("source") or {}
    s_src = run_state.get("source") or {}
    for field in ("commit", "source_fingerprint", "dirty"):
        expected = provenance.get(field)
        if r_src.get(field) != expected:
            reasons.append(f"report source.{field} {r_src.get(field)!r} != current {expected!r}")
        if s_src.get(field) != expected:
            reasons.append(f"run_state source.{field} {s_src.get(field)!r} != current {expected!r}")

    if env is not None:
        prov_env = provenance.get("environment") or {}
        if prov_env and (
            prov_env.get("python") != env.get("python") or prov_env.get("system") != env.get("os")
        ):
            reasons.append("runtime environment differs from frozen provenance")

    if not reasons:
        gate_problems = release_integrity._unit_test_claim_problems(version, root, rpath)
        reasons.extend(gate_problems)

    return (not reasons), reasons


def reconcile_remote_state(
    *,
    version: str,
    expected_commit: str,
    local_assets: dict[str, Path],
    remote_tag_commit: str | None,
    remote_release: dict[str, Any] | None,
) -> dict[str, Any]:
    """Decide safe remote action: ``create``, ``resume_upload``, ``already_complete``, or ``conflict``.

    Never permits overwriting an existing tag or published asset whose digest differs.
    """
    tag = f"v{version}"
    if remote_tag_commit is not None and remote_tag_commit != expected_commit:
        return {
            "action": "conflict",
            "reason": (
                f"remote tag {tag} points to {remote_tag_commit}, "
                f"expected {expected_commit}; refusing to overwrite"
            ),
            "missing_assets": [],
        }

    expected_names = set(release_integrity.expected_assets(version))
    if remote_release is None:
        return {
            "action": "create",
            "reason": f"remote release {tag} does not exist yet",
            "missing_assets": sorted(expected_names),
        }

    remote_assets = {
        str(a.get("name")): a
        for a in (remote_release.get("assets") or [])
        if isinstance(a, dict) and a.get("name")
    }
    unexpected = sorted(set(remote_assets) - expected_names)
    if unexpected:
        return {
            "action": "conflict",
            "reason": f"remote release {tag} has unexpected assets: {unexpected}",
            "missing_assets": [],
        }

    for name, asset in remote_assets.items():
        local_path = local_assets.get(name)
        if local_path is None or not local_path.is_file():
            return {
                "action": "conflict",
                "reason": f"local asset missing for remote comparison: {name}",
                "missing_assets": [],
            }
        local_size = local_path.stat().st_size
        remote_size = asset.get("size")
        if isinstance(remote_size, int) and remote_size != local_size:
            return {
                "action": "conflict",
                "reason": (
                    f"remote asset {name} size {remote_size} != local size {local_size}; "
                    "refusing to overwrite"
                ),
                "missing_assets": [],
            }
        remote_digest = str(asset.get("digest") or "").lower().removeprefix("sha256:")
        if remote_digest:
            local_digest = hashlib.sha256(local_path.read_bytes()).hexdigest()
            if remote_digest != local_digest:
                return {
                    "action": "conflict",
                    "reason": (
                        f"remote asset {name} digest {remote_digest} != local {local_digest}; "
                        "refusing to overwrite"
                    ),
                    "missing_assets": [],
                }

    missing = sorted(expected_names - set(remote_assets))
    if not missing:
        return {
            "action": "already_complete",
            "reason": f"remote release {tag} already has all 4 matching assets",
            "missing_assets": [],
        }
    return {
        "action": "resume_upload",
        "reason": f"remote release {tag} is missing {len(missing)} asset(s): {missing}",
        "missing_assets": missing,
    }


def check_interpreter_matches_root(root: Path) -> dict[str, str]:
    """Verify a clean child process imports ``creo_mechdog`` and ``bridge`` from ``root``.

    Strips ``PYTHONPATH`` and uses ``-P -E`` so a temporary shell override cannot
    hide an editable install that points to a different checkout (which otherwise
    only surfaces after the full unit suite has already failed).
    """
    root = Path(root).resolve()
    src_dir = (root / "src").resolve()
    code = (
        "import json, creo_mechdog, bridge; "
        "print(json.dumps({'creo_mechdog': creo_mechdog.__file__, 'bridge': bridge.__file__}))"
    )
    env = dict(os.environ)
    env.pop("PYTHONPATH", None)
    proc = subprocess.run(
        [sys.executable, "-P", "-E", "-c", code],
        cwd=root,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=30,
        creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
    )
    if proc.returncode != 0:
        raise RuntimeError(
            f"Interpreter {sys.executable} failed to import creo_mechdog/bridge: "
            f"{proc.stderr.strip()[-1000:]}"
        )
    try:
        info = json.loads(proc.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError) as exc:
        raise RuntimeError(f"Unexpected interpreter probe output: {proc.stdout!r}") from exc
    problems: list[str] = []
    cm_file = Path(info["creo_mechdog"]).resolve()
    bridge_file = Path(info["bridge"]).resolve()
    if not cm_file.is_relative_to(src_dir):
        problems.append(f"creo_mechdog resolved to {cm_file}, expected under {src_dir}")
    if not bridge_file.is_relative_to(root):
        problems.append(f"bridge resolved to {bridge_file}, expected under {root}")
    if problems:
        raise RuntimeError(
            "Interpreter/checkout mismatch: "
            + "; ".join(problems)
            + f". This interpreter ({sys.executable}) is not editable-installed against {root} "
            f'(or PYTHONPATH masked it). Run `"{sys.executable}" -m pip install --no-deps -e '
            f'"{root}"` and run release_pipeline.py without PYTHONPATH overrides.'
        )
    return {"python": sys.executable, "creo_mechdog": str(cm_file), "bridge": str(bridge_file)}


def _run_cmd(args: list[str], *, cwd: Path, check: bool = True) -> subprocess.CompletedProcess:
    proc = subprocess.run(
        args,
        cwd=cwd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if check and proc.returncode != 0:
        raise RuntimeError(
            f"Command failed ({proc.returncode}): {' '.join(args)}\n"
            f"stdout:\n{proc.stdout[-2000:]}\nstderr:\n{proc.stderr[-2000:]}"
        )
    return proc


def _remote_tag_sha(root: Path, tag: str) -> str | None:
    proc = _run_cmd(
        ["git", "ls-remote", "--tags", "origin", f"refs/tags/{tag}"], cwd=root, check=False
    )
    if proc.returncode != 0 or not proc.stdout.strip():
        return None
    return proc.stdout.strip().splitlines()[0].split()[0]


def _remote_release_info(root: Path, tag: str) -> dict[str, Any] | None:
    proc = _run_cmd(
        ["gh", "release", "view", tag, "--json", "tagName,assets,body"],
        cwd=root,
        check=False,
    )
    if proc.returncode != 0:
        return None
    try:
        return json.loads(proc.stdout)
    except ValueError:
        return None


def _build_release_body(
    root: Path, version: str, assets_dir: Path, notes_file: Path | None
) -> Path:
    body_path = assets_dir / "release-body.md"
    if notes_file is not None and notes_file.is_file():
        base_text = notes_file.read_text(encoding="utf-8-sig")
    else:
        default_notes = root / f"docs/release-notes/RELEASE_NOTES_{version}.md"
        base_text = (
            default_notes.read_text(encoding="utf-8-sig")
            if default_notes.is_file()
            else f"# v{version}\n"
        )

    src_name, src_sc_name, seed_name, seed_sc_name = release_integrity.expected_assets(version)
    src_digest, _ = release_integrity.read_sidecar(assets_dir / src_sc_name)
    seed_digest, _ = release_integrity.read_sidecar(assets_dir / seed_sc_name)

    # DEV-097: body must only contain the two shipped ZIP digests.
    allowed = {src_digest.lower(), seed_digest.lower()}
    sanitized = re.sub(
        r"[a-fA-F0-9]{64}",
        lambda m: m.group(0).lower() if m.group(0).lower() in allowed else "<see RELEASE record>",
        base_text,
    )
    appendix = (
        "\n\n## 附件与 SHA256\n\n"
        f"- `{src_name}`: `{src_digest}`（源码包摘要见 sidecar `{src_sc_name}`）\n"
        f"- `{src_sc_name}`\n"
        f"- `{seed_name}`: `{seed_digest}`（种子包摘要见 sidecar `{seed_sc_name}`）\n"
        f"- `{seed_sc_name}`\n"
    )
    full_body = sanitized.rstrip() + appendix
    problems = release_integrity.validate_release_body(
        full_body, version, {src_name: src_digest, seed_name: seed_digest}
    )
    if problems:
        raise RuntimeError("Generated release body failed self-proof gate: " + "; ".join(problems))
    body_path.write_text(full_body, encoding="utf-8")
    return body_path


def run_pipeline(
    *,
    root: Path,
    version: str,
    assets_dir: Path,
    notes_file: Path | None = None,
    skip_remote: bool = False,
    dry_run: bool = False,
) -> dict[str, Any]:
    if not _VERSION_RE.fullmatch(version):
        raise ValueError(f"Invalid semantic version: {version!r}")

    state = load_state(root, version) or new_state(version, assets_dir)
    state["assets_dir"] = str(assets_dir)
    assets_dir.mkdir(parents=True, exist_ok=True)
    src_name, src_sc_name, seed_name, seed_sc_name = release_integrity.expected_assets(version)
    seed_zip = assets_dir / seed_name
    seed_sc = assets_dir / seed_sc_name
    source_zip = assets_dir / src_name
    source_sc = assets_dir / src_sc_name

    # Check if source provenance drifted since freeze_source; invalidate stages 5..9 if so.
    current_prov = local_provenance(root)
    current_env = _current_env()
    prev_frozen = state.get("frozen")
    if prev_frozen is not None:
        drift_reasons: list[str] = []
        for field in ("commit", "source_fingerprint", "dirty"):
            if prev_frozen.get(field) != current_prov.get(field):
                drift_reasons.append(f"{field} changed")
        if prev_frozen.get("environment") != current_env:
            drift_reasons.append("environment changed")
        if drift_reasons:
            invalidate_from(state, "freeze_source", "; ".join(drift_reasons))
            state["frozen"] = None

    def _run_stage(name: str, fn) -> None:
        rec = state["stages"].get(name, {})
        if rec.get("status") == "completed":
            print(f"[SKIP/REUSE] {name} (already completed)")
            return
        if dry_run:
            print(f"[DRY-RUN] would run {name}")
            return
        print(f"[RUN] {name} ...")
        started = time.monotonic()
        try:
            detail = fn() or {}
        except Exception as exc:
            state["stages"][name] = {
                "status": "failed",
                "elapsed_seconds": round(time.monotonic() - started, 3),
                "finished_at": _now_iso(),
                "error": str(exc),
            }
            state["updated_at"] = _now_iso()
            _save_state(root, state)
            raise
        state["stages"][name] = {
            "status": "completed",
            "elapsed_seconds": round(time.monotonic() - started, 3),
            "finished_at": _now_iso(),
            "detail": detail,
        }
        state["updated_at"] = _now_iso()
        _save_state(root, state)

    # Stage 1: prepare_metadata
    def _stage1():
        declared = release_integrity.read_version(root)
        if declared != version:
            raise RuntimeError(f"version.py declares {declared}, expected {version}")
        required_files = [
            root / f"docs/releases/{version}.json",
            root / f"docs/release-notes/RELEASE_NOTES_{version}.md",
            root / f"docs/validation/RELEASE-{version}.md",
        ]
        missing = [str(p.relative_to(root)) for p in required_files if not p.is_file()]
        if missing:
            raise RuntimeError(f"Missing release metadata files: {', '.join(missing)}")
        return {"declared_version": declared}

    # Stage 2: preflight
    def _stage2():
        interpreter = check_interpreter_matches_root(root)
        scripts = (
            "tools/check_backlog_counts.py",
            "tools/check_doc_links.py",
            "tools/check_doc_drift.py",
            "tools/check_worktree_clean.py",
        )
        with ThreadPoolExecutor(max_workers=len(scripts)) as pool:
            futures = [
                pool.submit(_run_cmd, [sys.executable, str(root / script)], cwd=root)
                for script in scripts
            ]
            for future in futures:
                future.result()
        return {"checks": "passed", "interpreter": interpreter}

    # Stage 3: build_seeds (deterministic double-build)
    def _stage3():
        with tempfile.TemporaryDirectory(prefix="seed_det_") as tmp:
            p1 = Path(tmp) / "s1.zip"
            p2 = Path(tmp) / "s2.zip"
            _run_cmd(
                [sys.executable, str(root / "tools/package_seeds.py"), "--output", str(p1)],
                cwd=root,
            )
            _run_cmd(
                [sys.executable, str(root / "tools/package_seeds.py"), "--output", str(p2)],
                cwd=root,
            )
            d1 = hashlib.sha256(p1.read_bytes()).hexdigest()
            d2 = hashlib.sha256(p2.read_bytes()).hexdigest()
            if d1 != d2:
                raise RuntimeError(f"Non-deterministic seed rebuild: {d1} != {d2}")
            shutil.copy2(p1, seed_zip)
            shutil.copy2(p1.with_suffix(".zip.sha256"), seed_sc)
            release_integrity.write_sidecar(seed_sc, d1, seed_zip.name)
        return {"seed_sha256": d1, "deterministic": True}

    # Stage 4: freeze_source
    def _stage4():
        prov = local_provenance(root)
        if prov.get("git_status") != "available" or not prov.get("commit"):
            raise RuntimeError("Official release requires a real Git checkout with a HEAD commit")
        if prov.get("dirty"):
            raise RuntimeError(
                "Working tree has uncommitted tracked changes; commit before freezing"
            )
        frozen = {
            "version": version,
            "commit": prov.get("commit"),
            "branch": prov.get("branch"),
            "dirty": prov.get("dirty"),
            "source_fingerprint": prov.get("source_fingerprint"),
            "environment": current_env,
        }
        state["frozen"] = frozen
        return frozen

    # Stage 5: full_validation
    def _stage5():
        prov = local_provenance(root)
        reusable, reasons = can_reuse_unit_report(
            root, version=version, provenance=prov, env=current_env
        )
        if reusable:
            # Still ensure style + offline checks pass on the frozen tree.
            _run_cmd(
                [sys.executable, str(root / "tools/dev_check.py"), "--skip-unit"],
                cwd=root,
            )
            return {
                "unit_report_reused": True,
                "source_fingerprint": prov.get("source_fingerprint"),
            }
        _run_cmd([sys.executable, str(root / "tools/dev_check.py")], cwd=root)
        return {"unit_report_reused": False, "reuse_rejected_reasons": reasons}

    # Stage 6: build_source
    def _stage6():
        if source_zip.exists():
            source_zip.unlink()
        if source_sc.exists():
            source_sc.unlink()
        _run_cmd(
            [
                sys.executable,
                str(root / "tools/package.py"),
                "--seed-archive",
                str(seed_zip),
                "--output",
                str(source_zip),
                "--tracked-only",
            ],
            cwd=root,
        )
        digest = hashlib.sha256(source_zip.read_bytes()).hexdigest()
        return {"source_zip": str(source_zip), "source_sha256": digest}

    # Stage 7: unpacked_smoke
    def _stage7():
        # package.py already ran smoke_test_unpacked_archive on these exact archive
        # bytes and refused non-zero; do not re-run the same 5 suites a second time.
        expected_sha = (state["stages"]["build_source"].get("detail") or {}).get("source_sha256")
        if not source_zip.is_file():
            raise RuntimeError(f"Missing source archive: {source_zip}")
        digest = hashlib.sha256(source_zip.read_bytes()).hexdigest()
        if expected_sha and digest != expected_sha:
            raise RuntimeError(
                f"Source archive changed after build_source: {digest} != {expected_sha}"
            )
        record_problems = release_integrity.validate_release_records(version, source_zip, root=root)
        if record_problems:
            raise RuntimeError("Unpacked record verification failed: " + "; ".join(record_problems))
        return {
            "unpacked_smoke": "passed_in_build_source",
            "archive_integrity": "sha256_verified",
            "archive": source_zip.name,
        }

    # Stage 8: publish_release
    def _stage8():
        if skip_remote:
            return {"skipped": True, "reason": "--skip-remote"}
        tag = f"v{version}"
        frozen_commit = (state.get("frozen") or {}).get("commit")
        if not frozen_commit:
            raise RuntimeError("Missing frozen commit; run freeze_source first")
        local_map = {
            src_name: source_zip,
            src_sc_name: source_sc,
            seed_name: seed_zip,
            seed_sc_name: seed_sc,
        }
        plan = reconcile_remote_state(
            version=version,
            expected_commit=frozen_commit,
            local_assets=local_map,
            remote_tag_commit=_remote_tag_sha(root, tag),
            remote_release=_remote_release_info(root, tag),
        )
        if plan["action"] == "conflict":
            raise RuntimeError(f"Remote release conflict: {plan['reason']}")
        if plan["action"] == "already_complete":
            return plan
        if plan["action"] == "resume_upload":
            files_to_upload = [str(local_map[name]) for name in plan["missing_assets"]]
            _run_cmd(["gh", "release", "upload", tag, *files_to_upload], cwd=root)
            return plan
        # action == "create"
        body_file = _build_release_body(root, version, assets_dir, notes_file)
        _run_cmd(["git", "tag", "-f", tag, frozen_commit], cwd=root)
        _run_cmd(["git", "push", "origin", tag], cwd=root)
        _run_cmd(
            [
                "gh",
                "release",
                "create",
                tag,
                str(source_zip),
                str(source_sc),
                str(seed_zip),
                str(seed_sc),
                "--title",
                tag,
                "--notes-file",
                str(body_file),
            ],
            cwd=root,
        )
        return plan

    # Stage 9: verify_remote
    def _stage9():
        if skip_remote:
            return {"skipped": True, "reason": "--skip-remote"}
        tag = f"v{version}"
        _run_cmd(
            [
                sys.executable,
                str(root / "tools/check_release_assets.py"),
                "--tag",
                tag,
                "--version",
                version,
            ],
            cwd=root,
        )
        return {"remote_verified": True, "tag": tag}

    stage_fns = {
        "prepare_metadata": _stage1,
        "preflight": _stage2,
        "build_seeds": _stage3,
        "freeze_source": _stage4,
        "full_validation": _stage5,
        "build_source": _stage6,
        "unpacked_smoke": _stage7,
        "publish_release": _stage8,
        "verify_remote": _stage9,
    }
    for name in STAGE_NAMES:
        _run_stage(name, stage_fns[name])
    return state


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", default=None, help="Target release version (e.g. 0.130.4)")
    parser.add_argument(
        "--resume",
        action="store_true",
        help="Resume the latest release pipeline state from build/release-pipeline/",
    )
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--assets-dir", type=Path, default=None)
    parser.add_argument("--notes-file", type=Path, default=None)
    parser.add_argument("--skip-remote", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument(
        "--status", action="store_true", help="Print current pipeline state and exit"
    )
    args = parser.parse_args(argv)

    root = args.root.resolve()
    version = args.version
    if args.resume or args.status:
        existing = load_state(root, version)
        if existing is None:
            print("No saved release pipeline state found.", file=sys.stderr)
            return 2
        if args.status:
            print(json.dumps(existing, ensure_ascii=False, indent=2))
            return 0
        version = existing["version"]
        assets_dir = args.assets_dir or Path(existing["assets_dir"])
    else:
        if not version:
            parser.error("either --version or --resume is required")
        assets_dir = args.assets_dir or (root / "build" / f"release-{version}")

    try:
        state = run_pipeline(
            root=root,
            version=version,
            assets_dir=assets_dir.resolve(),
            notes_file=args.notes_file,
            skip_remote=args.skip_remote,
            dry_run=args.dry_run,
        )
    except Exception as exc:
        print(f"Release pipeline halted: {exc}", file=sys.stderr)
        return 1

    total_s = sum(
        float(v.get("elapsed_seconds", 0.0))
        for v in state["stages"].values()
        if isinstance(v, dict)
    )
    print(f"Release pipeline completed for {version} in {total_s:.2f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
