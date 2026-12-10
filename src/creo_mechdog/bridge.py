"""Local, file-backed job runner for the Creo Toolkit worker. Never logs licenses.

DEV-119: this module is only the facade. The service entry, runtime composition
root and every domain live in ``creo_mechdog.bridge_parts`` / ``bridge_runtime``;
domain callables are bound here with ``runtime()`` so ``bridge.<name>`` stays the
single patch point tests rely on.
"""

from __future__ import annotations

import ctypes  # noqa: F401  # tests use bridge.ctypes.set_last_error
import msvcrt  # noqa: F401  # tests patch bridge.msvcrt to observe lock contention
import os
import re
import shutil  # noqa: F401  # tests patch bridge.shutil to isolate install checks
import subprocess
import time  # noqa: F401  # runtime() exposes bridge.time; tests patch it
import uuid  # noqa: F401  # tests patch bridge.uuid to pin generated job ids
from functools import wraps
from inspect import signature
from types import ModuleType

from creo_mechdog.blend_callback import (  # noqa: F401
    callback_setup_status,
    prepare_callback,
    unknown_readiness,
)
from creo_mechdog.bridge_parts import (
    callback_status as _callback_probe,
)
from creo_mechdog.bridge_parts import (
    channel as _channel,
)
from creo_mechdog.bridge_parts import (
    cli as _cli,
)
from creo_mechdog.bridge_parts import (
    environment as _environment,
)
from creo_mechdog.bridge_parts import (
    job_compact as _job_compact,
)
from creo_mechdog.bridge_parts import (
    job_submit as _job_submit,
)
from creo_mechdog.bridge_parts import (
    jobs_view as _jobs_view,
)
from creo_mechdog.bridge_parts import (
    json_io as _json_io,
)
from creo_mechdog.bridge_parts import (
    native_build as _native_build,
)
from creo_mechdog.bridge_parts import (
    observations as _observations,
)
from creo_mechdog.bridge_parts import (
    process_launch as _process_launch,
)
from creo_mechdog.bridge_parts import (
    session_probe as _session_probe,
)
from creo_mechdog.bridge_parts.callback_status import CALLBACK_PROBE_BUDGET_SECONDS  # noqa: F401
from creo_mechdog.bridge_parts.channel import CHANNEL_CLAIM_FILE, ToolkitBusy  # noqa: F401
from creo_mechdog.bridge_parts.environment import (  # noqa: F401
    license_setting_state,
    windows_process_environment,
)
from creo_mechdog.bridge_parts.job_submit import timeout_message  # noqa: F401
from creo_mechdog.bridge_parts.jobs_view import (  # noqa: F401
    JOB_WAIT_POLL_SECONDS,
    MAX_JOB_WAIT_SECONDS,
    TERMINAL_JOB_STATUSES,
    UTILITY_WORKER_DEFAULT_SECONDS,
    UTILITY_WORKER_MAX_SECONDS,
    UTILITY_WORKER_MIN_SECONDS,
    apply_terminal_stage,
)
from creo_mechdog.bridge_parts.json_io import _is_readonly_file  # noqa: F401
from creo_mechdog.bridge_parts.model_spec import (  # noqa: F401
    MODEL_NAME,
    MODEL_NAME_CHARACTERS,
    MODEL_NAME_MAX_LENGTH,
    MODEL_NAME_PREFIX,
    MODEL_NAME_RULE,
    normalize_model_name,
    validate_spec,
)
from creo_mechdog.bridge_parts.native_build import (  # noqa: F401
    _NATIVE_INCLUDE,
    NATIVE_BUILD_FLAGS,
    NATIVE_TUS,
)
from creo_mechdog.bridge_parts.observations import (  # noqa: F401
    _env_fingerprint,
    channel_failure_source,
    connection_failure_invalidates,
)
from creo_mechdog.bridge_parts.session_probe import (  # noqa: F401
    TOOLKIT_HINTS,
    WORKER_LAUNCH_MODES,
)
from creo_mechdog.bridge_runtime import BridgeRuntime, _pid_alive, now, runtime  # noqa: F401
from creo_mechdog.build_fingerprints import (  # noqa: F401
    FINGERPRINT_ALGORITHM,
    legacy_digest_candidates,
    match_cached_fingerprint,
    normalize_lf,
    normalized_digest,
    read_dependency_snapshot,
)
from creo_mechdog.build_support import (  # noqa: F401
    compiler_setup_script,
    diagnose_build_failure,
    read_build_log_tail,
    validate_compiler_env,
    validate_local_path,
)
from creo_mechdog.capabilities import (  # noqa: F401
    REGISTERED_OPERATIONS,
    UNAVAILABLE_OPERATIONS,
)
from creo_mechdog.paths import SOURCE_PATHS
from creo_mechdog.recovery import process_identity  # noqa: F401
from creo_mechdog.session_choice import selected as selected_session  # noqa: F401

