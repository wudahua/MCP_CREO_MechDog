"""Bounded public diagnostics for operation validation (DEV-075).

FEAT-176: :class:`PreflightError` adds a structured self-healing payload to
Python-side preflight rejections while keeping ``str(exc)`` as the human
readable legacy text, so existing ``ValueError`` expectations stay valid.
"""

from __future__ import annotations

import difflib
from typing import Any

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError, UnexpectedToolError
from pydantic import ValidationError
from pydantic_core import PydanticCustomError

_MAX_ERRORS = 8
_MAX_MESSAGE = 600


class OperationValidationError(ValidationError):
    """Keep the ValidationError interface while giving users a small message."""

    def __str__(self) -> str:
        errors = self.errors(include_url=False, include_context=True, include_input=True)
        lines = []
        for error in errors[:_MAX_ERRORS]:
            loc = list(error["loc"])
            path = ""
            if (
                len(loc) >= 3
                and loc[0] == "operations"
                and type(loc[1]) is int
                and isinstance(loc[2], str)
            ):
                loc.pop(2)
            if loc and type(loc[0]) is int:
                index = loc.pop(0)
                if self.title != "operation":
                    path = f"operations[{index}]"
                # Discriminated-union branch names are internal, not parameters.
                if loc and isinstance(loc[0], str):
                    loc.pop(0)
            for part in loc:
                if type(part) is int:
                    path += f"[{part}]"
                else:
                    path += ("." if path else "") + str(part)[:80]
            kind = error["type"]
            if kind == "union_tag_invalid":
                ctx = error.get("ctx") or {}
                bad_tag = ctx.get("tag")
                expected_raw = ctx.get("expected_tags") or ""
                expected = [
                    t.strip().strip("'\"") for t in str(expected_raw).split(",") if t.strip()
                ]
                if isinstance(bad_tag, str) and bad_tag:
                    close = difflib.get_close_matches(bad_tag, expected, n=3, cutoff=0.5)
                    hint = f"; did you mean {', '.join(repr(c) for c in close)}?" if close else ""
                    message = f"Unknown operation{hint}; see creo_capabilities for enabled op names"
                else:
                    message = "Unknown operation; see creo_capabilities for enabled op names"
            elif kind == "union_tag_not_found":
                ctx = error.get("ctx") or {}
                disc = str(ctx.get("discriminator") or "").strip("'\"")
                inp = error.get("input")
                nested_entity = disc == "type" or any(
                    part in ("profile", "entities") for part in loc
                )
                if nested_entity and disc != "op":
                    if isinstance(inp, dict) and isinstance(inp.get("kind"), str):
                        bad_kind = inp.get("kind")[:24]
                        message = (
                            "Missing native entity discriminator field 'type' (found CrossCAD "
                            f"IR 'kind={bad_kind!r}' instead): native profile/entities items use "
                            "'type', e.g. type='arc' with name/center/radius/start_angle/"
                            "end_angle/dir or three_points. CrossCAD IR kind/cx/cy/x1/y1/x2/y2 "
                            "is not native sweep.profile syntax; see crosscad_interop.md"
                        )
                    else:
                        message = (
                            "Missing nested entity 'type' field (this position expects a native "
                            "entity type tag such as 'arc'/'line', not an 'op' name)"
                        )
                else:
                    message = "An op field is required"
            else:
                message = error["msg"].removeprefix("Value error, ")
            message = " ".join(message.split())
            if len(message) > _MAX_MESSAGE:
                message = message[:_MAX_MESSAGE] + "..."
            lines.append(f"{path or 'parameters'}: {message}")
        if len(errors) > _MAX_ERRORS:
            lines.append(f"{len(errors) - _MAX_ERRORS} more validation errors; fix these first")
        return "\n".join(lines)


