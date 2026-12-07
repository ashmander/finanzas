"""Spec 003 US3 (FR-013, research.md R8): correction rate per field, grouped by the versions
that produced each draft. Pure computation over span dicts as Phoenix returns them."""

from __future__ import annotations

from typing import Any

from evals.voice.drift_report import compute_rates, render_markdown

FIELDS = ("kind", "account", "to_account", "amount", "date", "description", "category")


def _span(name: str, span_id: str, parent: str | None, **attributes: Any) -> dict[str, Any]:
    return {
        "name": name,
        "context": {"trace_id": f"t-{span_id}", "span_id": span_id},
        "parent_id": parent,
        "attributes": attributes,
    }


def _note(
    note: str, llm: str = "gpt-a", prompt: str = "p1", stt: str = "stt-1"
) -> list[dict[str, Any]]:
    return [
        _span("voice.draft", f"d{note}", "root", **{"voice.note_id": note}),
        _span(
            "voice.interpret",
            f"i{note}",
            f"d{note}",
            **{"llm.model_name": llm, "prompt.version": prompt},
        ),
        _span("voice.transcribe", f"s{note}", f"d{note}", **{"llm.model_name": stt}),
    ]


def _outcome(note: str, decision: str, *corrected: str) -> dict[str, Any]:
    attributes: dict[str, Any] = {
        "voice.note_id": note,
        "voice.decision": decision,
        "corrected.count": len(corrected),
    }
    attributes |= {f"corrected.{f}": f in corrected for f in FIELDS}
    return _span("voice.outcome", f"o{note}", "root2", **attributes)


def test_rates_per_field_and_discards_grouped_by_version() -> None:
    spans = [
        *_note("n1"),
        *_note("n2"),
        *_note("n3"),
        *_note("n4"),
        *_note("n5", prompt="p2"),
        _outcome("n1", "confirmed"),
        _outcome("n2", "confirmed", "account"),
        _outcome("n3", "confirmed", "account", "amount"),
        _outcome("n4", "discarded"),
        _outcome("n5", "confirmed", "category"),
    ]
    rows = {(r.llm_model, r.prompt_version, r.stt_model): r for r in compute_rates(spans)}

    old = rows[("gpt-a", "p1", "stt-1")]
    assert old.notes == 4
    assert old.with_outcome == 4
    assert old.discarded == 1
    assert old.confirmed == 3
    assert old.rate("account") == 2 / 3  # over confirmed drafts
    assert old.rate("amount") == 1 / 3
    assert old.rate("category") == 0
    assert old.discard_rate == 1 / 4

    new = rows[("gpt-a", "p2", "stt-1")]
    assert new.notes == 1
    assert new.rate("category") == 1


def test_notes_without_outcome_are_counted_apart() -> None:
    rows = compute_rates([*_note("n1"), *_note("n2"), _outcome("n1", "confirmed")])
    (row,) = rows
    assert row.notes == 2
    assert row.with_outcome == 1
    assert row.confirmed == 1


def test_outcome_without_its_note_is_ignored() -> None:
    assert compute_rates([_outcome("lost", "confirmed", "amount")]) == []


def test_no_confirmed_drafts_gives_no_rate() -> None:
    (row,) = compute_rates([*_note("n1"), _outcome("n1", "discarded")])
    assert row.rate("amount") is None


def test_markdown_lists_every_field() -> None:
    text = render_markdown(compute_rates([*_note("n1"), _outcome("n1", "confirmed", "date")]))
    for field in FIELDS:
        assert field in text
    assert "100 %" in text
