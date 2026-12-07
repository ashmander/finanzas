"""Real client IP behind our own proxies (spec 004 US7, research R10)."""

from __future__ import annotations

import pytest
from starlette.requests import Request

from finanzas.api.client_ip import client_ip


def make_request(peer: str | None, forwarded_for: str | None = None) -> Request:
    headers = [] if forwarded_for is None else [(b"x-forwarded-for", forwarded_for.encode())]
    scope = {
        "type": "http",
        "method": "POST",
        "path": "/api/v1/auth/login",
        "headers": headers,
        "client": None if peer is None else (peer, 51234),
    }
    return Request(scope)


def test_without_trusted_hops_uses_the_socket_peer() -> None:
    assert client_ip(make_request("10.0.0.1", "1.2.3.4"), trusted_hops=0) == "10.0.0.1"


@pytest.mark.parametrize(("hops", "expected"), [(1, "9.9.9.9"), (2, "1.2.3.4")])
def test_counts_trusted_entries_from_the_right(hops: int, expected: str) -> None:
    request = make_request("169.254.1.1", "1.2.3.4, 9.9.9.9")

    assert client_ip(request, trusted_hops=hops) == expected


def test_spoofed_left_entries_do_not_change_the_result() -> None:
    honest = make_request("169.254.1.1", "9.9.9.9")
    spoofed = make_request("169.254.1.1", "6.6.6.6, 7.7.7.7, 9.9.9.9")

    assert client_ip(honest, trusted_hops=1) == client_ip(spoofed, trusted_hops=1) == "9.9.9.9"


@pytest.mark.parametrize("forwarded_for", [None, "", " , ", "1.2.3.4"])
def test_too_few_entries_fall_back_to_the_peer(forwarded_for: str | None) -> None:
    request = make_request("169.254.1.1", forwarded_for)

    assert client_ip(request, trusted_hops=2) == "169.254.1.1"


def test_entries_are_trimmed() -> None:
    assert client_ip(make_request("x", " 1.2.3.4 ,  9.9.9.9 "), trusted_hops=1) == "9.9.9.9"


def test_unknown_peer() -> None:
    assert client_ip(make_request(None), trusted_hops=0) == "unknown"
