from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from solarr.api.app import create_app


def _frontend(root: Path) -> Path:
    assets = root / "assets"
    assets.mkdir(parents=True)
    (root / "index.html").write_text("<!doctype html><title>Solarr</title>")
    (assets / "application-ABC123.js").write_text("globalThis.solarr = true")
    return root


def test_frontend_serves_the_shell_history_routes_and_immutable_assets(tmp_path: Path) -> None:
    app = create_app(
        tmp_path / "library.db",
        "api-secret",
        frontend_root=_frontend(tmp_path / "frontend"),
    )

    with TestClient(app) as client:
        root = client.get("/")
        history_route = client.get("/library/movie/blade-runner", headers={"Accept": "text/html"})
        head = client.head("/activity", headers={"Accept": "text/html"})
        asset = client.get("/assets/application-ABC123.js")

    assert root.status_code == 200 and "<title>Solarr</title>" in root.text
    assert root.headers["cache-control"] == "no-cache"
    assert history_route.status_code == 200 and history_route.text == root.text
    assert head.status_code == 200 and head.content == b""
    assert asset.text == "globalThis.solarr = true"
    assert asset.headers["cache-control"] == "public, max-age=31536000, immutable"


def test_frontend_serves_web_manifest_with_manifest_mime_type_and_no_cache(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import mimetypes

    monkeypatch.delitem(mimetypes.types_map, ".webmanifest", raising=False)
    root = _frontend(tmp_path / "frontend")
    (root / "manifest.webmanifest").write_text('{"name":"Solarr"}', encoding="utf-8")
    app = create_app(tmp_path / "library.db", "api-secret", frontend_root=root)

    with TestClient(app) as client:
        response = client.get("/manifest.webmanifest")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/manifest+json")
    assert response.headers["cache-control"] == "no-cache"
    assert response.headers["x-content-type-options"] == "nosniff"


def test_frontend_never_turns_missing_api_or_asset_paths_into_html(tmp_path: Path) -> None:
    app = create_app(
        tmp_path / "library.db",
        "api-secret",
        frontend_root=_frontend(tmp_path / "frontend"),
    )

    with TestClient(app) as client:
        health = client.get("/api/v1/health", headers={"X-Api-Key": "api-secret"})
        missing_native = client.get("/api/v1/not-a-route", headers={"Accept": "text/html"})
        missing_compat = client.get("/sonarr/api/v3/not-a-route", headers={"Accept": "text/html"})
        missing_asset = client.get("/assets/missing.js", headers={"Accept": "text/html"})
        openapi_anonymous = client.get("/openapi.json")
        openapi = client.get("/openapi.json", headers={"X-Api-Key": "api-secret"})
        docs = client.get("/docs", headers={"Accept": "application/json"})

    assert health.json() == {"status": "ok"}
    assert missing_native.status_code == 404
    assert missing_native.headers["content-type"].startswith("application/json")
    assert missing_compat.status_code == 404
    assert "text/html" not in missing_compat.headers.get("content-type", "")
    assert missing_asset.status_code == 404
    assert openapi_anonymous.status_code == 401
    assert openapi.status_code == 200
    assert docs.status_code == 404


@pytest.mark.parametrize("tail", ["x%0A", "x%0Ay", "%0A"])
@pytest.mark.parametrize("namespace", ["/api", "/sonarr", "/radarr", "/readarr", "/assets"])
def test_a_line_break_does_not_leave_a_reserved_namespace(
    tmp_path: Path, namespace: str, tail: str
) -> None:
    app = create_app(
        tmp_path / "library.db",
        "api-secret",
        frontend_root=_frontend(tmp_path / "frontend"),
    )

    with TestClient(app) as client:
        response = client.get(f"{namespace}/{tail}", headers={"Accept": "text/html"})

    assert response.status_code == 404
    assert "text/html" not in response.headers.get("content-type", "")
    assert "immutable" not in response.headers.get("cache-control", "")


def test_security_headers_protect_web_client_and_skip_compat(tmp_path: Path) -> None:
    """Set nosniff, X-Frame-Options, and CSP with inline script hashes."""

    import base64
    import hashlib

    root = tmp_path / "frontend"
    assets = root / "assets"
    assets.mkdir(parents=True)
    inline = "window.__solarr=1;"
    expected_hash = base64.b64encode(hashlib.sha256(inline.encode("utf-8")).digest()).decode(
        "ascii"
    )
    (root / "index.html").write_text(
        f'<!doctype html><script src="/assets/application-ABC123.js"></script><script>{inline}</script>'
    )
    (assets / "application-ABC123.js").write_text("globalThis.solarr = true")
    app = create_app(tmp_path / "library.db", "api-secret", frontend_root=root)

    with TestClient(app) as client:
        html = client.get("/")
        asset = client.get("/assets/application-ABC123.js")
        compat = client.get("/sonarr/api/v3/system/status", headers={"X-Api-Key": "api-secret"})

    assert html.headers["x-content-type-options"] == "nosniff"
    assert html.headers["x-frame-options"] == "DENY"
    csp = html.headers["content-security-policy"]
    assert "default-src 'self'" in csp
    assert "frame-src https://www.youtube-nocookie.com" in csp
    assert "frame-ancestors 'none'" in csp
    assert f"'sha256-{expected_hash}'" in csp
    assert asset.headers["x-content-type-options"] == "nosniff"
    assert asset.headers["x-frame-options"] == "DENY"
    assert "content-security-policy" not in compat.headers
    assert "x-frame-options" not in compat.headers


def test_compose_binds_loopback_by_default() -> None:
    """Root docker-compose.yml must default port publishing to 127.0.0.1."""

    compose = (Path(__file__).resolve().parents[1] / "docker-compose.yml").read_text()
    assert '"${SOLARR_BIND:-127.0.0.1}:${SOLARR_PORT:-3018}:8989"' in compose


def test_source_host_has_no_spa_catch_all_when_no_build_is_present(tmp_path: Path) -> None:
    app = create_app(tmp_path / "library.db", "api-secret", frontend_root=tmp_path / "absent")

    with TestClient(app) as client:
        response = client.get("/")

    assert response.status_code == 404


def test_packaged_frontend_build_is_the_default(tmp_path: Path) -> None:
    app = create_app(tmp_path / "library.db", "api-secret")

    with TestClient(app) as client:
        response = client.get("/")

    assert response.status_code == 200
    assert "<title>Solarr</title>" in response.text
    assert response.headers["cache-control"] == "no-cache"


def _create_admin(client: TestClient, prefix: str = "", origin: str = "http://testserver") -> None:
    """Create the host's first account with the key; what these tests check is
    the cookie that follows, not first-run setup (ADR-0066)."""

    created = client.post(
        f"{prefix}/api/v1/users",
        headers={"Origin": origin, "X-Api-Key": "api-secret"},
        json={"username": "admin", "password": "correct horse", "role": "admin"},
    )
    assert created.status_code == 201, created.text


@pytest.mark.usefixtures("any_root_folder")
def test_browser_session_is_http_only_and_origin_checked_for_writes(tmp_path: Path) -> None:
    app = create_app(tmp_path / "library.db", "api-secret")

    with TestClient(app) as client:
        _create_admin(client)
        client.cookies.clear()
        rejected = client.post(
            "/api/v1/session", json={"username": "admin", "password": "wrong password"}
        )
        logged_in = client.post(
            "/api/v1/session", json={"username": "admin", "password": "correct horse"}
        )
        health = client.get("/api/v1/health")
        cross_origin = client.post(
            "/api/v1/root-folders",
            headers={"Origin": "https://attacker.invalid"},
            json={"path": "/library/movies"},
        )
        same_origin = client.post(
            "/api/v1/root-folders",
            headers={"Origin": "http://testserver"},
            json={"path": "/library/movies"},
        )
        logged_out = client.delete("/api/v1/session", headers={"Origin": "http://testserver"})
        after = client.get("/api/v1/health")

    assert rejected.status_code == 401
    assert logged_in.json()["authenticated"] is True
    cookie = logged_in.headers["set-cookie"]
    assert "HttpOnly" in cookie
    assert "SameSite=strict" in cookie
    assert "api-secret" not in cookie
    assert health.json() == {"status": "ok"}
    assert cross_origin.status_code == 403
    assert same_origin.status_code == 201
    assert logged_out.json()["authenticated"] is False
    assert after.status_code == 401


@pytest.mark.usefixtures("any_root_folder")
def test_reverse_proxy_root_path_preserves_browser_origin_checks(tmp_path: Path) -> None:
    app = create_app(tmp_path / "library.db", "api-secret")

    with TestClient(app, base_url="https://media.example.com", root_path="/user/solarr") as client:
        prefix = "/user/solarr"
        _create_admin(client, prefix, origin="https://media.example.com")
        logged_in = client.post(
            f"{prefix}/api/v1/session", json={"username": "admin", "password": "correct horse"}
        )
        written = client.post(
            f"{prefix}/api/v1/root-folders",
            headers={"Origin": "https://media.example.com"},
            json={"path": "/home/user/media/movies"},
        )

    assert logged_in.status_code == 200
    assert "Path=/user/solarr" in logged_in.headers["set-cookie"]
    assert written.status_code == 201


def test_public_origin_allows_monitoring_behind_a_host_rewriting_proxy(tmp_path: Path) -> None:
    app = create_app(
        tmp_path / "library.db",
        "api-secret",
        public_origin="https://media.example.com",
    )
    prefix = "/user/solarr"
    with TestClient(
        app, base_url="https://user.media.example.com", root_path="/user/solarr"
    ) as client:
        created = client.post(
            f"{prefix}/api/v1/movies",
            headers={"X-Api-Key": "api-secret"},
            json={
                "key": "movie-key",
                "title": "Movie",
                "year": 2006,
                "editions": [{"key": "default", "aliases": [], "is_default": True}],
            },
        )
        assert created.status_code == 200
        _create_admin(client, prefix, origin="https://media.example.com")
        login = client.post(
            f"{prefix}/api/v1/session", json={"username": "admin", "password": "correct horse"}
        )
        assert "Secure" in login.headers["set-cookie"]
        route = f"{prefix}/api/v1/library/movie/movie-key/monitoring"
        for origin in (
            None,
            "null",
            "https://attacker.invalid",
            "https://user.media.example.com",
        ):
            headers = {} if origin is None else {"Origin": origin}
            headers["X-Forwarded-Host"] = "media.example.com"
            headers["X-Forwarded-Proto"] = "https"
            rejected = client.put(route, headers=headers, json={"monitored": False})
            assert rejected.status_code == 403
        for monitored in (False, True):
            changed = client.put(
                route,
                headers={"Origin": "https://media.example.com"},
                json={"monitored": monitored},
            )
            assert changed.status_code == 200
            assert changed.json()["monitored"] is monitored
        assert (
            client.put(
                route, headers={"X-Api-Key": "api-secret"}, json={"monitored": True}
            ).status_code
            == 200
        )


def test_https_public_origin_sets_secure_cookie_on_http_backend(tmp_path: Path) -> None:
    app = create_app(tmp_path / "library.db", "api-secret", public_origin="https://example.org")
    with TestClient(app) as client:
        first_admin = client.post(
            "/api/v1/users",
            headers={"Origin": "https://example.org"},
            json={
                "username": "admin",
                "password": "correct horse",
                "role": "admin",
                "setup_code": app.state.setup_code,
            },
        )
    assert first_admin.status_code == 201, first_admin.text
    assert "Secure" in first_admin.headers["set-cookie"]


@pytest.mark.parametrize(
    "origin",
    [
        "",
        "null",
        "ftp://example.org",
        "https://example.org/",
        "https://example.org/path",
        "https://user:secret@example.org",
        "https://example.org?query",
        "https://example.org#fragment",
        "https://example.org:bad",
        "https://example.org:65536",
        "https://bad host",
    ],
)
def test_invalid_public_origin_is_rejected_at_startup(tmp_path: Path, origin: str) -> None:
    with pytest.raises(ValueError):
        create_app(tmp_path / "library.db", "api-secret", public_origin=origin)
