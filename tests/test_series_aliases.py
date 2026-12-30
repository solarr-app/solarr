"""A series' alternative titles, edited through ``/api/v1/series/{key}/aliases``.

A fansub names a later season of an anime by its own title; a season-scoped
alias is how such a release reaches that season (the TV module's scene season).
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from fastapi.testclient import TestClient

from solarr.api.app import create_app
from solarr.media import LibraryTarget, TitleAlias
from solarr.storage.database import LibraryStore

HEADERS = {"X-Api-Key": "api-secret"}
ARC_RELEASE = "[SubsPlease] Anime Title Second Arc - 05 (1080p) [ABCD1234].mkv"


def _episode(season: int, number: int, absolute: int) -> dict[str, object]:
    return {
        "key": f"s{season:02d}e{number:02d}",
        "season": season,
        "number": number,
        "absolute_numbers": [absolute],
    }


def _client(tmp_path: Path) -> TestClient:
    return TestClient(create_app(tmp_path / "library.db", "api-secret"))


def _add_series(client: TestClient) -> None:
    """TVDB numbering: season 2 restarts at episode 1 and continues absolute 13."""

    episodes = [_episode(1, number, number) for number in range(1, 13)]
    episodes += [_episode(2, number, 12 + number) for number in range(1, 7)]
    response = client.post(
        "/api/v1/series",
        headers=HEADERS,
        json={
            "key": "anime-title",
            "title": "Anime Title",
            "aliases": [{"title": "Anime Title TV"}],
            "preferred_shape": "absolute-episode",
            "episodes": episodes,
        },
    )
    assert response.status_code == 200, response.text


def _claimed(client: TestClient, name: str) -> list[list[str]]:
    response = client.post("/api/v1/resolve", headers=HEADERS, json={"input": name})
    assert response.status_code == 200, response.text
    return [claim["items"] for claim in response.json()["claims"]]


def _shown(*aliases: dict[str, object]) -> list[dict[str, object]]:
    """Aliases as the host answers them, no other series binding any."""

    return [{"scene_season": None, **alias, "shared_with": []} for alias in aliases]


def test_aliases_round_trip_and_replace_the_held_list(tmp_path: Path) -> None:
    with _client(tmp_path) as client:
        _add_series(client)
        assert client.get("/api/v1/series/anime-title/aliases", headers=HEADERS).json() == {
            "key": "anime-title",
            "aliases": _shown({"title": "Anime Title TV", "season": None}),
            "removed": [],
        }

        stated: list[dict[str, object]] = [
            {"title": "Anime Title Second Arc", "season": 2, "scene_season": 1},
            {"title": "Anime Title Specials", "season": 0, "scene_season": None},
            {"title": "Anime Title (2024)", "season": None, "scene_season": None},
        ]
        saved = client.put(
            "/api/v1/series/anime-title/aliases", headers=HEADERS, json={"aliases": stated}
        )

        assert saved.status_code == 200, saved.text
        # The provider's title the list dropped is listed as removed.
        gone: dict[str, object] = {"title": "Anime Title TV", "season": None, "scene_season": None}
        expected = {"key": "anime-title", "aliases": _shown(*stated), "removed": [gone]}
        assert saved.json() == expected
        assert client.get("/api/v1/series/anime-title/aliases", headers=HEADERS).json() == expected
        # The rest of the series is untouched by an alias edit.
        series = client.get("/api/v1/series/anime-title", headers=HEADERS).json()
        assert series["aliases"] == stated
        assert len(series["episodes"]) == 18
        assert series["preferred_shape"] == "absolute-episode"

        cleared = client.put(
            "/api/v1/series/anime-title/aliases", headers=HEADERS, json={"aliases": []}
        )
        assert cleared.json() == {
            "key": "anime-title",
            "aliases": [],
            # Each with what it stood for, so restoring it restores that.
            "removed": [gone, *stated],
        }


def test_an_alias_edit_remembers_the_titles_it_removed(tmp_path: Path) -> None:
    """The removed titles are what keeps a refresh from restoring them
    (``test_a_provider_alias_a_person_removed_stays_removed_across_refreshes``)."""

    with _client(tmp_path) as client:
        _add_series(client)

        def put(*titles: str) -> None:
            body = {"aliases": [{"title": title} for title in titles]}
            response = client.put("/api/v1/series/anime-title/aliases", headers=HEADERS, json=body)
            assert response.status_code == 200, response.text

        def removed() -> tuple[TitleAlias, ...] | None:
            store = LibraryStore(tmp_path / "library.db")
            return store.tv_record(LibraryTarget("tv", "anime-title")).removed_aliases

        put("Anime Title Second Arc")
        assert removed() == (TitleAlias("Anime Title TV"),)
        # Shown, so restoring it needs no retyping: listing it again,
        # in any spelling that binds alike, forgets the removal.
        shown = client.get("/api/v1/series/anime-title/aliases", headers=HEADERS).json()
        assert [alias["title"] for alias in shown["removed"]] == ["Anime Title TV"]
        put("Anime Title Second Arc", "anime title tv")
        assert removed() == ()


def test_a_removed_title_keeps_every_season_it_stood_for(tmp_path: Path) -> None:
    """A title restored without its seasons matched the whole series."""

    arc: list[dict[str, object]] = [
        {"title": "Anime Title Arc", "season": 1, "scene_season": 1},
        {"title": "Anime Title Arc", "season": 2, "scene_season": 2},
    ]
    url = "/api/v1/series/anime-title/aliases"
    with _client(tmp_path) as client:
        _add_series(client)
        assert client.put(url, headers=HEADERS, json={"aliases": arc}).status_code == 200
        # One of its seasons dropped is an edit, not a removal.
        one = client.put(url, headers=HEADERS, json={"aliases": arc[:1]}).json()
        assert [alias["title"] for alias in one["removed"]] == ["Anime Title TV"]
        client.put(url, headers=HEADERS, json={"aliases": arc})

        client.put(url, headers=HEADERS, json={"aliases": []})
        # A series write that does not state the removed titles keeps them whole.
        store = LibraryStore(tmp_path / "library.db")
        record = store.tv_record(LibraryTarget("tv", "anime-title"))
        store.replace_tv(replace(record, removed_aliases=None))

        removed = client.get(url, headers=HEADERS).json()["removed"]
        assert removed[1:] == arc
        restored = client.put(url, headers=HEADERS, json={"aliases": removed[1:]}).json()
        assert restored["aliases"] == _shown(*arc)


def test_a_season_title_another_series_binds_names_that_series(tmp_path: Path) -> None:
    """The pack guard leaves such a title claiming no season pack, so the
    editor is told which series share it."""

    pack = "[Group] Anime Title Second Arc (BD 1080p)"
    with _client(tmp_path) as client:
        _add_series(client)
        other = client.post(
            "/api/v1/series",
            headers=HEADERS,
            json={
                "key": "other-show",
                "title": "Other Show",
                "aliases": [{"title": "Anime Title: Second Arc"}],
                "episodes": [_episode(1, 1, 1)],
            },
        )
        assert other.status_code == 200, other.text
        # A series' year comes from its catalog record, not the series write.
        store = LibraryStore(tmp_path / "library.db")
        target = LibraryTarget("tv", "other-show")
        store.replace_tv(replace(store.tv_record(target), year=2009))

        saved = client.put(
            "/api/v1/series/anime-title/aliases",
            headers=HEADERS,
            json={
                "aliases": [
                    {"title": "Anime Title Second Arc", "season": 2},
                    {"title": "Anime Title TV", "season": None},
                ]
            },
        )

        assert saved.status_code == 200, saved.text
        # Its year tells it apart from a same-titled series.
        holder = {"key": "other-show", "title": "Other Show", "year": 2009}
        expected: list[dict[str, object]] = [
            {
                "title": "Anime Title Second Arc",
                "season": 2,
                "scene_season": None,
                "shared_with": [holder],
            },
            {"title": "Anime Title TV", "season": None, "scene_season": None, "shared_with": []},
        ]
        assert saved.json()["aliases"] == expected
        held = client.get("/api/v1/series/anime-title/aliases", headers=HEADERS).json()
        assert held["aliases"] == expected
        # What the warning says: neither series claims the pack.
        assert _claimed(client, pack) == []

        # Once the other series lets the title go, the pack is this season's.
        client.put("/api/v1/series/other-show/aliases", headers=HEADERS, json={"aliases": []})
        held = client.get("/api/v1/series/anime-title/aliases", headers=HEADERS).json()
        assert held["aliases"][0]["shared_with"] == []
        assert _claimed(client, pack) == [[f"s02e{number:02d}" for number in range(1, 7)]]


def test_a_bilingual_season_title_names_a_series_binding_its_latin_part(
    tmp_path: Path,
) -> None:
    """A release title stating both scripts is read by its Latin part too, as the
    pack guard reads it, so a series binding that part shares the title."""

    with _client(tmp_path) as client:
        _add_series(client)
        other = client.post(
            "/api/v1/series",
            headers=HEADERS,
            json={"key": "titan", "title": "Attack on Titan", "episodes": [_episode(1, 1, 1)]},
        )
        assert other.status_code == 200, other.text

        saved = client.put(
            "/api/v1/series/anime-title/aliases",
            headers=HEADERS,
            json={"aliases": [{"title": "進撃の巨人 Attack on Titan", "season": 2}]},
        )

        assert saved.status_code == 200, saved.text
        assert saved.json()["aliases"][0]["shared_with"] == [
            {"key": "titan", "title": "Attack on Titan", "year": None}
        ]


def test_an_invalid_alias_list_is_refused_and_nothing_is_stored(tmp_path: Path) -> None:
    with _client(tmp_path) as client:
        _add_series(client)
        refusals = {
            "duplicate": [
                {"title": "Second Arc", "season": 2},
                {"title": "second arc!", "season": None},
            ],
            "the series' own title": [{"title": "Anime Title", "season": 2}],
            "blank": [{"title": "  ", "season": 2}],
            "negative season": [{"title": "Second Arc", "season": -1}],
            "season not a number": [{"title": "Second Arc", "season": "two"}],
            "title too long": [{"title": "A" * 201, "season": None}],
            "too many titles": [{"title": f"Arc {n}", "season": None} for n in range(101)],
        }
        for case, aliases in refusals.items():
            response = client.put(
                "/api/v1/series/anime-title/aliases", headers=HEADERS, json={"aliases": aliases}
            )
            assert response.status_code == 422, case

        held = client.get("/api/v1/series/anime-title/aliases", headers=HEADERS).json()
        assert held["aliases"] == _shown({"title": "Anime Title TV", "season": None})


def test_alias_titles_are_trimmed_before_storing(tmp_path: Path) -> None:
    with _client(tmp_path) as client:
        _add_series(client)
        saved = client.put(
            "/api/v1/series/anime-title/aliases",
            headers=HEADERS,
            json={"aliases": [{"title": "  Second Arc \t", "season": 2}, {"title": "A" * 200}]},
        )

        assert saved.status_code == 200, saved.text
        expected = _shown(
            {"title": "Second Arc", "season": 2}, {"title": "A" * 200, "season": None}
        )
        assert saved.json()["aliases"] == expected
        held = client.get("/api/v1/series/anime-title/aliases", headers=HEADERS).json()
        assert held["aliases"] == expected


def test_aliases_of_an_unknown_series_are_not_found_and_need_a_key(tmp_path: Path) -> None:
    with _client(tmp_path) as client:
        assert client.get("/api/v1/series/missing/aliases", headers=HEADERS).status_code == 404
        put = client.put("/api/v1/series/missing/aliases", headers=HEADERS, json={"aliases": []})
        assert put.status_code == 404
        assert client.get("/api/v1/series/missing/aliases").status_code == 401
        assert client.put("/api/v1/series/missing/aliases", json={"aliases": []}).status_code == 401


def test_a_release_named_by_a_season_alias_resolves_to_that_seasons_episode(
    tmp_path: Path,
) -> None:
    with _client(tmp_path) as client:
        _add_series(client)
        assert _claimed(client, ARC_RELEASE) == []

        # Without a season the title is the whole series, and 05 is absolute.
        client.put(
            "/api/v1/series/anime-title/aliases",
            headers=HEADERS,
            json={"aliases": [{"title": "Anime Title Second Arc", "season": None}]},
        )
        assert _claimed(client, ARC_RELEASE) == [["s01e05"]]

        saved = client.put(
            "/api/v1/series/anime-title/aliases",
            headers=HEADERS,
            json={"aliases": [{"title": "Anime Title Second Arc", "season": 2}]},
        )
        assert saved.status_code == 200, saved.text

        assert _claimed(client, ARC_RELEASE) == [["s02e05"]]


def test_a_pack_named_by_a_season_title_says_so_in_resolve(tmp_path: Path) -> None:
    pack = "[Group] Anime Title Second Arc (BD 1080p)"
    with _client(tmp_path) as client:
        _add_series(client)
        client.put(
            "/api/v1/series/anime-title/aliases",
            headers=HEADERS,
            json={"aliases": [{"title": "Anime Title Second Arc", "season": 2}]},
        )

        resolved = client.post("/api/v1/resolve", headers=HEADERS, json={"input": pack})
        assert resolved.status_code == 200, resolved.text
        (claim,) = resolved.json()["claims"]
        assert claim["items"] == [f"s02e{number:02d}" for number in range(1, 7)]
        episodes = claim["interpretation"]["episodes"]
        assert episodes["is_season_title"] is True
        assert episodes["is_full_season"] is True
        assert episodes["seasons"] == []

        ordinary = client.post(
            "/api/v1/resolve", headers=HEADERS, json={"input": "Anime.Title.S02.1080p.BluRay"}
        )
        (claim,) = ordinary.json()["claims"]
        assert claim["interpretation"]["episodes"]["is_season_title"] is False
