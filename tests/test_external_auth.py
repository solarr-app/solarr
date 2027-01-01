"""Comprehensive external media-server account, auto-creation, and Quick Connect tests (ADR-0101)."""

from __future__ import annotations

import threading
from collections.abc import Generator, Mapping
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from solarr.api.app import create_app
from solarr.plugins.channel import InProcessPluginChannel
from solarr.plugins.registry import HostPlugins, PluginRegistry
from solarr_plugin_api import (
    MEDIA_SERVER_KIND,
    ActivitySnapshot,
    ConfigField,
    MediaServerDefinition,
    MediaServerUser,
    PluginManifest,
    ProbeResult,
    QuickConnectChallenge,
    QuickConnectState,
)

KEY = "test-api-key"
PASSWORD = "correct horse battery staple"
ORIGIN = {"Origin": "http://testserver"}
COOKIE = "solarr_session"


@dataclass
class FakeServerState:
    users: list[MediaServerUser] = field(default_factory=list)
    passwords: dict[str, str] = field(default_factory=dict)
    unreachable: bool = False
    qc_enabled: bool = True
    qc_challenges: dict[str, tuple[str, QuickConnectState]] = field(default_factory=dict)
    qc_counter: int = 0
    qc_users: dict[str, MediaServerUser | None] = field(default_factory=dict)
    fail_qc_complete_once: bool = False
    calls: list[str] = field(default_factory=list)
    lock: threading.Lock = field(default_factory=threading.Lock)


_STATES: dict[str, FakeServerState] = {}


class _FakeAuthMediaServer:
    def __init__(self, configuration: Mapping[str, str]) -> None:
        self._id = configuration["server_id"]

    def _state(self) -> FakeServerState:
        return _STATES[self._id]

    def probe(self) -> ProbeResult:
        return ProbeResult(not self._state().unreachable, "ok")

    def snapshot(self) -> ActivitySnapshot:
        return ActivitySnapshot(datetime.now(UTC), ("u1",), ())

    def list_users(self) -> tuple[MediaServerUser, ...]:
        state = self._state()
        with state.lock:
            state.calls.append("list_users")
            if state.unreachable:
                raise ConnectionError("server down")
            return tuple(state.users)

    def authenticate_user(self, username: str, password: str) -> MediaServerUser | None:
        state = self._state()
        with state.lock:
            state.calls.append(f"auth:{username}")
            if state.unreachable:
                raise ConnectionError("server down")
            if state.passwords.get(username) != password:
                return None
            for user in state.users:
                if user.username == username:
                    return None if user.disabled else user
            return None

    def quick_connect_enabled(self) -> bool:
        state = self._state()
        with state.lock:
            state.calls.append("qc_enabled")
            if state.unreachable:
                raise ConnectionError("server down")
            return state.qc_enabled

    def start_quick_connect(self) -> QuickConnectChallenge:
        state = self._state()
        with state.lock:
            state.calls.append("qc_start")
            if state.unreachable:
                raise ConnectionError("server down")
            state.qc_counter += 1
            secret = f"qc-secret-{state.qc_counter}"
            code = f"{state.qc_counter:06d}"
            state.qc_challenges[secret] = (code, "pending")
            return QuickConnectChallenge(secret, code)

    def check_quick_connect(self, secret: str) -> QuickConnectState:
        state = self._state()
        with state.lock:
            state.calls.append(f"qc_check:{secret}")
            if state.unreachable:
                raise ConnectionError("server down")
            entry = state.qc_challenges.get(secret)
            return "expired" if entry is None else entry[1]

    def complete_quick_connect(self, secret: str) -> MediaServerUser | None:
        state = self._state()
        with state.lock:
            state.calls.append(f"qc_complete:{secret}")
            if state.fail_qc_complete_once:
                state.fail_qc_complete_once = False
                raise ConnectionError("transient outage")
            if state.unreachable:
                raise ConnectionError("server down")
            return state.qc_users.get(secret)


_FAKE_DEF = MediaServerDefinition(
    PluginManifest(
        "test.auth-media-server",
        1,
        "1.0.0",
        1,
        frozenset({"probe", "activity", "user-auth", "quick-connect", "jellyfin"}),
        (),
        kind=MEDIA_SERVER_KIND,
        display_name="Jellyfin",
    ),
    _FakeAuthMediaServer,
)


