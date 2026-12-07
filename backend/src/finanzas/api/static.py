"""Serve the compiled SPA from the API, so both share one origin (spec 004 research R3).

Only used by the production image (FINANZAS_STATIC_DIR); in development Vite serves the SPA
and proxies /api.
"""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse

API_PATH_PREFIX = "api/"
_ASSETS_PREFIX = "assets/"
# Vite puts a content hash in every file name under assets/: safe to cache forever.
_IMMUTABLE = "public, max-age=31536000, immutable"
_REVALIDATE = "no-cache"


def install_spa(app: FastAPI, static_dir: str) -> None:
    """Catch-all GET route, registered after the API routers so it never shadows them."""
    root = Path(static_dir).resolve()
    index = root / "index.html"

    @app.api_route("/{path:path}", methods=["GET", "HEAD"], include_in_schema=False)
    def spa(path: str) -> FileResponse:
        if path.startswith(API_PATH_PREFIX):
            raise HTTPException(status_code=404)
        file = _existing_file(root, path)
        if file is not None:
            cache = _IMMUTABLE if path.startswith(_ASSETS_PREFIX) else _REVALIDATE
            return FileResponse(file, headers={"Cache-Control": cache})
        if path.startswith(_ASSETS_PREFIX):
            raise HTTPException(status_code=404)
        # Client-side route (/accounts/123, /privacidad...): the SPA decides what to show.
        return FileResponse(index, headers={"Cache-Control": _REVALIDATE})


def _existing_file(root: Path, path: str) -> Path | None:
    if not path:
        return None
    try:
        candidate = (root / path).resolve()
        if not candidate.is_relative_to(root) or not candidate.is_file():
            return None
    except (OSError, ValueError):  # e.g. a NUL byte in the path
        return None
    return candidate
