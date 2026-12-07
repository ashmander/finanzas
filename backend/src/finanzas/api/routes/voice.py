"""Voice notes → drafts (specs/002-voice-entries/contracts/openapi.yaml).

The audio is read into memory, handed to the use case and dropped with the request: it is
never written to disk or the database (FR-010). The draft is not persisted either; the client
confirms it through POST /transactions or POST /transfers (FR-006, FR-008).
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, Request, UploadFile

from finanzas.api.deps import ClockDep, CurrentUserDep, SettingsDep, UowDep
from finanzas.api.rate_limit import FixedWindowRateLimiter
from finanzas.api.schemas import Problem, VoiceDraftOut, VoiceDraftResultOut, VoiceQuotaOut
from finanzas.application.voice import VoiceDraftService, VoiceLimits, VoiceQuota
from finanzas.domain.errors import DomainError
from finanzas.domain.ports import EntryInterpreter, SpeechToText
from finanzas.infrastructure.tracing import span

router = APIRouter(tags=["voice"])

_problem = {"model": Problem, "content": {"application/problem+json": {}}}


def get_voice_service(
    request: Request, uow: UowDep, clock: ClockDep, settings: SettingsDep
) -> VoiceDraftService:
    stt: SpeechToText = request.app.state.speech_to_text
    interpreter: EntryInterpreter = request.app.state.entry_interpreter
    return VoiceDraftService(
        uow=uow,
        clock=clock,
        stt=stt,
        interpreter=interpreter,
        limits=VoiceLimits(
            max_bytes=settings.voice_max_bytes,
            max_duration_ms=settings.voice_max_duration_ms,
            per_day=settings.voice_per_day,
        ),
    )


VoiceServiceDep = Annotated[VoiceDraftService, Depends(get_voice_service)]


def _quota_out(quota: VoiceQuota) -> VoiceQuotaOut:
    return VoiceQuotaOut(
        limit=quota.limit, used=quota.used, remaining=quota.remaining, resets_at=quota.resets_at
    )


@router.post(
    "/voice-drafts",
    summary="Transcribir e interpretar una nota de voz y devolver un borrador (FR-001..007)",
    responses={
        401: _problem,
        403: _problem,
        409: _problem,
        413: _problem,
        422: _problem,
        429: _problem,
        502: _problem,
        503: _problem,
    },
)
def create_voice_draft(
    request: Request,
    user: CurrentUserDep,
    voice: VoiceServiceDep,
    settings: SettingsDep,
    audio: Annotated[UploadFile, File(description="≤ 512 KB: webm, mp4, ogg, wav o mpeg")],
    duration_ms: Annotated[int, Form(ge=1, description="Duración declarada por el cliente")],
) -> VoiceDraftResultOut:
    limiter: FixedWindowRateLimiter = request.app.state.voice_limiter
    limiter.hit(str(user.id))

    # Read at most one byte over the limit: enough to reject without holding more.
    data = audio.file.read(settings.voice_max_bytes + 1)
    with span("voice.draft", {"audio.bytes": len(data)}) as current:
        try:
            result = voice.create_draft(
                user, audio=data, mime_type=audio.content_type or "", duration_ms=duration_ms
            )
        except DomainError as exc:
            current.set({"voice.result": "error", "error.code": exc.code})
            raise
        draft = result.draft
        if draft.kind is None:
            outcome = "unsupported"
        elif draft.confirmable:
            outcome = "draft"
        else:
            outcome = "clarification"
        current.set(
            {
                "voice.result": outcome,
                "draft.kind": draft.kind.value if draft.kind else None,
                "draft.notice_count": len(draft.notices),
            }
        )

    return VoiceDraftResultOut(
        transcript=result.transcript,
        draft=VoiceDraftOut.from_draft(draft),
        quota=_quota_out(result.quota),
    )


@router.get(
    "/voice-drafts/quota",
    summary="Cuota diaria de notas de voz del usuario (FR-015)",
    responses={401: _problem},
)
def get_voice_quota(user: CurrentUserDep, voice: VoiceServiceDep) -> VoiceQuotaOut:
    return _quota_out(voice.quota(user))
