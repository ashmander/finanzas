"""Operation reference (spec 003 FR-001, research.md R1, data-model.md › 1)."""

from __future__ import annotations

import os
import re

import pytest

from finanzas.infrastructure.logging import new_request_ref, resolve_request_ref

SHORT_REF = re.compile(r"^[0-9A-HJKMNP-TV-Z]{4}-[0-9A-HJKMNP-TV-Z]{4}$")


def test_ref_is_eight_crockford_chars_with_a_dash() -> None:
    assert new_request_ref(lambda n: bytes(n)) == "0000-0000"
    assert new_request_ref(lambda n: b"\xff" * n) == "ZZZZ-ZZZZ"
    for _ in range(200):
        assert SHORT_REF.fullmatch(new_request_ref(os.urandom))


def test_ref_never_uses_ambiguous_letters() -> None:
    seen = "".join(new_request_ref(os.urandom) for _ in range(500))
    assert not set(seen) & set("ILOU")


@pytest.mark.parametrize("incoming", ["7K3F-9QXA", "abc.DEF_123-x", "a" * 64])
def test_valid_incoming_ref_is_kept(incoming: str) -> None:
    assert resolve_request_ref(incoming, lambda n: bytes(n)) == incoming


@pytest.mark.parametrize("incoming", ["", "a" * 65, "tiene espacio", "x;drop", "ñ"])
def test_missing_or_invalid_ref_is_replaced_by_a_short_one(incoming: str) -> None:
    assert resolve_request_ref(incoming, lambda n: bytes(n)) == "0000-0000"
