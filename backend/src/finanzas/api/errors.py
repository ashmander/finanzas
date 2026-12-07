"""Map errors to RFC 9457 Problem Details (application/problem+json)."""

from __future__ import annotations

from http import HTTPStatus
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.routing import Match

from finanzas.domain.errors import (
    AudioTooLargeError,
    AuthenticationError,
    BusinessRuleError,
    ConflictError,
    DomainError,
    NotFoundError,
    RegistrationClosedError,
    VoiceDisabledError,
    VoiceProviderError,
    VoiceQuotaExceededError,
)
from finanzas.infrastructure.logging import REQUEST_ID_HEADER, error_where, get_logger

PROBLEM_JSON = "application/problem+json"


class CsrfError(Exception):
    """Missing or invalid X-CSRF-Token on a state-changing request."""


class RateLimitedError(Exception):
    def __init__(self, retry_after_seconds: int) -> None:
        super().__init__("Too many attempts")
        self.retry_after_seconds = retry_after_seconds


def problem_response(
    status: int,
    *,
    request: Request,
    title: str | None = None,
    detail: str | None = None,
    code: str | None = None,
    errors: list[dict[str, str]] | None = None,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    body: dict[str, Any] = {
        "type": f"/problems/{code}" if code else "about:blank",
        "title": title or HTTPStatus(status).phrase,
        "status": status,
        "instance": request.url.path,
    }
    if detail:
        body["detail"] = detail
    if errors:
        body["errors"] = errors
    # What the request log line and root span report (spec 003 data-model.md › 2). Only a
    # 500 without a code is unexpected; everything else is a documented, expected error.
    request.state.outcome = (
        "unexpected_error" if code is None and status >= 500 else ("business_error")
    )
    request.state.error_code = code or f"http_{status}"
    # The operation reference the user can report (spec 003 FR-002). Set here, not only in
    # the logging middleware, because a 500 is answered outside that middleware.
    ref: str | None = getattr(request.state, "ref", None)
    if ref:
        body["reference"] = ref
        headers = (headers or {}) | {REQUEST_ID_HEADER: ref}
    return JSONResponse(body, status_code=status, media_type=PROBLEM_JSON, headers=headers)


def _status_for(error: DomainError) -> int:
    # Voice notes (002 research.md R11) first: some subclass the generic families.
    if isinstance(error, AudioTooLargeError):
        return 413
    if isinstance(error, VoiceQuotaExceededError):
        return 429
    if isinstance(error, VoiceProviderError):
        return 502
    if isinstance(error, VoiceDisabledError):
        return 503
    if isinstance(error, RegistrationClosedError):
        return 403
    if isinstance(error, NotFoundError):
        return 404
    if isinstance(error, ConflictError):
        return 409
    if isinstance(error, AuthenticationError):
        return 401
    if isinstance(error, BusinessRuleError):
        return 422
    return 400


def _field_from_loc(loc: tuple[Any, ...]) -> str:
    parts = [str(p) for p in loc if p not in {"body", "query", "path"}]
    return ".".join(parts) or "body"


_HTTP_METHODS = ("GET", "POST", "PUT", "PATCH", "DELETE")


def _allowed_methods(request: Request) -> str:
    """Methods any route accepts for this path (Starlette lists only the first route's).

    Probes each method through the public `BaseRoute.matches`, so it also works with
    nested routers.
    """
    allowed = [
        method
        for method in _HTTP_METHODS
        if any(
            route.matches({**request.scope, "method": method})[0] is Match.FULL
            for route in request.app.router.routes
        )
    ]
    return ", ".join(allowed)


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(DomainError)
    async def domain_error(request: Request, exc: DomainError) -> JSONResponse:
        request.state.error_where = error_where(exc)
        errors = [{"field": exc.field, "message": exc.message}] if exc.field else None
        headers = (
            {"Retry-After": str(exc.retry_after_seconds)}
            if isinstance(exc, VoiceQuotaExceededError)
            else None
        )
        return problem_response(
            _status_for(exc),
            request=request,
            title=exc.title,
            detail=exc.message if exc.message != exc.title else None,
            code=exc.code,
            errors=errors,
            headers=headers,
        )

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
        errors = [
            {"field": _field_from_loc(tuple(e.get("loc", ()))), "message": str(e.get("msg", ""))}
            for e in exc.errors()
        ]
        return problem_response(
            422, request=request, title="Validation error", code="validation_error", errors=errors
        )

    @app.exception_handler(CsrfError)
    async def csrf_error(request: Request, _exc: CsrfError) -> JSONResponse:
        return problem_response(
            403, request=request, title="Invalid or missing CSRF token", code="csrf"
        )

    @app.exception_handler(RateLimitedError)
    async def rate_limited(request: Request, exc: RateLimitedError) -> JSONResponse:
        return problem_response(
            429,
            request=request,
            title="Too many attempts, try again later",
            code="rate_limited",
            headers={"Retry-After": str(exc.retry_after_seconds)},
        )

    @app.exception_handler(StarletteHTTPException)
    async def http_error(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        detail: str | None = exc.detail if isinstance(exc.detail, str) else None
        if detail == HTTPStatus(exc.status_code).phrase:
            detail = None
        headers = dict(exc.headers) if exc.headers else None
        if exc.status_code == 405:
            headers = (headers or {}) | {"Allow": _allowed_methods(request)}
        return problem_response(exc.status_code, request=request, detail=detail, headers=headers)

    @app.exception_handler(Exception)
    async def unexpected_error(request: Request, exc: Exception) -> JSONResponse:
        # The message is dropped by safe_exc_info; the frames show where it failed.
        get_logger("finanzas.errors").error(
            "unhandled_exception", error_code=type(exc).__name__, exc_info=exc
        )
        response = problem_response(500, request=request)
        request.state.error_code = type(exc).__name__
        return response
