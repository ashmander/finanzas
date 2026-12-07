"""Users and sessions (data-model.md › User, Session)."""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from finanzas.domain.errors import InvalidTimezoneError

DEFAULT_TIMEZONE = "America/Bogota"


def normalize_email(email: str) -> str:
    """User.email is unique case-insensitively: we store it trimmed and lower-cased."""
    return email.strip().lower()


def validate_timezone(timezone: str | None) -> str:
    """User.timezone MUST be a valid IANA zone; None means the default."""
    if timezone is None:
        return DEFAULT_TIMEZONE
    if "/" not in timezone and timezone != "UTC":
        raise InvalidTimezoneError(field="timezone")
    try:
        ZoneInfo(timezone)
    except (ZoneInfoNotFoundError, ValueError):
        raise InvalidTimezoneError(field="timezone") from None
    return timezone


@dataclass(frozen=True, slots=True)
class DataConsent:
    """Data-processing authorization given at registration (Ley 1581; spec 004
    data-model.md › DataConsent.user_id, DataConsent.policy_version, DataConsent.accepted_at)."""

    user_id: UUID
    policy_version: str
    accepted_at: datetime


@dataclass(frozen=True, slots=True)
class User:
    id: UUID
    email: str
    password_hash: str = field(repr=False)
    timezone: str
    created_at: datetime


@dataclass(frozen=True, slots=True)
class Session:
    id: UUID
    user_id: UUID
    token_hash: str = field(repr=False)
    csrf_token: str = field(repr=False)
    expires_at: datetime
    created_at: datetime

    def is_expired(self, now: datetime) -> bool:
        return now >= self.expires_at

    def needs_refresh(self, now: datetime, ttl: timedelta) -> bool:
        """Sliding expiration: extend only once less than half of the TTL remains."""
        return self.expires_at - now < ttl / 2

    def refreshed(self, now: datetime, ttl: timedelta) -> Session:
        return replace(self, expires_at=now + ttl)
