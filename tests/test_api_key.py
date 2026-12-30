"""The generated API key, its override and the first administrator (ADR-0066)."""

from __future__ import annotations

import errno
import logging
import os
import re
import stat
import tomllib
from collections.abc import Iterator
from pathlib import Path
from typing import cast

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from solarr import cli
from solarr.accounts.service import InitialAdmin
from solarr.api.app import create_app
from solarr.host import CONFIG_FILE_NAME, HostApiKey
from solarr.log_text import redact_credentials

ORIGIN = {"Origin": "http://testserver"}
PASSWORD = "correct horse"


def _stored_key(directory: Path) -> str:
    document = tomllib.loads((directory / CONFIG_FILE_NAME).read_text())
    key = document["api_key"]
    assert isinstance(key, str)
    return key


def _held_code(client: TestClient) -> object:
    """The setup code the host holds: this start's, or ``None`` once spent."""

    app = client.app
    assert isinstance(app, FastAPI)
    return app.state.setup_code


def _setup_code(client: TestClient) -> str:
    code = _held_code(client)
    assert isinstance(code, str)
    return code


def _create_admin(client: TestClient, username: str = "admin") -> None:
    created = client.post(
        "/api/v1/users",
        headers=ORIGIN,
        json={
            "username": username,
            "password": PASSWORD,
            "role": "admin",
            "setup_code": _setup_code(client),
        },
    )
    assert created.status_code == 201, created.text


def _status(client: TestClient, path: str, key: str, *, query: bool = False) -> int:
    if query:
        return client.get(f"{path}?apikey={key}").status_code
    return client.get(path, headers={"X-Api-Key": key}).status_code


# --- the configuration file ------------------------------------------------------


def test_the_key_is_generated_once_private_and_stable_across_restarts(tmp_path: Path) -> None:
    first = HostApiKey(tmp_path)
    path = tmp_path / CONFIG_FILE_NAME

    assert re.fullmatch(r"[0-9a-f]{32}", first.value)
    assert first.source == "generated"
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert _stored_key(tmp_path) == first.value
    # Only the finished file remains: no temporary sibling is left behind.
    assert [entry.name for entry in tmp_path.iterdir()] == [CONFIG_FILE_NAME]

    assert HostApiKey(tmp_path).value == first.value


def test_a_broken_file_is_refused_and_an_empty_one_gets_a_key(tmp_path: Path) -> None:
    path = tmp_path / CONFIG_FILE_NAME
    path.write_text("api_key = \n")
    with pytest.raises(ValueError, match="not valid TOML"):
        HostApiKey(tmp_path)

    path.write_text('# emptied by hand\napi_key = "  "\n')
    with pytest.raises(ValueError, match="non-blank"):
        HostApiKey(tmp_path)

    path.write_text("# no key yet\n")
    generated = HostApiKey(tmp_path).value
    assert _stored_key(tmp_path) == generated
    assert stat.S_IMODE(path.stat().st_mode) == 0o600


