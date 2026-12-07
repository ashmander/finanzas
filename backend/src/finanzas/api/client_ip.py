"""Client IP for the login rate limit behind our own proxies (spec 004 US7, research R10).

Each proxy appends the address it received the request from to X-Forwarded-For, so only the
entries added by *our* infrastructure can be trusted: counted from the right. The left-most
entries are whatever the client sent and can be forged.
"""

from __future__ import annotations

from starlette.requests import Request


def client_ip(request: Request, *, trusted_hops: int) -> str:
    peer = request.client.host if request.client else "unknown"
    if trusted_hops <= 0:
        return peer
    forwarded = request.headers.get("x-forwarded-for", "")
    entries = [entry.strip() for entry in forwarded.split(",") if entry.strip()]
    if len(entries) < trusted_hops:
        return peer
    return entries[-trusted_hops]
