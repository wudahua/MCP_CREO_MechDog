"""Explicit owned-model reconciliation. Never replay an uncertain modeling plan."""

from __future__ import annotations

import hashlib  # noqa: F401
import json  # noqa: F401
import os  # noqa: F401
import re  # noqa: F401
import subprocess  # noqa: F401
import sys  # noqa: F401
import time  # noqa: F401
import uuid  # noqa: F401
from collections.abc import Callable  # noqa: F401
from datetime import datetime, timezone  # noqa: F401
from pathlib import Path  # noqa: F401

from creo_mechdog import bridge, creo_startup, inspection_refs, model_registry, panel_session_guard  # noqa: F401
from creo_mechdog import generic_bridge as general  # noqa: F401
from creo_mechdog.legacy_recovery import previous_boot_evidence  # noqa: F401
from creo_mechdog.reconciliation_parts.actions import (  # noqa: F401
    _actions,
    _finish,
    _journal,
    _live,
    _native,
    _native_request,
    inspect,
)
from creo_mechdog.reconciliation_parts.apply import (  # noqa: F401
    _check_execution,
    _record_failure,
    _run_locked,
    apply,
    reconcile,
    run,
)
from creo_mechdog.reconciliation_parts.model import (  # noqa: F401
    _READ_KINDS,
    ACTIONABLE_NATIVE_FAILURES,
    ACTIONS,
    COMPONENT_ACTIONS,
    HASH_SECONDS,
    MAX_FILE_BYTES,
    READ_BUDGET_BYTES,
    RECOVERY_PHASE_MARGIN_SECONDS,
    RECOVERY_PHASE_MAX_SECONDS,
    RECOVERY_PHASE_MIN_SECONDS,
    RECOVERY_PHASE_SECONDS,
    RUNNER_CHANNEL_WAIT_SECONDS,
    SNAPSHOT_SECONDS,
    STALLED_INTENT_SECONDS,
    TERMINAL_FAILURE_STATUSES,
    TOKEN_SECONDS,
    WORKER_SECONDS,
    RecoveryMetadataBudgetExceeded,
    RecoveryRefused,
    _baseline_hash,
    _binding,
    _directory,
    _read,
    digest,
    identity,
    owned_file,
    recovery_phase_seconds,
    validate_baseline,
)
from creo_mechdog.reconciliation_parts.recovery import (  # noqa: F401
    RecoverySessionAbsent,
    _abandon_stalled_intent,
    _abandon_unknown_recovery,
    _ack_model_after,
    _check_recovery_session,
    _retire_panel_guard,
    _validate_evidence,
    resume_committed,
)
from creo_mechdog.reconciliation_parts.state import (  # noqa: F401
    _age_seconds,
    _cached_boot_reader,
    _deployment,
    _job_status,
    _legacy_identity_incomplete,
    _owners,
    _panel_guard_state,
    _pending_job_status,
    _readonly_pending,
    _recovery_wait,
    _snapshot,
    _stalled_intent,
    _stopped,
    admission_failure_message,
)
from creo_mechdog.recovery import process_identity  # noqa: F401
from creo_mechdog.windows_boot import boot_info  # noqa: F401
