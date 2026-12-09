"""Structured JSON logging with request correlation and redaction (constitution V, VII).

Spec 003: one `request` line and one root span per operation, both keyed by the operation
reference the user sees (data-model.md › 2 and › 3).
"""

from __future__ import annotations

import logging
import os
import re
import sys
import time
import traceback
from collections.abc import Awaitable, Callable, MutableMapping
from contextvars import ContextVar
from types import TracebackType
from typing import Any

import structlog
from opentelemetry.trace import SpanKind
from starlette.requests import Request
from starlette.responses import Response

from finanzas.domain.errors import DomainError
from finanzas.infrastructure import tracing

REQUEST_ID_HEADER = "X-Request-ID"
_VALID_REQUEST_ID = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
# Crockford base32: no I, L, O, U, so a reference read aloud is never ambiguous.
_CROCKFORD = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"


def new_request_ref(rand: Callable[[int], bytes] = os.urandom) -> str:
    """Short operation reference shown to users, e.g. 7K3F-9QXA (spec 003 R1): 40 random bits."""
    value = int.from_bytes(rand(5), "big")
    chars = "".join(_CROCKFORD[(value >> shift) & 31] for shift in range(35, -1, -5))
    return f"{chars[:4]}-{chars[4:]}"


def resolve_request_ref(incoming: str, rand: Callable[[int], bytes] = os.urandom) -> str:
    """Keep the client's reference (the browser generates it) or create one."""
    return incoming if _VALID_REQUEST_ID.fullmatch(incoming) else new_request_ref(rand)


# Keys whose values must never reach the logs (personal or financial data, secrets).
SENSITIVE_KEYS = frozenset(
    {
        "email",
        "password",
        "password_hash",
        "token",
        "csrf_token",
        "cookie",
        "authorization",
        "amount",
        "balance",
        "initial_balance",
        "description",
        # Voice notes (feature 002, FR-011)
        "transcript",
        "text",
        "prompt",
        "account_name",
        "hints",
    }
)
REDACTED = "[REDACTED]"


def redact_sensitive(
    _logger: Any, _method: str, event_dict: MutableMapping[str, Any]
) -> MutableMapping[str, Any]:
    for key in list(event_dict):
        if key.lower() in SENSITIVE_KEYS:
            event_dict[key] = REDACTED
    return event_dict


ExcInfo = tuple[type[BaseException], BaseException, TracebackType | None]


def _exc_info(value: object) -> ExcInfo | None:
    if value is True:
        current = sys.exc_info()
        return None if current[1] is None else (current[0], current[1], current[2])
    if isinstance(value, BaseException):
        return type(value), value, value.__traceback__
    if isinstance(value, tuple) and len(value) == 3 and isinstance(value[1], BaseException):
        return value
    return None


def safe_exc_info(
    _logger: Any, _method: str, event_dict: MutableMapping[str, Any]
) -> MutableMapping[str, Any]:
    """Render tracebacks with frames but without the message of non-domain exceptions.

    The message of an arbitrary exception may carry values (spec 003 R4); domain errors have
    fixed messages. Chained exceptions are not rendered for the same reason.
    """
    info = _exc_info(event_dict.pop("exc_info", None))
    if info is None:
        return event_dict
    exc_type, exc, tb = info
    # Frames without their source lines: a line of code can hold literal values too.
    frames = "".join(
        f'  File "{frame.filename}", line {frame.lineno}, in {frame.name}\n'
        for frame in traceback.extract_tb(tb)
    )
    message = f"{exc_type.__name__}: {exc}" if isinstance(exc, DomainError) else exc_type.__name__
    event_dict["exception"] = f"Traceback (most recent call last):\n{frames}{message}"
    return event_dict


def error_where(exc: BaseException, package: str = "finanzas") -> str | None:
    """`module:function:line` of the deepest frame of `package` where `exc` passed."""
    where = None
    for frame, line in traceback.walk_tb(exc.__traceback__):
        module = str(frame.f_globals.get("__name__", ""))
        if module == package or module.startswith(f"{package}."):
            where = f"{module}:{frame.f_code.co_name}:{line}"
    return where


# Fields of the current request that a sync dependency learns (user_id). FastAPI runs sync
# dependencies and endpoints in a thread on a COPY of the context, so a structlog
# `bind_contextvars` there is lost. The middleware sets one dict per request; every copy
# shares that same object, so what the dependency writes reaches every later log line.
_request_fields: ContextVar[dict[str, str] | None] = ContextVar(
    "finanzas_request_fields", default=None
)


def bind_request_user(user_id: str) -> None:
    """Add the pseudonymous user id to every log line of the current request (FR-003)."""
    fields = _request_fields.get()
    if fields is not None:
        fields["user_id"] = user_id


