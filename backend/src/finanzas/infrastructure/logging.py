"""Structured JSON logging with request correlation and redaction (constitution V, VII)."""

from __future__ import annotations

import logging
import os
import re
import time
from collections.abc import Awaitable, Callable, MutableMapping
from typing import Any

import structlog
from starlette.requests import Request
from starlette.responses import Response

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


def configure_logging(level: str = "INFO") -> None:
    logging.basicConfig(format="%(message)s", level=level, force=True)
    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso", utc=True),
            redact_sensitive,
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
    """Assign the operation reference, bind it to the log context and log one line per request."""
    ref = resolve_request_ref(request.headers.get(REQUEST_ID_HEADER, ""))
    # request.state survives outside this middleware (the 500 handler runs further out).
    request.state.ref = ref
    structlog.contextvars.clear_contextvars()
    structlog.contextvars.bind_contextvars(ref=ref)

    start = time.perf_counter()
    response = await call_next(request)
    get_logger("finanzas.http").info(
        "request",
        method=request.method,
        path=request.url.path,
        status=response.status_code,
        duration_ms=round((time.perf_counter() - start) * 1000, 1),
    )
    response.headers[REQUEST_ID_HEADER] = ref
    return response