@contextmanager
def _setup(
    tmp_path: Path,
    state: FakeServerState,
    *,
    bootstrap: bool = True,
    requests_on: bool = True,
    add_server: bool = True,
) -> Generator[tuple[TestClient, str]]:
    server_id = str(tmp_path)
    _STATES[server_id] = state
    fake_def = MediaServerDefinition(
        PluginManifest(
            "test.auth-media-server",
            1,
            "1.0.0",
            1,
            frozenset({"probe", "activity", "user-auth", "quick-connect", "jellyfin"}),
            (ConfigField("server_id"),),
            kind=MEDIA_SERVER_KIND,
            display_name="Jellyfin",
        ),
        _FakeAuthMediaServer,
    )
    plugins = HostPlugins(
        media_servers=PluginRegistry({fake_def.manifest.plugin_id: fake_def}, ()),
        channel=InProcessPluginChannel(),
    )
    app = create_app(tmp_path / "library.db", KEY, plugins=plugins, scheduled_tasks=False)
    with TestClient(app) as client:
        if bootstrap:
            code = app.state.setup_code
            created = client.post(
                "/api/v1/users",
                headers=ORIGIN,
                json={
                    "username": "admin",
                    "password": PASSWORD,
                    "role": "admin",
                    "setup_code": code,
                },
            )
            assert created.status_code == 201, created.text
            client.cookies.clear()
        if requests_on:
            resp = client.put(
                "/api/v1/requests/enabled",
                headers={"X-Api-Key": KEY},
                json={"enabled": True},
            )
            assert resp.status_code == 200, resp.text
        if add_server:
            added = client.post(
                "/api/v1/media-servers",
                headers={"X-Api-Key": KEY},
                json={
                    "key": "jf",
                    "name": "Home Jellyfin",
                    "plugin_id": fake_def.manifest.plugin_id,
                    "configuration": {"server_id": server_id},
                    "enabled": True,
                },
            )
            assert added.status_code == 200, added.text
        yield client, server_id


def _as(token: str) -> dict[str, str]:
    return {"Cookie": f"{COOKIE}={token}", **ORIGIN}


def _sign_in_token(response: Any) -> str:
    token = response.cookies.get(COOKIE)
    assert token
    return token


