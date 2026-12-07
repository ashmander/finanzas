"""Speech-to-text with OpenAI (research.md R3). Audio stays in memory; nothing is logged."""

from __future__ import annotations

import time
from collections.abc import Sequence

import openai
from openai import OpenAI

from finanzas.domain.errors import VoiceProviderError
from finanzas.infrastructure.tracing import voice_span

_EXTENSIONS = {
    "audio/webm": "webm",
    "audio/mp4": "mp4",
    "audio/ogg": "ogg",
    "audio/wav": "wav",
    "audio/mpeg": "mp3",
}
_MAX_HINTS = 40
_PROMPT_BASE = "Nota de gasto, ingreso o transferencia en pesos colombianos."
_HINTS_LABEL = "Nombres posibles:"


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

        with voice_span(
            "voice.transcribe", provider="openai", model=self._model, audio_bytes=len(audio)
        ) as span:
            started = time.perf_counter()
            try:
                result = self._client.audio.transcriptions.create(
                    file=(filename, audio, base_mime),
                    model=self._model,
                    language="es",
                    prompt=prompt,
                )
            except openai.OpenAIError as exc:
                span.set(outcome="error", error_code=type(exc).__name__)
                raise VoiceProviderError from None
            span.set(latency_ms=round((time.perf_counter() - started) * 1000), outcome="ok")
            usage = getattr(result, "usage", None)
            # Duration-billed models report seconds; gpt-4o-*-transcribe bills audio tokens.
            seconds = getattr(usage, "seconds", None)
            if isinstance(seconds, int | float):
                span.set(audio_ms=round(seconds * 1000))
            input_tokens = getattr(usage, "input_tokens", None)
            output_tokens = getattr(usage, "output_tokens", None)
            if isinstance(input_tokens, int) and isinstance(output_tokens, int):
                span.set(input_tokens=input_tokens, output_tokens=output_tokens)
            text = (result if isinstance(result, str) else result.text).strip()
            if _is_prompt_echo(text):
                span.set(outcome="empty")
                return ""  # treated as unintelligible (422), like a blank transcript
            return text
