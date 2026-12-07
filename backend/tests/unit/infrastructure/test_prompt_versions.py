"""Spec 003 research.md R6: every change to the prompts or the schema bumps its version, so a
drift in the correction rate can be grouped by the version that produced each draft.

If this test fails after editing a prompt, bump the version constant next to it and update the
hash here in the same commit.
"""

from __future__ import annotations

import hashlib
import json
from datetime import date

from finanzas.domain.categories import CategoryKind
from finanzas.domain.voice import ContextAccount, ContextCategory, InterpretationContext
from finanzas.infrastructure.ai import openai_interpreter, openai_stt

PINNED = {
    "interpreter_prompt": ("2026-12-07.2", "ba479aa9b35eff77"),
    "interpreter_schema": ("2026-12-04.1", "53b3a929e49811d3"),
    "stt_prompt": ("2026-12-06.1", "7697e5d913dcdf5a"),
}


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def _sample_schema() -> str:
    sample = InterpretationContext.of(
        today=date(2026, 1, 1),
        accounts=[ContextAccount("a1", "X", "COP")],
        categories=[ContextCategory("c1", "Y", CategoryKind.EXPENSE)],
        account_ids={},
        category_ids={},
    )
    return json.dumps(openai_interpreter.response_schema(sample), sort_keys=True)


def current() -> dict[str, tuple[str, str]]:
    return {
        "interpreter_prompt": (
            openai_interpreter.PROMPT_VERSION,
            _sha(openai_interpreter.SYSTEM_PROMPT),
        ),
        "interpreter_schema": (openai_interpreter.SCHEMA_VERSION, _sha(_sample_schema())),
        "stt_prompt": (
            openai_stt.STT_PROMPT_VERSION,
            _sha(openai_stt._PROMPT_BASE + openai_stt._HINTS_LABEL),
        ),
    }


def test_prompt_and_schema_changes_bump_their_version() -> None:
    assert current() == PINNED