def test_first_sign_in_auto_create_respects_requests_toggle_and_local_collisions(
    tmp_path: Path,
) -> None:
    state = FakeServerState(
        users=[
            MediaServerUser("jf-alice", "Alice"),
            MediaServerUser("jf-admin-clash", "Admin"),
            MediaServerUser("jf-bob", "Bob"),
            MediaServerUser("jf-off", "Disabled", disabled=True),
        ],
        passwords={
            "Alice": "alice-jf-pw",
            "Admin": "evil-pw",
            "Bob": "bob-jf-pw",
            "Disabled": "off-pw",
        },
    )
    # 0 accounts on host: auto-creation must NOT create the first account.
    with _setup(tmp_path / "empty", state, bootstrap=False, requests_on=True) as (client_empty, _):
        assert client_empty.get("/api/v1/session").json()["external_sign_in"] == []
        assert (
            client_empty.post(
                "/api/v1/session",
                json={"server_key": "jf", "username": "Alice", "password": "alice-jf-pw"},
            ).status_code
            == 401
        )

    # With Requests OFF and no linked users: auto-creation stays inactive, session hides Jellyfin.
    with _setup(tmp_path / "reqoff", state, bootstrap=True, requests_on=False) as (client_off, _):
        state.calls.clear()
        session_off = client_off.get("/api/v1/session").json()
        assert session_off["external_sign_in"] == []
        assert state.calls == []
        assert (
            client_off.post(
                "/api/v1/session",
                json={"server_key": "jf", "username": "Alice", "password": "alice-jf-pw"},
            ).status_code
            == 401
        )
        assert len(client_off.get("/api/v1/users", headers={"X-Api-Key": KEY}).json()) == 1

    # With Requests ON (auto_create defaults ON): GET /api/v1/session offers Jellyfin without network I/O.
    with _setup(tmp_path / "reqon", state, bootstrap=True, requests_on=True) as (client, _):
        state.calls.clear()
        session = client.get("/api/v1/session").json()
        assert session["external_sign_in"] == [
            {
                "server_key": "jf",
                "name": "Home Jellyfin",
                "plugin_display_name": "Jellyfin",
                "supports_quick_connect": True,
            }
        ]
        assert state.calls == []

        # Concurrent first sign-ins for Alice race cleanly into a single external requester account.
        def login_alice(_i: int) -> int:
            return client.post(
                "/api/v1/session",
                json={"server_key": "jf", "username": "Alice", "password": "alice-jf-pw"},
            ).status_code

        with ThreadPoolExecutor(max_workers=2) as pool:
            statuses = list(pool.map(login_alice, range(2)))
        assert statuses == [200, 200]
        users = client.get("/api/v1/users", headers={"X-Api-Key": KEY}).json()
        alice_rows = [u for u in users if u["external_user_id"] == "jf-alice"]
        assert len(alice_rows) == 1
        assert alice_rows[0]["role"] == "requester"
        assert alice_rows[0]["auth_source"] == "external"
        assert alice_rows[0]["auth_server_key"] == "jf"
        assert alice_rows[0]["requests"] is not None

        # Local Admin username collision returns 409 and never takes over local Admin.
        clash = client.post(
            "/api/v1/session",
            json={"server_key": "jf", "username": "Admin", "password": "evil-pw"},
        )
        assert clash.status_code == 409
        assert clash.json()["detail"]["code"] == "username_taken"
        assert (
            client.post(
                "/api/v1/session", json={"username": "admin", "password": PASSWORD}
            ).status_code
            == 200
        )

        # Toggling auto-create OFF blocks unimported Bob while keeping imported Alice working.
        toggled = client.put(
            "/api/v1/users/external-sign-in",
            headers={"X-Api-Key": KEY},
            json={"auto_create": False},
        )
        assert toggled.status_code == 200
        assert toggled.json() == {"auto_create": False}
        assert (
            client.post(
                "/api/v1/session",
                json={"server_key": "jf", "username": "Bob", "password": "bob-jf-pw"},
            ).status_code
            == 401
        )
        alice_again = client.post(
            "/api/v1/session",
            json={"server_key": "jf", "username": "Alice", "password": "alice-jf-pw"},
        )
        assert alice_again.status_code == 200
        assert alice_again.json()["user"]["auth_source"] == "external"
        assert alice_again.json()["user"]["auth_server_name"] == "Home Jellyfin"

        # Disabled user is refused.
        assert (
            client.post(
                "/api/v1/session",
                json={"server_key": "jf", "username": "Disabled", "password": "off-pw"},
            ).status_code
            == 401
        )


def test_import_candidates_import_rename_isolation_and_admin_guards(tmp_path: Path) -> None:
    state = FakeServerState(
        users=[
            MediaServerUser("jf-1", "Cara"),
            MediaServerUser("jf-2", "admin"),
            MediaServerUser("jf-3", "Gone", disabled=True),
            MediaServerUser("jf-4", "Bad\nName"),
        ],
        passwords={"Cara": "cara-pw", "CaraNew": "cara-pw", "admin": "cara-pw"},
    )
    with _setup(tmp_path, state, requests_on=False) as (client, _):
        _check_import_rename_and_guards(client, state)


