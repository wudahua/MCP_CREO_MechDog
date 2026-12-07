"""Channel-health, worker-identity and host-release observations (DEV-119).

Extracted from ``bridge.py``. Everything that a test may replace on the
``creo_mechdog.bridge`` module — ``read_json``, ``write_json``, ``now``,
``channel_health``, ``worker_build_identity``, ``_parse_worker_build_info``,
``native_environment``, ``record_channel_health`` and the identity cache — is
resolved through ``runtime.module`` per call, never captured at import time.
"""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
from datetime import datetime

from creo_mechdog.bridge_runtime import BridgeRuntime

_WORKER_IDENTITY_CACHE: dict[tuple[str, int, int, str], dict] = {}
_SOURCE_DIGEST = re.compile(r"[0-9a-f]{64}\Z")

# Failure-only fields that must never survive a transition to a verified
# identity, so a healed build does not keep advertising an old exit code.
_IDENTITY_FAILURE_FIELDS = ("worker_exit_code", "message", "budget_seconds")


def channel_health(runtime: BridgeRuntime) -> dict:
    try:
        return runtime.module.read_json(runtime.root / "build/toolkit_health.json")
    except (OSError, ValueError):
        return {}


def connection_failure_invalidates(health: dict, verified_at: str | None) -> bool:
    """An older probe may finish writing its failure after a later successful check."""
    if health.get("connected") is not False:
        return False
    observed_at = health.get("observation_started_at") or health.get("checked_at")
    try:
        return datetime.fromisoformat(observed_at) >= datetime.fromisoformat(verified_at)
    except (TypeError, ValueError):
        # Without comparable timestamps the earlier readiness cannot be confirmed.
        return True


def channel_failure_source(health: dict) -> str:
    """Name the observation that revoked readiness so a refusal can be attributed."""
    parts = [f"connection_state={health.get('connection_state')}"]
    observed_at = health.get("observation_started_at") or health.get("checked_at")
    if observed_at:
        parts.append(f"observed_at={observed_at}")
    if health.get("job_id"):
        parts.append(f"job_id={health['job_id']}")
    if health.get("toolkit_code") is not None:
        parts.append(f"toolkit_code={health.get('toolkit_code')}")
    return f"failure source: {', '.join(parts)}"


def record_channel_health(
    runtime: BridgeRuntime, connected: bool, *, observed_at: str | None = None, **fields
) -> dict:
    """Write one channel observation.

    ``checked_at`` is when this record was written. ``observation_started_at`` is
    when the observation was made: the moment a probe launched its worker or the
    job that reported the outcome finished. Startup readiness compares the latter
    with its own ``verified_at``, so an observation that began before a successful
    verification cannot invalidate it just because it was written afterwards
    (BUG-204: an old failure arriving late).
    """
    module = runtime.module
    path = runtime.root / "build/toolkit_health.json"
    value = {"connected": connected, "checked_at": module.now(), **fields}
    if observed_at:
        value["observation_started_at"] = observed_at
    try:
        previous = module.read_json(path)
    except (OSError, ValueError):
        previous = {}
    if isinstance(previous, dict):
        # A probe rewrites the channel status. The observations these writers keep
        # are keyed by worker SHA and own their own records, so a status refresh
        # must not erase them.
        for key in ("surface_loft_runtime", "host_release", "callback_runtime"):
            if key not in value and isinstance(previous.get(key), dict):
                value[key] = previous[key]
    (runtime.root / "build").mkdir(exist_ok=True)
    module.write_json(path, value)
    return value