def test_a_filesystem_without_hard_links_still_gets_a_private_key(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(source: object, destination: object) -> None:
        raise OSError(errno.EPERM, "Operation not permitted")

    # CIFS, FUSE and Docker Desktop mounts answer a hard link with EPERM.
    monkeypatch.setattr(os, "link", refuse)

    key = HostApiKey(tmp_path).value

    assert _stored_key(tmp_path) == key
    assert stat.S_IMODE((tmp_path / CONFIG_FILE_NAME).stat().st_mode) == 0o600
    assert [entry.name for entry in tmp_path.iterdir()] == [CONFIG_FILE_NAME]
    # Still never overwrites a key another start wrote first.
    assert HostApiKey(tmp_path).value == key


def test_a_key_file_left_readable_by_others_is_narrowed(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    key = HostApiKey(tmp_path).value
    path = tmp_path / CONFIG_FILE_NAME
    path.chmod(0o644)

    assert HostApiKey(tmp_path).value == key

    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert "narrowed it to 0600" in caplog.text
    assert key not in caplog.text


def test_the_environment_override_wins_and_is_never_written(tmp_path: Path) -> None:
    generated = HostApiKey(tmp_path).value

    overridden = HostApiKey(tmp_path, "from-environment")

    assert (overridden.value, overridden.source) == ("from-environment", "environment")
    with pytest.raises(PermissionError, match="SOLARR_API_KEY"):
        overridden.regenerate()
    assert _stored_key(tmp_path) == generated
    with pytest.raises(ValueError, match="non-blank"):
        HostApiKey(tmp_path, "   ")


# --- the host ----------------------------------------------------------------------


@pytest.fixture
def generated_host(tmp_path: Path) -> Iterator[TestClient]:
    with TestClient(create_app(tmp_path / "library.db")) as client:
        yield client


def test_a_host_started_without_a_key_serves_its_generated_one(tmp_path: Path) -> None:
    with TestClient(create_app(tmp_path / "library.db")) as client:
        key = _stored_key(tmp_path)
        assert _status(client, "/api/v1/health", key) == 200
        assert _status(client, "/sonarr/api/v3/system/status", key) == 200

    # A restart reads the same key back.
    with TestClient(create_app(tmp_path / "library.db")) as client:
        assert _stored_key(tmp_path) == key
        assert _status(client, "/radarr/api/v3/system/status", key, query=True) == 200


def test_an_admin_reads_the_key_and_regenerating_replaces_it_everywhere_at_once(
    generated_host: TestClient, tmp_path: Path
) -> None:
    client = generated_host
    _create_admin(client)
    old = _stored_key(tmp_path)

    shown = client.get("/api/v1/settings/api-key")
    assert shown.status_code == 200
    assert shown.json() == {"api_key": old, "source": "generated"}
    assert shown.headers["Cache-Control"] == "no-store"

    regenerated = client.post("/api/v1/settings/api-key/regenerate", headers=ORIGIN)
    assert regenerated.status_code == 200, regenerated.text
    new = regenerated.json()["api_key"]
    assert regenerated.json()["source"] == "generated"
    assert re.fullmatch(r"[0-9a-f]{32}", new) and new != old
    assert _stored_key(tmp_path) == new
    assert stat.S_IMODE((tmp_path / CONFIG_FILE_NAME).stat().st_mode) == 0o600

    # The browser's own session never depended on the key.
    assert client.get("/api/v1/health").status_code == 200
    client.cookies.clear()
    # The native API takes the key as a header; the compatibility surfaces
    # take it as a header or as ``?apikey=``, as upstream does.
    for path, query in (
        ("/api/v1/health", False),
        ("/sonarr/api/v3/system/status", False),
        ("/sonarr/api/v3/system/status", True),
        ("/radarr/api/v3/system/status", False),
        ("/radarr/api/v3/system/status", True),
    ):
        assert _status(client, path, old, query=query) == 401, (path, query)
        assert _status(client, path, new, query=query) == 200, (path, query)


def test_regenerating_from_another_site_is_refused(generated_host: TestClient) -> None:
    _create_admin(generated_host)

    refused = generated_host.post(
        "/api/v1/settings/api-key/regenerate", headers={"Origin": "http://elsewhere.example"}
    )

    assert refused.status_code == 403


def test_an_environment_key_is_shown_but_cannot_be_regenerated(tmp_path: Path) -> None:
    generated = HostApiKey(tmp_path).value
    with TestClient(create_app(tmp_path / "library.db", "from-environment")) as client:
        _create_admin(client)

        shown = client.get("/api/v1/settings/api-key").json()
        refused = client.post("/api/v1/settings/api-key/regenerate", headers=ORIGIN)

        assert shown == {"api_key": "from-environment", "source": "environment"}
        assert refused.status_code == 409
        assert "SOLARR_API_KEY" in refused.json()["detail"]
        assert _status(client, "/api/v1/health", "from-environment") == 200
        assert _status(client, "/sonarr/api/v3/system/status", generated) == 401
    assert _stored_key(tmp_path) == generated


def test_the_key_is_never_logged(
    generated_host: TestClient, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    _create_admin(generated_host)
    old = _stored_key(tmp_path)
    new = generated_host.post("/api/v1/settings/api-key/regenerate", headers=ORIGIN).json()[
        "api_key"
    ]

    assert "regenerated" in caplog.text
    assert old not in caplog.text and new not in caplog.text


# --- seeding the first administrator --------------------------------------------------


def test_the_environment_admin_is_created_only_on_a_host_without_accounts(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO, logger="solarr")
    database = tmp_path / "library.db"
    with TestClient(
        create_app(database, "key", initial_admin=InitialAdmin("Root", "first password"))
    ) as client:
        signed_in = client.post(
            "/api/v1/session", json={"username": "root", "password": "first password"}
        )
        assert signed_in.status_code == 200
        assert signed_in.json()["user"]["role"] == "admin"
        assert client.get("/api/v1/session").json()["setup_required"] is False
    assert "Created the first administrator 'Root'" in caplog.text

    caplog.clear()
    with TestClient(
        create_app(database, "key", initial_admin=InitialAdmin("other", "second password"))
    ) as client:
        users = client.get("/api/v1/users", headers={"X-Api-Key": "key"}).json()
        assert [user["username"] for user in users] == ["Root"]
        refused = client.post(
            "/api/v1/session", json={"username": "other", "password": "second password"}
        )
        assert refused.status_code == 401
    assert "already has accounts; ignoring it" in caplog.text
    assert "password" not in caplog.text.replace("SOLARR_ADMIN", "")


def test_a_host_without_accounts_logs_a_setup_code_to_create_the_admin_now(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    database = tmp_path / "library.db"
    with TestClient(create_app(database, "key", web_url="http://nas.local:3018/")) as client:
        code = _setup_code(client)
        _create_admin(client)
    assert re.fullmatch(r"[0-9A-HJKMNP-TV-Z]{4}(-[0-9A-HJKMNP-TV-Z]{4}){2}", code)
    warned = [record for record in caplog.records if code in record.getMessage()]
    # Once to the host's log and once to the server console, as an action;
    # creating the administrator with it logs it nowhere else.
    assert {record.name for record in warned} == {"solarr.api", "uvicorn.error"}
    assert len(warned) == 2 and caplog.text.count(code) == 2
    assert all(record.levelno == logging.WARNING for record in warned)
    message = warned[0].getMessage()
    assert f"Open http://nas.local:3018/ and create one now with setup code {code}" in message
    assert "restarting issues a new code" in message
    assert "SOLARR_ADMIN_USERNAME" in message
    # The server console's credential filter leaves the code readable.
    assert redact_credentials(message) == message

    caplog.clear()
    with TestClient(create_app(database, "key")) as client:
        assert _held_code(client) is None
    assert "setup code" not in caplog.text


def test_a_seeded_host_issues_no_setup_code(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    admin = InitialAdmin("root", PASSWORD)
    with TestClient(create_app(tmp_path / "library.db", "key", initial_admin=admin)) as client:
        assert _held_code(client) is None
    assert "setup code" not in caplog.text


def test_serve_reads_the_admin_from_the_environment(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import uvicorn

    seen: list[FastAPI] = []

    def fake_run(server: uvicorn.Server, sockets: object = None) -> None:
        seen.append(cast(FastAPI, server.config.app))
        server.started = True

    # The server ``solarr serve`` runs is uvicorn's own, by inheritance.
    monkeypatch.setattr(uvicorn.Server, "run", fake_run)
    monkeypatch.delenv("SOLARR_API_KEY", raising=False)
    secret = tmp_path / "admin_password"
    secret.write_text("from a secret file\n")
    monkeypatch.setenv("SOLARR_ADMIN_USERNAME", "root")
    monkeypatch.setenv("SOLARR_ADMIN_PASSWORD_FILE", str(secret))
    database = tmp_path / "library.db"

    assert cli.main(["--database", str(database), "serve"]) == 0

    # Started without SOLARR_API_KEY, the host generated its own.
    assert re.fullmatch(r"[0-9a-f]{32}", _stored_key(tmp_path))
    with TestClient(seen[0]) as client:
        signed_in = client.post(
            "/api/v1/session", json={"username": "root", "password": "from a secret file"}
        )
        assert signed_in.status_code == 200, signed_in.text


def test_serve_takes_the_admin_password_out_of_its_environment(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import uvicorn

    seen: list[FastAPI] = []

    def fake_run(server: uvicorn.Server, sockets: object = None) -> None:
        seen.append(cast(FastAPI, server.config.app))
        server.started = True

    # The server ``solarr serve`` runs is uvicorn's own, by inheritance.
    monkeypatch.setattr(uvicorn.Server, "run", fake_run)
    monkeypatch.delenv("SOLARR_ADMIN_PASSWORD_FILE", raising=False)
    monkeypatch.setenv("SOLARR_ADMIN_USERNAME", "root")
    monkeypatch.setenv("SOLARR_ADMIN_PASSWORD", "from the environment")

    assert cli.main(["--database", str(tmp_path / "library.db"), "serve"]) == 0

    assert "SOLARR_ADMIN_PASSWORD" not in os.environ
    with TestClient(seen[0]) as client:
        signed_in = client.post(
            "/api/v1/session", json={"username": "root", "password": "from the environment"}
        )
        assert signed_in.status_code == 200, signed_in.text


@pytest.mark.parametrize(
    ("environment", "message"),
    [
        (
            {"SOLARR_ADMIN_USERNAME": "root", "SOLARR_ADMIN_PASSWORD": "long enough"}
            | {"SOLARR_ADMIN_PASSWORD_FILE": "/run/secrets/admin"},
            "not both",
        ),
        ({"SOLARR_ADMIN_USERNAME": "root"}, "needs SOLARR_ADMIN_PASSWORD"),
        ({"SOLARR_ADMIN_PASSWORD": "long enough"}, "SOLARR_ADMIN_USERNAME is required"),
        ({"SOLARR_ADMIN_PASSWORD_FILE": "/run/secrets/admin"}, "SOLARR_ADMIN_USERNAME is required"),
        (
            {"SOLARR_ADMIN_USERNAME": "root", "SOLARR_ADMIN_PASSWORD": "short"},
            "SOLARR_ADMIN_PASSWORD: password must be 8 to 1024",
        ),
        (
            {"SOLARR_ADMIN_USERNAME": "ro\x01ot", "SOLARR_ADMIN_PASSWORD": "long enough"},
            "SOLARR_ADMIN_USERNAME: username must not contain control characters",
        ),
        (
            {"SOLARR_ADMIN_USERNAME": "root", "SOLARR_ADMIN_PASSWORD_FILE": "/nonexistent/x"},
            "cannot read password file",
        ),
    ],
)
def test_serve_refuses_an_incomplete_admin_before_starting(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    environment: dict[str, str],
    message: str,
) -> None:
    import uvicorn

    started: list[FastAPI] = []

    def fake_run(server: uvicorn.Server, sockets: object = None) -> None:
        started.append(cast(FastAPI, server.config.app))
        server.started = True

    # The server ``solarr serve`` runs is uvicorn's own, by inheritance.
    monkeypatch.setattr(uvicorn.Server, "run", fake_run)
    for name in ("SOLARR_ADMIN_USERNAME", "SOLARR_ADMIN_PASSWORD", "SOLARR_ADMIN_PASSWORD_FILE"):
        monkeypatch.delenv(name, raising=False)
    for name, value in environment.items():
        monkeypatch.setenv(name, value)

    assert cli.main(["--database", str(tmp_path / "library.db"), "serve"]) == 1

    error = capsys.readouterr().err
    assert message in error
    assert "long enough" not in error
    assert started == []


# --- the offline user command -------------------------------------------------------


def test_user_create_works_offline_with_the_host_stopped(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    database = str(tmp_path / "library.db")
    secret = tmp_path / "password"
    secret.write_text("offline password\n")

    assert (
        cli.main(
            [
                "--database",
                database,
                "user",
                "create",
                "kid",
                "--role",
                "viewer",
                "--password-file",
                str(secret),
            ]
        )
        == 1
    )
    assert "first account must be an admin" in capsys.readouterr().err
    assert (
        cli.main(
            [
                "--database",
                database,
                "user",
                "create",
                "Root",
                "--role",
                "admin",
                "--password-file",
                str(secret),
            ]
        )
        == 0
    )
    created = capsys.readouterr().out
    assert '"role": "admin"' in created and "offline password" not in created
    assert cli.main(["--database", database, "user", "remove", "root"]) == 1
    assert "last admin" in capsys.readouterr().err
    assert cli.main(["--database", database, "user", "list"]) == 0
    assert '"username": "Root"' in capsys.readouterr().out

    with TestClient(create_app(Path(database), "key")) as client:
        signed_in = client.post(
            "/api/v1/session", json={"username": "root", "password": "offline password"}
        )
        assert signed_in.status_code == 200
        # The host has an account, so its first-run step is closed.
        assert client.get("/api/v1/session").json()["setup_required"] is False


# --- the setup code ---------------------------------------------------------------


def _claim(client: TestClient, code: str | None, username: str = "admin") -> tuple[int, str]:
    """Answer a first-run create: its status, and the refusal's reason if any."""

    body: dict[str, str] = {"username": username, "password": PASSWORD, "role": "admin"}
    if code is not None:
        body["setup_code"] = code
    answer = client.post("/api/v1/users", headers=ORIGIN, json=body)
    detail = answer.json().get("detail", "") if answer.status_code >= 400 else ""
    if answer.status_code == 429:
        assert "Retry-After" in answer.headers
    return answer.status_code, str(detail)


def test_the_first_admin_needs_this_starts_setup_code(tmp_path: Path) -> None:
    with TestClient(create_app(tmp_path / "library.db", "key")) as client:
        code = _setup_code(client)
        for given in (None, "", "0000-0000-0000", code[:-1]):
            status, detail = _claim(client, given)
            assert status == 403, given
            assert "setup code" in detail
        assert client.get("/api/v1/session").json()["setup_required"] is True

        assert _claim(client, code) == (201, "")
        assert client.get("/api/v1/session").json()["user"]["role"] == "admin"
        # Spent: the host holds no code once it has an administrator.
        assert _held_code(client) is None
        client.cookies.clear()
        assert _claim(client, code, "second")[0] == 401


def test_the_setup_code_ignores_case_spaces_and_hyphens(tmp_path: Path) -> None:
    with TestClient(create_app(tmp_path / "library.db", "key")) as client:
        typed = " " + _setup_code(client).lower().replace("-", " ") + " "
        assert _claim(client, typed)[0] == 201


def test_wrong_setup_codes_are_throttled_per_address(tmp_path: Path) -> None:
    with TestClient(create_app(tmp_path / "library.db", "key")) as client:
        code = _setup_code(client)
        for _ in range(10):
            assert _claim(client, "AAAA-AAAA-AAAA")[0] == 403
        # Even the right code waits now, so guessing cannot outrun the limit.
        assert _claim(client, code)[0] == 429
        assert client.get("/api/v1/session").json()["setup_required"] is True


def test_a_restart_issues_a_new_setup_code_and_the_old_one_dies(tmp_path: Path) -> None:
    database = tmp_path / "library.db"
    with TestClient(create_app(database, "key")) as client:
        old = _setup_code(client)
    with TestClient(create_app(database, "key")) as client:
        new = _setup_code(client)
        assert new != old
        assert _claim(client, old)[0] == 403
        assert _claim(client, new)[0] == 201


def test_the_api_key_creates_the_first_admin_without_a_code(tmp_path: Path) -> None:
    with TestClient(create_app(tmp_path / "library.db", "key")) as client:
        created = client.post(
            "/api/v1/users",
            headers={"X-Api-Key": "key"},
            json={"username": "admin", "password": PASSWORD, "role": "admin"},
        )
        assert created.status_code == 201, created.text
        assert client.get("/api/v1/session").json()["setup_required"] is False


def test_isolated_trial_uses_its_own_generated_key(tmp_path: Path) -> None:
    with TestClient(create_app(tmp_path / "trial.db")) as client:
        path = "/sonarr/api/v3/system/status"
        assert _status(client, path, "production-stand-in") == 401
        assert _status(client, path, _stored_key(tmp_path)) == 200
