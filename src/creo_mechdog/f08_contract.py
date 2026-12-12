"""C1/F08: frozen design contract for a selective extrusion cut scope.

Status: ``implemented`` for the first native pass (B4, 2026-11-10). The
namespace, error codes and limitation text below are the single source of
truth for ``ExtrudeOp.scope``, ``creo_extrude(scope=...)`` and the native
executor.

Design decisions (see the SDD C1 contract note for the full rationale):

* ``scope`` is deliberately **not** named ``targets`` and does not reuse
  ``BooleanOp.targets``. That field is a required, body-only reference list for
  ``boolean_bodies``; a cut scope is optional and must keep the current global
  ``PRO_BODY_USE_ALL`` behaviour when omitted.
* A scope uses a positive native body ID or Creo's initial body ID (-5778).
  The worker verifies that the ID names an active body of the target part.
* One target body per cut: the Creo 12 Toolkit extrude body branch has a single
  ``PRO_E_BODY_SELECT`` selection element (``ProBodyOpts.h``), so ``body_ids``
  is limited to one entry and several targets become several cut operations.
  This is the 2026-11-10 amendment to the original 100-body design.
* ``through_all`` cuts (``positive``, ``negative``, ``symmetric``) are accepted
  with a single-body ``scope`` (FEAT-075, 2026-11-23), because
  ``PRO_E_BODY_SELECT`` and ``PRO_EXT_DEPTH_TO_ALL`` / ``PRO_EXT_DEPTH_FROM_ALL``
  are independent element-tree branches; ``new_body`` stays refused because a
  scoped cut never creates a new body.
* Applied scope evidence must come from the created feature's element tree,
  never from the request (FEAT-051 ``reference_application`` precedent).
* An explicit ``scope=None`` means "no scope requested" and is accepted for any
  operation; only a non-null scope is restricted to extrude cuts.
"""

from __future__ import annotations

from typing import Any

CONTRACT_VERSION = "C1.F08.design-2"
STATUS = "implemented"

FIELD = "scope"
DEFAULT = None
OPERATIONS = ("extrude",)
MODE = "cut"
SUPPORTED_KIND = "bodies"
SCOPE_ALLOWED_KEYS = ("kind", "body_ids", "body_labels")
MIN_BODY_ID = 1
MAX_BODY_ID = (1 << 31) - 1
INITIAL_BODY_ID = -5778
#: Feedback 2026-12-03 S3: ProBodyOpts.h supports selecting one or more target
#: bodies in ``PRO_E_BODY_SELECT`` for a cut feature.
MAX_BODY_IDS = 100

SUBMISSION_ERROR_CODES = (
    "F08_SCOPE_INVALID_SHAPE",
    "F08_SCOPE_UNSUPPORTED_KIND",
    "F08_SCOPE_INVALID_BODY_ID",
    "F08_SCOPE_DUPLICATE_BODY_ID",
    "F08_SCOPE_TOO_MANY_BODIES",
    "F08_SCOPE_MODE_UNSUPPORTED",
    "F08_SCOPE_NEW_BODY_UNSUPPORTED",
)
NATIVE_ERROR_CODES = (
    "F08_SCOPE_RESOLVE_FAILED",
    "F08_SCOPE_NON_TARGET_CHANGED",
)
ERROR_CODES = SUBMISSION_ERROR_CODES + NATIVE_ERROR_CODES
MAX_ERROR_MESSAGE_CHARS = 600

ERROR_MESSAGES = {
    "F08_SCOPE_INVALID_SHAPE": (
        "scope must be an object with kind='bodies' and a non-empty body_ids and/or body_labels "
        "list; see creo_capabilities known_limitations.cut_scope"
    ),
    "F08_SCOPE_UNSUPPORTED_KIND": (
        "scope.kind must be 'bodies'; feature-label and surface scopes are not "
        "supported by the native executor"
    ),
    "F08_SCOPE_INVALID_BODY_ID": (
        "scope.body_ids expects a positive 32-bit integer or Creo's initial body ID; "
        "see creo_capabilities known_limitations.cut_scope"
    ),
    "F08_SCOPE_DUPLICATE_BODY_ID": (
        "scope.body_ids must not repeat a body ID; submit each target body once"
    ),
    "F08_SCOPE_TOO_MANY_BODIES": (
        "scope.body_ids supports at most 100 target bodies per cut; "
        "split larger selections into separate cut operations"
    ),
    "F08_SCOPE_MODE_UNSUPPORTED": (
        "scope applies only to extrude cuts; remove scope from other operations "
        "and see creo_capabilities known_limitations.cut_scope"
    ),
    "F08_SCOPE_THROUGH_ALL_UNSUPPORTED": (
        "scope with through_all is not yet validated against the native executor; "
        "use blind depth or omit scope"
    ),
    "F08_SCOPE_NEW_BODY_UNSUPPORTED": (
        "scope cannot be combined with new_body; a scoped cut does not create a new body"
    ),
    "F08_SCOPE_RESOLVE_FAILED": (
        "the native executor could not resolve the requested scope body IDs from "
        "the created feature; no geometry claim is made"
    ),
    "F08_SCOPE_NON_TARGET_CHANGED": (
        "a body outside scope.body_ids changed; the cut was rolled back because it "
        "touched geometry it was told to leave alone"
    ),
}