def _parse_worker_build_info(
    runtime: BridgeRuntime, payload: object, worker_sha256: str
) -> dict | None:
    """Validate the executor's own build-info projection (H13)."""
    if not isinstance(payload, dict) or payload.get("identity_schema") != 1:
        return None
    digest = payload.get("source_digest")
    features = payload.get("features")
    if not isinstance(digest, str) or not runtime.module._SOURCE_DIGEST.fullmatch(digest):
        return None
    loft = features.get("surface_loft") if isinstance(features, dict) else None
    if not isinstance(loft, dict) or not isinstance(loft.get("available"), bool):
        return None
    requirements = loft.get("sdk_requirements")
    missing = loft.get("missing_sdk_requirements")
    projected = {
        "surface_loft": {
            "available": loft["available"],
            "state": loft.get("state"),
            "sdk_requirements": (
                list(requirements) if isinstance(requirements, list) else ["Probbl.h"]
            ),
            "missing_sdk_requirements": (list(missing) if isinstance(missing, list) else []),
        }
    }
    # BUG-120/D1: the resident panel route is a separate backend and its own
    # declaration. A worker that predates it simply omits the key, which admission
    # reads as "not declared" rather than as a supported route.
    panel = features.get("surface_loft_panel")
    if isinstance(panel, dict) and isinstance(panel.get("available"), bool):
        projected["surface_loft_panel"] = {
            "available": panel["available"],
            "state": panel.get("state"),
            "sdk_requirements": (
                list(panel["sdk_requirements"])
                if isinstance(panel.get("sdk_requirements"), list)
                else []
            ),
            "missing_sdk_requirements": (
                list(panel["missing_sdk_requirements"])
                if isinstance(panel.get("missing_sdk_requirements"), list)
                else []
            ),
        }
    return {
        "identity_status": "verified",
        "identity_schema": payload["identity_schema"],
        "source_digest": digest,
        "worker_sha256": worker_sha256,
        "identity_source": "worker_self_report",
        "features": projected,
    }


def _env_fingerprint(env: object) -> str:
    """Stable short hash of the probe environment for attribution (BUG-139)."""
    if not isinstance(env, dict):
        env = {}
    material = json.dumps({key: env.get(key) for key in sorted(env)}, sort_keys=True, default=str)
    return hashlib.sha256(material.encode("utf-8")).hexdigest()[:16]


