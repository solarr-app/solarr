"""User accounts, built-in roles and browser sessions (ADR-0054)."""

from __future__ import annotations

import asyncio
import hashlib
import sqlite3
import threading
import time
from collections.abc import Iterator, Mapping
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, override

import pytest
from fastapi import FastAPI
from fastapi.routing import APIRoute, iter_route_contexts
from fastapi.testclient import TestClient
from sqlalchemy.exc import SQLAlchemyError

from solarr import cli
from solarr.accounts import service as accounts_module
from solarr.accounts.preferences import MAX_ADD_KINDS
from solarr.accounts.service import (
    ADMIN_PERMISSIONS,
    ROLE_PERMISSIONS,
    SESSION_IDLE_LIFETIME,
    AccountService,
    LastAdminError,
    LoginThrottle,
    hash_password,
    normalize_username,
    username_key,
    validate_password,
    verify_password,
)
from solarr.api import change_feed
from solarr.api.app import create_app
from solarr.api.kernel import RequestsOwn, RequestsView, Runtime, access_of
from solarr.host import WriteCoordinator
from solarr.storage.accounts import AccountStore
from solarr.storage.database import create_library_engine, migrate
from solarr.system.diagnostics import Redactor
from solarr_cli import server
from solarr_cli.parser import build_parser

from .conftest import allow_writes, enable_requests, refuse_writes

KEY = "api-secret"
ORIGIN = {"Origin": "http://testserver"}
PASSWORD = "correct horse"
COOKIE = "solarr_session"


# --- hashing and validation --------------------------------------------------


def test_password_hash_is_self_describing_salted_scrypt() -> None:
    encoded = hash_password("correct horse")
    scheme, n, r, p, salt, digest = encoded.split("$")

    assert (scheme, n, r, p) == ("scrypt", str(2**15), "8", "1")
    assert salt and digest
    assert verify_password("correct horse", encoded)
    assert not verify_password("correct horsE", encoded)
    # A fresh salt every time: equal passwords never share a stored hash.
    assert hash_password("correct horse") != encoded


@pytest.mark.parametrize(
    "encoded",
    [
        "",
        "plain",
        "bcrypt$1$2$3$c2FsdA==$ZGlnZXN0",
        "scrypt$x$8$1$c2FsdA==$ZGlnZXN0",
        "scrypt$16384$8$1$not base64$ZGlnZXN0",
        # A tampered row must not be able to ask for an unbounded allocation.
        f"scrypt${2**30}$8$1$c2FsdA==$ZGlnZXN0",
    ],
)
def test_a_malformed_hash_never_verifies(encoded: str) -> None:
    assert not verify_password("anything", encoded)


def test_password_and_username_rules() -> None:
    validate_password("8 chars!")
    validate_password("x" * 1024)
    for refused in ("7 chars", "x" * 1025):
        with pytest.raises(ValueError):
            validate_password(refused)

    assert normalize_username("  Alice  ") == ("Alice", "alice")
    assert normalize_username("x" * 64)[0] == "x" * 64
    for refused in ("", "   ", "x" * 65, "bad\nname", "tab\tname"):
        with pytest.raises(ValueError):
            normalize_username(refused)


# --- service ------------------------------------------------------------------


