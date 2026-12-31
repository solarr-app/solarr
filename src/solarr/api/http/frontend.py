"""First-party web client mounting and asset fallback routes."""

from __future__ import annotations

import mimetypes
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request, status
from starlette.responses import Response

from solarr.api.http.compression import PrecompressedFiles
from solarr.api.http.frontend_cache import FrontendCachePolicy
from solarr.reserved_paths import everything_under


def default_frontend_root() -> Path:
    """Where the packaged web client sits relative to this package."""

    return Path(__file__).resolve().parents[2] / "web" / "client"


def _missing_asset(_request: Request) -> Response:
    raise HTTPException(status.HTTP_404_NOT_FOUND)


def install_frontend(app: FastAPI, frontend_root: Path | None) -> Path:
    """Mount the web client if built and return the path to its ``index.html``."""

    # Minimal container images may omit `.webmanifest` from `/etc/mime.types`;
    # register in strict mode because Starlette's FileResponse calls
    # `mimetypes.guess_type(..., strict=True)`.
    mimetypes.add_type("application/manifest+json", ".webmanifest")

    root = frontend_root or default_frontend_root()
    index = root / "index.html"
    if not index.is_file():
        return index

    app.add_middleware(FrontendCachePolicy)

    assets = root / "assets"
    if assets.is_dir():
        # A concrete mount makes an absent fingerprinted asset a real 404 even
        # when a browser navigation advertises that it accepts HTML.
        app.mount("/assets", PrecompressedFiles(directory=assets), name="frontend-assets")
        # The mount does not match a path holding a line break.
        app.add_route(everything_under("/assets"), _missing_asset, include_in_schema=False)
    # FastAPI's frontend router is lower priority than normal routes. The
    # explicit native catch-all and asset mount above reserve their namespaces.
    app.frontend("/", directory=root, fallback="index.html", check_dir=True)
    return index
