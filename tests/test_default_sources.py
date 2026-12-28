"""A new host starts with TMDB, TheTVDB, TVmaze and Audible, once (ADR-0083)."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from solarr.accounts import AccountService, InitialAdmin
from solarr.api import create_app
from solarr.host import WriteCoordinator
from solarr.storage import (
    AccountStore,
    PluginInstance,
    PluginInstanceStore,
    create_library_engine,
    migrate,
)
from solarr_plugin_api import INDEXER_KIND

API_KEY = "controlled-host-key"
PASSWORD = "correct horse battery staple"
DEFAULTS = [
    ("tmdb", "TMDB", "org.solarr.tmdb"),
    ("tvmaze", "TVmaze", "org.solarr.tvmaze"),
    ("audible", "Audible", "org.solarr.audible"),
]
TVDB = ("tvdb", "TheTVDB", "org.solarr.tvdb")


def _sources(
    database: Path, *, remove: str | None = None, initial_admin: InitialAdmin | None = None
) -> list[tuple[str, str, str]]:
    """Start the host once and read its metadata sources, removing one first if asked."""

    app = create_app(database, API_KEY, initial_admin=initial_admin)
    with TestClient(app, headers={"X-Api-Key": API_KEY}) as client:
        if remove is not None:
            client.delete(f"/api/v1/metadata-providers/{remove}").raise_for_status()
        answer = client.get("/api/v1/metadata-providers").raise_for_status()
    assert "controlled-shared" not in answer.text
    assert all(row["enabled"] for row in answer.json())
    return [(row["key"], row["name"], row["plugin_id"]) for row in answer.json()]


def test_a_new_host_starts_with_tmdb_and_tvmaze(tmp_path: Path, shared_tmdb_token: str) -> None:
    database = tmp_path / "library.db"

    assert _sources(database) == DEFAULTS
    # Only the build holds the token, so a release can replace it.
    for stored in tmp_path.rglob("*"):
        if stored.is_file():
            assert shared_tmdb_token.encode() not in stored.read_bytes()


@pytest.mark.usefixtures("shared_tmdb_token")
def test_the_defaults_are_added_beside_a_configured_first_administrator(tmp_path: Path) -> None:
    admin = InitialAdmin("admin", PASSWORD)

    assert _sources(tmp_path / "library.db", initial_admin=admin) == DEFAULTS


@pytest.mark.usefixtures("shared_tmdb_token")
def test_a_restart_before_setup_adds_nothing_more(tmp_path: Path) -> None:
    database = tmp_path / "library.db"

    assert _sources(database) == DEFAULTS
    assert _sources(database) == DEFAULTS


@pytest.mark.usefixtures("shared_tmdb_token")
def test_removed_defaults_stay_removed_after_a_restart(tmp_path: Path) -> None:
    database = tmp_path / "library.db"

    assert _sources(database, remove="tmdb") == DEFAULTS[1:]
    # The host has no source, plugin or account left, as a new one has none.
    assert _sources(database, remove="tvmaze") == DEFAULTS[2:]
    assert _sources(database, remove="audible") == []
    assert _sources(database) == []


@pytest.mark.usefixtures("shared_tmdb_token")
def test_a_host_with_an_account_gains_nothing(tmp_path: Path) -> None:
    database = tmp_path / "library.db"
    migrate(database)
    engine = create_library_engine(database)
    AccountService(AccountStore(engine), WriteCoordinator()).create("admin", PASSWORD, "admin")
    engine.dispose()

    assert _sources(database) == []


@pytest.mark.usefixtures("shared_tmdb_token")
def test_a_host_with_only_an_indexer_gains_nothing(tmp_path: Path) -> None:
    database = tmp_path / "library.db"
    migrate(database)
    engine = create_library_engine(database)
    PluginInstanceStore(engine, kind=INDEXER_KIND).add(
        PluginInstance(None, "mine", "Mine", "org.solarr.torznab", 1, {}, enabled=False)
    )
    engine.dispose()

    assert _sources(database) == []


@pytest.mark.usefixtures("shared_tmdb_token")
def test_a_new_host_starts_with_thetvdb_when_the_build_has_a_key(
    tmp_path: Path, shared_tvdb_key: str
) -> None:
    database = tmp_path / "library.db"

    assert _sources(database) == [DEFAULTS[0], TVDB, *DEFAULTS[1:]]
    for stored in tmp_path.rglob("*"):
        if stored.is_file():
            assert shared_tvdb_key.encode() not in stored.read_bytes()

    app = create_app(database, API_KEY)
    with TestClient(app, headers={"X-Api-Key": API_KEY}):
        providers = app.state.runtime.metadata_providers
        # Before TVmaze, which has no absolute numbers for anime.
        assert providers.capable_keys(frozenset({"lookup", "series", "tvdb"})) == (
            "tvdb",
            "tvmaze",
        )


def test_a_host_from_before_the_thetvdb_key_does_not_gain_the_source(
    tmp_path: Path, shared_tmdb_token: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    database = tmp_path / "library.db"
    assert _sources(database) == DEFAULTS

    monkeypatch.setattr("solarr.builtins._tvdb_shared.SHARED_API_KEY", "controlled-shared-tvdb")

    # Still without an account, so only the marker says it is not new.
    assert _sources(database) == DEFAULTS


@pytest.mark.usefixtures("shared_tmdb_token")
def test_a_host_from_before_audible_does_not_gain_the_source(tmp_path: Path) -> None:
    """Hosts whose default-sources marker is already set are left untouched."""

    database = tmp_path / "library.db"
    assert _sources(database) == DEFAULTS
    assert _sources(database, remove="audible") == DEFAULTS[:2]
    assert _sources(database) == DEFAULTS[:2]


@pytest.mark.usefixtures("shared_tvdb_key")
def test_a_build_with_only_a_thetvdb_key_adds_nothing(tmp_path: Path) -> None:
    assert _sources(tmp_path / "library.db") == []


def test_a_build_without_a_shared_token_adds_nothing(tmp_path: Path) -> None:
    assert _sources(tmp_path / "library.db") == []


@pytest.mark.usefixtures("shared_tmdb_token")
def test_a_plugin_that_fails_to_start_is_offered_again_on_the_next_start(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    database = tmp_path / "library.db"

    def broken(_self: object, _configuration: object) -> None:
        raise OSError("no worker")

    with monkeypatch.context() as patched:
        patched.setattr("solarr.builtins._tvmaze.TvmazeMetadataProvider.__init__", broken)
        assert _sources(database) == []

    assert _sources(database) == DEFAULTS


@pytest.mark.usefixtures("shared_tmdb_token")
def test_a_source_a_person_adds_answers_before_the_defaults(tmp_path: Path) -> None:
    """TVmaze resolves TheTVDB ids too, with its own numbering and no absolute numbers."""

    app = create_app(tmp_path / "library.db", API_KEY)
    with TestClient(app, headers={"X-Api-Key": API_KEY}) as client:
        for key, plugin, configuration in (
            ("mine", "org.solarr.tmdb", {"api_token": "controlled-secret"}),
            ("anime", "org.solarr.tvdb", {"api_key": "controlled-secret"}),
        ):
            client.post(
                "/api/v1/metadata-providers",
                json={"key": key, "name": key, "plugin_id": plugin, "configuration": configuration},
            ).raise_for_status()
        # Editing a default does not promote it.
        client.put(
            "/api/v1/metadata-providers/tvmaze",
            json={
                "name": "TVmaze",
                "plugin_id": "org.solarr.tvmaze",
                "key": "tvmaze",
                "configuration": {"timeout": "20"},
            },
        ).raise_for_status()
        providers = app.state.runtime.metadata_providers

        assert providers.capable_keys(frozenset({"lookup", "series", "tvdb"})) == (
            "anime",
            "tvmaze",
        )
        assert providers.capable_keys(frozenset({"search", "movie"})) == ("mine", "tmdb")
