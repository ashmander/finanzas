"""Application factory. Run with: uv run fastapi dev src/finanzas/main.py"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from datetime import timedelta

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware

from finanzas.api.errors import install_error_handlers
from finanzas.api.rate_limit import LoginRateLimiter
from finanzas.api.routes import (
    accounts,
    auth,
    categories,
    currencies,
    health,
    summary,
    transactions,
    transfers,
)
from finanzas.config import Settings
from finanzas.domain.ports import Clock
from finanzas.infrastructure.db import create_db_engine, create_session_factory
from finanzas.infrastructure.logging import configure_logging, request_context_middleware
from finanzas.infrastructure.security import SystemClock

API_PREFIX = "/api/v1"
_DOCS_PATHS = (f"{API_PREFIX}/docs", f"{API_PREFIX}/redoc")

_SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'",
    "Cache-Control": "no-store",
}


async def security_headers_middleware(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    response = await call_next(request)
    if not request.url.path.startswith(_DOCS_PATHS):  # Swagger UI needs scripts/styles
        for name, value in _SECURITY_HEADERS.items():
            response.headers.setdefault(name, value)
    return response


def create_app(settings: Settings | None = None, *, clock: Clock | None = None) -> FastAPI:
    settings = settings or Settings()
    clock = clock or SystemClock()
    configure_logging(settings.log_level)

    is_prod = settings.env == "production"
    app = FastAPI(
        title="Finanzas API",
        version="1.0.0",
        openapi_url=None if is_prod else f"{API_PREFIX}/openapi.json",
        docs_url=None if is_prod else f"{API_PREFIX}/docs",
        redoc_url=None,
    )

    engine = create_db_engine(settings.database_url)
    app.state.settings = settings
    app.state.clock = clock
    app.state.engine = engine
    app.state.session_factory = create_session_factory(engine)
    app.state.login_limiter = LoginRateLimiter(
        max_attempts=settings.login_max_attempts,
        window=timedelta(seconds=settings.login_window_seconds),
        now=clock.now,
    )

    install_error_handlers(app)

    for router in (
        health.router,
        auth.router,
        currencies.router,
        accounts.router,
        categories.router,
        transactions.router,
        summary.router,
        transfers.router,
    ):
        app.include_router(router, prefix=API_PREFIX)

    # Middleware added last runs first: CORS outermost so preflight requests short-circuit.
    app.middleware("http")(security_headers_middleware)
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
