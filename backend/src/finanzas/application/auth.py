"""Authentication use cases: register, login, authenticate (sliding session), logout."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import timedelta
from uuid import UUID

from finanzas.application.data_policy import CURRENT_POLICY_VERSION
from finanzas.domain.errors import (
    AuthenticationError,
    DuplicateEmailError,
    PolicyVersionOutdatedError,
    RegistrationClosedError,
)
from finanzas.domain.ids import new_id
from finanzas.domain.ports import Clock, PasswordHasher, TokenService, UnitOfWork
from finanzas.domain.users import DataConsent, Session, User, normalize_email, validate_timezone

# Verified when the email is unknown so both failure paths cost the same (no user enumeration).
_TIMING_DECOY_PASSWORD = "timing-decoy-password"  # noqa: S105 - not a credential


@dataclass(frozen=True, slots=True)
class LoginResult:
    user: User
    token: str
    csrf_token: str


class AuthService:
    def __init__(
        self,
        *,
        uow: UnitOfWork,
        clock: Clock,
        hasher: PasswordHasher,
        tokens: TokenService,
        session_ttl: timedelta,
        is_invited: Callable[[str], bool] | None = None,
    ) -> None:
        self._uow = uow
        # None = open registration (development/test without an invitation list).
        self._is_invited = is_invited
        self._clock = clock
        self._hasher = hasher
        self._tokens = tokens
        self._ttl = session_ttl
        self._decoy_hash: str | None = None

    def register(
        self,
        email: str,
        password: str,
        accepted_policy_version: str,
        timezone: str | None = None,
    ) -> User:
        """Create the user and record the data-processing consent in one transaction
        (spec 004 FR-015, FR-016)."""
        normalized = normalize_email(email)
        # Before looking for duplicates: the answer must not reveal whether the email exists.
        if self._is_invited is not None and not self._is_invited(normalized):
            raise RegistrationClosedError
        if accepted_policy_version != CURRENT_POLICY_VERSION:
            raise PolicyVersionOutdatedError
        tz = validate_timezone(timezone)
        with self._uow as uow:
            if uow.users.get_by_email(normalized) is not None:
                raise DuplicateEmailError(field="email")
            user = User(
                id=new_id(),
                email=normalized,
                password_hash=self._hasher.hash(password),
                timezone=tz,
                created_at=self._clock.now(),
            )
            uow.users.add(user)
            uow.consents.add(
                DataConsent(
                    user_id=user.id,
                    policy_version=accepted_policy_version,
                    accepted_at=user.created_at,
                )
            )
            uow.commit()
        return user

    def login(self, email: str, password: str) -> LoginResult:
        with self._uow as uow:
            user = uow.users.get_by_email(normalize_email(email))
            if user is None:
                self._hasher.verify(self._timing_decoy(), password)
                raise AuthenticationError("Invalid email or password")
            if not self._hasher.verify(user.password_hash, password):
                raise AuthenticationError("Invalid email or password")

            token = self._tokens.new_token()
            csrf_token = self._tokens.new_token()
            now = self._clock.now()
            uow.sessions.add(
                Session(
                    id=new_id(),
                    user_id=user.id,
                    token_hash=self._tokens.hash_token(token),
                    csrf_token=csrf_token,
                    expires_at=now + self._ttl,
                    created_at=now,
                )
            )
            uow.commit()
        return LoginResult(user=user, token=token, csrf_token=csrf_token)

    def authenticate(self, token: str) -> tuple[User, Session]:
        now = self._clock.now()
        with self._uow as uow:
            session = uow.sessions.get_by_token_hash(self._tokens.hash_token(token))
            if session is None:
                raise AuthenticationError
            if session.is_expired(now):
                uow.sessions.delete(session.id)
                uow.commit()
                raise AuthenticationError
            user = uow.users.get(session.user_id)
            if user is None:
                raise AuthenticationError
            if session.needs_refresh(now, self._ttl):
                session = session.refreshed(now, self._ttl)
                uow.sessions.update_expiry(session.id, session.expires_at)
                uow.commit()
        return user, session

    def logout(self, session_id: UUID) -> None:
        with self._uow as uow:
            uow.sessions.delete(session_id)
            uow.commit()

    def _timing_decoy(self) -> str:
        if self._decoy_hash is None:
            self._decoy_hash = self._hasher.hash(_TIMING_DECOY_PASSWORD)
        return self._decoy_hash