def operation_validation_error(
    error: ValidationError,
    *,
    single_operation: bool | None,
    operations: list[Any] | None = None,
) -> OperationValidationError:
    """Preserve structured errors without rendering inputs or the union title.

    Custom errors also occur in nested validators. Rewrap their already formatted
    messages with a fixed template so arbitrary braces in a diagnostic cannot be
    interpreted as template fields. Original inputs remain available to internal
    ``errors()`` callers; public ``str()`` never requests them.
    """
    lines = []
    for item in error.errors(include_url=False):
        msg = item["msg"]
        # FEAT-271: never suggest the similarly spelled wall operation.
        ctx = item.get("ctx") or {}
        if (
            item["type"] == "union_tag_invalid"
            and ctx.get("tag") == "quilt_offset"
            and str(ctx.get("discriminator")).strip("'\"") == "op"
        ):
            item["type"] = "quilt_offset_unavailable"
            msg = "quilt_offset unavailable: independent standard offset quilt pending verification"
        if single_operation is not True and isinstance(operations, list) and len(operations) > 1:
            loc = item.get("loc") or ()
            op_idx = None
            if loc and type(loc[0]) is int:
                op_idx = loc[0]
            elif len(loc) >= 2 and loc[0] == "operations" and type(loc[1]) is int:
                op_idx = loc[1]
            if op_idx is not None and 0 <= op_idx < len(operations):
                raw_op = operations[op_idx]
                if isinstance(raw_op, dict) and isinstance(raw_op.get("label"), str):
                    label = raw_op["label"]
                    if label and f"label={label!r}" not in msg:
                        msg = f"{msg} [label={label!r}]"
        lines.append(
            {
                "type": PydanticCustomError(
                    item["type"], "{message}", {**item.get("ctx", {}), "message": msg}
                ),
                "loc": item["loc"],
                "input": item.get("input"),
            }
        )
    return OperationValidationError.from_exception_data(
        "arguments" if single_operation is None else "operation" if single_operation else "plan",
        lines,
        hide_input=True,
    )


class PreflightError(ValueError):
    """Structured Python preflight rejection (FEAT-176).

    Raised before any job exists and before the serial Toolkit channel is
    touched. ``str(exc)`` stays the human readable legacy message so existing
    ``assertRaisesRegex(ValueError, ...)`` expectations keep matching; the
    self-healing payload (``label`` / ``reason`` / ``suggested_fix`` per issue)
    rides on ``.payload`` for the MCP boundary (``server.invoke`` serializes it
    into ``structured_content`` when ``preflight_rejected`` is set).
    """

    def __init__(
        self,
        message: str,
        *,
        errors: list[dict[str, Any]] | None = None,
        warnings: list[dict[str, Any]] | None = None,
        code: str = "PYTHON_PREFLIGHT_REJECTED",
        stage: str = "python_preflight",
    ) -> None:
        self.code = code
        self.stage = stage
        self.preflight_rejected = True
        self.errors = _bounded_issues(errors)
        self.warnings = _bounded_issues(warnings)
        self.payload = {
            "status": "rejected",
            "error_code": code,
            "stage": stage,
            "native_called": False,
            "job_created": False,
            "message": message,
            "errors": self.errors,
            "warnings": self.warnings,
        }
        if len(errors or ()) > _MAX_PREFLIGHT_ISSUES:
            self.payload["errors_truncated"] = True
        super().__init__(message)

    def enriched(self, message: str | None = None, **context: Any) -> "PreflightError":
        """Copy with op context (op_index/label/op/node_id) filled into issues."""
        out = PreflightError(
            message if message is not None else str(self),
            errors=[_fill_context(issue, context) for issue in self.errors],
            warnings=[_fill_context(issue, context) for issue in self.warnings],
            code=self.code,
            stage=self.stage,
        )
        return out


_MAX_PREFLIGHT_ISSUES = 20


