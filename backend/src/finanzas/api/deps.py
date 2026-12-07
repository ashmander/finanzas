"""FastAPI dependencies: unit of work, services, authenticated user and CSRF check."""

from __future__ import annotations

import secrets
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, Request

from finanzas.api.errors import CsrfError
from finanzas.application.auth import AuthService
from finanzas.config import Settings
from finanzas.domain.errors import AuthenticationError
from finanzas.domain.ports import Clock
from finanzas.domain.users import Session, User
from finanzas.infrastructure.db import SqlAlchemyUnitOfWork
from finanzas.infrastructure.logging import bind_request_user
from finanzas.infrastructure.security import Argon2PasswordHasher, SecureTokenService

SESSION_COOKIE = "session"
CSRF_HEADER = "X-CSRF-Token"
_SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})

_hasher = Argon2PasswordHasher()
_tokens = SecureTokenService()


def get_settings(request: Request) -> Settings:
    settings: Settings = request.app.state.settings
    return settings


def get_clock(request: Request) -> Clock:
    clock: Clock = request.app.state.clock
    return clock


def get_uow(request: Request) -> Iterator[SqlAlchemyUnitOfWork]:
    uow = SqlAlchemyUnitOfWork(request.app.state.session_factory)
    try:
        yield uow
    finally:
        uow.close()


UowDep = Annotated[SqlAlchemyUnitOfWork, Depends(get_uow)]
SettingsDep = Annotated[Settings, Depends(get_settings)]
ClockDep = Annotated[Clock, Depends(get_clock)]


def get_auth_service(uow: UowDep, clock: ClockDep, settings: SettingsDep) -> AuthService:
    # data-model.md › Invitación: an empty list means open registration (never in production,
    # where Settings refuses to start without it).
    invited = settings.invited_emails
    return AuthService(
        uow=uow,
        clock=clock,
        hasher=_hasher,
        tokens=_tokens,
        session_ttl=settings.session_ttl,
        is_invited=invited.__contains__ if invited else None,
    )


AuthServiceDep = Annotated[AuthService, Depends(get_auth_service)]


@dataclass(frozen=True, slots=True)
class CurrentSession:
    user: User
    session: Session


def get_current_session(request: Request, auth: AuthServiceDep) -> CurrentSession:
    """Require a valid session cookie; on state-changing methods also require the CSRF token."""
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        raise AuthenticationError
    user, session = auth.authenticate(token)
    # Pseudonymous id for the request log line and root span (spec 003 FR-003). Never the
    # e-mail. request.state is read by the middleware; bind_request_user serves the other log
    # lines (this sync dependency runs on a copy of the context: contextvars would be lost).
    request.state.user_id = str(user.id)
    bind_request_user(str(user.id))
    if request.method not in _SAFE_METHODS:
        sent = request.headers.get(CSRF_HEADER, "")
        if not secrets.compare_digest(sent.encode(), session.csrf_token.encode()):
            raise CsrfError
    return CurrentSession(user=user, session=session)


CurrentSessionDep = Annotated[CurrentSession, Depends(get_current_session)]


def get_current_user(current: CurrentSessionDep) -> User:
    return current.user


CurrentUserDep = Annotated[User, Depends(get_current_user)]