# Mutable state observed by tests. ``runtime()`` snapshots these per call, so
# ``patch.object(bridge, name)`` still reaches the code that executes.
ROOT = SOURCE_PATHS.resource_root
JOBS = ROOT / "jobs"
HIDDEN = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
_REAL_POPEN = subprocess.Popen
JOB_ID = re.compile(r"[a-f0-9]{32}\Z")
JSON_REPLACE_TIMEOUT = 4.0
JSON_REPLACE_MAX_ATTEMPTS = 100
JSON_UNLINK_RETRY_TIMEOUT = 0.5
JSON_UNLINK_MAX_ATTEMPTS = 10

if os.name == "nt":
    from creo_mechdog.bridge_parts.win32_file_api import (  # noqa: F401
        _close_handle,
        _create_file,
        _FileRenameInfo,
        _set_file_information,
    )

_WORKER_IDENTITY_CACHE = _observations._WORKER_IDENTITY_CACHE
_SOURCE_DIGEST = _observations._SOURCE_DIGEST
_IDENTITY_FAILURE_FIELDS = _observations._IDENTITY_FAILURE_FIELDS

#: Domain callables whose first parameter is the injected runtime.
_DOMAIN_FUNCTIONS: dict[ModuleType, tuple[str, ...]] = {
    _channel: (
        "_open_toolkit_lock",
        "toolkit_lock",
        "toolkit_owner",
        "channel_claim",
        "admission_holder",
        "write_channel_claim",
        "clear_channel_claim",
    ),
    _json_io: (
        "_open_json_reader",
        "read_json",
        "_atomic_replace",
        "_unlink_with_retry",
        "_replace_json",
        "write_json",
        "_write_stamp_text",
    ),
    _environment: (
        "config",
        "resolve_license_environment",
        "native_environment",
        "check_environment",
    ),
    _native_build: (
        "_published_callback_generation",
        "_native_include_closure",
        "_native_source_signature",
        "_cached_fingerprint",
        "build_native",
    ),
    _observations: (
        "channel_health",
        "_parse_worker_build_info",
        "worker_build_identity",
        "record_channel_health",
        "record_surface_loft_runtime",
        "surface_loft_runtime_observation",
        "record_host_release",
        "record_probe_host_release",
        "host_release_observation",
        "surface_loft_admission_identity",
        "note_native_outcome",
    ),
    _session_probe: (
        "worker_launch_mode",
        "toolkit_hint",
        "_worker_launch_mode_for_readonly_probe",
        "_desktop_probe",
        "_probe_timeout_result",
        "session_status",
        "_parse_probe_result",
        "_record_probe_result",
    ),
    _callback_probe: ("_callback_context", "callback_admission_status", "callback_status"),
    _job_submit: ("create_job", "run_job", "_run_job_dispatch"),
    _jobs_view: (
        "job_path",
        "_validate_wait_seconds",
        "_manifest_status",
        "get_job",
        "utility_worker_timeout_seconds",
        "expected_lifetime_seconds",
        "_identity_stopped",
        "_owner_liveness",
        "_read_job",
        "list_jobs",
    ),
    _job_compact: ("compact_job", "poll_job", "summary_job"),
    _process_launch: (
        "_process_in_job",
        "spawn_detached_runner",
        "retry_generic_utility_via_desktop",
    ),
    _cli: ("main",),
}


def _expose(module: ModuleType, name: str) -> None:
    """Bind one domain callable, injecting ``runtime()`` when it is required."""
    target = getattr(module, name)
    parameters = list(signature(target).parameters.values())
    if parameters and parameters[0].name == "runtime":
        signature_without_runtime = signature(target).replace(parameters=parameters[1:])

        @wraps(target)
        def bound(*args, **kwargs):
            return target(runtime(), *args, **kwargs)

        bound.__signature__ = signature_without_runtime
        globals()[name] = bound
    else:
        globals()[name] = target


for _module, _names in _DOMAIN_FUNCTIONS.items():
    for _name in _names:
        _expose(_module, _name)
del _module, _names, _name