class Clock:
    def __init__(self) -> None:
        self.now = datetime(2026, 1, 1, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.now


@pytest.fixture
def service(tmp_path: Path) -> Iterator[tuple[AccountService, Clock, Path]]:
    database = tmp_path / "accounts.db"
    migrate(database)
    engine = create_library_engine(database)
    clock = Clock()
    try:
        yield AccountService(AccountStore(engine), WriteCoordinator(), clock), clock, database
    finally:
        engine.dispose()


def _last_used(database: Path) -> list[str]:
    with sqlite3.connect(database) as connection:
        return [row[0] for row in connection.execute("SELECT last_used_at FROM user_sessions")]


def test_sessions_slide_and_touch_at_most_once_a_minute(
    service: tuple[AccountService, Clock, Path],
) -> None:
    accounts, clock, database = service
    admin = accounts.create("admin", PASSWORD, "admin")
    token = accounts.open_session(admin.id)
    recorded = _last_used(database)

    clock.now += timedelta(seconds=30)
    seen = accounts.principal(token)
    assert seen is not None and not seen.renewed
    assert _last_used(database) == recorded

    clock.now += timedelta(seconds=31)
    seen = accounts.principal(token)
    assert seen is not None and seen.renewed
    assert _last_used(database) != recorded

    # Used within every 30-day window, a session outlives 30 days in total.
    for _ in range(3):
        clock.now += SESSION_IDLE_LIFETIME - timedelta(minutes=1)
        assert accounts.principal(token) is not None
    clock.now += SESSION_IDLE_LIFETIME + timedelta(seconds=1)
    assert accounts.principal(token) is None
    assert _last_used(database) == []


class _RacingClock(Clock):
    """A clock whose first reading after ``arm`` runs a racing change.

    ``sign_in`` reads the clock between checking the password and adding the
    session, which is the window a concurrent change can commit in.
    """

    def __init__(self) -> None:
        super().__init__()
        self.race: Any = None

    @override
    def __call__(self) -> datetime:
        race, self.race = self.race, None
        if race is not None:
            race()
        return self.now


@pytest.mark.parametrize("change", ["password", "removal"])
def test_a_sign_in_racing_a_password_change_opens_no_session(tmp_path: Path, change: str) -> None:
    """The session must not outlive the change that revoked the password."""

    database = tmp_path / "accounts.db"
    migrate(database)
    engine = create_library_engine(database)
    clock = _RacingClock()
    accounts = AccountService(AccountStore(engine), WriteCoordinator(), clock)
    try:
        accounts.create("admin", PASSWORD, "admin")
        victim = accounts.create("victim", PASSWORD, "viewer")
        clock.race = (
            (lambda: accounts.update(victim.id, password="a brand new secret", keeping=None))
            if change == "password"
            else (lambda: accounts.remove(victim.id))
        )

        signed_in = accounts.sign_in("victim", PASSWORD)

        assert clock.race is None, "the racing change never ran"
        assert signed_in is None
        with sqlite3.connect(database) as connection:
            assert connection.execute("SELECT count(*) FROM user_sessions").fetchone() == (0,)
        # Positive control: the same sign-in with no race opens a session.
        if change == "password":
            reopened = accounts.sign_in("victim", "a brand new secret")
            assert reopened is not None
            assert accounts.principal(reopened[1]) is not None
    finally:
        engine.dispose()


def test_a_password_change_that_fails_part_way_changes_neither_password_nor_sessions(
    service: tuple[AccountService, Clock, Path],
) -> None:
    """The session revocation and the new hash commit together."""

    accounts, _clock, database = service
    accounts.create("admin", PASSWORD, "admin")
    user = accounts.create("user", PASSWORD, "viewer")
    signed_in = accounts.sign_in("user", PASSWORD)
    assert signed_in is not None
    _account, token = signed_in
    refuse_writes(database, "users", "disk full", events=("UPDATE",))

    with pytest.raises(SQLAlchemyError):
        accounts.update(user.id, password="a brand new secret", keeping=None)

    allow_writes(database, "users")
    still_old = accounts.authenticate("user", PASSWORD) is not None
    session_alive = accounts.principal(token) is not None
    assert still_old, "the password changed though the change failed"
    assert session_alive, "a failed password change revoked sessions it rolled back"


@pytest.mark.parametrize("change", ["password", "removal", "sign_out"])
def test_change_own_password_racing_concurrent_account_change_is_refused(
    service: tuple[AccountService, Clock, Path],
    monkeypatch: pytest.MonkeyPatch,
    change: str,
) -> None:
    """A concurrent reset, removal or sign-out is never overwritten by change_own_password."""

    accounts, _clock, _database = service
    accounts.create("admin", PASSWORD, "admin")
    victim = accounts.create("victim", PASSWORD, "viewer")
    signed_in = accounts.sign_in("victim", PASSWORD)
    assert signed_in is not None
    _account, token = signed_in
    raced = False

    def racing_hash(password: str) -> str:
        nonlocal raced
        encoded = hash_password(password)
        if not raced:
            raced = True
            if change == "password":
                accounts.update(victim.id, password="admin reset secret", keeping=None)
            elif change == "removal":
                accounts.remove(victim.id)
            else:
                accounts.close_session(token)
        return encoded

    monkeypatch.setattr(accounts_module, "hash_password", racing_hash)

    with pytest.raises(PermissionError):
        accounts.change_own_password(victim.id, PASSWORD, "attacker new password", keeping=token)

    assert raced, "the racing change never ran"
    if change == "password":
        assert accounts.authenticate("victim", "admin reset secret") is not None
        assert accounts.authenticate("victim", "attacker new password") is None
        assert accounts.principal(token) is None
    elif change == "removal":
        assert accounts.principal(token) is None
        assert accounts.authenticate("victim", "attacker new password") is None
    else:
        assert accounts.authenticate("victim", PASSWORD) is not None
        assert accounts.authenticate("victim", "attacker new password") is None
        assert accounts.principal(token) is None


def test_unknown_names_are_verified_against_a_dummy_hash(
    service: tuple[AccountService, Clock, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    accounts, _, _ = service
    accounts.create("admin", PASSWORD, "admin")
    # Any hash the refusal of an unknown name prepares once is prepared by now.
    assert accounts.authenticate("warm", PASSWORD) is None
    hashed: list[bytes] = []
    real = hashlib.scrypt

    def counting(password: bytes, **options: Any) -> bytes:
        hashed.append(password)
        return real(password, **options)

    monkeypatch.setattr(hashlib, "scrypt", counting)

    assert accounts.authenticate("nobody", PASSWORD) is None
    assert accounts.authenticate("ADMIN", "wrong password") is None
    authenticated = accounts.authenticate(" Admin ", PASSWORD)

    assert authenticated is not None and authenticated.username == "admin"
    # One hash per attempt: an unknown name costs what a known one does.
    assert hashed == [PASSWORD.encode(), b"wrong password", PASSWORD.encode()]


def test_the_last_admin_cannot_be_removed_or_demoted(
    service: tuple[AccountService, Clock, Path],
) -> None:
    accounts, _, _ = service
    admin = accounts.create("admin", PASSWORD, "admin")
    with pytest.raises(LastAdminError):
        accounts.update(admin.id, role="editor")
    with pytest.raises(LastAdminError):
        accounts.remove(admin.id)

    second = accounts.create("second", PASSWORD, "admin")
    accounts.update(admin.id, role="viewer")
    with pytest.raises(LastAdminError):
        accounts.remove(second.id)


def test_only_the_first_account_can_be_created_as_first(
    service: tuple[AccountService, Clock, Path],
) -> None:
    """Two first visitors racing: the check sits inside the write's critical section."""

    accounts, _, _ = service
    accounts.create("admin", PASSWORD, "admin", first_only=True)

    with pytest.raises(PermissionError):
        accounts.create("racer", PASSWORD, "admin", first_only=True)
    assert [account.username for account in accounts.list()] == ["admin"]


def test_login_throttle_counts_each_key_in_a_sliding_window() -> None:
    now = [0.0]
    throttle = LoginThrottle(limit=3, window=60, clock=lambda: now[0])

    for _ in range(3):
        assert throttle.retry_after(["address:a"]) is None
        throttle.fail(["address:a", "user:bob"])
        now[0] += 1
    # The oldest of the three failures (t=0) leaves the window at t=60.
    assert throttle.retry_after(["address:a"]) == 57
    assert throttle.retry_after(["user:bob", "address:b"]) == 57
    assert throttle.retry_after(["address:b", "user:alice"]) is None

    now[0] = 60.5
    assert throttle.retry_after(["address:a"]) is None
    throttle.clear("user:bob")
    assert throttle.retry_after(["user:bob"]) is None


def test_every_spelling_that_opens_an_account_shares_its_key() -> None:
    assert {
        username_key(name) for name in ("admin", " ADMIN ", "ＡＤＭＩＮ", "𝐚𝐝𝐦𝐢𝐧", "𝔞𝔡𝔪𝔦𝔫")
    } == {"admin"}
    # Names no account can have have no key, and an oversized one is refused
    # before it is normalized at all.
    for refused in ("", "bad\nname", "x" * 65, "x" * 2_000_000):
        assert username_key(refused) is None


def test_an_oversized_name_is_refused_before_it_is_normalized(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen: list[int] = []
    real = accounts_module.normalize_username

    def recording(username: str) -> tuple[str, str]:
        seen.append(len(username))
        return real(username)

    monkeypatch.setattr(accounts_module, "normalize_username", recording)

    assert username_key("x" * 2_000_000) is None
    assert username_key("Admin") == "admin"
    assert seen == [5]


def test_a_reservation_counts_until_released_and_a_late_failure_reports_a_full_key() -> None:
    now = [0.0]
    throttle = LoginThrottle(limit=2, window=60, clock=lambda: now[0])

    first = throttle.reserve(["address:a"])
    second = throttle.reserve(["address:a"])
    assert not isinstance(first, int) and not isinstance(second, int)
    # Two attempts in flight already fill the key; a third waits.
    assert throttle.reserve(["address:a"]) == 60
    throttle.release(first)
    assert not isinstance(throttle.reserve(["address:a"]), int)

    assert throttle.fail(["user:bob"]) is None
    assert throttle.fail(["user:bob"]) is None
    assert throttle.fail(["user:bob"]) == 60


def test_parallel_attempts_cannot_exceed_the_limit() -> None:
    throttle = LoginThrottle(limit=10, window=600)
    start = threading.Barrier(40)
    admitted: list[bool] = []

    def attempt() -> None:
        start.wait()
        admitted.append(not isinstance(throttle.reserve(["address:a"]), int))

    threads = [threading.Thread(target=attempt) for _ in range(40)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert admitted.count(True) == 10


def test_concurrent_password_checks_are_bounded(monkeypatch: pytest.MonkeyPatch) -> None:
    encoded = hash_password(PASSWORD)
    running = [0]
    peak = [0]
    guard = threading.Lock()
    real = hashlib.scrypt

    def counting(password: bytes, **options: Any) -> bytes:
        with guard:
            running[0] += 1
            peak[0] = max(peak[0], running[0])
        time.sleep(0.05)
        with guard:
            running[0] -= 1
        return real(password, **options)

    monkeypatch.setattr(hashlib, "scrypt", counting)
    threads = [
        threading.Thread(target=verify_password, args=("wrong guess", encoded)) for _ in range(12)
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert 1 <= peak[0] <= 4


def test_throttle_keys_stay_small_expire_and_are_capped() -> None:
    now = [0.0]
    throttle = LoginThrottle(limit=10, window=60, clock=lambda: now[0], max_keys=50)

    throttle.fail(["user:" + "x" * 2_000_000])
    assert all(len(slot) == 32 for slot in throttle._failures)

    for index in range(200):
        throttle.fail([f"address:{index}"])
    assert len(throttle._failures) == 50

    now[0] = 61.0
    throttle.fail(["address:late"])
    # The sweep a window later drops every key whose failures have all expired.
    assert len(throttle._failures) == 1


# --- HTTP --------------------------------------------------------------------


def _setup_code(client: TestClient) -> str:
    """The one-time code this start logged for the first administrator."""

    app = client.app
    assert isinstance(app, FastAPI)
    code = app.state.setup_code
    assert isinstance(code, str)
    return code


def _bootstrap(client: TestClient) -> dict[str, Any]:
    created = client.post(
        "/api/v1/users",
        headers=ORIGIN,
        json={
            "username": "admin",
            "password": PASSWORD,
            "role": "admin",
            "setup_code": _setup_code(client),
        },
    )
    assert created.status_code == 201, created.text
    return created.json()


def _add_user(client: TestClient, username: str, role: str) -> int:
    created = client.post(
        "/api/v1/users",
        headers={"X-Api-Key": KEY},
        json={"username": username, "password": PASSWORD, "role": role},
    )
    assert created.status_code == 201, created.text
    return created.json()["id"]


def _sign_in(client: TestClient, username: str, password: str = PASSWORD) -> str:
    client.cookies.clear()
    response = client.post("/api/v1/session", json={"username": username, "password": password})
    assert response.status_code == 200, response.text
    token = client.cookies.get(COOKIE)
    assert token
    client.cookies.clear()
    return token


def _as(token: str | None, **headers: str) -> dict[str, str]:
    combined = dict(ORIGIN)
    if token is not None:
        combined["Cookie"] = f"{COOKIE}={token}"
    combined.update(headers)
    return combined


@pytest.fixture
def client(tmp_path: Path) -> Iterator[TestClient]:
    database = tmp_path / "library.db"
    enable_requests(database)
    with TestClient(create_app(database, KEY)) as client:
        yield client


def test_first_run_takes_the_setup_code_and_closes_after(client: TestClient) -> None:
    """ADR-0066: the code from the log, not the key, creates the first admin."""

    code = _setup_code(client)

    anonymous = client.get("/api/v1/session")
    assert anonymous.status_code == 200
    assert anonymous.json() == {
        "authenticated": False,
        "setup_required": True,
        "setup_complete": False,
        "principal": None,
        "user": None,
        "permissions": [],
        "preferences": None,
        "shows_requests": False,
        "requests_enabled": False,
        "external_sign_in": [],
    }
    # Nothing but the first account opens before it exists.
    assert client.get("/api/v1/health").status_code == 401
    assert client.get("/api/v1/users").status_code == 401
    viewer_first = client.post(
        "/api/v1/users",
        headers=ORIGIN,
        json={"username": "first", "password": PASSWORD, "role": "viewer", "setup_code": code},
    )
    assert viewer_first.status_code == 422
    # Another site cannot claim the host through a visitor's browser.
    cross_site = client.post(
        "/api/v1/users",
        headers={"Origin": "http://elsewhere.example"},
        json={"username": "Admin", "password": PASSWORD, "role": "admin", "setup_code": code},
    )
    assert cross_site.status_code == 403
    # A wrong key is a wrong key, never a first visitor.
    wrong_key = client.post(
        "/api/v1/users",
        headers={"X-Api-Key": "wrong"},
        json={"username": "Admin", "password": PASSWORD, "role": "admin", "setup_code": code},
    )
    assert wrong_key.status_code == 401

    created = client.post(
        "/api/v1/users",
        headers=ORIGIN,
        json={"username": "Admin", "password": PASSWORD, "role": "admin", "setup_code": code},
    )
    assert created.status_code == 201
    assert client.cookies.get(COOKIE)
    assert "Max-Age=2592000" in created.headers["set-cookie"]

    session = client.get("/api/v1/session").json()
    assert session["principal"] == "user"
    assert session["setup_required"] is False
    assert session["user"]["username"] == "Admin"
    assert client.get("/api/v1/health").status_code == 200

    # Setup is closed: a second visitor creates nothing, even with the code.
    client.cookies.clear()
    late = client.post(
        "/api/v1/users",
        headers=ORIGIN,
        json={"username": "intruder", "password": PASSWORD, "role": "admin", "setup_code": code},
    )
    assert late.status_code == 401
    assert client.cookies.get(COOKIE) is None
    assert [
        user["username"] for user in client.get("/api/v1/users", headers={"X-Api-Key": KEY}).json()
    ] == ["Admin"]


def test_concurrent_first_visitors_create_exactly_one_admin(client: TestClient) -> None:
    """Six visitors who all hold the code race; the write keeps exactly one."""

    code = _setup_code(client)
    start = threading.Barrier(6)
    statuses: list[int] = []

    def claim(index: int) -> None:
        visitor = TestClient(client.app)
        start.wait()
        response = visitor.post(
            "/api/v1/users",
            headers=ORIGIN,
            json={
                "username": f"admin-{index}",
                "password": PASSWORD,
                "role": "admin",
                "setup_code": code,
            },
        )
        statuses.append(response.status_code)

    threads = [threading.Thread(target=claim, args=(index,)) for index in range(6)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert sorted(statuses).count(201) == 1
    # The losers were refused either inside the write (403) or at the door (401).
    assert set(statuses) - {201} <= {401, 403}
    assert len(client.get("/api/v1/users", headers={"X-Api-Key": KEY}).json()) == 1


def test_the_api_key_no_longer_opens_a_browser_session(client: TestClient) -> None:
    refused = client.post("/api/v1/session", json={"api_key": KEY})

    assert refused.status_code == 422
    assert client.cookies.get(COOKIE) is None


def test_sign_in_is_generic_and_rejects_mixed_or_partial_bodies(client: TestClient) -> None:
    _bootstrap(client)
    client.cookies.clear()

    unknown = client.post("/api/v1/session", json={"username": "nobody", "password": PASSWORD})
    wrong = client.post("/api/v1/session", json={"username": "admin", "password": "not it!!"})
    mixed = client.post(
        "/api/v1/session", json={"username": "admin", "password": PASSWORD, "api_key": KEY}
    )
    partial = client.post("/api/v1/session", json={"username": "admin"})
    differently_cased = client.post(
        "/api/v1/session", json={"username": "ADMIN", "password": PASSWORD}
    )

    assert unknown.status_code == wrong.status_code == 401
    assert unknown.json() == wrong.json() == {"detail": "invalid username or password"}
    assert mixed.status_code == partial.status_code == 422
    assert differently_cased.status_code == 200


def test_an_editor_may_only_place_a_title_inside_a_root_folder(
    client: TestClient, tmp_path: Path
) -> None:
    _bootstrap(client)
    _add_user(client, "editor", "editor")
    editor = _sign_in(client, "editor")
    root = tmp_path / "movies"
    root.mkdir()
    assert (
        client.post(
            "/api/v1/root-folders", headers={"X-Api-Key": KEY}, json={"path": str(root)}
        ).status_code
        < 400
    )

    def add(key: str, path: str, token: str | None, **details: str) -> int:
        return client.post(
            "/api/v1/movies",
            headers=_as(token) if token else {"X-Api-Key": KEY},
            json={
                "key": key,
                "title": key,
                "editions": [{"key": "default", "is_default": True}],
                "details": {"path": path, **details},
            },
        ).status_code

    assert add("inside", f"{root}/Inside (2020)", editor) == 200
    assert add("stated", f"{root}/Stated (2020)", editor, root_folder=str(root)) == 200
    assert add("outside", str(tmp_path / "elsewhere"), editor) == 422
    assert add("climbing", f"{root}/../elsewhere", editor) == 422
    assert add("sibling", f"{root}-other/Title", editor) == 422
    # Choosing where content lives is the administrator's call.
    assert add("admin", str(tmp_path / "elsewhere"), None) == 200

    updated = client.put(
        "/api/v1/movies/inside",
        headers=_as(editor),
        json={
            "key": "inside",
            "title": "inside",
            "editions": [{"key": "default", "is_default": True}],
            "details": {"path": str(tmp_path / "elsewhere")},
        },
    )
    assert updated.status_code == 422


def test_only_a_settings_manager_reads_a_provider_configuration(client: TestClient) -> None:
    _bootstrap(client)
    _add_user(client, "viewer", "viewer")
    viewer = _sign_in(client, "viewer")
    hook = "https://chat.example.com/hooks/secret-token"
    created = client.post(
        "/api/v1/notifiers",
        headers={"X-Api-Key": KEY},
        json={
            "name": "Chat",
            "plugin_id": "org.solarr.webhook",
            "config_schema_version": 1,
            "configuration": {"url": hook, "surface": "sonarr"},
            "enabled": False,
        },
    )
    assert created.status_code < 400, created.text
    key = created.json()["key"]

    listed = client.get("/api/v1/notifiers", headers=_as(viewer)).json()
    one = client.get(f"/api/v1/notifiers/{key}", headers=_as(viewer)).json()
    assert [item["configuration"] for item in listed] == [{}]
    assert one["configuration"] == {}
    assert one["name"] == "Chat"
    admin = client.get(f"/api/v1/notifiers/{key}", headers={"X-Api-Key": KEY}).json()
    assert admin["configuration"]["url"] == hook


def test_each_role_is_allowed_and_refused_by_permission(client: TestClient) -> None:
    _bootstrap(client)
    _add_user(client, "editor", "editor")
    _add_user(client, "viewer", "viewer")
    tokens = {role: _sign_in(client, role) for role in ("admin", "editor", "viewer")}
    samples: list[tuple[str, str, dict[str, object] | None, set[str]]] = [
        # library.read
        ("GET", "/api/v1/library", None, {"admin", "editor", "viewer"}),
        # library.manage
        ("POST", "/api/v1/acquisitions/reconcile", None, {"admin", "editor"}),
        # settings.manage
        ("POST", "/api/v1/tags", {"label": "kids"}, {"admin"}),
        # users.manage
        ("GET", "/api/v1/users", None, {"admin"}),
    ]
    for method, path, body, allowed in samples:
        for role, token in tokens.items():
            response = client.request(method, path, headers=_as(token), json=body)
            if role in allowed:
                assert response.status_code < 400, (role, method, path, response.text)
            else:
                assert response.status_code == 403, (role, method, path, response.text)
    session = client.get("/api/v1/session", headers=_as(tokens["viewer"])).json()
    assert session["permissions"] == ["discover.browse", "library.read"]
    assert session["user"]["role"] == "viewer"


def test_the_api_key_keeps_every_permission(client: TestClient) -> None:
    _bootstrap(client)
    client.cookies.clear()
    headers = {"X-Api-Key": KEY}

    assert client.get("/api/v1/users", headers=headers).status_code == 200
    assert client.post("/api/v1/tags", headers=headers, json={"label": "x"}).status_code < 400
    session = client.get("/api/v1/session", headers=headers).json()
    assert session["principal"] == "api_key"
    assert session["permissions"] == [
        "discover.browse",
        "library.manage",
        "library.read",
        "requests.view",
        "settings.manage",
        "users.manage",
    ]
    # The key is no account, so it has no own password to change.
    changed = client.put(
        "/api/v1/session/password",
        headers=headers,
        json={"current_password": PASSWORD, "new_password": "another one"},
    )
    assert changed.status_code == 403


def test_a_wrong_key_is_refused_even_beside_a_valid_session(client: TestClient) -> None:
    """A client that sends a key means that key; a cookie does not rescue it (ADR-0066)."""

    _bootstrap(client)
    assert client.get("/api/v1/health").status_code == 200

    refused = client.get("/api/v1/health", headers={"X-Api-Key": "stale-key"})

    assert refused.status_code == 401
    assert refused.json() == {"detail": "invalid API key"}
    # An empty key is a key that was sent, so it is wrong too (the typed answers kept this
    # when the key became a security scheme, which reads an empty one as none).
    empty = client.get("/api/v1/health", headers={"X-Api-Key": ""})
    assert empty.status_code == 401
    assert empty.json() == {"detail": "invalid API key"}
    assert client.get("/api/v1/health").status_code == 200


def test_users_api_guards_the_last_admin_and_duplicate_names(client: TestClient) -> None:
    admin = _bootstrap(client)

    duplicate = client.post(
        "/api/v1/users",
        headers=ORIGIN,
        json={"username": " ADMIN ", "password": PASSWORD, "role": "viewer"},
    )
    demote = client.put(f"/api/v1/users/{admin['id']}", headers=ORIGIN, json={"role": "editor"})
    remove = client.delete(f"/api/v1/users/{admin['id']}", headers=ORIGIN)
    missing = client.put("/api/v1/users/999", headers=ORIGIN, json={"role": "viewer"})
    short = client.post(
        "/api/v1/users",
        headers=ORIGIN,
        json={"username": "short", "password": "1234567", "role": "viewer"},
    )

    assert duplicate.status_code == 409
    assert demote.status_code == 409 and remove.status_code == 409
    assert missing.status_code == 404
    assert short.status_code == 422
    assert "1234567" not in short.text

    second = _add_user(client, "second", "admin")
    assert (
        client.put(
            f"/api/v1/users/{admin['id']}", headers=ORIGIN, json={"role": "editor"}
        ).status_code
        == 200
    )
    assert client.delete(f"/api/v1/users/{second}", headers={"X-Api-Key": KEY}).status_code == 409


def test_password_role_change_and_removal_revoke_that_users_sessions(client: TestClient) -> None:
    _bootstrap(client)
    bob = _add_user(client, "bob", "editor")
    api = {"X-Api-Key": KEY}

    def alive(token: str) -> bool:
        return client.get("/api/v1/session", headers=_as(token)).json()["authenticated"]

    first, second = _sign_in(client, "bob"), _sign_in(client, "bob")
    client.put(f"/api/v1/users/{bob}", headers=api, json={"password": "a new password"})
    assert not alive(first) and not alive(second)

    token = _sign_in(client, "bob", "a new password")
    client.put(f"/api/v1/users/{bob}", headers=api, json={"role": "viewer"})
    assert not alive(token)

    token = _sign_in(client, "bob", "a new password")
    client.delete(f"/api/v1/users/{bob}", headers=api)
    assert not alive(token)
    assert client.get("/api/v1/health", headers=_as(token)).status_code == 401


def test_changing_ones_own_password_keeps_only_the_current_session(client: TestClient) -> None:
    _bootstrap(client)
    _add_user(client, "carol", "viewer")
    other, current = _sign_in(client, "carol"), _sign_in(client, "carol")

    wrong = client.put(
        "/api/v1/session/password",
        headers=_as(current),
        json={"current_password": "not my password", "new_password": "brand new one"},
    )
    changed = client.put(
        "/api/v1/session/password",
        headers=_as(current),
        json={"current_password": PASSWORD, "new_password": "brand new one"},
    )

    assert wrong.status_code == 422
    assert changed.status_code == 200
    assert client.get("/api/v1/health", headers=_as(current)).status_code == 200
    assert client.get("/api/v1/health", headers=_as(other)).status_code == 401
    client.cookies.clear()
    assert (
        client.post("/api/v1/session", json={"username": "carol", "password": PASSWORD}).status_code
        == 401
    )
    _sign_in(client, "carol", "brand new one")


def test_an_admin_changing_their_own_password_stays_signed_in(client: TestClient) -> None:
    admin = _bootstrap(client)
    current = client.cookies.get(COOKIE)
    assert current
    other = _sign_in(client, "admin")

    changed = client.put(
        f"/api/v1/users/{admin['id']}", headers=_as(current), json={"password": "rotated pass"}
    )

    assert changed.status_code == 200
    assert client.get("/api/v1/health", headers=_as(current)).status_code == 200
    assert client.get("/api/v1/health", headers=_as(other)).status_code == 401


def test_sign_out_deletes_the_server_side_session(client: TestClient) -> None:
    _bootstrap(client)
    token = _sign_in(client, "admin")

    logged_out = client.delete("/api/v1/session", headers=_as(token))

    assert logged_out.status_code == 200
    assert logged_out.json()["authenticated"] is False
    assert f'{COOKIE}=""' in logged_out.headers["set-cookie"]
    # Replaying the copied cookie after sign-out opens nothing.
    assert client.get("/api/v1/health", headers=_as(token)).status_code == 401


def test_an_idle_session_expires_through_the_http_surface(
    client: TestClient, tmp_path: Path
) -> None:
    _bootstrap(client)
    token = _sign_in(client, "admin")
    stale = (datetime.now(UTC) - SESSION_IDLE_LIFETIME - timedelta(minutes=1)).replace(tzinfo=None)
    recent = (datetime.now(UTC) - timedelta(minutes=5)).replace(tzinfo=None)
    with sqlite3.connect(tmp_path / "library.db") as connection:
        connection.execute("UPDATE user_sessions SET last_used_at = ?", (recent.isoformat(" "),))

    renewed = client.get("/api/v1/health", headers=_as(token))
    assert renewed.status_code == 200
    # Last use was recorded, so the browser's cookie lifetime slides as well.
    assert "Max-Age=2592000" in renewed.headers["set-cookie"]

    with sqlite3.connect(tmp_path / "library.db") as connection:
        connection.execute("UPDATE user_sessions SET last_used_at = ?", (stale.isoformat(" "),))
    assert client.get("/api/v1/health", headers=_as(token)).status_code == 401


def test_failed_sign_ins_are_throttled_with_retry_after(client: TestClient) -> None:
    _bootstrap(client)
    client.cookies.clear()
    for attempt in range(10):
        response = client.post(
            "/api/v1/session", json={"username": f"guess-{attempt}", "password": "wrong pass"}
        )
        assert response.status_code == 401

    throttled = client.post("/api/v1/session", json={"username": "admin", "password": PASSWORD})

    assert throttled.status_code == 429
    assert 0 < int(throttled.headers["Retry-After"]) <= 600


def _from(client: TestClient, address: str) -> TestClient:
    """The same host, reached from another client address."""

    return TestClient(client.app, client=(address, 1))


def _guess(client: TestClient, address: str, username: str, password: str = "wrong pass") -> int:
    return (
        _from(client, address)
        .post("/api/v1/session", json={"username": username, "password": password})
        .status_code
    )


def test_a_correct_password_opens_the_account_while_its_name_is_under_attack(
    client: TestClient,
) -> None:
    _bootstrap(client)
    client.cookies.clear()
    assert [_guess(client, f"10.0.0.{index}", "admin") for index in range(10)] == [401] * 10

    # Further wrong guesses for that name answer 429 from any address...
    assert _guess(client, "10.0.1.1", "admin") == 429
    # ...but the owner's correct password still signs in, and clears the name.
    assert _guess(client, "10.0.1.2", "admin", PASSWORD) == 200
    assert _guess(client, "10.0.1.3", "admin") == 401


def test_addresses_in_one_ipv6_64_share_a_sign_in_bucket(client: TestClient) -> None:
    _bootstrap(client)
    client.cookies.clear()
    assert [
        _guess(client, f"2001:db8:0:1::{index:x}", f"guess-{index}") for index in range(10)
    ] == [401] * 10

    assert _guess(client, "2001:db8:0:1::ffff", "guess-10") == 429
    assert _guess(client, "2001:db8:0:2::1", "guess-11") == 401


def test_proxy_headers_from_an_untrusted_proxy_are_reported_once(
    client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    _bootstrap(client)
    client.cookies.clear()
    behind = _from(client, "172.18.0.2")
    for _ in range(2):
        behind.post(
            "/api/v1/session",
            json={"username": "admin", "password": "wrong pass"},
            headers={"X-Forwarded-For": "203.0.113.9"},
        )

    warnings = [r for r in caplog.records if "untrusted proxy" in r.getMessage()]
    assert len(warnings) == 1
    assert "172.18.0.2" in warnings[0].getMessage()


def test_every_spelling_of_a_name_shares_its_sign_in_bucket(client: TestClient) -> None:
    _bootstrap(client)
    client.cookies.clear()
    for index in range(10):
        _guess(client, f"10.0.0.{index}", "admin")

    for index, spelling in enumerate(["ＡＤＭＩＮ", "𝐚𝐝𝐦𝐢𝐧", " Admin "]):
        assert _guess(client, f"10.0.2.{index}", spelling) == 429
    # The same spellings do open the account, which is why they share a bucket.
    assert _guess(client, "10.0.2.9", "𝔞𝔡𝔪𝔦𝔫", PASSWORD) == 200


def test_oversized_names_share_one_bucket_and_are_refused_generically(
    client: TestClient,
) -> None:
    _bootstrap(client)
    client.cookies.clear()
    huge = "x" * 200_000
    assert [_guess(client, f"10.0.3.{index}", f"{huge}{index}") for index in range(10)] == [
        401
    ] * 10
    assert _guess(client, "10.0.3.10", f"{huge}-other") == 429
    assert _guess(client, "10.0.3.11", "admin", "x" * 5000) == 401


def test_a_full_address_bucket_refuses_even_a_correct_password(client: TestClient) -> None:
    _bootstrap(client)
    client.cookies.clear()
    for index in range(10):
        assert _guess(client, "10.0.4.1", f"guess-{index}") == 401

    assert _guess(client, "10.0.4.1", "admin", PASSWORD) == 429
    assert _guess(client, "10.0.4.2", "admin", PASSWORD) == 200


def test_failed_sign_ins_for_a_name_do_not_block_its_password_change(
    client: TestClient,
) -> None:
    _bootstrap(client)
    token = _sign_in(client, "admin")
    for index in range(11):
        _guess(client, f"10.0.5.{index}", "admin")

    changed = client.put(
        "/api/v1/session/password",
        headers=_as(token),
        json={"current_password": PASSWORD, "new_password": "brand new one"},
    )

    assert changed.status_code == 200, changed.text


def test_cli_finds_an_account_by_any_spelling_that_signs_in(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[tuple[str, str]] = []

    def fake_http_json(
        server: str, api_key: str, method: str, path: str, body: object = None
    ) -> object:
        calls.append((method, path))
        if method == "GET":
            return [{"id": 7, "username": "Admin"}]
        return {"removed": True}

    monkeypatch.setattr(server, "http_json", fake_http_json)
    arguments = build_parser(cli.HOST).parse_args(["user", "remove", "ＡＤＭＩＮ"])

    server._user_over_http(arguments, "http://host", KEY, "remove")

    assert calls[-1] == ("DELETE", "/api/v1/users/7")


def test_serve_passes_trusted_proxy_addresses_to_uvicorn(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import gc

    import uvicorn

    seen: list[object] = []
    thresholds: list[tuple[int, int, int]] = []

    def fake_run(server: uvicorn.Server, sockets: object = None) -> None:
        seen.append(server.config.forwarded_allow_ips)
        thresholds.append(gc.get_threshold())
        server.started = True

    # The server ``solarr serve`` runs is uvicorn's own, by inheritance.
    monkeypatch.setattr(uvicorn.Server, "run", fake_run)
    monkeypatch.setenv("SOLARR_API_KEY", KEY)
    database = str(tmp_path / "library.db")

    before = gc.get_threshold()
    try:
        assert cli.main(["--database", database, "serve", "--forwarded-allow-ips", "10.0.0.2"]) == 0
        assert cli.main(["--database", database, "serve"]) == 0
    finally:
        gc.set_threshold(*before)
    # Unset, uvicorn falls back to FORWARDED_ALLOW_IPS or its loopback default
    # on its own, as it would for any server not told otherwise.
    assert seen == ["10.0.0.2", uvicorn.Config("unused:app").forwarded_allow_ips]
    # The host serves with the collector tuned for its long-lived library.
    assert thresholds == [cli.SERVE_GC_THRESHOLDS] * 2
    assert cli.SERVE_GC_THRESHOLDS != before


def test_an_open_change_feed_ends_when_its_session_is_revoked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(change_feed, "CHANGE_FEED_IDLE_SECONDS", 0.05)

    async def run() -> tuple[int, bool]:
        app = create_app(tmp_path / "library.db", KEY)
        async with app.router.lifespan_context(app):
            runtime = app.state.runtime
            assert isinstance(runtime, Runtime)
            account = runtime.accounts.create("admin", PASSWORD, "admin")
            token = runtime.accounts.open_session(account.id)
            started: dict[str, Any] = {}
            answered = asyncio.Event()
            hung_up = asyncio.Event()

            async def receive() -> dict[str, Any]:
                await hung_up.wait()
                return {"type": "http.disconnect"}

            async def send(message: Any) -> None:
                if message["type"] == "http.response.start":
                    started.update(message)
                    answered.set()

            scope = {
                "type": "http",
                "asgi": {"version": "3.0", "spec_version": "2.3"},
                "http_version": "1.1",
                "method": "GET",
                "scheme": "http",
                "path": "/api/v1/events",
                "raw_path": b"/api/v1/events",
                "root_path": "",
                "query_string": b"",
                "headers": [(b"cookie", f"{COOKIE}={token}".encode())],
                "client": ("127.0.0.1", 1),
                "server": ("testserver", 80),
            }
            stream = asyncio.create_task(app(scope, receive, send))
            try:
                # Revoked only once admitted: before that the answer is a 401.
                await asyncio.wait_for(answered.wait(), timeout=10)
                open_before = not stream.done()
                runtime.accounts.close_session(token)
                await asyncio.wait_for(stream, timeout=10)
            finally:
                hung_up.set()
                stream.cancel()
                await asyncio.gather(stream, return_exceptions=True)
            return started["status"], open_before

    assert asyncio.run(run()) == (200, True)


def test_cookie_writes_still_need_this_hosts_origin(client: TestClient) -> None:
    _bootstrap(client)
    token = _sign_in(client, "admin")

    for origin in (None, "https://attacker.invalid"):
        headers = {"Cookie": f"{COOKIE}={token}"}
        if origin is not None:
            headers["Origin"] = origin
        forged = client.post(
            "/api/v1/users",
            headers=headers,
            json={"username": "mallory", "password": PASSWORD, "role": "admin"},
        )
        assert forged.status_code == 403
    # The API key is not a cookie and needs no Origin.
    assert _add_user(client, "legit", "viewer")


def test_a_cookie_holding_the_old_api_key_is_unauthenticated(client: TestClient) -> None:
    _bootstrap(client)
    client.cookies.clear()

    health = client.get("/api/v1/health", headers={"Cookie": f"{COOKIE}={KEY}"})
    session = client.get("/api/v1/session", headers={"Cookie": f"{COOKIE}={KEY}"})

    assert health.status_code == 401
    assert session.status_code == 200 and session.json()["authenticated"] is False
    assert f'{COOKIE}=""' in session.headers["set-cookie"]


def test_compatibility_surfaces_still_take_only_the_api_key(client: TestClient) -> None:
    _bootstrap(client)
    token = _sign_in(client, "admin")

    with_cookie = client.get("/sonarr/api/v3/system/status", headers=_as(token))
    with_key = client.get("/sonarr/api/v3/system/status", headers={"X-Api-Key": KEY})

    assert with_cookie.status_code == 401
    assert with_key.status_code == 200


def test_passwords_never_reach_the_diagnostic_log(client: TestClient) -> None:
    secret = "unmistakable-password-value"
    _bootstrap(client)
    client.post("/api/v1/session", json={"username": "admin", "password": secret})
    client.post(
        "/api/v1/users",
        headers=ORIGIN,
        json={"username": "dora", "password": secret, "role": "viewer"},
    )

    entries = client.get("/api/v1/diagnostics/entries", headers={"X-Api-Key": KEY})

    assert entries.status_code == 200
    assert secret not in entries.text
    redact = Redactor(lambda: ())
    for line in (
        f'{{"password": "{secret}"}}',
        f'{{"new_password": "{secret}", "current_password": "{secret}"}}',
        f"password={secret}",
    ):
        assert secret not in redact(line)


# --- the Requester role --------------------------------------------------------


def test_requester_holds_only_its_own_requests(client: TestClient) -> None:
    assert ROLE_PERMISSIONS["requester"] == {"requests.own"}
    assert ROLE_PERMISSIONS["admin"] == ADMIN_PERMISSIONS
    assert "requests.own" not in ADMIN_PERMISSIONS
    assert "discover.browse" in ADMIN_PERMISSIONS
    assert "requests.view" in ADMIN_PERMISSIONS
    assert ROLE_PERMISSIONS["editor"] == {"library.read", "library.manage", "discover.browse"}
    assert ROLE_PERMISSIONS["viewer"] == {"library.read", "discover.browse"}
    session = client.get("/api/v1/session", headers={"X-Api-Key": KEY}).json()
    assert set(session["permissions"]) == ADMIN_PERMISSIONS


def test_request_access_needs_its_permission_and_its_own_an_account(tmp_path: Path) -> None:
    """Each requirement on a bare route, apart from what a request route adds to it."""

    database = tmp_path / "library.db"
    enable_requests(database)
    app = create_app(database, KEY, frontend_root=tmp_path / "no-spa")

    @app.get("/probe/own")
    def own(_auth: RequestsOwn) -> None:
        return None

    @app.get("/probe/view")
    def view(_auth: RequestsView) -> None:
        return None

    with TestClient(app) as client:
        _bootstrap(client)
        allowed = {"own": {"requester"}, "view": {"admin", "key"}}
        for role in ("editor", "viewer", "requester"):
            _add_user(client, role, role)
        callers = {"key": {"X-Api-Key": KEY}} | {
            role: _as(_sign_in(client, role)) for role in ("admin", "editor", "viewer", "requester")
        }
        for probe, expected in allowed.items():
            for caller, headers in callers.items():
                status = client.get(f"/probe/{probe}", headers=headers).status_code
                assert status == (200 if caller in expected else 403), (probe, caller)


#: Everything a requester is answered on: asking for titles, its own session and
#: the API description, which names none. Any route not listed must refuse.
_REQUESTER_REACHES = {
    ("GET", "/api/v1/requests/discover"),
    ("GET", "/api/v1/requests/search"),
    ("GET", "/api/v1/requests/titles/{kind}/{namespace}/{value}"),
    ("GET", "/api/v1/requests/titles/{kind}/{namespace}/{value}/poster"),
    ("GET", "/api/v1/requests/titles/{kind}/{namespace}/{value}/backdrop"),
    ("GET", "/api/v1/requests/titles/{kind}/{namespace}/{value}/explore"),
    ("GET", "/api/v1/requests/people/{namespace}/{value}"),
    ("GET", "/api/v1/requests/people/{namespace}/{value}/image"),
    ("GET", "/api/v1/requests/titles/{kind}/{namespace}/{value}/parts/{part_key}/items"),
    (
        "GET",
        "/api/v1/requests/titles/{kind}/{namespace}/{value}/parts/{part_key}/items/{code}/image",
    ),
    ("POST", "/api/v1/requests"),
    ("DELETE", "/api/v1/requests/{request_id}"),
    ("GET", "/api/v1/requests/mine"),
    ("GET", "/api/v1/requests/remaining"),
    ("GET", "/api/v1/requests/calendar"),
    ("GET", "/api/v1/session"),
    ("POST", "/api/v1/session"),
    ("POST", "/api/v1/session/quick-connect"),
    ("POST", "/api/v1/session/quick-connect/poll"),
    ("DELETE", "/api/v1/session"),
    ("GET", "/api/v1/session/preferences"),
    ("PATCH", "/api/v1/session/preferences"),
    ("PUT", "/api/v1/session/password"),
    ("GET", "/openapi.json"),
}


def _surface_path(path: str) -> bool:
    return path.startswith(("/sonarr", "/radarr", "/readarr"))


def test_a_requester_is_refused_everywhere_else(tmp_path: Path) -> None:
    web = tmp_path / "web"
    (web / "assets").mkdir(parents=True)
    (web / "index.html").write_text("<html></html>")
    database = tmp_path / "library.db"
    enable_requests(database)
    with TestClient(create_app(database, KEY, frontend_root=web)) as client:
        _sweep_as_a_requester(client)


def _sweep_as_a_requester(client: TestClient) -> None:
    _bootstrap(client)
    _add_user(client, "requester", "requester")
    token = _sign_in(client, "requester")
    assert isinstance(client.app, FastAPI)
    entries = list(iter_route_contexts(client.app.routes))
    # What is no API route takes no credential, so only the web files may be
    # one: a websocket or a plain route added later fails here. FastAPI lists
    # its frontend apart, and has no public way to read it.
    assert {
        (type(context.original_route).__name__, path)
        for context in entries
        if not isinstance(context.original_route, APIRoute)
        and not _surface_path(path := str(context.path))
    } == {("Mount", "/assets"), ("Route", "/assets/{unrouted:anything}")}
    assert [type(one).__name__ for one in client.app.router._low_priority_routes] == [
        "_FrontendRouteGroup"
    ]
    # Every API route the app holds, but for the compatibility surfaces and the
    # fallback that answers 404 for what no native route serves.
    routes = {
        (method, route.path)
        for context in entries
        if isinstance(route := context.original_route, APIRoute)
        and not _surface_path(route.path)
        and not route.path.startswith("/api/{")
        for method in route.methods or ()
    }
    assert routes >= _REQUESTER_REACHES

    # Signing out last: it ends the session the sweep uses.
    for method, path in sorted(routes, key=lambda one: (one == ("DELETE", "/api/v1/session"), one)):
        body: dict[str, object] | None = None if method in {"GET", "DELETE"} else {}
        response = client.request(method, _url(path), headers=_as(token), json=body)
        if (method, path) in _REQUESTER_REACHES:
            assert response.status_code not in {401, 403}, (method, path, response.text)
        else:
            assert response.status_code == 403, (method, path, response.text)


@pytest.mark.parametrize("root", ["/sonarr/api/v3", "/radarr/api/v3", "/readarr/api/v1"])
def test_a_requester_session_opens_no_compat_surface(client: TestClient, root: str) -> None:
    _bootstrap(client)
    _add_user(client, "requester", "requester")
    token = _sign_in(client, "requester")
    path = f"{root}/system/status"

    refused = client.get(path, headers=_as(token))

    assert refused.status_code == 401, refused.text
    # Positive control: the path is served, to the key.
    assert client.get(path, headers={"X-Api-Key": KEY}).status_code == 200


def test_the_web_files_are_public_to_a_requester_as_to_anyone(tmp_path: Path) -> None:
    web = tmp_path / "web"
    web.mkdir()
    (web / "index.html").write_text("<html>shell</html>")
    database = tmp_path / "library.db"
    enable_requests(database)
    with TestClient(create_app(database, KEY, frontend_root=web)) as client:
        _bootstrap(client)
        _add_user(client, "requester", "requester")
        for headers in (_as(_sign_in(client, "requester")), _as(None)):
            served = client.get("/", headers=headers)
            assert (served.status_code, served.text) == (200, "<html>shell</html>")


def test_only_requester_editor_and_admin_users_can_request(client: TestClient) -> None:
    _bootstrap(client)
    for role in ("editor", "viewer", "requester"):
        _add_user(client, role, role)
    callers = {"key": {"X-Api-Key": KEY}} | {
        role: _as(_sign_in(client, role)) for role in ("admin", "editor", "viewer")
    }
    body = {"kind": "movie", "namespace": "tmdb", "value": "78"}

    for caller, headers in callers.items():
        asked = client.post("/api/v1/requests", headers=headers, json=body)
        if caller in {"admin", "editor"}:
            # Admin and editor pass the permission check; this bare host has no metadata source.
            assert asked.status_code != 403, (caller, asked.text)
        else:
            assert asked.status_code == 403, (caller, asked.text)
        listed = client.get("/api/v1/requests", headers=headers)
        assert listed.status_code == (200 if caller in {"admin", "key"} else 403), caller


def test_becoming_a_requester_ends_every_session(client: TestClient) -> None:
    _bootstrap(client)
    other = _add_user(client, "other", "admin")
    admin = _sign_in(client, "admin")
    first, second = _sign_in(client, "other"), _sign_in(client, "other")

    changed = client.put(f"/api/v1/users/{other}", headers=_as(admin), json={"role": "requester"})

    assert changed.status_code == 200, changed.text
    for token in (first, second):
        assert client.get("/api/v1/health", headers=_as(token)).status_code == 401

    # Demoting oneself signs out the session making the change too.
    another = _add_user(client, "another", "admin")
    own, elsewhere = _sign_in(client, "another"), _sign_in(client, "another")
    changed = client.put(f"/api/v1/users/{another}", headers=_as(own), json={"role": "requester"})
    assert changed.status_code == 200, changed.text
    for token in (own, elsewhere):
        assert client.get("/api/v1/health", headers=_as(token)).status_code == 401


def test_another_role_change_keeps_the_own_session(client: TestClient) -> None:
    _bootstrap(client)
    other = _add_user(client, "other", "admin")
    own, elsewhere = _sign_in(client, "other"), _sign_in(client, "other")

    changed = client.put(f"/api/v1/users/{other}", headers=_as(own), json={"role": "editor"})

    assert changed.status_code == 200, changed.text
    assert client.get("/api/v1/health", headers=_as(own)).status_code == 200
    assert client.get("/api/v1/health", headers=_as(elsewhere)).status_code == 401


def test_a_requester_preferences_answer_omits_add_choices(client: TestClient) -> None:
    _bootstrap(client)
    member = _add_user(client, "member", "editor")
    url = "/api/v1/session/preferences"
    chosen = {"root_folder": "/srv/movies", "profile": "web"}
    saved = client.patch(
        url,
        headers=_as(_sign_in(client, "member")),
        json={"pages": {"add": {"kinds": {"movie": chosen}}}},
    )
    assert saved.status_code == 200, saved.text

    def become(role: str) -> str:
        changed = client.put(
            f"/api/v1/users/{member}", headers={"X-Api-Key": KEY}, json={"role": role}
        )
        assert changed.status_code == 200, changed.text
        return _sign_in(client, "member")

    token = become("requester")
    answers = [
        client.get(url, headers=_as(token)),
        client.patch(url, headers=_as(token), json={"shell": {"start_page": "calendar"}}),
    ]
    signed_in = client.get("/api/v1/session", headers=_as(token)).json()["preferences"]
    for document in [*(answer.json() for answer in answers), signed_in]:
        assert document["pages"]["add"] == {"kinds": {}}
    for answer in answers:
        assert answer.status_code == 200, answer.text
        assert chosen["root_folder"] not in answer.text

    restored = client.get(url, headers=_as(become("editor"))).json()
    kept = restored["pages"]["add"]["kinds"]["movie"]
    assert {key: kept[key] for key in chosen} == chosen


# --- every route declares what it needs ----------------------------------------

#: The permission every native route requires (ADR-0054). ``public`` answers
#: signed-out callers, ``signed-in`` any principal, ``user`` only a signed-in
#: account, and ``+first-run`` admits a caller with no credential while the
#: host has no account (ADR-0066). A new route fails ``test_every_native_route_declares_access``
#: until it is classified here.
EXPECTED_ACCESS: dict[tuple[str, str], str | None] = {
    ("POST", "/api/v1/session"): None,
    ("POST", "/api/v1/session/quick-connect"): None,
    ("POST", "/api/v1/session/quick-connect/poll"): None,
    ("GET", "/api/v1/session"): "public",
    ("DELETE", "/api/v1/session"): "signed-in",
    ("PUT", "/api/v1/session/password"): "user",
    ("GET", "/api/v1/session/preferences"): "user",
    ("PATCH", "/api/v1/session/preferences"): "user",
    ("GET", "/api/v1/users"): "users.manage",
    ("GET", "/api/v1/users/external-sign-in"): "users.manage",
    ("PUT", "/api/v1/users/external-sign-in"): "users.manage",
    ("GET", "/api/v1/users/import-sources"): "users.manage",
    ("GET", "/api/v1/users/import-candidates"): "users.manage",
    ("POST", "/api/v1/users/import"): "users.manage",
    ("POST", "/api/v1/users"): "users.manage+first-run",
    ("PUT", "/api/v1/users/{user_id}"): "users.manage",
    ("POST", "/api/v1/users/{user_id}/link"): "users.manage",
    ("POST", "/api/v1/users/{user_id}/unlink"): "users.manage",
    ("DELETE", "/api/v1/users/{user_id}"): "users.manage",
    ("GET", "/api/v1/health"): "library.read",
    ("GET", "/api/v1/diagnostics/health"): "library.read",
    ("POST", "/api/v1/diagnostics/health"): "settings.manage",
    ("GET", "/api/v1/diagnostics/status"): "library.read",
    ("GET", "/api/v1/diagnostics/entries"): "library.read",
    ("GET", "/api/v1/diagnostics/logging"): "library.read",
    ("PUT", "/api/v1/diagnostics/logging"): "settings.manage",
    ("GET", "/api/v1/settings/api-key"): "settings.manage",
    ("POST", "/api/v1/settings/api-key/regenerate"): "settings.manage",
    ("GET", "/api/v1/settings/search-sweep"): "library.read",
    ("PUT", "/api/v1/settings/search-sweep"): "settings.manage",
    ("GET", "/api/v1/settings/rss-sync"): "library.read",
    ("PUT", "/api/v1/settings/rss-sync"): "settings.manage",
    ("GET", "/api/v1/settings/stalled-downloads"): "library.read",
    ("PUT", "/api/v1/settings/stalled-downloads"): "settings.manage",
    ("GET", "/api/v1/settings/completed-downloads"): "library.read",
    ("PUT", "/api/v1/settings/completed-downloads"): "settings.manage",
    ("GET", "/api/v1/settings/extra-files"): "library.read",
    ("PUT", "/api/v1/settings/extra-files"): "settings.manage",
    ("GET", "/api/v1/settings/season-packs"): "library.read",
    ("PUT", "/api/v1/settings/season-packs"): "settings.manage",
    ("GET", "/api/v1/settings/media-analysis"): "library.read",
    ("PUT", "/api/v1/settings/media-analysis"): "settings.manage",
    ("GET", "/api/v1/diagnostics/updates"): "library.read",
    ("GET", "/api/v1/settings/update-check"): "library.read",
    ("PUT", "/api/v1/settings/update-check"): "settings.manage",
    ("GET", "/api/v1/settings/unmonitor-deleted"): "library.read",
    ("PUT", "/api/v1/settings/unmonitor-deleted"): "settings.manage",
    ("GET", "/api/v1/settings/scene-numbering"): "library.read",
    ("PUT", "/api/v1/settings/scene-numbering"): "settings.manage",
    ("POST", "/api/v1/library/{owner}/{key}/refresh"): "library.manage",
    ("GET", "/api/v1/diagnostics/log-files/{name}"): "library.read",
    ("POST", "/api/v1/movies"): "library.manage",
    ("PUT", "/api/v1/movies/{key}"): "library.manage",
    ("GET", "/api/v1/movies"): "library.read",
    ("GET", "/api/v1/movies/{key}"): "library.read",
    ("DELETE", "/api/v1/movies/{key}"): "library.manage",
    ("POST", "/api/v1/series"): "library.manage",
    ("PUT", "/api/v1/series/{key}"): "library.manage",
    ("GET", "/api/v1/series"): "library.read",
    ("GET", "/api/v1/series/{key}"): "library.read",
    ("DELETE", "/api/v1/series/{key}"): "library.manage",
    ("GET", "/api/v1/series/{key}/aliases"): "library.read",
    ("PUT", "/api/v1/series/{key}/aliases"): "library.manage",
    ("GET", "/api/v1/series/{key}/scene-numbers"): "library.read",
    ("PUT", "/api/v1/series/{key}/scene-numbers"): "library.manage",
    ("POST", "/api/v1/root-folders"): "settings.manage",
    ("GET", "/api/v1/root-folders"): "library.read",
    ("GET", "/api/v1/filesystem/directories"): "library.manage",
    ("GET", "/api/v1/root-folders/{path:path}"): "library.read",
    ("PUT", "/api/v1/root-folders/{path:path}"): "settings.manage",
    ("DELETE", "/api/v1/root-folders/{path:path}"): "settings.manage",
    ("POST", "/api/v1/resolve"): "library.read",
    ("POST", "/api/v1/resolve-path"): "library.read",
    **{
        (method, f"/api/v1/{collection}{suffix}"): access
        for collection in (
            "indexers",
            "download-clients",
            "metadata-providers",
            "media-servers",
            "notifiers",
        )
        for method, suffix, access in (
            ("POST", "/test", "settings.manage"),
            ("POST", "", "settings.manage"),
            ("GET", "", "library.read"),
            ("GET", "/{key}", "library.read"),
            ("PUT", "/{key}", "settings.manage"),
            ("DELETE", "/{key}", "settings.manage"),
        )
    },
    ("GET", "/api/v1/indexer-status"): "library.read",
    ("GET", "/api/v1/plugins"): "library.read",
    ("GET", "/api/v1/quality-definitions"): "library.read",
    ("GET", "/api/v1/quality-sizes"): "library.read",
    ("PUT", "/api/v1/quality-sizes"): "settings.manage",
    ("DELETE", "/api/v1/quality-sizes"): "settings.manage",
    ("DELETE", "/api/v1/quality-sizes/{kind}/{definition}"): "settings.manage",
    ("POST", "/api/v1/quality-profiles"): "settings.manage",
    ("GET", "/api/v1/quality-profiles"): "library.read",
    ("GET", "/api/v1/quality-profiles/{key}"): "library.read",
    ("PUT", "/api/v1/quality-profiles/{key}"): "settings.manage",
    ("DELETE", "/api/v1/quality-profiles/{key}"): "settings.manage",
    ("POST", "/api/v1/custom-formats"): "settings.manage",
    ("POST", "/api/v1/custom-formats/test"): "library.read",
    ("GET", "/api/v1/custom-formats"): "library.read",
    ("POST", "/api/v1/custom-formats/translate"): "library.read",
    ("POST", "/api/v1/custom-formats/import"): "settings.manage",
    ("POST", "/api/v1/custom-formats/export"): "library.read",
    ("GET", "/api/v1/custom-formats/{key}"): "library.read",
    ("PUT", "/api/v1/custom-formats/{key}"): "settings.manage",
    ("DELETE", "/api/v1/custom-formats/{key}"): "settings.manage",
    ("PUT", "/api/v1/quality-profile-assignments"): "library.manage",
    ("GET", "/api/v1/quality-profile-assignments/{owner}/{key}"): "library.read",
    ("POST", "/api/v1/acquisitions"): "library.manage",
    ("POST", "/api/v1/search-operations"): "library.manage",
    ("GET", "/api/v1/search-operations/{operation_id}"): "library.read",
    ("GET", "/api/v1/search-operations"): "library.read",
    ("POST", "/api/v1/search-operations/{operation_id}/cancel"): "library.manage",
    ("POST", "/api/v1/library-removals"): "library.manage",
    ("GET", "/api/v1/library-removals"): "library.read",
    ("GET", "/api/v1/library-removals/{removal_id}"): "library.read",
    ("POST", "/api/v1/acquisitions/reconcile"): "library.manage",
    ("GET", "/api/v1/acquisitions"): "library.read",
    ("GET", "/api/v1/item-files"): "library.read",
    ("GET", "/api/v1/item-files/{owner}/{key}/{item}"): "library.read",
    ("DELETE", "/api/v1/item-files/{owner}/{key}/{item}"): "library.manage",
    ("POST", "/api/v1/file-organization/preview"): "library.manage",
    ("GET", "/api/v1/file-organization"): "library.read",
    ("GET", "/api/v1/file-organization/{organization_id}"): "library.read",
    ("POST", "/api/v1/file-organization/{organization_id}/apply"): "library.manage",
    ("POST", "/api/v1/file-organization/{organization_id}/retry"): "library.manage",
    ("POST", "/api/v1/cleanup/scans"): "library.manage",
    ("GET", "/api/v1/cleanup/scans"): "library.read",
    ("GET", "/api/v1/cleanup/scans/{scan_id}"): "library.read",
    ("GET", "/api/v1/cleanup/candidates"): "library.read",
    ("PUT", "/api/v1/cleanup/exclusions"): "library.manage",
    ("GET", "/api/v1/manual-import"): "library.manage",
    ("POST", "/api/v1/manual-import/preview"): "library.manage",
    ("POST", "/api/v1/manual-import"): "library.manage",
    ("GET", "/api/v1/cutoff-unmet"): "library.read",
    ("POST", "/api/v1/upgrades"): "library.manage",
    ("GET", "/api/v1/acquisition-history"): "library.read",
    ("GET", "/api/v1/acquisitions/{acquisition_id}/history"): "library.read",
    ("GET", "/api/v1/acquisitions/{acquisition_id}"): "library.read",
    ("GET", "/api/v1/acquisitions/{acquisition_id}/download"): "library.read",
    ("POST", "/api/v1/acquisitions/{acquisition_id}/import"): "library.manage",
    ("GET", "/api/v1/naming"): "library.read",
    ("PUT", "/api/v1/naming/{owner}"): "settings.manage",
    ("POST", "/api/v1/naming/{owner}/preview"): "library.read",
    ("GET", "/api/v1/tags"): "library.read",
    ("GET", "/api/v1/media-kinds"): "library.read",
    ("PUT", "/api/v1/media-kinds/{owner}"): "settings.manage",
    ("POST", "/api/v1/tags"): "settings.manage",
    ("PUT", "/api/v1/tags/{tag_id}"): "settings.manage",
    ("DELETE", "/api/v1/tags/{tag_id}"): "settings.manage",
    ("GET", "/api/v1/library/{owner}/{key}/tags"): "library.read",
    ("PUT", "/api/v1/library/{owner}/{key}/tags"): "library.manage",
    ("GET", "/api/v1/library/{owner}/{key}/media"): "library.read",
    ("GET", "/api/v1/library"): "library.read",
    ("GET", "/api/v1/library/fields"): "library.read",
    ("GET", "/api/v1/library/resolve"): "library.read",
    ("POST", "/api/v1/library/resolve/batch"): "library.read",
    ("GET", "/api/v1/wanted"): "library.read",
    ("GET", "/api/v1/wanted-titles"): "library.read",
    ("GET", "/api/v1/library/{owner}/{key}"): "library.read",
    ("GET", "/api/v1/calendar"): "library.read",
    ("GET", "/api/v1/queue"): "library.read",
    ("GET", "/api/v1/history"): "library.read",
    ("GET", "/api/v1/activity"): "library.read",
    ("GET", "/api/v1/overview"): "library.read",
    ("GET", "/api/v1/events"): "library.read",
    ("GET", "/api/v1/metadata/search"): "library.read",
    ("GET", "/api/v1/metadata/{namespace}/{identifier}/poster"): "library.read",
    ("GET", "/api/v1/library/{owner}/{key}/poster"): "library.read",
    ("GET", "/api/v1/library/{owner}/{key}/descriptions"): "library.read",
    ("GET", "/api/v1/library/{owner}/{key}/items/{item}/image"): "library.read",
    ("POST", "/api/v1/library"): "library.manage",
    ("PUT", "/api/v1/library/{owner}/{key}/monitoring"): "library.manage",
    ("PUT", "/api/v1/library/{owner}/{key}/availability"): "library.manage",
    ("PUT", "/api/v1/library/{owner}/{key}/numbering"): "library.manage",
    ("POST", "/api/v1/library/bulk-edit"): "library.manage",
    ("DELETE", "/api/v1/library/{owner}/{key}"): "library.manage",
    ("POST", "/api/v1/library/remove"): "library.manage",
    ("GET", "/api/v1/releases"): "library.manage",
    ("POST", "/api/v1/releases/grab"): "library.manage",
    ("DELETE", "/api/v1/acquisitions/{acquisition_id}"): "library.manage",
    ("POST", "/api/v1/acquisitions/{acquisition_id}/retry"): "library.manage",
    ("GET", "/api/v1/blocklist"): "library.read",
    ("POST", "/api/v1/blocklist"): "library.manage",
    ("GET", "/api/v1/download-transfers/unused"): "library.read",
    ("POST", "/api/v1/download-transfers/remove"): "library.manage",
    ("DELETE", "/api/v1/blocklist/{entry_id}"): "library.manage",
    ("POST", "/api/v1/blocklist/unblock"): "library.manage",
    ("GET", "/api/v1/requests/enabled"): "settings.manage",
    ("PUT", "/api/v1/requests/enabled"): "settings.manage",
    ("GET", "/api/v1/requests/discover"): "requests.own|discover.browse",
    ("GET", "/api/v1/requests/search"): "requests.own|discover.browse",
    ("GET", "/api/v1/requests/titles/{kind}/{namespace}/{value}"): "requests.own|discover.browse",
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
    ("GET", "/api/v1/requests/people/{namespace}/{value}/image"): "requests.own|discover.browse",
    ("GET", "/api/v1/requests/titles/{kind}/{namespace}/{value}/parts/{part_key}/items"): (
        "requests.own|discover.browse"
    ),
    (
        "GET",
        "/api/v1/requests/titles/{kind}/{namespace}/{value}/parts/{part_key}/items/{code}/image",
    ): ("requests.own|discover.browse"),
    ("POST", "/api/v1/requests"): "requests.own|library.manage|requests.view",
    ("DELETE", "/api/v1/requests/{request_id}"): "requests.own|library.manage|requests.view",
    ("GET", "/api/v1/requests/mine"): "requests.own|library.manage",
    ("GET", "/api/v1/requests/remaining"): "requests.own|discover.browse",
    ("GET", "/api/v1/requests/calendar"): "requests.own",
    ("GET", "/api/v1/requests"): "requests.view",
    ("GET", "/api/v1/requests/defaults"): "library.manage",
    ("PUT", "/api/v1/requests/defaults"): "settings.manage",
    ("PUT", "/api/v1/requests/default-allowances"): "settings.manage",
    ("POST", "/api/v1/users/bulk-requests"): "users.manage",
}

#: The only native route that takes no credential: it is how one is obtained.
UNGUARDED = {
    ("POST", "/api/v1/session"),
    ("POST", "/api/v1/session/quick-connect"),
    ("POST", "/api/v1/session/quick-connect/poll"),
}


def _native_routes(app: object) -> dict[tuple[str, str], APIRoute]:
    assert isinstance(app, FastAPI)
    return {
        (method, route.path): route
        for context in iter_route_contexts(app.routes)
        if isinstance(route := context.original_route, APIRoute)
        and route.path.startswith("/api/v1/")
        for method in route.methods or ()
    }


def test_every_native_route_declares_access(tmp_path: Path) -> None:
    routes = _native_routes(create_app(tmp_path / "library.db", KEY))

    undeclared = sorted(
        key for key, route in routes.items() if access_of(route) is None and key not in UNGUARDED
    )
    declared = {
        key: (None if (access := access_of(route)) is None else access.label)
        for key, route in routes.items()
    }

    assert undeclared == []
    assert declared == EXPECTED_ACCESS


def _url(path: str) -> str:
    return (
        path.replace("{user_id}", "999")
        .replace("{tag_id}", "999")
        .replace("{owner}", "movie")
        .replace("{namespace}", "tmdb")
        .replace("{", "")
        .replace("}", "")
    )


#: Routes the sweep cannot call as a role: the change feed streams forever and
#: sign-out would end the session the sweep is using. Both are covered above.
_NOT_SWEPT = {("GET", "/api/v1/events"), ("DELETE", "/api/v1/session")}


def test_every_route_answers_each_role_by_its_declared_permission(client: TestClient) -> None:
    _bootstrap(client)
    _add_user(client, "editor", "editor")
    _add_user(client, "viewer", "viewer")
    routes = _native_routes(client.app)
    for role in ("viewer", "editor", "admin"):
        token = _sign_in(client, role)
        granted = ROLE_PERMISSIONS[role]
        for (method, path), route in sorted(routes.items()):
            access = access_of(route)
            if access is None or (access.permission is None and not access.any_of):
                continue
            allowed = access.permits(granted)
            if allowed and (method, path) in _NOT_SWEPT:
                continue
            body: dict[str, object] | None = None if method in {"GET", "DELETE"} else {}
            response = client.request(method, _url(path), headers=_as(token), json=body)
            if allowed:
                assert response.status_code not in {401, 403}, (role, method, path, response.text)
            else:
                assert response.status_code == 403, (role, method, path, response.text)
        # The session the sweep signed in with is still the role it was.
        assert client.get("/api/v1/session", headers=_as(token)).json()["user"]["role"] == role


def test_a_host_without_accounts_opens_nothing_but_the_first_admin(client: TestClient) -> None:
    for (method, path), route in sorted(_native_routes(client.app).items()):
        access = access_of(route)
        if access is None or access.anonymous or access.first_run:
            continue
        body: dict[str, object] | None = None if method in {"GET", "DELETE"} else {}
        response = client.request(method, _url(path), headers=ORIGIN, json=body)
        assert response.status_code == 401, (method, path, response.text)


def test_signed_out_callers_are_refused_with_401(client: TestClient) -> None:
    _bootstrap(client)
    client.cookies.clear()
    for (method, path), route in sorted(_native_routes(client.app).items()):
        access = access_of(route)
        if access is None or access.anonymous:
            continue
        body: dict[str, object] | None = None if method in {"GET", "DELETE"} else {}
        response = client.request(method, _url(path), headers=ORIGIN, json=body)
        assert response.status_code == 401, (method, path, response.text)


# --- what a requester may ask for --------------------------------------------


def _allowance(
    kind: str, allowed: bool, weekly_limit: int | None, *, inherited: bool | None = None
) -> dict[str, object]:
    body: dict[str, object] = {"kind": kind, "allowed": allowed, "weekly_limit": weekly_limit}
    if inherited is not None:
        body["inherited"] = inherited
    return body


def _account(client: TestClient, user_id: int) -> dict[str, Any]:
    users = client.get("/api/v1/users", headers={"X-Api-Key": KEY}).json()
    return next(user for user in users if user["id"] == user_id)


def _change(client: TestClient, user_id: int, body: Mapping[str, object]) -> int:
    response = client.put(f"/api/v1/users/{user_id}", headers={"X-Api-Key": KEY}, json=body)
    return response.status_code


def _audiobooks(client: TestClient, on: bool) -> None:
    switched = client.put(
        "/api/v1/media-kinds/audiobook", headers={"X-Api-Key": KEY}, json={"enabled": on}
    )
    assert switched.status_code == 200, switched.text


def _requests(client: TestClient, user_id: int) -> dict[str, tuple[bool, int | None]]:
    return {
        entry["kind"]: (entry["allowed"], entry["weekly_limit"])
        for entry in _account(client, user_id)["requests"]
    }


def test_a_limit_left_out_keeps_the_stored_one(client: TestClient) -> None:
    _bootstrap(client)
    sam = _add_user(client, "sam", "requester")

    def put(kind: str, allowed: bool, **limit: int | None) -> None:
        assert (
            _change(client, sam, {"requests": [{"kind": kind, "allowed": allowed, **limit}]}) == 200
        )

    put("movie", True, weekly_limit=2)
    put("movie", False)
    assert _requests(client, sam)["movie"] == (False, 2)
    put("movie", True)
    assert _requests(client, sam)["movie"] == (True, 2)
    # Null said out loud is no limit, and that is kept too.
    put("movie", True, weekly_limit=None)
    put("movie", False)
    assert _requests(client, sam)["movie"] == (False, None)

    # A type that is off for the host has its stored limit all the same.
    put("audiobook", True, weekly_limit=2)
    put("audiobook", False)
    _audiobooks(client, True)
    assert _requests(client, sam)["audiobook"] == (False, 2)


def test_a_limit_left_out_with_nothing_stored_is_the_types_default(client: TestClient) -> None:
    _bootstrap(client)
    created = client.post(
        "/api/v1/users",
        headers={"X-Api-Key": KEY},
        json={
            "username": "sam",
            "password": PASSWORD,
            "role": "requester",
            "requests": [
                {"kind": "movie", "allowed": False},
                {"kind": "audiobook", "allowed": False},
            ],
        },
    )
    assert created.status_code == 201, created.text
    _audiobooks(client, True)

    kept = _requests(client, created.json()["id"])

    assert (kept["movie"], kept["audiobook"]) == ((False, 5), (False, 5))


@pytest.mark.parametrize("limit", [0, -1, 2**31, 10**30])
def test_a_limit_out_of_range_is_refused_in_one_sentence(client: TestClient, limit: int) -> None:
    _bootstrap(client)
    sam = _add_user(client, "sam", "requester")

    refused = client.put(
        f"/api/v1/users/{sam}",
        headers={"X-Api-Key": KEY},
        json={"requests": [_allowance("movie", True, limit)]},
    )

    assert (refused.status_code, refused.json()) == (
        422,
        {"detail": "a weekly limit is 1 to 2147483647, or null for no limit"},
    )


def test_a_new_requester_gets_the_defaults(client: TestClient, tmp_path: Path) -> None:
    admin = _bootstrap(client)
    assert admin["requests"] is None
    assert admin["uses_default_requests"] is None
    defaults = [
        _allowance("movie", True, 5, inherited=True),
        _allowance("series", True, 3, inherited=True),
    ]

    early = _add_user(client, "early", "requester")

    early_row = _account(client, early)
    assert early_row["requests"] == defaults
    assert early_row["uses_default_requests"] is True
    # Zero rows are materialized for inheriting requesters (ADR-0102).
    with closing(sqlite3.connect(tmp_path / "library.db")) as connection:
        stored = connection.execute("SELECT kind FROM request_allowances ORDER BY kind")
        assert stored.fetchall() == []
    # A media type switched on later inherits the live host default (built-in off for audiobooks).
    _audiobooks(client, True)
    assert _account(client, early)["requests"] == [
        *defaults,
        _allowance("audiobook", False, 5, inherited=True),
    ]
    late = _add_user(client, "late", "requester")
    assert _account(client, late)["requests"] == [
        *defaults,
        _allowance("audiobook", False, 5, inherited=True),
    ]


def test_a_requester_is_created_with_what_was_chosen(client: TestClient) -> None:
    _bootstrap(client)

    created = client.post(
        "/api/v1/users",
        headers={"X-Api-Key": KEY},
        json={
            "username": "ada",
            "password": PASSWORD,
            "role": "requester",
            "requests": [_allowance("series", True, None)],
        },
    )

    assert created.status_code == 201, created.text
    assert created.json()["uses_default_requests"] is False
    assert created.json()["requests"] == [
        _allowance("movie", True, 5, inherited=True),
        _allowance("series", True, None, inherited=False),
    ]


@pytest.mark.parametrize(
    "requests",
    [
        [_allowance("podcast", True, 1)],
        [_allowance("movie", True, 0)],
        [_allowance("movie", True, -1)],
        [_allowance("movie", True, 2**63)],
        [_allowance("movie", True, 1), _allowance("movie", False, 1)],
    ],
    ids=["unknown", "zero", "negative", "huge", "twice"],
)
def test_allowances_that_make_no_sense_are_refused(
    client: TestClient, requests: list[dict[str, object]]
) -> None:
    _bootstrap(client)
    user = _add_user(client, "ada", "requester")
    before = _account(client, user)["requests"]
    body = {"username": "bob", "password": PASSWORD, "role": "requester", "requests": requests}

    assert client.post("/api/v1/users", headers={"X-Api-Key": KEY}, json=body).status_code == 422
    assert _change(client, user, {"requests": requests}) == 422
    assert _account(client, user)["requests"] == before
    assert len(client.get("/api/v1/users", headers={"X-Api-Key": KEY}).json()) == 2


def test_allowances_are_only_for_a_requester(client: TestClient) -> None:
    admin = _bootstrap(client)
    viewer = _add_user(client, "vera", "viewer")
    requester = _add_user(client, "ada", "requester")
    requests = [_allowance("movie", True, 1)]
    body = {"username": "bob", "password": PASSWORD, "role": "viewer", "requests": requests}

    assert client.post("/api/v1/users", headers={"X-Api-Key": KEY}, json=body).status_code == 422
    assert _change(client, viewer, {"requests": requests}) == 422
    assert _change(client, requester, {"role": "viewer", "requests": requests}) == 422
    assert _account(client, requester)["role"] == "requester"
    assert _change(client, admin["id"], {"requests": []}) == 422


def test_a_refused_allowance_write_creates_no_account(client: TestClient, tmp_path: Path) -> None:
    _bootstrap(client)
    body = {
        "username": "ada",
        "password": PASSWORD,
        "role": "requester",
        "requests": [_allowance("movie", True, 2)],
    }

    refuse_writes(tmp_path / "library.db", "request_allowances", "no room")
    with pytest.raises(SQLAlchemyError):
        client.post("/api/v1/users", headers={"X-Api-Key": KEY}, json=body)
    allow_writes(tmp_path / "library.db", "request_allowances")

    assert len(client.get("/api/v1/users", headers={"X-Api-Key": KEY}).json()) == 1


def test_allowances_change_with_the_role_or_not_at_all(client: TestClient, tmp_path: Path) -> None:
    admin = _bootstrap(client)

    # Refused: the last admin keeps the role and gets no allowances.
    demoted = {"role": "requester", "requests": [_allowance("movie", True, 1)]}
    assert _change(client, admin["id"], demoted) == 409
    with closing(sqlite3.connect(tmp_path / "library.db")) as connection:
        assert connection.execute("SELECT * FROM request_allowances").fetchall() == []

    # An existing account inherits defaults when it becomes a requester; explicit
    # overrides fail atomically with the role change when the allowance table fails.
    user = _add_user(client, "vera", "viewer")
    assert _account(client, user)["requests"] is None
    refuse_writes(tmp_path / "library.db", "request_allowances", "no room")
    with pytest.raises(SQLAlchemyError):
        _change(client, user, {"role": "requester", "requests": [_allowance("movie", True, 2)]})
    allow_writes(tmp_path / "library.db", "request_allowances")
    assert _account(client, user)["role"] == "viewer"
    assert _change(client, user, {"role": "requester"}) == 200
    assert _account(client, user)["uses_default_requests"] is True
    assert _account(client, user)["requests"] == [
        _allowance("movie", True, 5, inherited=True),
        _allowance("series", True, 3, inherited=True),
    ]

    # A change of some media types leaves the others inherited, and keeps sessions.
    token = _sign_in(client, "vera")
    assert _change(client, user, {"requests": [_allowance("movie", False, None)]}) == 200
    chosen = [
        _allowance("movie", False, None, inherited=False),
        _allowance("series", True, 3, inherited=True),
    ]
    assert _account(client, user)["uses_default_requests"] is False
    assert _account(client, user)["requests"] == chosen
    assert client.get("/api/v1/session", headers=_as(token)).status_code == 200
    assert client.get("/api/v1/session", headers=_as(token)).json()["authenticated"]

    # Another role and back keeps custom overrides; a type switched on in between
    # inherits the host default (audiobook defaults to off).
    assert _change(client, user, {"role": "viewer"}) == 200
    assert _account(client, user)["uses_default_requests"] is False
    assert _account(client, user)["requests"] == chosen
    _audiobooks(client, True)
    assert _account(client, user)["requests"] == [
        *chosen,
        _allowance("audiobook", False, 5, inherited=True),
    ]
    _audiobooks(client, False)
    assert _change(client, user, {"role": "requester"}) == 200
    assert _account(client, user)["requests"] == chosen


def test_host_default_allowances_propagate_to_inheriting_requesters(
    client: TestClient, tmp_path: Path
) -> None:
    _bootstrap(client)
    inheriting = _add_user(client, "sam", "requester")
    custom = client.post(
        "/api/v1/users",
        headers={"X-Api-Key": KEY},
        json={
            "username": "pat",
            "password": PASSWORD,
            "role": "requester",
            "requests": [_allowance("movie", True, 1)],
        },
    ).json()["id"]

    # Update host defaults atomically (movie -> 10/wk, series -> unlimited, audiobook -> allowed 2/wk).
    saved = client.put(
        "/api/v1/requests/default-allowances",
        headers={"X-Api-Key": KEY},
        json={
            "allowances": [
                {"kind": "movie", "allowed": True, "weekly_limit": 10},
                {"kind": "series", "allowed": True, "weekly_limit": None},
                {"kind": "audiobook", "allowed": True, "weekly_limit": 2},
            ]
        },
    )
    assert saved.status_code == 200, saved.text
    defaults_by_kind = {row["kind"]: row["new_requester"] for row in saved.json()}
    assert defaults_by_kind == {
        "movie": {"allowed": True, "weekly_limit": 10},
        "series": {"allowed": True, "weekly_limit": None},
    }

    # Inheriting requester sees new host defaults immediately; custom movie override stays pinned
    # while custom user's non-overridden series inherits unlimited.
    assert _account(client, inheriting)["requests"] == [
        _allowance("movie", True, 10, inherited=True),
        _allowance("series", True, None, inherited=True),
    ]
    assert _account(client, custom)["requests"] == [
        _allowance("movie", True, 1, inherited=False),
        _allowance("series", True, None, inherited=True),
    ]

    # Enabling audiobooks propagates the configured host default (allowed 2/wk) to both accounts
    # because neither has an explicit audiobook override (ADR-0102).
    _audiobooks(client, True)
    assert _account(client, inheriting)["requests"][-1] == _allowance(
        "audiobook", True, 2, inherited=True
    )
    assert _account(client, custom)["requests"][-1] == _allowance(
        "audiobook", True, 2, inherited=True
    )

    # Omitting weekly_limit when disabling movie for an inheriting account stores the live host
    # default (10), not the built-in fallback (5).
    assert _change(client, inheriting, {"requests": [{"kind": "movie", "allowed": False}]}) == 200
    assert _requests(client, inheriting)["movie"] == (False, 10)

    # Per-kind reset restores inheritance for movie without touching other overrides.
    assert _change(client, custom, {"requests": [_allowance("series", True, 4)]}) == 200
    assert _change(client, custom, {"reset_request_kinds": ["movie"]}) == 200
    assert _account(client, custom)["uses_default_requests"] is False
    assert _account(client, custom)["requests"][:2] == [
        _allowance("movie", True, 10, inherited=True),
        _allowance("series", True, 4, inherited=False),
    ]

    # Disabled-kind override still marks uses_default_requests=False until reset_all_requests clears it.
    assert _change(client, inheriting, {"requests": [_allowance("audiobook", False, 1)]}) == 200
    assert _change(client, inheriting, {"reset_request_kinds": ["movie"]}) == 200
    _audiobooks(client, False)
    assert _account(client, inheriting)["uses_default_requests"] is False
    assert _change(client, inheriting, {"reset_all_requests": True}) == 200
    assert _account(client, inheriting)["uses_default_requests"] is True


def test_host_default_allowances_persist_across_restart(tmp_path: Path) -> None:
    db = tmp_path / "restart.db"
    with TestClient(create_app(db, KEY)) as first:
        _bootstrap(first)
        saved = first.put(
            "/api/v1/requests/default-allowances",
            headers={"X-Api-Key": KEY},
            json={
                "allowances": [
                    {"kind": "movie", "allowed": True, "weekly_limit": 10},
                    {"kind": "series", "allowed": True, "weekly_limit": None},
                ]
            },
        )
        assert saved.status_code == 200, saved.text

    with TestClient(create_app(db, KEY)) as restarted:
        reloaded = {
            row["kind"]: row["new_requester"]
            for row in restarted.get("/api/v1/requests/defaults", headers={"X-Api-Key": KEY}).json()
        }
        assert reloaded == {
            "movie": {"allowed": True, "weekly_limit": 10},
            "series": {"allowed": True, "weekly_limit": None},
        }


def test_bulk_user_requests_is_atomic_and_preserves_sessions(
    client: TestClient, tmp_path: Path
) -> None:
    _bootstrap(client)
    sam = _add_user(client, "sam", "requester")
    pat = _add_user(client, "pat", "requester")
    viewer = _add_user(client, "vera", "viewer")
    sam_token = _sign_in(client, "sam")

    # Give pat a custom series override that bulk movie edits must preserve.
    assert _change(client, pat, {"requests": [_allowance("series", True, 7)]}) == 200

    # Rejects mixed non-requester atomically (sam stays unchanged).
    refused = client.post(
        "/api/v1/users/bulk-requests",
        headers={"X-Api-Key": KEY},
        json={"user_ids": [sam, viewer], "requests": [_allowance("movie", True, 2)]},
    )
    assert refused.status_code == 422
    assert _account(client, sam)["uses_default_requests"] is True

    # Rejects conflicting reset_all_requests + requests, and overlapping requests + reset_request_kinds.
    conflict = client.post(
        "/api/v1/users/bulk-requests",
        headers={"X-Api-Key": KEY},
        json={
            "user_ids": [sam],
            "reset_all_requests": True,
            "requests": [_allowance("movie", True, 2)],
        },
    )
    assert conflict.status_code == 422
    overlap_bulk = client.post(
        "/api/v1/users/bulk-requests",
        headers={"X-Api-Key": KEY},
        json={
            "user_ids": [sam],
            "requests": [_allowance("movie", True, 2)],
            "reset_request_kinds": ["movie"],
        },
    )
    assert overlap_bulk.status_code == 422
    assert (
        _change(
            client,
            sam,
            {"requests": [_allowance("movie", True, 2)], "reset_request_kinds": ["movie"]},
        )
        == 422
    )

    # Partial bulk update sets movie only and preserves pat's series override and sam's session.
    updated = client.post(
        "/api/v1/users/bulk-requests",
        headers={"X-Api-Key": KEY},
        json={"user_ids": [sam, pat], "requests": [_allowance("movie", True, 2)]},
    )
    assert updated.status_code == 200, updated.text
    assert _account(client, sam)["requests"] == [
        _allowance("movie", True, 2, inherited=False),
        _allowance("series", True, 3, inherited=True),
    ]
    assert _account(client, pat)["requests"] == [
        _allowance("movie", True, 2, inherited=False),
        _allowance("series", True, 7, inherited=False),
    ]
    assert client.get("/api/v1/session", headers=_as(sam_token)).json()["authenticated"] is True

    # Bulk reset_all_requests restores both to host defaults.
    reset = client.post(
        "/api/v1/users/bulk-requests",
        headers={"X-Api-Key": KEY},
        json={"user_ids": [sam, pat], "reset_all_requests": True},
    )
    assert reset.status_code == 200, reset.text
    assert _account(client, sam)["uses_default_requests"] is True
    assert _account(client, pat)["uses_default_requests"] is True
    with closing(sqlite3.connect(tmp_path / "library.db")) as connection:
        assert connection.execute("SELECT * FROM request_allowances").fetchall() == []


def test_a_requester_preferences_refusal_says_nothing_stored(client: TestClient) -> None:
    _bootstrap(client)
    member = _add_user(client, "member", "editor")
    url = "/api/v1/session/preferences"
    chosen = {"root_folder": "/srv/movies", "profile": "web"}
    saved = client.patch(
        url,
        headers=_as(_sign_in(client, "member")),
        json={"pages": {"add": {"kinds": {f"k{n}": chosen for n in range(MAX_ADD_KINDS)}}}},
    )
    assert saved.status_code == 200, saved.text
    # One kind more than is remembered: the merged document is refused as a whole.
    invalid = {"pages": {"add": {"kinds": {"more": {"search": True}}}}}
    changed = client.put(
        f"/api/v1/users/{member}", headers={"X-Api-Key": KEY}, json={"role": "requester"}
    )
    assert changed.status_code == 200, changed.text

    answer = client.patch(url, headers=_as(_sign_in(client, "member")), json=invalid)

    assert answer.status_code == 422
    assert answer.json()["detail"] == "these preferences could not be saved"
    assert chosen["root_folder"] not in answer.text


def test_session_setup_complete_tracks_five_step_readiness_undo_domain_toggle_and_failure_isolation(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from solarr.storage.plugins import PluginInstance

    app = client.app
    assert isinstance(app, FastAPI)
    host: Runtime = app.state.runtime

    # Unauthenticated before bootstrap: setup_required is True, setup_complete is False.
    anon_before = client.get("/api/v1/session").json()
    assert anon_before["setup_required"] is True
    assert anon_before["setup_complete"] is False

    _bootstrap(client)
    admin_token = _sign_in(client, "admin")
    requester_id = _add_user(client, "raya", "requester")
    assert requester_id > 0
    requester_token = _sign_in(client, "raya")
    viewer_id = _add_user(client, "vera", "viewer")
    assert viewer_id > 0
    viewer_token = _sign_in(client, "vera")

    # After bootstrap: setup_required flips False, setup_complete stays False until 5 essentials exist.
    admin_empty = client.get("/api/v1/session", headers=_as(admin_token)).json()
    assert admin_empty["setup_required"] is False
    assert admin_empty["setup_complete"] is False

    # Add root folder and ensure a video quality profile exists.
    root = tmp_path / "media"
    root.mkdir()
    assert (
        client.post(
            "/api/v1/root-folders", headers={"X-Api-Key": KEY}, json={"path": str(root)}
        ).status_code
        < 400
    )
    if not any(profile.domain == "video" for profile in host.profiles.list()):
        host.profiles.store_default("video")

    def add_instance(service: Any, key: str, enabled: bool = True) -> None:
        service._store.add(
            PluginInstance(
                id=None,
                key=key,
                name=key,
                plugin_id="org.solarr.stub",
                config_schema_version=1,
                configuration={},
                enabled=enabled,
            )
        )

    # Disabled instances do not count toward readiness (checks InstanceStatus.instance.enabled).
    add_instance(host.metadata_providers, "meta-disabled", enabled=False)
    add_instance(host.indexers, "idx-disabled", enabled=False)
    add_instance(host.download_clients, "dl-disabled", enabled=False)
    assert client.get("/api/v1/session", headers=_as(admin_token)).json()["setup_complete"] is False

    add_instance(host.metadata_providers, "meta-1", enabled=True)
    add_instance(host.indexers, "idx-1", enabled=True)
    assert client.get("/api/v1/session", headers=_as(admin_token)).json()["setup_complete"] is False

    add_instance(host.download_clients, "dl-1", enabled=True)
    # All 5 local essentials present -> True for principals with library.read, False otherwise.
    assert client.get("/api/v1/session", headers=_as(admin_token)).json()["setup_complete"] is True
    assert client.get("/api/v1/session", headers=_as(viewer_token)).json()["setup_complete"] is True
    assert (
        client.get("/api/v1/session", headers={"X-Api-Key": KEY}).json()["setup_complete"] is True
    )
    assert (
        client.get("/api/v1/session", headers=_as(requester_token)).json()["setup_complete"]
        is False
    )
    client.cookies.clear()
    anon_after = client.get("/api/v1/session").json()
    assert anon_after["setup_required"] is False
    assert anon_after["setup_complete"] is False

    # Removing one essential drops setup_complete back to False; restoring returns True.
    host.download_clients._store.remove("dl-1")
    assert client.get("/api/v1/session", headers=_as(admin_token)).json()["setup_complete"] is False
    add_instance(host.download_clients, "dl-2", enabled=True)
    assert client.get("/api/v1/session", headers=_as(admin_token)).json()["setup_complete"] is True

    # Enabling Audiobooks without an audio quality profile drops setup_complete to False.
    _audiobooks(client, True)
    audio_profiles = [profile.key for profile in host.profiles.list() if profile.domain != "video"]
    for key in audio_profiles:
        host.profiles.remove(key)
    assert client.get("/api/v1/session", headers=_as(admin_token)).json()["setup_complete"] is False
    _audiobooks(client, False)
    assert client.get("/api/v1/session", headers=_as(admin_token)).json()["setup_complete"] is True

    # Failure isolation: a raising local store returns False without breaking /api/v1/session.
    def boom() -> tuple[Any, ...]:
        raise RuntimeError("store exploded")

    monkeypatch.setattr(host.root_folders, "list", boom)
    degraded = client.get("/api/v1/session", headers=_as(admin_token))
    assert degraded.status_code == 200
    assert degraded.json()["setup_complete"] is False
