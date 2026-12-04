"""Choose speech-to-text and interpreter adapters from configuration (FR-014, research.md R2)."""

from __future__ import annotations

from collections.abc import Sequence

from openai import OpenAI

from finanzas.config import Settings
from finanzas.domain.errors import VoiceDisabledError
from finanzas.domain.ports import EntryInterpreter, SpeechToText
from finanzas.domain.voice import Interpretation, InterpretationContext
from finanzas.infrastructure.ai.openai_interpreter import OpenAICompatibleInterpreter
from finanzas.infrastructure.ai.openai_stt import OpenAISpeechToText


class DisabledVoice:
    """Stand-in when a provider is `disabled` or has no credentials: every call → 503."""

    def transcribe(self, audio: bytes, mime_type: str, hints: Sequence[str]) -> str:
        raise VoiceDisabledError

    def interpret(self, transcript: str, context: InterpretationContext) -> Interpretation:
        raise VoiceDisabledError


def _openai_client(settings: Settings, *, base_url: str | None = None) -> OpenAI | None:
    key = settings.openai_api_key.get_secret_value() if settings.openai_api_key else None
    if not key and base_url is None:
        return None
    return OpenAI(
        # Ollama ignores the key but the SDK requires one.
        api_key=key or "ollama",
        base_url=base_url,
        timeout=settings.ai_timeout_seconds,
        max_retries=1,
    )


def build_speech_to_text(settings: Settings) -> SpeechToText:
    if settings.stt_provider == "openai":
        client = _openai_client(settings)
        if client is not None:
            return OpenAISpeechToText(client, model=settings.stt_model)
    return DisabledVoice()


def build_entry_interpreter(settings: Settings) -> EntryInterpreter:
    if settings.llm_provider == "openai":
        client = _openai_client(settings, base_url=settings.llm_base_url)
        if client is not None:
            provider = "openai-compatible" if settings.llm_base_url else "openai"
            return OpenAICompatibleInterpreter(client, model=settings.llm_model, provider=provider)
    return DisabledVoice()