def worker_build_identity(runtime: BridgeRuntime, *, refresh: bool = False) -> dict:
    """Read build facts from the built executor itself; never infer its SDK.

    The probe reads only compile-time constants embedded in ``creo_worker.exe``.
    It does not connect to Creo, call Toolkit or inspect this machine's SDK
    headers, so a stale worker or a worker built against another SDK generation
    cannot be mistaken for the current Python environment. A missing or
    unverifiable identity stays explicit; callers must not turn it into an
    availability claim.

    BUG-139: every observation carries ``observed_at`` and ``env_fingerprint``
    so a cached failure can be attributed to the machine/environment that
    produced it. The cache key includes the environment fingerprint, so fixing a
    broken PATH/Creo environment invalidates a stale ``invalid_build_info`` and
    re-probes. A verified identity never carries stale failure fields.
    """
    module = runtime.module
    exe = runtime.root / "build/creo_worker.exe"
    observed_at = module.now()
    try:
        env = module.native_environment()
    except (OSError, ValueError, KeyError):
        env = None
    env_fingerprint = module._env_fingerprint(env)
    try:
        info = exe.stat()
    except OSError:
        return {
            "identity_status": "worker_missing",
            "identity_source": "worker_self_report",
            "observed_at": observed_at,
            "env_fingerprint": env_fingerprint,
        }
    key = (str(exe), info.st_mtime_ns, info.st_size, env_fingerprint)
    cache = module._WORKER_IDENTITY_CACHE
    if not refresh and key in cache:
        return dict(cache[key])
    try:
        result = subprocess.run(
            [str(exe), "build-info"],
            cwd=runtime.root / "build",
            env=env,
            capture_output=True,
            timeout=15,
            creationflags=runtime.hidden_flags,
        )
    except subprocess.TimeoutExpired:
        identity = {
            "identity_status": "probe_timeout",
            "identity_source": "worker_self_report",
            "budget_seconds": 15,
        }
    except OSError as exc:
        identity = {
            "identity_status": "probe_failed",
            "identity_source": "worker_self_report",
            "message": str(exc),
        }
    else:
        try:
            payload = json.loads(result.stdout.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            payload = None
        parsed = module._parse_worker_build_info(
            payload, hashlib.sha256(exe.read_bytes()).hexdigest()
        )
        if result.returncode != 0 or parsed is None:
            identity = {
                "identity_status": "invalid_build_info",
                "identity_source": "worker_self_report",
                "worker_exit_code": result.returncode,
            }
        else:
            identity = parsed
    identity["observed_at"] = observed_at
    identity["env_fingerprint"] = env_fingerprint
    if identity.get("identity_status") == "verified":
        for stale_key in module._IDENTITY_FAILURE_FIELDS:
            identity.pop(stale_key, None)
    cache[key] = identity
    return dict(identity)


def record_surface_loft_runtime(runtime: BridgeRuntime, manifest: dict) -> None:
    """Persist the last kernel-completion observation from a job receipt.

    BUG-120 published this record; BUG-122 lets admission read it, but only the
    measured signature (same worker SHA, create_code=0, extract_code=-18) refuses a
    later request, so a transient rollback or another executor's record cannot lock
    the route. The record is keyed by worker SHA and a new build clears it.
    """
    module = runtime.module
    try:
        result = manifest.get("result")
        operations = result.get("operations") if isinstance(result, dict) else None
        if not isinstance(operations, list):
            return
        record = next(
            (
                entry
                for entry in operations
                if isinstance(entry, dict)
                and entry.get("op") == "surface_loft"
                and entry.get("kernel_completion") in ("supported", "unsupported")
            ),
            None,
        )
        if record is None:
            return
        identity = module.worker_build_identity()
        worker_sha = identity.get("worker_sha256")
        if not worker_sha:
            return
        evidence = record.get("kernel_evidence")
        path = runtime.root / "build/toolkit_health.json"
        try:
            health = module.read_json(path)
        except (OSError, ValueError):
            health = {}
        if not isinstance(health, dict):
            health = {}
        health["surface_loft_runtime"] = {
            "kernel_completion": record["kernel_completion"],
            "worker_sha256": worker_sha,
            "release_numeric": (
                evidence.get("release_numeric") if isinstance(evidence, dict) else None
            ),
            "job_id": manifest.get("job_id"),
            "observed_at": module.now(),
            "evidence": evidence if isinstance(evidence, dict) else None,
        }
        (runtime.root / "build").mkdir(exist_ok=True)
        module.write_json(path, health)
    except Exception:
        # A disclosure record must never change the task's terminal outcome.
        return


def surface_loft_runtime_observation(runtime: BridgeRuntime, identity: dict) -> dict:
    """The kernel-completion observation that belongs to ``identity``."""
    health = runtime.module.channel_health()
    observed = health.get("surface_loft_runtime") if isinstance(health, dict) else None
    worker_sha = identity.get("worker_sha256") if isinstance(identity, dict) else None
    if not isinstance(observed, dict) or not worker_sha:
        return {"kernel_completion": "unknown"}
    if observed.get("worker_sha256") != worker_sha:
        return {"kernel_completion": "unknown"}
    return observed


def record_host_release(runtime: BridgeRuntime, manifest: dict) -> None:
    """Persist the Creo release a completed native job ran on.

    A certified panel profile is bound to one Creo release, and admission must
    decide before a job exists — before this process may ask Creo anything. The
    only verified host fact a request can carry is one a connected job already
    reported, so keep it keyed by the worker SHA that produced it. A worker
    rebuild invalidates the record rather than lending it a new build.
    """
    module = runtime.module
    try:
        result = manifest.get("result")
        if not isinstance(result, dict):
            return
        release = result.get("creo_release_numeric")
        if type(release) is not int:
            return
        if result.get("creo_release_query_code") not in (0, None):
            return
        identity = module.worker_build_identity()
        worker_sha = identity.get("worker_sha256")
        if not worker_sha:
            return
        path = runtime.root / "build/toolkit_health.json"
        try:
            health = module.read_json(path)
        except (OSError, ValueError):
            health = {}
        if not isinstance(health, dict):
            health = {}
        health["host_release"] = {
            "worker_sha256": worker_sha,
            "release_numeric": release,
            "job_id": manifest.get("job_id"),
            "observed_at": module.now(),
        }
        (runtime.root / "build").mkdir(exist_ok=True)
        module.write_json(path, health)
    except Exception:
        # A disclosure record must never change the task's terminal outcome.
        return


def record_probe_host_release(runtime: BridgeRuntime, identity: dict, value: dict) -> None:
    """Persist the Creo release a connected read-only probe reported.

    A certified panel profile is matched to the host release before any job
    exists. A status probe already connects and reads that number, so recording
    it here lets a client make the panel route usable by reading status once,
    instead of running a job that the old refusal told it to expect to fail.
    Keyed by the worker SHA like ``record_host_release``: a rebuild invalidates
    the record instead of lending it a new build.
    """
    module = runtime.module
    try:
        if not value.get("connected"):
            return
        release = value.get("release_numeric")
        if type(release) is not int:
            return
        worker_sha = identity.get("worker_sha256") if isinstance(identity, dict) else None
        if not worker_sha:
            return
        path = runtime.root / "build/toolkit_health.json"
        try:
            health = module.read_json(path)
        except (OSError, ValueError):
            health = {}
        if not isinstance(health, dict):
            health = {}
        health["host_release"] = {
            "worker_sha256": worker_sha,
            "release_numeric": release,
            "job_id": None,
            "source": "session_probe",
            "observed_at": module.now(),
        }
        (runtime.root / "build").mkdir(exist_ok=True)
        module.write_json(path, health)
    except Exception:
        # A disclosure record must never change the probe outcome.
        return


def host_release_observation(runtime: BridgeRuntime, identity: dict) -> int | None:
    """The Creo release this exact worker reported on a connected job."""
    health = runtime.module.channel_health()
    observed = health.get("host_release") if isinstance(health, dict) else None
    worker_sha = identity.get("worker_sha256") if isinstance(identity, dict) else None
    if not isinstance(observed, dict) or not worker_sha:
        return None
    if observed.get("worker_sha256") != worker_sha:
        return None
    release = observed.get("release_numeric")
    return release if type(release) is int else None


def surface_loft_admission_identity(runtime: BridgeRuntime) -> dict:
    """Copy worker build facts and attach only this worker's recorded loft result.

    Admission uses the same read-only observation as status disclosure. Keep the
    cached build identity untouched so a later worker or probe cannot inherit a
    previous worker's kernel result. The recorded host release rides along for the
    same reason: a certified panel profile is matched to it before any job exists.
    """
    module = runtime.module
    identity = module.worker_build_identity()
    projected = dict(identity)
    features = identity.get("features")
    feature = features.get("surface_loft") if isinstance(features, dict) else None
    if isinstance(feature, dict):
        projected["features"] = {
            **features,
            "surface_loft": {**feature, **module.surface_loft_runtime_observation(identity)},
        }
    release = module.host_release_observation(identity)
    if release is not None:
        projected.setdefault("release_numeric", release)
    return projected


def note_native_outcome(runtime: BridgeRuntime, manifest: dict) -> None:
    module = runtime.module
    result = manifest.get("result", {})
    if (
        manifest["status"] == "unknown_outcome"
        or result.get("connected") is False
        or result.get("toolkit_code") in (-11, -38)
        or result.get("disconnect_code") not in (None, 0)
    ):
        toolkit_code = result.get("toolkit_code")
        # BUG-214: -11 means Creo refused the connection and only a restart clears
        # it; reporting the generic recheck state would send callers into retries
        # that cannot succeed against the same process.
        refused = toolkit_code == -11
        message = manifest.get("message")
        if refused:
            message = (
                "Creo refused the Toolkit connection (PRO_TK_COMM_ERROR, -11); restart "
                "the Creo session before retrying. " + (message or "")
            ).strip()
        module.record_channel_health(
            False,
            # The failure was observed when the job finished, not when this
            # process noticed its manifest (BUG-204: a job that started before a
            # later successful verification must not revoke it).
            observed_at=manifest.get("finished_at") or module.now(),
            job_id=manifest["job_id"],
            model_id=manifest.get("model_id"),
            connection_state="session_refused_connection" if refused else "recheck_required",
            toolkit_code=toolkit_code,
            message=message,
        )
