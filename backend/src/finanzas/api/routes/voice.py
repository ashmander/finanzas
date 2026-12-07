"""Voice notes → drafts (specs/002-voice-entries/contracts/openapi.yaml).

The audio is read into memory, handed to the use case and dropped with the request: it is
never written to disk or the database (FR-010). The draft is not persisted either; the client
confirms it through POST /transactions or POST /transfers (FR-006, FR-008).
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, Path, Request, Response, UploadFile
from fastapi.exceptions import RequestValidationError
from opentelemetry.trace import Link
from opentelemetry.util.types import AttributeValue

from finanzas.api.deps import ClockDep, CurrentUserDep, SettingsDep, UowDep
from finanzas.api.rate_limit import FixedWindowRateLimiter
from finanzas.api.schemas import (
    NOTE_ID_PATTERN,
    Problem,
    VoiceDraftOut,
    VoiceDraftOutcomeIn,
    VoiceDraftResultOut,
    VoiceQuotaOut,
)
from finanzas.application.voice import (
    VoiceDraftResult,
    VoiceDraftService,
    VoiceLimits,
    VoiceQuota,
    base_mime_type,
)
from finanzas.domain.errors import AudioUnintelligibleError, DomainError, NotFoundError
from finanzas.domain.ports import EntryInterpreter, SpeechToText
from finanzas.domain.voice import VoiceDraft, VoiceDraftKind
from finanzas.infrastructure.logging import get_logger
from finanzas.infrastructure.tracing import (
    CORRECTABLE_FIELDS,
    browser_family,
    current_note_id,
    duration_bucket,
    parse_note_id,
    sign_note_id,
    span,
    verify_note_id,
)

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
    browser, mobile = browser_family(request.headers.get("user-agent", ""))
    with span(
        "voice.draft",
        {
            "openinference.span.kind": "CHAIN",
            "audio.bytes": len(data),
            "audio.mime": base_mime_type(audio.content_type or ""),
            "audio.duration_bucket": duration_bucket(duration_ms),
            "client.browser": browser,
            "client.mobile": mobile,
        },
    ) as current:
        note_id = current_note_id()
        current.set({"voice.note_id": note_id})
        try:
            result = voice.create_draft(
                user, audio=data, mime_type=audio.content_type or "", duration_ms=duration_ms
            )
        except DomainError as exc:
            silence = isinstance(exc, AudioUnintelligibleError)
            current.set({"voice.result": "silence" if silence else "error", "error.code": exc.code})
            raise
        current.set(_draft_attributes(result))

    return VoiceDraftResultOut(
        transcript=result.transcript,
        draft=VoiceDraftOut.from_draft(result.draft),
        quota=_quota_out(result.quota),
        note_id=sign_note_id(note_id, str(user.id), request.app.state.note_id_key),
    )


def _draft_attributes(result: VoiceDraftResult) -> dict[str, AttributeValue | None]:
    """What was detected and interpreted, without any content (data-model.md › voice.draft)."""
    draft = result.draft
    if draft.kind is None:
        outcome = "unsupported"
    elif draft.confirmable:
        outcome = "draft"
    else:
        outcome = "clarification"
    attributes: dict[str, AttributeValue | None] = {
        "voice.result": outcome,
        "draft.kind": draft.kind.value if draft.kind else None,
        "draft.notice_count": len(draft.notices),
        "context.accounts": result.context_accounts,
        "context.categories": result.context_categories,
        "transcript.words": len(result.transcript.split()),
    }
    if draft.kind is not None:
        attributes |= _resolution(draft)
    return attributes


def _resolution(draft: VoiceDraft) -> dict[str, AttributeValue | None]:
    if draft.kind is VoiceDraftKind.TRANSFER:
        fields = {
            "from_account": draft.from_account_id,
            "to_account": draft.to_account_id,
            "amount": draft.amount,
            "description": draft.description,
        }
        return {
            "draft.null_fields": [name for name, value in fields.items() if value is None],
            "draft.account_resolved": None not in (draft.from_account_id, draft.to_account_id),
        }
    fields = {
        "account": draft.account_id,
        "amount": draft.amount,
        "description": draft.description,
        "category": draft.category_id,
    }
    return {
        "draft.null_fields": [name for name, value in fields.items() if value is None],
        "draft.account_resolved": draft.account_id is not None,
        "draft.category_resolved": draft.category_id is not None,
    }


@router.post(
    "/voice-drafts/{note_id}/outcome",
    status_code=204,
    summary="Registrar si el borrador de voz se confirmó o descartó (spec 003 FR-012)",
    responses={
        400: _problem,
        401: _problem,
        403: _problem,
        404: _problem,
        422: _problem,
        429: _problem,
    },
)
def record_voice_outcome(
    request: Request,
    user: CurrentUserDep,
    body: VoiceDraftOutcomeIn,
    note_id: Annotated[str, Path(pattern=NOTE_ID_PATTERN)],
) -> Response:
    """Telemetry only: no value is received, nothing is persisted, the quota is unchanged.

    Only the user the note was signed for may report it: another user's note is not found."""
    # Before verifying: forged or foreign ids count against the limit too.
    limiter: FixedWindowRateLimiter = request.app.state.voice_outcome_limiter
    limiter.hit(str(user.id))
    plain_id = verify_note_id(note_id, str(user.id), request.app.state.note_id_key)
    if plain_id is None:
        raise NotFoundError("Voice note not found")
    note = parse_note_id(plain_id)
    if note is None:  # the pattern allows an all-zero id, which is not a valid span
        raise RequestValidationError(
            [{"loc": ("path", "note_id"), "msg": "Invalid note id", "type": "value_error"}]
        )

    corrected = set(body.corrected_fields)
    with span(
        "voice.outcome",
        {
            "voice.note_id": plain_id,
            "user.id": str(user.id),
            "voice.decision": body.outcome,
            "corrected.count": len(corrected),
            **{f"corrected.{name}": name in corrected for name in CORRECTABLE_FIELDS},
        },
        links=[Link(note)],
    ):
        get_logger("finanzas.voice").info(
            "voice_outcome",
            note_id=plain_id,
            decision=body.outcome,
            corrected_fields=sorted(corrected),
        )
    return Response(status_code=204)


@router.get(
    "/voice-drafts/quota",
    summary="Cuota diaria de notas de voz del usuario (FR-015)",
    responses={401: _problem},
)
def get_voice_quota(user: CurrentUserDep, voice: VoiceServiceDep) -> VoiceQuotaOut:
    return _quota_out(voice.quota(user))
