"""Application factory. Run with: uv run fastapi dev src/finanzas/main.py"""

from __future__ import annotations

from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from datetime import timedelta

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from pydantic import SecretStr

from finanzas.api.errors import install_error_handlers, problem_response
from finanzas.api.rate_limit import FixedWindowRateLimiter, LoginRateLimiter
from finanzas.api.routes import (
    accounts,
    auth,
    categories,
    currencies,
    health,
    legal,
    summary,
    transactions,
    transfers,
    voice,
)
from finanzas.api.static import install_spa
from finanzas.config import Settings
from finanzas.domain.ports import Clock
from finanzas.infrastructure.ai.factory import build_entry_interpreter, build_speech_to_text
from finanzas.infrastructure.db import create_db_engine, create_session_factory
from finanzas.infrastructure.logging import configure_logging, request_context_middleware
from finanzas.infrastructure.security import SystemClock
from finanzas.infrastructure.tracing import instrument_engine, setup_tracing, shutdown_tracing

API_PREFIX = "/api/v1"
_DOCS_PATHS = (f"{API_PREFIX}/docs", f"{API_PREFIX}/redoc")

_COMMON_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
}
_API_HEADERS = {
    **_COMMON_HEADERS,
    "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'",
    "Cache-Control": "no-store",
}
# The SPA loads its own scripts and styles, and the voice recorder needs the microphone and
# blob: URLs (spec 004 research R14). Cache-Control for the SPA is set by api/static.py.
_SPA_HEADERS = {
    **_COMMON_HEADERS,
    "Content-Security-Policy": (
        "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
        "media-src 'self' blob:; connect-src 'self'; base-uri 'none'; form-action 'self'; "
        "frame-ancestors 'none'"
    ),
    "Permissions-Policy": "microphone=(self), camera=(), geolocation=()",
}
_HSTS = "max-age=31536000"


VOICE_UPLOAD_PATH = f"{API_PREFIX}/voice-drafts"
# Multipart framing around the audio part (boundaries, headers, duration_ms field).
_MULTIPART_OVERHEAD_BYTES = 16 * 1024


def voice_upload_limit_middleware(
    max_bytes: int,
) -> Callable[[Request, Callable[[Request], Awaitable[Response]]], Awaitable[Response]]:
    """Reject oversized voice uploads from Content-Length, before the body is parsed.

    The multipart parser spools large parts to a temporary file; this keeps oversized audio
    from ever touching the disk (FR-010). The use case re-checks the real size.
    """

    async def middleware(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        if request.method == "POST" and request.url.path == VOICE_UPLOAD_PATH:
            length = request.headers.get("content-length", "")
            if length.isdigit() and int(length) > max_bytes + _MULTIPART_OVERHEAD_BYTES:
                return problem_response(
                    413,
                    request=request,
                    title="Audio file is too large",
                    code="audio_too_large",
                )
        return await call_next(request)

    return middleware


def security_headers_middleware(
    *, hsts: bool
) -> Callable[[Request, Callable[[Request], Awaitable[Response]]], Awaitable[Response]]:
    """Strict headers on the API, a CSP fit for the SPA elsewhere; HSTS only in production."""

    async def middleware(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        response = await call_next(request)
        path = request.url.path
        if path.startswith(_DOCS_PATHS):  # Swagger UI needs scripts/styles (never in production)
            return response
        headers = _API_HEADERS if path.startswith("/api/") or path == "/api" else _SPA_HEADERS
        for name, value in headers.items():
            response.headers.setdefault(name, value)
        if hsts:
            response.headers.setdefault("Strict-Transport-Security", _HSTS)
        return response

    return middleware


# Outside production a missing secret falls back to this fixed key, so a reload or a restart
# does not invalidate the note ids of drafts still open in the browser. Never used in
# production: Settings refuses to start there without a real secret (spec 004 research R9).
_DEV_NOTE_ID_KEY = b"finanzas-development-voice-note-key"


def _note_id_key(secret: SecretStr | None) -> bytes:
    """Key that signs voice note ids (FINANZAS_VOICE_NOTE_SECRET); blank counts as missing."""
    value = secret.get_secret_value().strip() if secret else ""
    return value.encode() if value else _DEV_NOTE_ID_KEY


@asynccontextmanager
async def _lifespan(_app: FastAPI) -> AsyncIterator[None]:
    yield
    shutdown_tracing()


def create_app(settings: Settings | None = None, *, clock: Clock | None = None) -> FastAPI:
    settings = settings or Settings()
    clock = clock or SystemClock()
    configure_logging(settings.log_level)

    is_prod = settings.env == "production"
    app = FastAPI(
        lifespan=_lifespan,
        title="Finanzas API",
        version="1.0.0",
        openapi_url=None if is_prod else f"{API_PREFIX}/openapi.json",
        docs_url=None if is_prod else f"{API_PREFIX}/docs",
        redoc_url=None,
    )

    note_id_key = _note_id_key(settings.voice_note_secret)

    engine = create_db_engine(settings.database_url)
    instrument_engine(engine)
    app.state.settings = settings
    app.state.clock = clock
    app.state.engine = engine
    app.state.session_factory = create_session_factory(engine)
    app.state.login_limiter = LoginRateLimiter(
        max_attempts=settings.login_max_attempts,
        window=timedelta(seconds=settings.login_window_seconds),
        now=clock.now,
    )

    app.state.voice_limiter = FixedWindowRateLimiter(
        max_attempts=settings.voice_per_minute, window=timedelta(minutes=1), now=clock.now
    )
    # Draft outcomes are telemetry (spec 003 R7): their own, generous limit, so reporting an
    # outcome never uses up the 3-notes-per-minute budget.
    app.state.voice_outcome_limiter = FixedWindowRateLimiter(
        max_attempts=30, window=timedelta(minutes=1), now=clock.now
    )
    app.state.note_id_key = note_id_key
    app.state.speech_to_text = build_speech_to_text(settings)
    app.state.entry_interpreter = build_entry_interpreter(settings)
    setup_tracing(
        settings.otel_endpoint,
        settings.otel_headers.get_secret_value() if settings.otel_headers else None,
    )

    install_error_handlers(app)

    for router in (
        health.router,
        legal.router,
        auth.router,
        currencies.router,
        accounts.router,
        categories.router,
        transactions.router,
        summary.router,
        transfers.router,
        voice.router,
    ):
        app.include_router(router, prefix=API_PREFIX)
    if settings.static_dir:
        install_spa(app, settings.static_dir)  # after the routers: never shadows the API

    # Middleware added last runs first: CORS outermost so preflight requests short-circuit.
    app.middleware("http")(voice_upload_limit_middleware(settings.voice_max_bytes))
    app.middleware("http")(security_headers_middleware(hsts=is_prod))
    app.middleware("http")(request_context_middleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "DELETE"],
        allow_headers=["Content-Type", "X-CSRF-Token", "X-Request-ID"],
        expose_headers=["X-Request-ID", "Retry-After"],
    )
    return app


app = create_app()