def _check_import_rename_and_guards(client: TestClient, state: FakeServerState) -> None:

    # Local account exists with name "local" to test rename collision isolation.
    local_resp = client.post(
        "/api/v1/users",
        headers={"X-Api-Key": KEY},
        json={"username": "local", "password": PASSWORD, "role": "viewer"},
    )
    assert local_resp.status_code == 201

    sources = client.get("/api/v1/users/import-sources", headers={"X-Api-Key": KEY}).json()
    assert len(sources) == 1
    assert sources[0]["key"] == "jf"

    candidates = client.get(
        "/api/v1/users/import-candidates?server_key=jf", headers={"X-Api-Key": KEY}
    ).json()
    statuses = {c["id"]: c["status"] for c in candidates}
    assert statuses == {
        "jf-1": "available",
        "jf-2": "username_taken",
        "jf-3": "disabled",
        "jf-4": "invalid_username",
    }

    # Refuses admin, disabled, and username_taken imports.
    assert (
        client.post(
            "/api/v1/users/import",
            headers={"X-Api-Key": KEY},
            json={"server_key": "jf", "external_user_ids": ["jf-1"], "role": "admin"},
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/v1/users/import",
            headers={"X-Api-Key": KEY},
            json={"server_key": "jf", "external_user_ids": ["jf-3"]},
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/v1/users/import",
            headers={"X-Api-Key": KEY},
            json={"server_key": "jf", "external_user_ids": ["jf-2"]},
        ).status_code
        == 409
    )

    # Default role when Requests is OFF is viewer.
    imported = client.post(
        "/api/v1/users/import",
        headers={"X-Api-Key": KEY},
        json={"server_key": "jf", "external_user_ids": ["jf-1"]},
    )
    assert imported.status_code == 201, imported.text
    cara = imported.json()[0]
    assert cara["role"] == "viewer"
    assert cara["auth_source"] == "external"

    # Re-importing the same external user returns 409.
    assert (
        client.post(
            "/api/v1/users/import",
            headers={"X-Api-Key": KEY},
            json={"server_key": "jf", "external_user_ids": ["jf-1"]},
        ).status_code
        == 409
    )
    # Candidate is now marked imported.
    after_candidates = client.get(
        "/api/v1/users/import-candidates?server_key=jf", headers={"X-Api-Key": KEY}
    ).json()
    assert next(c for c in after_candidates if c["id"] == "jf-1")["status"] == "imported"

    # Promoting linked account to admin or setting password is refused.
    assert (
        client.put(
            f"/api/v1/users/{cara['id']}",
            headers={"X-Api-Key": KEY},
            json={"role": "admin"},
        ).status_code
        == 422
    )
    assert (
        client.put(
            f"/api/v1/users/{cara['id']}",
            headers={"X-Api-Key": KEY},
            json={"password": "new-local-password"},
        ).status_code
        == 422
    )

    # Linked user can be Editor, cannot change own password, and cannot sign in locally.
    assert (
        client.put(
            f"/api/v1/users/{cara['id']}",
            headers={"X-Api-Key": KEY},
            json={"role": "editor"},
        ).status_code
        == 200
    )
    assert (
        client.post("/api/v1/session", json={"username": "Cara", "password": "cara-pw"}).status_code
        == 401
    )

    cara_login = client.post(
        "/api/v1/session",
        json={"server_key": "jf", "username": "Cara", "password": "cara-pw"},
    )
    assert cara_login.status_code == 200
    cara_token = _sign_in_token(cara_login)
    assert (
        client.put(
            "/api/v1/session/password",
            headers=_as(cara_token),
            json={"current_password": "cara-pw", "new_password": "other-password"},
        ).status_code
        == 422
    )

    # Renaming in Jellyfin keeps the same Solarr account ID and syncs unused display name.
    state.users[0] = MediaServerUser("jf-1", "CaraNew")
    renamed = client.post(
        "/api/v1/session",
        json={"server_key": "jf", "username": "CaraNew", "password": "cara-pw"},
    )
    assert renamed.status_code == 200
    assert renamed.json()["user"]["id"] == cara["id"]
    assert renamed.json()["user"]["username"] == "CaraNew"

    # Renaming onto an existing local account's name keeps CaraNew and never takes over "local".
    state.users[0] = MediaServerUser("jf-1", "local")
    state.passwords["local"] = "cara-pw"
    collided = client.post(
        "/api/v1/session",
        json={"server_key": "jf", "username": "local", "password": "cara-pw"},
    )
    assert collided.status_code == 200
    assert collided.json()["user"]["id"] == cara["id"]
    assert collided.json()["user"]["username"] == "CaraNew"


def test_link_unlink_unreachable_and_active_sessions(tmp_path: Path) -> None:
    state = FakeServerState(
        users=[MediaServerUser("jf-ed", "ed")],
        passwords={"ed": "jf-ed-pw"},
    )
    with _setup(tmp_path, state, requests_on=False) as (client, _):
        _check_link_unlink_and_unreachable(client, state)


