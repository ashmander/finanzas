"""Voice note → draft use case (spec 002 FR-001..017, research.md R1, R6, R7).

Order matters for cost: every check that can fail without a provider call runs first, so a
rejected note costs nothing. Nothing here is persisted except the daily usage counter.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from finanzas.domain.accounts import AccountStatus
from finanzas.domain.errors import (
    AudioEmptyError,
    AudioTooLargeError,
    AudioTooLongError,
    AudioUnintelligibleError,
    AudioUnsupportedError,
    NoActiveAccountsError,
    VoiceQuotaExceededError,
)
from finanzas.domain.ports import Clock, EntryInterpreter, SpeechToText, UnitOfWork
from finanzas.domain.users import User
from finanzas.domain.voice import VoiceDraft, build_context, build_draft

TRANSCRIPT_MAX_LENGTH = 2000
ALLOWED_MIME_TYPES = frozenset({"audio/webm", "audio/mp4", "audio/ogg", "audio/wav", "audio/mpeg"})


@dataclass(frozen=True, slots=True)
class VoiceLimits:
    max_bytes: int
    max_duration_ms: int
    per_day: int


@dataclass(frozen=True, slots=True)
class VoiceQuota:
    limit: int
    used: int
    resets_at: datetime

    @property
    def remaining(self) -> int:
        return max(0, self.limit - self.used)


@dataclass(frozen=True, slots=True)
class VoiceDraftResult:
    transcript: str
    draft: VoiceDraft
    quota: VoiceQuota
    # Sizes of what the interpreter could choose from, for the trace (spec 003 FR-011).
    context_accounts: int = 0
    context_categories: int = 0


def base_mime_type(mime_type: str) -> str:
    return mime_type.split(";", 1)[0].strip().lower()


class VoiceDraftService:
    def __init__(
        self,
        *,
        uow: UnitOfWork,
        clock: Clock,
        stt: SpeechToText,
        interpreter: EntryInterpreter,
        limits: VoiceLimits,
    ) -> None:
        self._uow = uow
        self._clock = clock
        self._stt = stt
        self._interpreter = interpreter
        self._limits = limits

    # --- quota (FR-015) ---------------------------------------------------------------------

    def _local_day(self, user: User) -> tuple[date, datetime]:
        """The user's current calendar day and the UTC instant of its next midnight."""
        zone = ZoneInfo(user.timezone)
        today = self._clock.now().astimezone(zone).date()
        midnight = datetime.combine(today + timedelta(days=1), time(), tzinfo=zone)
        return today, midnight.astimezone(UTC)

    def quota(self, user: User) -> VoiceQuota:
        today, resets_at = self._local_day(user)
        with self._uow as uow:
            used = uow.voice_usage.count(user.id, today)
        return VoiceQuota(limit=self._limits.per_day, used=used, resets_at=resets_at)

    # --- draft --------------------------------------------------------------------------------

    def _validate_audio(self, audio: bytes, mime_type: str, duration_ms: int) -> None:
        if not audio:
            raise AudioEmptyError(field="audio")
        if len(audio) > self._limits.max_bytes:
            raise AudioTooLargeError(field="audio")
        if duration_ms > self._limits.max_duration_ms:
            raise AudioTooLongError(field="duration_ms")
        if base_mime_type(mime_type) not in ALLOWED_MIME_TYPES:
            raise AudioUnsupportedError(field="audio")

    def create_draft(
        self, user: User, *, audio: bytes, mime_type: str, duration_ms: int
    ) -> VoiceDraftResult:
        self._validate_audio(audio, mime_type, duration_ms)
        today, resets_at = self._local_day(user)

        with self._uow as uow:
            used = uow.voice_usage.count(user.id, today)
            if used >= self._limits.per_day:
                retry = (resets_at - self._clock.now()).total_seconds()
                raise VoiceQuotaExceededError(max(1, int(retry)))

            accounts = uow.accounts.list_for_user(user.id, [AccountStatus.ACTIVE])
            if not accounts:
                raise NoActiveAccountsError
            context = build_context(
                today=today,
                accounts=accounts,
                categories=uow.categories.list_visible(user.id, None),
            )

            # Provider errors propagate without counting (system failure, not the user's).
            transcript = self._stt.transcribe(audio, base_mime_type(mime_type), context.hints)
            transcript = transcript.strip()[:TRANSCRIPT_MAX_LENGTH]
            if not transcript:
                # The provider was paid: an unintelligible note counts (analyze B1).
                uow.voice_usage.increment(user.id, today)
                uow.commit()
                raise AudioUnintelligibleError

            draft = build_draft(self._interpreter.interpret(transcript, context), context)
            uow.voice_usage.increment(user.id, today)
            uow.commit()

        quota = VoiceQuota(limit=self._limits.per_day, used=used + 1, resets_at=resets_at)
        return VoiceDraftResult(
            transcript=transcript,
            draft=draft,
            quota=quota,
            context_accounts=len(context.accounts),
            context_categories=len(context.categories),
        )
