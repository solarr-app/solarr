"""Target-wide monitoring presets over the native host action."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import override

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import IntegrityError

from solarr.api.app import create_app
from solarr.files.records import ItemFile
from solarr.host import WriteCoordinator
from solarr.library.service import TargetMonitoringService
from solarr.media import LibraryTarget, PresentableModule, TargetPresentation
from solarr.storage.database import create_library_engine, migrate
from tests.conftest import refuse_writes

HEADERS = {"X-Api-Key": "api-secret"}


def _series() -> dict[str, object]:
    return {
        "key": "long-show",
        "title": "Long Show",
        "episodes": [
            {"key": f"s01e{number:02d}", "season": 1, "number": number} for number in range(1, 76)
        ],
    }


def _states(client: TestClient, target: str) -> tuple[bool, dict[str, bool]]:
    response = client.get(f"/api/v1/library/{target}", headers=HEADERS)
    assert response.status_code == 200, response.text
    body = response.json()
    return body["monitored"], {item["key"]: item["monitored"] for item in body["items"]}


def test_presets_apply_to_the_complete_catalog_and_persist_across_restart(tmp_path: Path) -> None:
    database = tmp_path / "library.db"
    app = create_app(database, "api-secret")
    target = LibraryTarget("tv", "long-show")

    with TestClient(app) as client:
        assert client.post("/api/v1/series", headers=HEADERS, json=_series()).status_code == 200
        assert (
            client.post(
                "/api/v1/quality-profiles",
                headers=HEADERS,
                json={"key": "hd", "name": "HD", "groups": [["bluray-1080p"]]},
            ).status_code
            == 201
        )
        assert (
            client.put(
                "/api/v1/quality-profile-assignments",
                headers=HEADERS,
                json={"target": "tv/long-show", "profile": "hd"},
            ).status_code
            == 200
        )
        app.state.runtime.item_files.record(
            ItemFile(None, target, "s01e01", "/media/s01e01.mkv", "bluray-1080p")
        )

        missing = client.put(
            "/api/v1/library/tv/long-show/monitoring",
            headers=HEADERS,
            json={"preset": "missing"},
        )
        assert missing.status_code == 200, missing.text
        assert missing.json()["monitoring"] == {
            "preset": "missing",
            "target_monitored": True,
            "item_count": 75,
            "monitored_item_count": 74,
            "missing_item_count": 74,
        }
        monitored, states = _states(client, "tv/long-show")
        assert monitored is True
        assert states["s01e01"] is False
        assert all(states[f"s01e{number:02d}"] for number in range(2, 76))

        all_items = client.put(
            "/api/v1/library/tv/long-show/monitoring",
            headers=HEADERS,
            json={"preset": "all"},
        )
        repeated = client.put(
            "/api/v1/library/tv/long-show/monitoring",
            headers=HEADERS,
            json={"preset": "all"},
        )
        assert all_items.json() == repeated.json()
        assert all_items.json()["monitoring"]["monitored_item_count"] == 75

        none = client.put(
            "/api/v1/library/tv/long-show/monitoring",
            headers=HEADERS,
            json={"preset": "none"},
        )
        assert none.json()["monitoring"]["target_monitored"] is False
        assert none.json()["monitoring"]["monitored_item_count"] == 0
        assert client.get("/api/v1/item-files", headers=HEADERS).json()[0]["item"] == "s01e01"
        assert client.get("/api/v1/queue", headers=HEADERS).json()["items"] == []
        assert (
            client.get("/api/v1/quality-profile-assignments/tv/long-show", headers=HEADERS).json()[
                "assigned"
            ]
            == "hd"
        )

    restarted = create_app(database, "api-secret")
    with TestClient(restarted) as client:
        monitored, states = _states(client, "tv/long-show")
        assert monitored is False
        assert set(states.values()) == {False}
        assert client.get("/api/v1/item-files", headers=HEADERS).json()[0]["item"] == "s01e01"
        assert (
            client.get("/api/v1/quality-profile-assignments/tv/long-show", headers=HEADERS).json()[
                "assigned"
            ]
            == "hd"
        )


def test_movie_preset_returns_committed_counts(tmp_path: Path) -> None:
    app = create_app(tmp_path / "library.db", "api-secret")
    with TestClient(app) as client:
        assert (
            client.post(
                "/api/v1/movies",
                headers=HEADERS,
                json={
                    "key": "arrival",
                    "title": "Arrival",
                    "editions": [{"key": "default", "is_default": True}],
                },
            ).status_code
            == 200
        )
        movie = client.put(
            "/api/v1/library/movie/arrival/monitoring",
            headers=HEADERS,
            json={"preset": "missing"},
        )
        assert movie.json()["monitoring"] == {
            "preset": "missing",
            "target_monitored": True,
            "item_count": 1,
            "monitored_item_count": 1,
            "missing_item_count": 1,
        }


def test_empty_catalog_preset_commits_the_target_state(tmp_path: Path) -> None:
    database = tmp_path / "library.db"
    migrate(database)
    empty_target = LibraryTarget("test", "empty")

    class EmptyModule(PresentableModule):
        @property
        @override
        def owner(self) -> str:
            return "test"

        @override
        def presentations(self) -> tuple[TargetPresentation, ...]:
            return (self.presentation(empty_target),)

        @override
        def presentation(self, target: LibraryTarget) -> TargetPresentation:
            if target != empty_target:
                raise LookupError(target)
            return TargetPresentation(empty_target, "test", "Empty", "empty", None, ())

    service = TargetMonitoringService(
        create_library_engine(database), lambda: (EmptyModule(),), WriteCoordinator()
    )
    outcome = service.apply(empty_target, "all")
    assert outcome.target_monitored is True
    assert outcome.item_count == outcome.monitored_item_count == outcome.missing_item_count == 0


def test_failed_preset_rolls_back_every_monitoring_change(tmp_path: Path) -> None:
    app = create_app(tmp_path / "library.db", "api-secret")
    with TestClient(app) as client:
        assert client.post("/api/v1/series", headers=HEADERS, json=_series()).status_code == 200
        before = _states(client, "tv/long-show")
        # The last episode, so every earlier change has been made when this one fails.
        refuse_writes(
            tmp_path / "library.db",
            "item_monitoring",
            "controlled write failure",
            when="NEW.item_key = 's01e75'",
        )
        with pytest.raises(IntegrityError, match="controlled write failure"):
            client.put(
                "/api/v1/library/tv/long-show/monitoring",
                headers=HEADERS,
                json={"preset": "none"},
            )
        assert _states(client, "tv/long-show") == before


def test_preset_rejects_ambiguous_direct_edits(tmp_path: Path) -> None:
    app = create_app(tmp_path / "library.db", "api-secret")
    with TestClient(app) as client:
        assert (
            client.post(
                "/api/v1/movies",
                headers=HEADERS,
                json={
                    "key": "arrival",
                    "title": "Arrival",
                    "editions": [{"key": "default", "is_default": True}],
                },
            ).status_code
            == 200
        )
        ambiguous = client.put(
            "/api/v1/library/movie/arrival/monitoring",
            headers=HEADERS,
            json={"preset": "all", "monitored": False},
        )
    assert ambiguous.status_code == 422


def test_future_preset_monitors_unaired_and_undated_episodes_without_specials(
    tmp_path: Path,
) -> None:
    today = datetime.now(UTC).date()
    dates = {
        "s00e01": today + timedelta(days=30),
        "s01e01": today - timedelta(days=30),
        "s01e02": today + timedelta(days=30),
        "s01e03": None,
    }
    app = create_app(tmp_path / "library.db", "api-secret")
    with TestClient(app) as client:
        episodes = [
            {
                "key": key,
                "season": int(key[1:3]),
                "number": int(key[4:]),
                "air_date": None if aired is None else aired.isoformat(),
            }
            for key, aired in dates.items()
        ]
        added = client.post(
            "/api/v1/series",
            headers=HEADERS,
            json={"key": "show", "title": "Show", "episodes": episodes},
        )
        assert added.status_code == 200, added.text
        url = "/api/v1/library/tv/show/monitoring"
        client.put(url, headers=HEADERS, json={"preset": "none"})
        future = client.put(url, headers=HEADERS, json={"preset": "future"})
        assert future.status_code == 200, future.text
        assert future.json()["monitoring"] == {
            "preset": "future",
            "target_monitored": True,
            "item_count": 4,
            "monitored_item_count": 2,
            "missing_item_count": 4,
        }
        assert future.json()["future_items"] == ["s01e02", "s01e03"]
        assert _states(client, "tv/show") == (
            True,
            {"s00e01": False, "s01e01": False, "s01e02": True, "s01e03": True},
        )


def test_future_preset_is_refused_where_the_media_type_has_none(tmp_path: Path) -> None:
    app = create_app(tmp_path / "library.db", "api-secret")
    with TestClient(app) as client:
        movie = {
            "key": "arrival",
            "title": "Arrival",
            "editions": [{"key": "default", "is_default": True}],
        }
        assert client.post("/api/v1/movies", headers=HEADERS, json=movie).status_code == 200
        before = _states(client, "movie/arrival")
        refused = client.put(
            "/api/v1/library/movie/arrival/monitoring", headers=HEADERS, json={"preset": "future"}
        )
        assert refused.status_code == 422
        assert "no future items" in refused.text
        assert _states(client, "movie/arrival") == before
        shown = client.get("/api/v1/library/movie/arrival", headers=HEADERS).json()
        assert shown["future_items"] is None