def _check_link_unlink_and_unreachable(client: TestClient, state: FakeServerState) -> None:
    admin_id = client.get("/api/v1/users", headers={"X-Api-Key": KEY}).json()[0]["id"]
    ed_id = client.post(
        "/api/v1/users",
        headers={"X-Api-Key": KEY},
        json={"username": "ed", "password": PASSWORD, "role": "editor"},
    ).json()["id"]

    # Admin account cannot be linked.
    assert (
        client.post(
            f"/api/v1/users/{admin_id}/link",
            headers={"X-Api-Key": KEY},
            json={"server_key": "jf", "external_user_id": "jf-ed"},
        ).status_code
        == 422
    )

    # Linking revokes ed's local sessions and disables local password.
    ed_local_token = _sign_in_token(
        client.post("/api/v1/session", json={"username": "ed", "password": PASSWORD})
    )
    linked = client.post(
        f"/api/v1/users/{ed_id}/link",
        headers={"X-Api-Key": KEY},
        json={"server_key": "jf", "external_user_id": "jf-ed"},
    )
    assert linked.status_code == 200
    assert linked.json()["auth_source"] == "external"
    assert (
        client.get("/api/v1/session", headers=_as(ed_local_token)).json()["authenticated"] is False
    )
    assert (
        client.post("/api/v1/session", json={"username": "ed", "password": PASSWORD}).status_code
        == 401
    )

    ed_ext_token = _sign_in_token(
        client.post(
            "/api/v1/session",
            json={"server_key": "jf", "username": "ed", "password": "jf-ed-pw"},
        )
    )

    # Unreachable Jellyfin answers 503 (releasing throttle) while ed's active session stays alive.
    state.unreachable = True
    for _ in range(12):
        unreach = client.post(
            "/api/v1/session",
            json={"server_key": "jf", "username": "ed", "password": "jf-ed-pw"},
        )
        assert unreach.status_code == 503
        assert unreach.json()["detail"]["code"] == "auth_server_unreachable"
    assert client.get("/api/v1/session", headers=_as(ed_ext_token)).json()["authenticated"] is True

    # Removing the Jellyfin server leaves ed's account and session alive; auth_server_available becomes False.
    assert client.delete("/api/v1/media-servers/jf", headers={"X-Api-Key": KEY}).status_code == 200
    ed_row = next(
        u
        for u in client.get("/api/v1/users", headers={"X-Api-Key": KEY}).json()
        if u["id"] == ed_id
    )
    assert ed_row["auth_server_available"] is False
    assert client.get("/api/v1/session", headers=_as(ed_ext_token)).json()["authenticated"] is True
    # Attempting to sign in against the removed linked server answers 503, not 401.
    assert (
        client.post(
            "/api/v1/session",
            json={"server_key": "jf", "username": "ed", "password": "jf-ed-pw"},
        ).status_code
        == 503
    )

    # Unlinking sets a local password, revokes sessions, and allows promoting to admin.
    unlinked = client.post(
        f"/api/v1/users/{ed_id}/unlink",
        headers={"X-Api-Key": KEY},
        json={"password": "new-ed-local-password"},
    )
    assert unlinked.status_code == 200
    assert unlinked.json()["auth_source"] == "local"
    assert client.get("/api/v1/session", headers=_as(ed_ext_token)).json()["authenticated"] is False
    assert (
        client.put(
            f"/api/v1/users/{ed_id}", headers={"X-Api-Key": KEY}, json={"role": "admin"}
        ).status_code
        == 200
    )
    assert (
        client.post(
            "/api/v1/session", json={"username": "ed", "password": "new-ed-local-password"}
        ).status_code
        == 200
    )


def test_quick_connect_lifecycle_replay_expiry_disabled_unreachable_and_throttle(
    tmp_path: Path,
) -> None:
    state = FakeServerState(
        users=[MediaServerUser("jf-sam", "Sam"), MediaServerUser("jf-admin", "admin")]
    )
    with _setup(tmp_path, state, requests_on=True) as (client, _):
        _check_quick_connect(client, state)


