"""Requests are a beta behind a switch that starts off (issue #106)."""

from __future__ import annotations

import sqlite3
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Event
from typing import cast

import pytest
from fastapi import FastAPI
from fastapi.routing import APIRoute, iter_route_contexts
from fastapi.testclient import TestClient

from solarr.api.app import create_app
from solarr.api.kernel import Runtime, access_of
from solarr.events import RequestsSwitched
from solarr.requests.service import RequestRefused
from solarr.storage.requests import TitleRequest

from .conftest import run_cli
from .request_host import (
    HEADERS,
    PASSWORD,
    SOURCE,
    a_film,
    known,
    running_host,
)

ORIGIN = {"Origin": "http://testserver"}
ENABLED_KEY = "requests.enabled"
OFF_MESSAGE = "Requests are switched off."


def _runtime(client: TestClient) -> Runtime:
    assert isinstance(client.app, FastAPI)
    return cast(Runtime, client.app.state.runtime)


def _sign_in(client: TestClient, username: str) -> str:
    client.cookies.clear()
    response = client.post("/api/v1/session", json={"username": username, "password": PASSWORD})
    assert response.status_code == 200, response.text
    token = client.cookies.get("solarr_session")
    assert token
    client.cookies.clear()
    return token


def _as(token: str) -> dict[str, str]:
    return {**ORIGIN, "Cookie": f"solarr_session={token}"}


def _setting(database: Path) -> str | None:
    with sqlite3.connect(database) as connection:
        row = connection.execute(
            "SELECT value FROM host_settings WHERE setting_key = ?", (ENABLED_KEY,)
        ).fetchone()
    return None if row is None else str(row[0])


def _url(path: str) -> str:
    return (
        path.replace("{kind}", "movie")
        .replace("{namespace}", "tmdb")
        .replace("{value}", "78")
        .replace("{request_id}", "1")
    )


def test_requests_start_off_and_persist_across_restarts(tmp_path: Path) -> None:
    database = tmp_path / "library.db"
    with TestClient(create_app(database, "api-secret")) as client:
        assert _setting(database) is None
        answer = client.get("/api/v1/requests/enabled", headers=HEADERS)
        assert (answer.status_code, answer.json()) == (200, {"enabled": False})

        switched = client.put("/api/v1/requests/enabled", headers=HEADERS, json={"enabled": True})
        assert (switched.status_code, switched.json()) == (200, {"enabled": True})
        assert _setting(database) == "true"

    with TestClient(create_app(database, "api-secret")) as client:
        answer = client.get("/api/v1/requests/enabled", headers=HEADERS)
        assert (answer.status_code, answer.json()) == (200, {"enabled": True})

        switched = client.put("/api/v1/requests/enabled", headers=HEADERS, json={"enabled": False})
        assert (switched.status_code, switched.json()) == (200, {"enabled": False})
        assert _setting(database) == "false"

    with TestClient(create_app(database, "api-secret")) as client:
        answer = client.get("/api/v1/requests/enabled", headers=HEADERS)
        assert (answer.status_code, answer.json()) == (200, {"enabled": False})