def merge_request_fields(
    _logger: Any, _method: str, event_dict: MutableMapping[str, Any]
) -> MutableMapping[str, Any]:
    for key, value in (_request_fields.get() or {}).items():
        event_dict.setdefault(key, value)
    return event_dict


def add_severity(
    _logger: object, method_name: str, event_dict: MutableMapping[str, Any]
) -> MutableMapping[str, Any]:
    """Cloud Logging maps `severity` in a JSON line to the entry's level (spec 004 R16)."""
    level = str(event_dict.get("level") or method_name).upper()
    event_dict["severity"] = "WARNING" if level == "WARN" else level
    return event_dict


def configure_logging(level: str = "INFO") -> None:
    logging.basicConfig(format="%(message)s", level=level, force=True)
    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            merge_request_fields,
            structlog.processors.add_log_level,
            add_severity,
            structlog.processors.TimeStamper(fmt="iso", utc=True),
            redact_sensitive,
            safe_exc_info,
            structlog.processors.format_exc_info,
            structlog.processors.JSONRenderer(),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(logging.getLevelName(level)),
        logger_factory=structlog.stdlib.LoggerFactory(),
        cache_logger_on_first_use=False,
    )


def get_logger(name: str = "finanzas") -> structlog.stdlib.BoundLogger:
    logger: structlog.stdlib.BoundLogger = structlog.get_logger(name)
    return logger


async def request_context_middleware(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    """Reference, one root span and one `request` log line per operation (spec 003 R1–R3).

    Error handlers leave `outcome`, `error_code` and `error_where` in `request.state`. A 500 is
    answered by Starlette's ServerErrorMiddleware, outside this one, so `call_next` raises:
    the line and the span are still written before the exception goes on.
    """
    ref = resolve_request_ref(request.headers.get(REQUEST_ID_HEADER, ""))
    # request.state survives outside this middleware (the 500 handler runs further out).
    request.state.ref = ref
    structlog.contextvars.clear_contextvars()
    structlog.contextvars.bind_contextvars(ref=ref)
    _request_fields.set({})

    start = time.perf_counter()
    with tracing.span(
        # Only the method until a route template is known (_record renames it): a concrete
        # path (unmatched route, 404) would carry ids into the trace.
        f"HTTP {request.method}",
        {
            "openinference.span.kind": "CHAIN",
            "request.ref": ref,
            "http.request.method": request.method,
        },
        kind=SpanKind.SERVER,
    ) as root:
        try:
            response = await call_next(request)
        except Exception as exc:
            request.state.outcome = "unexpected_error"
            request.state.error_code = type(exc).__name__
            request.state.error_where = error_where(exc)
            _record(request, root, 500, start, error_type=type(exc).__name__)
            raise
        _record(request, root, response.status_code, start)
    response.headers[REQUEST_ID_HEADER] = ref
    return response


def _route_template(request: Request, route: object) -> str | None:
    """Full path template (`/api/v1/accounts/{account_id}`): ids and query never logged.

    The matched route knows its template without the router prefix; the prefix is what
    remains of the real path after removing the route with its parameters filled in.
    """
    template = getattr(route, "path_format", None)
    if not isinstance(template, str):
        return None
    try:
        concrete = template.format(**request.path_params)
    except (KeyError, IndexError, ValueError):
        return template
    path = request.url.path
    return path[: len(path) - len(concrete)] + template if path.endswith(concrete) else template


_LEVELS = {"ok": "info", "business_error": "warning", "unexpected_error": "error"}


def _record(
    request: Request,
    root: tracing.TracedSpan,
    status: int,
    start: float,
    *,
    error_type: str | None = None,
) -> None:
    route = request.scope.get("route")
    template = _route_template(request, route)
    operation = getattr(route, "name", None)
    state = request.state
    outcome: str = getattr(state, "outcome", None) or ("ok" if status < 400 else "business_error")
    fields: dict[str, Any] = {
        "operation": operation,
        "method": request.method,
        "route": template,
        "status": status,
        "outcome": outcome,
        "user_id": getattr(state, "user_id", None),
        "error_code": getattr(state, "error_code", None),
        "error_where": getattr(state, "error_where", None),
        "duration_ms": round((time.perf_counter() - start) * 1000, 1),
    }
    fields = {key: value for key, value in fields.items() if value is not None}
    getattr(get_logger("finanzas.http"), _LEVELS[outcome])("request", **fields)

    if template:
        root.rename(f"{request.method} {template}")
    # No user identifier on spans (spec 004 T074): the log line has user_id, the span has ref.
    root.set(
        {
            "operation": operation,
            "http.route": template,
            "http.response.status_code": status,
            "outcome": outcome,
            "error.code": fields.get("error_code"),
            "error.where": fields.get("error_where"),
            "error.type": error_type,
        }
    )
    if outcome != "ok":
        root.fail()