def _check_quick_connect(client: TestClient, state: FakeServerState) -> None:

    # Disabled Quick Connect returns 409.
    state.qc_enabled = False
    off = client.post("/api/v1/session/quick-connect", json={"server_key": "jf"})
    assert off.status_code == 409
    assert off.json()["detail"]["code"] == "quick_connect_disabled"

    # Unreachable during start returns 503 and releases throttle.
    state.qc_enabled = True
    state.unreachable = True
    assert (
        client.post("/api/v1/session/quick-connect", json={"server_key": "jf"}).status_code == 503
    )
    state.unreachable = False

    # Normal lifecycle: start -> pending -> unreachable keeps alive -> authenticated -> replay 410.
    started = client.post("/api/v1/session/quick-connect", json={"server_key": "jf"})
    assert started.status_code == 200, started.text
    challenge_id = started.json()["challenge_id"]
    assert "qc-secret-1" not in started.text

    pending = client.post("/api/v1/session/quick-connect/poll", json={"challenge_id": challenge_id})
    assert pending.status_code == 200
    assert pending.json() == {"status": "pending", "session": None}

    state.unreachable = True
    assert (
        client.post(
            "/api/v1/session/quick-connect/poll", json={"challenge_id": challenge_id}
        ).status_code
        == 503
    )
    state.unreachable = False

    state.qc_challenges["qc-secret-1"] = ("000001", "authenticated")
    state.qc_users["qc-secret-1"] = MediaServerUser("jf-sam", "Sam")
    # Transient 503 during complete_quick_connect keeps the challenge alive for retry.
    state.fail_qc_complete_once = True
    transient = client.post(
        "/api/v1/session/quick-connect/poll", json={"challenge_id": challenge_id}
    )
    assert transient.status_code == 503
    done = client.post("/api/v1/session/quick-connect/poll", json={"challenge_id": challenge_id})
    assert done.status_code == 200, done.text
    assert done.json()["status"] == "authenticated"
    assert done.json()["session"]["user"]["username"] == "Sam"
    assert done.json()["session"]["user"]["role"] == "requester"
    assert done.json()["session"]["user"]["auth_source"] == "external"
    assert done.cookies.get(COOKIE)

    # Replaying the same challenge returns 410.
    replay = client.post("/api/v1/session/quick-connect/poll", json={"challenge_id": challenge_id})
    assert replay.status_code == 410

    # Expired server-side challenge returns 410.
    exp_start = client.post("/api/v1/session/quick-connect", json={"server_key": "jf"}).json()
    state.qc_challenges.pop("qc-secret-2")
    assert (
        client.post(
            "/api/v1/session/quick-connect/poll", json={"challenge_id": exp_start["challenge_id"]}
        ).status_code
        == 410
    )

    # Username collision returns 409 username_taken.
    clash_start = client.post("/api/v1/session/quick-connect", json={"server_key": "jf"}).json()
    state.qc_challenges["qc-secret-3"] = ("000003", "authenticated")
    state.qc_users["qc-secret-3"] = MediaServerUser("jf-admin", "admin")
    clash = client.post(
        "/api/v1/session/quick-connect/poll", json={"challenge_id": clash_start["challenge_id"]}
    )
    assert clash.status_code == 409
    assert clash.json()["detail"]["code"] == "username_taken"

    # Unimported user with auto_create OFF returns 401.
    client.put(
        "/api/v1/users/external-sign-in", headers={"X-Api-Key": KEY}, json={"auto_create": False}
    )
    denied_start = client.post("/api/v1/session/quick-connect", json={"server_key": "jf"}).json()
    state.qc_challenges["qc-secret-4"] = ("000004", "authenticated")
    state.qc_users["qc-secret-4"] = MediaServerUser("jf-new", "NewPerson")
    denied = client.post(
        "/api/v1/session/quick-connect/poll", json={"challenge_id": denied_start["challenge_id"]}
    )
    assert denied.status_code == 401

    # Initiation throttle kicks in after 10 counted attempts (1 disabled + 4 started + 5 more).
    for _ in range(5):
        r = client.post("/api/v1/session/quick-connect", json={"server_key": "jf"})
        assert r.status_code == 200
    limited = client.post("/api/v1/session/quick-connect", json={"server_key": "jf"})
    assert limited.status_code == 429
    assert "Retry-After" in limited.headers

    # Overlong password is refused without forwarding to the media server.
    calls_before = len(state.calls)
    too_long = client.post(
        "/api/v1/session",
        json={"username": "Sam", "password": "x" * 1025, "server_key": "jf"},
    )
    assert too_long.status_code == 401
    assert len(state.calls) == calls_before

    # Disabled MediaServerUser returned by a buggy plugin is refused in core.
    app_obj: Any = client.app
    runtime = app_obj.state.runtime
    assert (
        runtime.accounts.complete_external_sign_in(
            "jf", MediaServerUser("jf-sam", "Sam", disabled=True)
        )
        is None
    )