def _bounded_issues(issues: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for issue in issues or ():
        if isinstance(issue, dict):
            out.append(dict(issue))
        if len(out) >= _MAX_PREFLIGHT_ISSUES:
            break
    return out


def _fill_context(issue: dict[str, Any], context: dict[str, Any]) -> dict[str, Any]:
    merged = dict(issue)
    for key, value in context.items():
        if value is not None and not merged.get(key):
            merged[key] = value
    return merged


class ValidationMCPServer(MCPServer):
    """Sanitize argument-validation failures through the public call hook.

    The SDK validates typed tool arguments before invoking their bodies. This
    hook handles that boundary as well, while retaining the registered schemas,
    resolver behavior, and all non-validation error handling in the SDK.
    Also enforces ``tool_profile`` filtering on ``list_tools()`` so ``compact``
    mode exposes only the core whitelist while keeping every tool/operation
    internally callable.
    """

    def __init__(self, *args: Any, config_path: Any = None, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._config_path = config_path

    def current_tool_profile(self) -> tuple[str, str]:
        from pathlib import Path

        from creo_mechdog.config import resolve_tool_profile

        cfg_path = Path(self._config_path) if self._config_path is not None else None
        return resolve_tool_profile(config_path=cfg_path)

    async def list_all_tools(self) -> list[Any]:
        """Return every registered tool regardless of active tool_profile."""
        return await super().list_tools()

    async def list_tools(self) -> list[Any]:
        from creo_mechdog.compact_tool_schema import slim_compact_tool
        from creo_mechdog.config import COMPACT_TOOL_SET

        all_tools = await super().list_tools()
        profile, _ = self.current_tool_profile()
        if profile == "compact":
            return [slim_compact_tool(tool) for tool in all_tools if tool.name in COMPACT_TOOL_SET]
        return all_tools

    async def call_tool(self, name: str, arguments: dict[str, Any], context: Any = None) -> Any:
        # BUG-189: reject unknown tool arguments instead of silently dropping them.
        if isinstance(arguments, dict) and arguments:
            tool = self._tool_manager.get_tool(name)
            params = getattr(tool, "parameters", None) if tool is not None else None
            properties = params.get("properties") if isinstance(params, dict) else None
            if isinstance(properties, dict) and params.get("additionalProperties") is not True:
                allowed = sorted(properties.keys())
                unknown = sorted(k for k in arguments if k not in properties)
                if unknown:
                    hints = []
                    for key in unknown[:5]:
                        # BUG-279 (P3-1): 'mode' on creo_execute_plan fuzzy-matches 'model_id'
                        # via difflib, misleading callers. Explain inline-wait + get_job instead.
                        if key == "mode" and "operations" in properties:
                            hints.append(
                                "unknown argument 'mode' (this tool has no 'mode' argument; "
                                "submissions wait briefly inline by default and return a job_id "
                                "you can poll with creo_get_job)"
                            )
                            continue
                        close = difflib.get_close_matches(key, allowed, n=1, cutoff=0.6)
                        if close:
                            hints.append(f"unknown argument '{key}'; did you mean '{close[0]}'?")
                        else:
                            hints.append(f"unknown argument '{key}'")
                    valid_list = ", ".join(allowed[:20])
                    if len(allowed) > 20:
                        valid_list += f", ... ({len(allowed)} total)"
                    raise ToolError(
                        f"Error executing tool {name}: {'; '.join(hints)}. "
                        f"Valid arguments: {valid_list}"
                    ) from None
        try:
            return await super().call_tool(name, arguments, context)
        except UnexpectedToolError:
            # Output conversion failures and validator crashes keep SDK masking.
            raise
        except ToolError as exc:
            if isinstance(exc.__cause__, ValidationError):
                raw_ops = (
                    arguments.get("operations")
                    if isinstance(arguments, dict) and isinstance(arguments.get("operations"), list)
                    else None
                )
                safe = operation_validation_error(
                    exc.__cause__, single_operation=None, operations=raw_ops
                )
                raise ToolError(f"Error executing tool {name}: {safe}") from None
            raise