LIMITATION_ID = "cut_scope"
LIMITATION_NOTE = (
    "one or more body IDs per cut (up to 100; positive or -5778; blind or through_all); "
    "feature-label scope, revolve cuts and new_body are unsupported"
)

APPLIED_RECEIPT_FIELDS = (
    "requested_body_ids",
    "applied_body_ids",
    "source",
    "query_code",
    "non_target_bodies_unchanged",
)
APPLIED_RECEIPT_SOURCE = "feature_tree"
#: ``scope_rejection`` is reserved for an operation record that carries its own
#: refusal. Shape rejections happen before a job exists, so they surface as
#: tool errors today and no operation record produces this key yet.
COMPACT_OPERATION_KEYS = ("scope_applied", "scope_rejection")
PUBLIC_DOCUMENTATION_TARGETS = (
    "scope",
    "scope_applied",
    "cut_scope",
)

_FALLBACK_MESSAGE = "invalid extrude cut scope; see creo_capabilities known_limitations.cut_scope"


def error_message(code: str) -> str:
    """Bounded, input-free guidance for one contract error code."""
    return ERROR_MESSAGES.get(code, _FALLBACK_MESSAGE)


def _verdict(
    accepted: bool,
    *,
    defaulted: bool,
    body_ids: list[int] | None,
    code: str | None,
    body_labels: list[str] | None = None,
):
    result = {
        "accepted": accepted,
        "defaulted": defaulted,
        "body_ids": body_ids,
        "code": code,
    }
    if body_labels is not None:
        result["body_labels"] = body_labels
    return result


def _reject(code: str):
    return _verdict(False, defaulted=False, body_ids=None, code=code)


def is_cut_scope_body_id(value: Any) -> bool:
    """Check the ID format accepted at submission, independently of body state."""
    return type(value) is int and (value == INITIAL_BODY_ID or MIN_BODY_ID <= value <= MAX_BODY_ID)


def validate_scope(operation: dict[str, Any]) -> dict[str, Any]:
    """Validate an optional cut scope before any job is submitted.

    Returns a bounded receipt only: ``accepted``, ``defaulted``, ``body_ids``
    and ``code``. Rejection receipts never echo the malformed value; an accepted
    receipt returns only the normalized body IDs. It never mutates the
    operation and never claims that any geometry was produced. ``defaulted``
    distinguishes an omitted scope (the existing global cut) from an explicit
    one, and must not enter ``defaulted_fields`` in the native receipt.
    """
    if not isinstance(operation, dict):
        return _reject("F08_SCOPE_INVALID_SHAPE")
    scope = operation.get(FIELD)
    if scope is None:
        return _verdict(
            True,
            defaulted=FIELD not in operation,
            body_ids=None,
            code=None,
        )
    if operation.get("op") not in OPERATIONS or operation.get("mode") != MODE:
        return _reject("F08_SCOPE_MODE_UNSUPPORTED")
    if not isinstance(scope, dict) or set(scope) - set(SCOPE_ALLOWED_KEYS) or "kind" not in scope:
        return _reject("F08_SCOPE_INVALID_SHAPE")
    if scope.get("kind") != SUPPORTED_KIND:
        return _reject("F08_SCOPE_UNSUPPORTED_KIND")
    has_ids = "body_ids" in scope and scope["body_ids"] is not None
    has_labels = "body_labels" in scope and scope["body_labels"] is not None
    if not has_ids and not has_labels:
        return _reject("F08_SCOPE_INVALID_SHAPE")
    body_ids: list[int] | None = None
    body_labels: list[str] | None = None
    total_targets = 0
    if has_ids:
        raw_ids = scope.get("body_ids")
        if not isinstance(raw_ids, list) or not raw_ids:
            return _reject("F08_SCOPE_INVALID_SHAPE")
        if any(not is_cut_scope_body_id(value) for value in raw_ids):
            return _reject("F08_SCOPE_INVALID_BODY_ID")
        if len(set(raw_ids)) != len(raw_ids):
            return _reject("F08_SCOPE_DUPLICATE_BODY_ID")
        body_ids = list(raw_ids)
        total_targets += len(body_ids)
    if has_labels:
        raw_labels = scope.get("body_labels")
        if not isinstance(raw_labels, list) or not raw_labels:
            return _reject("F08_SCOPE_INVALID_SHAPE")
        if any(not isinstance(value, str) or not value.strip() for value in raw_labels):
            return _reject("F08_SCOPE_INVALID_SHAPE")
        if len(set(raw_labels)) != len(raw_labels):
            return _reject("F08_SCOPE_DUPLICATE_BODY_ID")
        body_labels = list(raw_labels)
        total_targets += len(body_labels)
    if total_targets > MAX_BODY_IDS:
        return _reject("F08_SCOPE_TOO_MANY_BODIES")
    if operation.get("new_body") is True:
        return _reject("F08_SCOPE_NEW_BODY_UNSUPPORTED")
    return _verdict(
        True,
        defaulted=False,
        body_ids=body_ids,
        body_labels=body_labels,
        code=None,
    )