def test_external_roles_when_requests_are_switched_off(tmp_path: Path) -> None:
    state = FakeServerState(
        users=[
            MediaServerUser("jf-req", "Rae"),
            MediaServerUser("jf-view", "Vee"),
            MediaServerUser("jf-edit", "Ed"),
            MediaServerUser("jf-new", "Newcomer"),
        ],
        passwords={
            "Rae": "rae-pw",
            "Vee": "vee-pw",
            "Ed": "ed-pw",
            "Newcomer": "new-pw",
        },
    )
    with _setup(tmp_path, state, bootstrap=True, requests_on=True) as (client, _):
        # Auto-create Rae as an external Requester while requests are on.
        rae_on = client.post(
            "/api/v1/session",
            json={"server_key": "jf", "username": "Rae", "password": "rae-pw"},
        )
        assert rae_on.status_code == 200, rae_on.text
        rae_token = _sign_in_token(rae_on)
        assert rae_on.json()["user"]["role"] == "requester"

        # Import Vee (viewer) and Ed (editor) as linked external users.
        imported_viewer = client.post(
            "/api/v1/users/import",
            headers={"X-Api-Key": KEY},
            json={"server_key": "jf", "external_user_ids": ["jf-view"], "role": "viewer"},
        )
        assert imported_viewer.status_code == 201, imported_viewer.text
        imported_editor = client.post(
            "/api/v1/users/import",
            headers={"X-Api-Key": KEY},
            json={"server_key": "jf", "external_user_ids": ["jf-edit"], "role": "editor"},
        )
        assert imported_editor.status_code == 201, imported_editor.text

        # Turn requests off.
        off = client.put(
            "/api/v1/requests/enabled",
            headers={"X-Api-Key": KEY},
            json={"enabled": False},
        )
        assert off.status_code == 200, off.text

        # Auto-creation of new external Requesters is blocked while off.
        client.cookies.clear()
        assert (
            client.post(
                "/api/v1/session",
                json={"server_key": "jf", "username": "Newcomer", "password": "new-pw"},
            ).status_code
            == 401
        )

        # Linked server remains listed because existing external accounts are linked.
        assert client.get("/api/v1/session").json()["external_sign_in"] != []

        # Existing linked Requester keeps session and can sign in, but hits requests_off.
        rae_session = client.get("/api/v1/session", headers=_as(rae_token))
        assert rae_session.status_code == 200
        assert rae_session.json()["authenticated"] is True
        assert rae_session.json()["requests_enabled"] is False
        rae_again = client.post(
            "/api/v1/session",
            json={"server_key": "jf", "username": "Rae", "password": "rae-pw"},
        )
        assert rae_again.status_code == 200, rae_again.text
        client.cookies.clear()
        for path in ("/api/v1/requests/mine", "/api/v1/requests/remaining"):
            blocked = client.get(path, headers=_as(rae_token))
            assert blocked.status_code == 403, (path, blocked.text)
            assert blocked.json()["detail"]["code"] == "requests_off", (path, blocked.json())

        # Already-linked external Viewer and Editor sign in normally and bypass requests_off.
        vee_login = client.post(
            "/api/v1/session",
            json={"server_key": "jf", "username": "Vee", "password": "vee-pw"},
        )
        assert vee_login.status_code == 200, vee_login.text
        vee_token = _sign_in_token(vee_login)
        client.cookies.clear()
        assert vee_login.json()["user"]["role"] == "viewer"
        assert client.get("/api/v1/requests/remaining", headers=_as(vee_token)).status_code == 200

        ed_login = client.post(
            "/api/v1/session",
            json={"server_key": "jf", "username": "Ed", "password": "ed-pw"},
        )
        assert ed_login.status_code == 200, ed_login.text
        ed_token = _sign_in_token(ed_login)
        client.cookies.clear()
        assert ed_login.json()["user"]["role"] == "editor"
        assert client.get("/api/v1/requests/remaining", headers=_as(ed_token)).status_code == 200
        assert client.get("/api/v1/requests/mine", headers=_as(ed_token)).status_code == 200
