"""Speech-to-text with OpenAI (research.md R3). Audio stays in memory; nothing is logged."""

from __future__ import annotations

import time
from collections.abc import Sequence

import openai
from openai import OpenAI
from opentelemetry.util.types import AttributeValue

from finanzas.domain.errors import VoiceProviderError
from finanzas.infrastructure.tracing import span

_EXTENSIONS = {
    "audio/webm": "webm",
    "audio/mp4": "mp4",
    "audio/ogg": "ogg",
    "audio/wav": "wav",
    "audio/mpeg": "mp3",
}
_MAX_HINTS = 40
# Bump when _PROMPT_BASE/_HINTS_LABEL change (tests/unit/infrastructure/test_prompt_versions.py).
STT_PROMPT_VERSION = "2026-12-06.1"
_PROMPT_BASE = "Nota de gasto, ingreso o transferencia en pesos colombianos."
_HINTS_LABEL = "Nombres posibles:"


def _usage_attributes(usage: object) -> dict[str, AttributeValue | None]:
    """OpenInference token counts (Phoenix prices them) and billed seconds, when reported."""
    attributes: dict[str, AttributeValue | None] = {}
    # Duration-billed models report seconds; gpt-4o-*-transcribe bills audio tokens.
    seconds = getattr(usage, "seconds", None)
    if isinstance(seconds, int | float):
        attributes["audio.provider_ms"] = round(seconds * 1000)
    input_tokens = getattr(usage, "input_tokens", None)
    output_tokens = getattr(usage, "output_tokens", None)
    if isinstance(input_tokens, int) and isinstance(output_tokens, int):
        attributes["llm.token_count.prompt"] = input_tokens
        attributes["llm.token_count.completion"] = output_tokens
        attributes["llm.token_count.total"] = input_tokens + output_tokens
    details = getattr(usage, "input_token_details", None)
    audio_tokens = getattr(details, "audio_tokens", None)
    if isinstance(audio_tokens, int):
        attributes["llm.token_count.prompt_details.audio"] = audio_tokens
    return attributes


def _is_prompt_echo(text: str) -> bool:
    """On silence the model may return its own prompt instead of nothing (T050, note 11)."""
    lowered = text.lower()
    return _PROMPT_BASE.lower()[:40] in lowered or _HINTS_LABEL.lower() in lowered


class OpenAISpeechToText:
    def __init__(self, client: OpenAI, *, model: str) -> None:
        self._client = client
        self._model = model

    def transcribe(self, audio: bytes, mime_type: str, hints: Sequence[str]) -> str:
        base_mime = mime_type.split(";", 1)[0].strip().lower()
        filename = f"note.{_EXTENSIONS.get(base_mime, 'webm')}"
        prompt = _PROMPT_BASE
        if hints:
            prompt += f" {_HINTS_LABEL} " + ", ".join(hints[:_MAX_HINTS]) + "."

        with span(
            "voice.transcribe",
            {
                "openinference.span.kind": "LLM",
                "llm.provider": "openai",
                "llm.model_name": self._model,
                "prompt.version": STT_PROMPT_VERSION,
            },
        ) as current:
            started = time.perf_counter()
            try:
                result = self._client.audio.transcriptions.create(
                    file=(filename, audio, base_mime),
                    model=self._model,
                    language="es",
                    prompt=prompt,
                )
            except openai.OpenAIError as exc:
                current.set({"provider.result": "error", "error.code": type(exc).__name__})
                raise VoiceProviderError from None
            current.set(
                {
                    "latency_ms": round((time.perf_counter() - started) * 1000),
                    "provider.result": "ok",
                }
            )
            current.set(_usage_attributes(getattr(result, "usage", None)))
            text = (result if isinstance(result, str) else result.text).strip()
            if _is_prompt_echo(text):
                current.set({"provider.result": "empty"})
                return ""  # treated as unintelligible (422), like a blank transcript
            return text