def test_every_request_route_refuses_while_off_after_permission_check(
    tmp_path: Path, any_root_folder: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    expected_access: dict[tuple[str, str], str] = {
        ("GET", "/api/v1/requests/enabled"): "settings.manage",
        ("PUT", "/api/v1/requests/enabled"): "settings.manage",
        ("GET", "/api/v1/requests/discover"): "requests.own|discover.browse",
        ("GET", "/api/v1/requests/search"): "requests.own|discover.browse",
        ("GET", "/api/v1/requests/titles/{kind}/{namespace}/{value}"): (
            "requests.own|discover.browse"
        ),
        ("GET", "/api/v1/requests/titles/{kind}/{namespace}/{value}/poster"): (
            "requests.own|discover.browse"
        ),
        ("GET", "/api/v1/requests/titles/{kind}/{namespace}/{value}/backdrop"): (
            "requests.own|discover.browse"
        ),
        ("GET", "/api/v1/requests/titles/{kind}/{namespace}/{value}/explore"): (
            "requests.own|discover.browse"
        ),
        ("GET", "/api/v1/requests/people/{namespace}/{value}"): "requests.own|discover.browse",
        ("GET", "/api/v1/requests/people/{namespace}/{value}/image"): (
            "requests.own|discover.browse"
        ),
        ("GET", "/api/v1/requests/titles/{kind}/{namespace}/{value}/parts/{part_key}/items"): (
            "requests.own|discover.browse"
        ),
        (
            "GET",
            "/api/v1/requests/titles/{kind}/{namespace}/{value}/parts/{part_key}/items/{code}/image",
        ): "requests.own|discover.browse",
        ("POST", "/api/v1/requests"): "requests.own|library.manage|requests.view",
        ("DELETE", "/api/v1/requests/{request_id}"): "requests.own|library.manage|requests.view",
        ("GET", "/api/v1/requests/mine"): "requests.own|library.manage",
        ("GET", "/api/v1/requests/remaining"): "requests.own|discover.browse",
        ("GET", "/api/v1/requests/calendar"): "requests.own",
        ("GET", "/api/v1/requests"): "requests.view",
        ("GET", "/api/v1/requests/defaults"): "library.manage",
        ("PUT", "/api/v1/requests/defaults"): "settings.manage",
        ("PUT", "/api/v1/requests/default-allowances"): "settings.manage",
    }

    with running_host(tmp_path, monkeypatch) as host:
        _, requester_token = host.person("sam")
        admin_token = _sign_in(host.client, "admin")
        host.runtime.accounts.create("editor", PASSWORD, "editor")
        editor_token = _sign_in(host.client, "editor")
        host.runtime.accounts.create("viewer", PASSWORD, "viewer")
        viewer_token = _sign_in(host.client, "viewer")
        film = a_film()
        known(film)

        off = host.client.put("/api/v1/requests/enabled", headers=HEADERS, json={"enabled": False})
        assert off.status_code == 200, off.text

        assert isinstance(host.client.app, FastAPI)
        routes = [
            (method, route.path, route)
            for context in iter_route_contexts(host.client.app.routes)
            if isinstance(route := context.original_route, APIRoute)
            and route.path.startswith("/api/v1/requests")
            for method in sorted(route.methods or ())
        ]
        assert len(routes) >= 12
        assert {(method, path) for method, path, _ in routes} == set(expected_access)

        callers: list[tuple[str, dict[str, str], frozenset[str], bool]] = [
            ("requester", _as(requester_token), frozenset({"requests.own"}), True),
            (
                "admin",
                _as(admin_token),
                frozenset(
                    {"discover.browse", "library.manage", "requests.view", "settings.manage"}
                ),
                True,
            ),
            (
                "editor",
                _as(editor_token),
                frozenset({"discover.browse", "library.manage"}),
                True,
            ),
            (
                "key",
                HEADERS,
                frozenset(
                    {"discover.browse", "library.manage", "requests.view", "settings.manage"}
                ),
                False,
            ),
            ("viewer", _as(viewer_token), frozenset({"discover.browse"}), True),
        ]

        for method, path, route in routes:
            access = access_of(route)
            assert access is not None and (access.permission is not None or access.any_of)
            assert access.label == expected_access[(method, path)], (method, path, access.label)
            body: dict[str, object] | None = (
                None
                if method in {"GET", "DELETE"}
                else ({"enabled": False} if path.endswith("/enabled") else {})
            )
            # Signed-out callers always get 401, never requests_off.
            anon = host.client.request(method, _url(path), headers=ORIGIN, json=body)
            assert anon.status_code == 401, (method, path, anon.text)

            for name, headers, perms, is_user in callers:
                response = host.client.request(method, _url(path), headers=headers, json=body)
                has_access = (
                    any(permission in perms for permission in access.any_of)
                    if access.any_of
                    else access.permission in perms
                ) and (not access.users_only or is_user)
                if path == "/api/v1/requests/enabled":
                    if has_access:
                        assert response.status_code == 200, (name, method, path, response.text)
                    else:
                        assert response.status_code == 403, (name, method, path, response.text)
                        assert isinstance(response.json()["detail"], str), (name, method, path)
                elif has_access and "requests.own" in perms:
                    # Only Requesters hit requests_off (even before body/query validation).
                    assert response.status_code == 403, (name, method, path, response.text)
                    detail = response.json()["detail"]
                    assert isinstance(detail, dict) and detail.get("code") == "requests_off", (
                        name,
                        method,
                        path,
                        detail,
                    )
                elif has_access:
                    # Non-Requesters pass the switch gate and never see requests_off.
                    payload = response.json() if response.content else None
                    detail = payload.get("detail") if isinstance(payload, dict) else None
                    assert not (
                        isinstance(detail, dict) and detail.get("code") == "requests_off"
                    ), (name, method, path, response.text)
                else:
                    # Permission check comes first: caller learns no more than before.
                    assert response.status_code == 403, (name, method, path, response.text)
                    detail = response.json()["detail"]
                    assert isinstance(detail, str), (name, method, path, detail)

        # Verify every permitted core workflow succeeds while requests.enabled is False.
        for name, token in (
            ("admin", admin_token),
            ("editor", editor_token),
            ("viewer", viewer_token),
        ):
            headers = _as(token)
            for url in (
                "/api/v1/requests/discover?feed=trending&kind=movie&page=1",
                "/api/v1/requests/search?kind=movie&term=Film",
                "/api/v1/requests/titles/movie/tmdb/78",
                "/api/v1/requests/remaining",
            ):
                answer = host.client.get(url, headers=headers)
                assert answer.status_code == 200, (name, url, answer.text)

        for name, headers in (("admin", _as(admin_token)), ("key", HEADERS)):
            assert host.client.get("/api/v1/requests", headers=headers).status_code == 200, name
            defaults = host.client.get("/api/v1/requests/defaults", headers=headers)
            assert defaults.status_code == 200, (name, defaults.text)
            updated = host.client.put(
                "/api/v1/requests/defaults",
                headers=headers,
                json={"kind": "movie", "root_folder_key": "/library", "profile_key": "web"},
            )
            assert updated.status_code == 200, (name, updated.text)

        created = host.client.post(
            "/api/v1/requests",
            headers=_as(admin_token),
            json={"kind": "movie", "namespace": "tmdb", "value": "78"},
        )
        assert created.status_code == 200, created.text
        req_id = created.json()[0]["id"]
        assert host.client.get("/api/v1/requests/mine", headers=_as(admin_token)).status_code == 200
        assert (
            host.client.delete(f"/api/v1/requests/{req_id}", headers=_as(admin_token)).status_code
            == 200
        )

        editor_created = host.client.post(
            "/api/v1/requests",
            headers=_as(editor_token),
            json={"kind": "movie", "namespace": "tmdb", "value": "78"},
        )
        assert editor_created.status_code == 200, editor_created.text
        editor_req_id = editor_created.json()[0]["id"]
        assert (
            host.client.get("/api/v1/requests/mine", headers=_as(editor_token)).status_code == 200
        )
        assert (
            host.client.get("/api/v1/requests/defaults", headers=_as(editor_token)).status_code
            == 200
        )
        assert (
            host.client.delete(
                f"/api/v1/requests/{editor_req_id}", headers=_as(editor_token)
            ).status_code
            == 200
        )

        key_req = host.client.post(
            "/api/v1/requests",
            headers=_as(admin_token),
            json={"kind": "movie", "namespace": "tmdb", "value": "78"},
        )
        assert key_req.status_code == 200, key_req.text
        key_req_id = key_req.json()[0]["id"]
        key_deleted = host.client.delete(f"/api/v1/requests/{key_req_id}", headers=HEADERS)
        assert key_deleted.status_code == 200, key_deleted.text


def test_role_and_allowances_are_refused_while_off_by_api_and_offline_cli(tmp_path: Path) -> None:
    database = tmp_path / "library.db"
    with TestClient(create_app(database, "api-secret")) as client:
        runtime = _runtime(client)
        runtime.accounts.create("admin", PASSWORD, "admin")
        viewer = runtime.accounts.create("viewer", PASSWORD, "viewer")

        created = client.post(
            "/api/v1/users",
            headers=HEADERS,
            json={"username": "sam", "password": PASSWORD, "role": "requester"},
        )
        assert (created.status_code, created.json()) == (422, {"detail": OFF_MESSAGE})

        with_allowances = client.post(
            "/api/v1/users",
            headers=HEADERS,
            json={
                "username": "sam",
                "password": PASSWORD,
                "role": "viewer",
                "requests": [{"kind": "movie", "allowed": True, "weekly_limit": 5}],
            },
        )
        assert (with_allowances.status_code, with_allowances.json()) == (
            422,
            {"detail": OFF_MESSAGE},
        )

        promoted = client.put(
            f"/api/v1/users/{viewer.id}", headers=HEADERS, json={"role": "requester"}
        )
        assert (promoted.status_code, promoted.json()) == (422, {"detail": OFF_MESSAGE})

        edited_allowances = client.put(
            f"/api/v1/users/{viewer.id}",
            headers=HEADERS,
            json={"requests": [{"kind": "movie", "allowed": True, "weekly_limit": 5}]},
        )
        assert (edited_allowances.status_code, edited_allowances.json()) == (
            422,
            {"detail": OFF_MESSAGE},
        )

    # Host offline CLI refuses the same way.
    for command in (
        ("user", "add", "sam", "--role", "requester", "--password-stdin"),
        ("user", "set-role", "viewer", "requester"),
        ("user", "set-requests", "viewer", "movie=3"),
    ):
        result = run_cli("--database", str(database), *command, stdin=f"{PASSWORD}\n")
        assert result.returncode != 0, (command, result.stdout, result.stderr)
        assert OFF_MESSAGE in result.stderr, (command, result.stderr)


def test_existing_requester_keeps_everything_while_off_and_works_again_once_on(
    tmp_path: Path, any_root_folder: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    with running_host(tmp_path, monkeypatch) as host:
        user_id, token = host.person("sam", movie=4)
        (requested,) = host.request(token, a_film())
        assert requested.target is not None

        # Turn requests off.
        off = host.client.put("/api/v1/requests/enabled", headers=HEADERS, json={"enabled": False})
        assert off.status_code == 200

        # Existing Requester keeps session, can sign in again, and can reach preferences.
        session = host.client.get("/api/v1/session", headers=_as(token)).json()
        assert session["authenticated"] is True
        assert session["user"]["role"] == "requester"
        assert session["requests_enabled"] is False
        assert session["shows_requests"] is False

        fresh_token = _sign_in(host.client, "sam")
        prefs = host.client.get("/api/v1/session/preferences", headers=_as(fresh_token))
        assert prefs.status_code == 200

        # Cannot edit allowances while off, but can change role to another role or reset password.
        refused = host.client.put(
            f"/api/v1/users/{user_id}",
            headers=HEADERS,
            json={"requests": [{"kind": "movie", "allowed": True, "weekly_limit": 2}]},
        )
        assert (refused.status_code, refused.json()) == (422, {"detail": OFF_MESSAGE})

        # Already requested title stays in the library and monitored.
        assert host.held_titles() == [requested.target]
        assert host.watched(requested.target)

        # Turn requests back on: Requester works again with role, limits and requests intact.
        on = host.client.put("/api/v1/requests/enabled", headers=HEADERS, json={"enabled": True})
        assert on.status_code == 200

        session_on = host.client.get("/api/v1/session", headers=_as(fresh_token)).json()
        assert session_on["requests_enabled"] is True
        mine = host.client.get("/api/v1/requests/mine", headers=_as(fresh_token))
        assert mine.status_code == 200 and len(mine.json()) == 1
        remaining = host.client.get("/api/v1/requests/remaining", headers=_as(fresh_token)).json()
        movie_rem = next(entry for entry in remaining if entry["kind"] == "movie")
        assert (movie_rem["weekly_limit"], movie_rem["left"]) == (4, 3)

        # Admin can also demote an existing Requester while requests are off.
        host.client.put("/api/v1/requests/enabled", headers=HEADERS, json={"enabled": False})
        demoted = host.client.put(
            f"/api/v1/users/{user_id}", headers=HEADERS, json={"role": "viewer"}
        )
        assert demoted.status_code == 200 and demoted.json()["role"] == "viewer"


def test_switching_off_between_resolving_and_writing_refuses_and_records_nothing(
    tmp_path: Path, any_root_folder: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    with running_host(tmp_path, monkeypatch) as host:
        _, token = host.person("sam")
        film = a_film()
        known(film)
        before = host.library_state()
        SOURCE.release = Event()

        def ask() -> None:
            host.request(token, film)

        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(ask)
            assert SOURCE.waiting.wait(10)
            host.runtime.request_switch.set_enabled(False)
            SOURCE.release.set()
            with pytest.raises(RequestRefused) as refusal:
                future.result(timeout=10)

        assert refusal.value.code == "requests_off"
        assert host.library_state() == before
        assert host.searched() == []


def test_switching_off_between_resolving_and_writing_allows_admin(
    tmp_path: Path, any_root_folder: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    with running_host(tmp_path, monkeypatch) as host:
        admin_token = _sign_in(host.client, "admin")
        film = a_film()
        known(film)
        SOURCE.release = Event()

        def ask() -> tuple[TitleRequest, ...]:
            return host.request(admin_token, film)

        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(ask)
            assert SOURCE.waiting.wait(10)
            host.runtime.request_switch.set_enabled(False)
            SOURCE.release.set()
            rows = future.result(timeout=10)

        assert len(rows) == 1
        assert rows[0].target is not None


def test_remove_refuses_requester_while_off_in_service_and_http(
    tmp_path: Path, any_root_folder: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    with running_host(tmp_path, monkeypatch) as host:
        user_id, token = host.person("sam")
        (requested,) = host.request(token, a_film())
        host.runtime.request_switch.set_enabled(False)

        response = host.client.delete(f"/api/v1/requests/{requested.id}", headers=_as(token))
        assert response.status_code == 403, response.text
        assert response.json()["detail"]["code"] == "requests_off"

        with pytest.raises(RequestRefused) as refusal:
            host.runtime.title_requests.remove(requested.id, token=token)
        assert refusal.value.code == "requests_off"
        assert [row.id for row in host.runtime.requests.of_user(user_id)] == [requested.id]


def test_session_fields_follow_switch_and_signed_out_stays_false(
    tmp_path: Path, any_root_folder: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    with running_host(tmp_path, monkeypatch) as host:
        _, token = host.person("sam")
        # Requests are on (from running_host) and a Requester exists.
        anon_on = host.client.get("/api/v1/session").json()
        assert (anon_on["requests_enabled"], anon_on["shows_requests"]) == (False, False)

        admin_on = host.client.get("/api/v1/session", headers=HEADERS).json()
        assert (admin_on["requests_enabled"], admin_on["shows_requests"]) == (True, True)

        req_on = host.client.get("/api/v1/session", headers=_as(token)).json()
        assert (req_on["requests_enabled"], req_on["shows_requests"]) == (True, False)

        # Turn off: both fields become False for everyone.
        events: list[RequestsSwitched] = []
        host.runtime.events.subscribe(RequestsSwitched, events.append)
        host.client.put("/api/v1/requests/enabled", headers=HEADERS, json={"enabled": False})
        assert len(events) == 1

        admin_off = host.client.get("/api/v1/session", headers=HEADERS).json()
        assert (admin_off["requests_enabled"], admin_off["shows_requests"]) == (False, False)

        req_off = host.client.get("/api/v1/session", headers=_as(token)).json()
        assert (req_off["requests_enabled"], req_off["shows_requests"]) == (False, False)
