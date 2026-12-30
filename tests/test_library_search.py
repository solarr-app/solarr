"""Unit and HTTP tests for normalized, typo-tolerant, relevance-ranked library search."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from solarr.api.app import create_app
from solarr.files.records import ItemFile
from solarr.library.search import damerau_within, library_match_rank, normalize_query
from solarr.media import LibraryTarget
from solarr.quality.definitions import QualityGroup, QualityProfile
from solarr_parser import Revision

HEADERS = {"X-Api-Key": "api-secret"}


def _movie(
    key: str, title: str, *, sort_title: str | None = None, year: int = 2020
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "key": key,
        "title": title,
        "year": year,
        "editions": [{"key": "default", "aliases": [], "is_default": True}],
    }
    if sort_title is not None:
        payload["sort_title"] = sort_title
    return payload


def _series(key: str, title: str, *, year: int = 2020) -> dict[str, Any]:
    return {
        "key": key,
        "title": title,
        "year": year,
        "episodes": [{"key": "s01e01", "season": 1, "number": 1, "air_date": "2020-01-01"}],
    }


def _ranked_titles(query: str, items: list[tuple[str, str, str]]) -> list[str]:
    scored: list[tuple[int, str, str]] = []
    for key, title, sort_title in items:
        rank = library_match_rank(query, title=title, sort_title=sort_title, key=key)
        if rank is not None:
            scored.append((rank, sort_title, title))
    scored.sort(key=lambda entry: (entry[0], entry[1]))
    return [entry[2] for entry in scored]


def test_normalize_query_and_damerau_within() -> None:
    assert normalize_query("  Pokémon: Detective_Pikachu!  ") == "pokemon detective pikachu"
    assert damerau_within("incpetion", "inception", 1) is True
    assert damerau_within("interstelar", "interstellar", 1) is True
    assert damerau_within("dune", "june", 0) is False


def test_library_match_rank_handles_accents_punctuation_articles_tokens_acronyms_and_typos() -> (
    None
):
    # Diacritics
    assert (
        library_match_rank("pokemon", title="Pokémon", sort_title="pokemon", key="pokemon")
        is not None
    )
    assert (
        library_match_rank("amelie", title="Amélie", sort_title="amelie", key="amelie") is not None
    )

    # Punctuation & compact forms
    assert (
        library_match_rank(
            "spiderman", title="Spider-Man", sort_title="spider-man", key="spider-man"
        )
        == 0
    )
    assert library_match_rank("wall e", title="WALL·E", sort_title="wall e", key="walle") == 0
    assert library_match_rank("walle", title="WALL·E", sort_title="wall e", key="walle") == 0
    assert (
        library_match_rank("mr robot", title="Mr. Robot", sort_title="mr. robot", key="mr-robot")
        == 0
    )

    # Leading article matches whether searched with or without "the"
    assert (
        library_match_rank("the matrix", title="The Matrix", sort_title="matrix", key="the-matrix")
        == 0
    )
    assert (
        library_match_rank("matrix", title="The Matrix", sort_title="matrix", key="the-matrix") == 0
    )

    # Multi-token matching
    assert (
        library_match_rank(
            "blade 2049",
            title="Blade Runner 2049",
            sort_title="blade runner 2049",
            key="blade-runner-2049",
        )
        == 2
    )
    assert (
        library_match_rank(
            "lord rings",
            title="The Lord of the Rings",
            sort_title="lord of the rings",
            key="lotr",
        )
        == 2
    )

    # Acronyms (>= 3 chars only)
    assert (
        library_match_rank(
            "lotr",
            title="The Lord of the Rings",
            sort_title="lord of the rings",
            key="the-lord-of-the-rings",
        )
        == 4
    )
    assert (
        library_match_rank(
            "wa",
            title="Wild Animals",
            sort_title="wild animals",
            key="wild-animals",
        )
        is None
    )

    # Typos tolerated cleanly without short-word false positives
    assert (
        library_match_rank(
            "interstelar", title="Interstellar", sort_title="interstellar", key="interstellar"
        )
        == 5
    )
    assert (
        library_match_rank("incpetion", title="Inception", sort_title="inception", key="inception")
        == 5
    )
    assert (
        library_match_rank("babyln", title="Babylon 5", sort_title="babylon 5", key="babylon-5")
        == 5
    )
    assert library_match_rank("dune", title="June", sort_title="june", key="june") is None
    assert library_match_rank("dune", title="Done", sort_title="done", key="done") is None

    # Punctuation-only query remains safe and falls back cleanly
    assert library_match_rank("·", title="WALL·E", sort_title="wall e", key="walle") == 3
    assert library_match_rank("...", title="Dune", sort_title="dune", key="dune") is None

    # & <-> and swaps and apostrophe preservation
    assert (
        library_match_rank(
            "kurt and courtney",
            title="Kurt & Courtney",
            sort_title="kurt & courtney",
            key="kurt-and-courtney",
        )
        == 0
    )
    assert (
        library_match_rank(
            "parks & rec",
            title="Parks and Recreation",
            sort_title="parks and recreation",
            key="parks-and-recreation",
        )
        == 1
    )
    assert (
        library_match_rank(
            "iasip",
            title="It's Always Sunny in Philadelphia",
            sort_title="its always sunny in philadelphia",
            key="its-always-sunny-in-philadelphia",
        )
        == 4
    )

    # Roman <-> Arabic numerals without clobbering initial "V"
    assert (
        library_match_rank(
            "rocky 4",
            title="Rocky IV",
            sort_title="rocky iv",
            key="rocky-iv",
        )
        == 0
    )
    assert (
        library_match_rank(
            "the hangover part 2",
            title="The Hangover Part II",
            sort_title="the hangover part ii",
            key="hangover-2",
        )
        == 0
    )
    assert (
        library_match_rank(
            "dune 2",
            title="Dune: Part Two",
            sort_title="dune: part two",
            key="dune-part-two",
        )
        == 2
    )
    assert (
        library_match_rank(
            "rocky 5",
            title="Rocky V",
            sort_title="rocky v",
            key="rocky-v",
        )
        == 0
    )
    assert (
        library_match_rank(
            "rocky 5",
            title="V for Vendetta",
            sort_title="v for vendetta",
            key="v-for-vendetta",
        )
        is None
    )

    # Subtitle acronyms and mid-word prefix typos
    assert (
        library_match_rank(
            "aou",
            title="Avengers: Age of Ultron",
            sort_title="avengers: age of ultron",
            key="avengers-age-of-ultron",
        )
        == 4
    )
    assert (
        library_match_rank(
            "tdkr",
            title="Batman: The Dark Knight Returns",
            sort_title="batman: the dark knight returns",
            key="batman-the-dark-knight-returns",
        )
        == 4
    )
    assert (
        library_match_rank(
            "interstle",
            title="Interstellar",
            sort_title="interstellar",
            key="interstellar",
        )
        == 5
    )
    assert (
        library_match_rank(
            "clocwkor",
            title="A Clockwork Orange",
            sort_title="a clockwork orange",
            key="a-clockwork-orange",
        )
        == 5
    )
    assert (
        library_match_rank(
            "oppenhiem",
            title="Oppenheimer",
            sort_title="oppenheimer",
            key="oppenheimer",
        )
        == 5
    )


def test_library_match_rank_orders_exact_prefix_then_substring() -> None:
    titles = [
        ("jodorowskys-dune", "Jodorowsky's Dune", "jodorowskys dune"),
        ("dune-part-two", "Dune: Part Two", "dune part two"),
        ("dune", "Dune", "dune"),
    ]
    assert _ranked_titles("dune", titles) == [
        "Dune",
        "Dune: Part Two",
        "Jodorowsky's Dune",
    ]


def test_library_endpoint_search_ranks_relevance_and_preserves_explicit_sorts(
    tmp_path: Path,
) -> None:
    app = create_app(tmp_path / "library.db", "api-secret")
    with TestClient(app) as client:
        for payload in (
            _movie("jodorowskys-dune", "Jodorowsky's Dune", year=2013),
            _movie("dune-part-two", "Dune: Part Two", year=2024),
            _movie("dune", "Dune", year=2021),
            _movie("spider-man", "Spider-Man", year=2002),
            _movie("the-matrix", "The Matrix", year=1999),
            _movie("interstellar", "Interstellar", year=2014),
            _movie("the-lord-of-the-rings", "The Lord of the Rings", year=2001),
            _movie("june", "June", year=2022),
            _movie("rocky-iv", "Rocky IV", year=1985),
            _movie("kurt-and-courtney", "Kurt & Courtney", year=1998),
            _movie("avengers-aou", "Avengers: Age of Ultron", year=2015),
            _movie("a-clockwork-orange", "A Clockwork Orange", year=1971),
        ):
            assert client.post("/api/v1/movies", headers=HEADERS, json=payload).status_code == 200
        assert (
            client.post(
                "/api/v1/series", headers=HEADERS, json=_series("pokemon", "Pokémon")
            ).status_code
            == 200
        )

        # Default sort=title ranks exact/prefix ahead of substring
        dune_default = client.get(
            "/api/v1/library", headers=HEADERS, params={"query": "dune"}
        ).json()
        assert [row["title"] for row in dune_default["items"]] == [
            "Dune",
            "Dune: Part Two",
            "Jodorowsky's Dune",
        ]

        # Explicit sort=year&descending=true preserves chronological order over matches
        dune_by_year = client.get(
            "/api/v1/library",
            headers=HEADERS,
            params={"query": "dune", "sort": "year", "descending": True},
        ).json()
        assert [row["title"] for row in dune_by_year["items"]] == [
            "Dune: Part Two",
            "Dune",
            "Jodorowsky's Dune",
        ]

        # Explicit sort=title&descending=true preserves reverse alphabetical order
        dune_desc_title = client.get(
            "/api/v1/library",
            headers=HEADERS,
            params={"query": "dune", "sort": "title", "descending": True},
        ).json()
        assert [row["title"] for row in dune_desc_title["items"]] == [
            "Jodorowsky's Dune",
            "Dune: Part Two",
            "Dune",
        ]

        # Accents, punctuation, leading article, typo, acronym
        for q, expected in (
            ("pokemon", ["Pokémon"]),
            ("spiderman", ["Spider-Man"]),
            ("the matrix", ["The Matrix"]),
            ("interstelar", ["Interstellar"]),
            ("lotr", ["The Lord of the Rings"]),
            ("rocky 4", ["Rocky IV"]),
            ("kurt and courtney", ["Kurt & Courtney"]),
            ("aou", ["Avengers: Age of Ultron"]),
            ("clocwkor", ["A Clockwork Orange"]),
        ):
            res = client.get("/api/v1/library", headers=HEADERS, params={"query": q}).json()
            assert [row["title"] for row in res["items"]] == expected


def test_library_cutoff_unmet_fallback_shares_normalized_ranked_search(tmp_path: Path) -> None:
    app = create_app(tmp_path / "library.db", "api-secret")
    with TestClient(app) as client:
        runtime = app.state.runtime
        runtime.profiles.add(
            QualityProfile(
                None,
                "hd-profile",
                "HD Profile",
                (QualityGroup(("hdtv-720p",)), QualityGroup(("webdl-1080p",))),
                cutoff="webdl-1080p",
            )
        )
        for key, title, year in (
            ("jodorowskys-dune", "Jodorowsky's Dune", 2013),
            ("dune-part-two", "Dune: Part Two", 2024),
            ("dune", "Dune", 2021),
            ("spider-man", "Spider-Man", 2002),
            ("interstellar", "Interstellar", 2014),
        ):
            assert (
                client.post(
                    "/api/v1/movies",
                    headers=HEADERS,
                    json=_movie(key, title, year=year),
                ).status_code
                == 200
            )
            runtime.profiles.assign(LibraryTarget("movie", key), "hd-profile")
            runtime.item_files.record(
                ItemFile(
                    None,
                    LibraryTarget("movie", key),
                    "default",
                    f"/{key}/file.mkv",
                    "hdtv-720p",
                    Revision(),
                    release_title=f"{key}.720p.HDTV",
                )
            )

        dune_ranked = client.get(
            "/api/v1/library",
            headers=HEADERS,
            params={"cutoff_unmet": True, "query": "dune"},
        ).json()
        assert [row["title"] for row in dune_ranked["items"]] == [
            "Dune",
            "Dune: Part Two",
            "Jodorowsky's Dune",
        ]

        dune_by_year = client.get(
            "/api/v1/library",
            headers=HEADERS,
            params={"cutoff_unmet": True, "query": "dune", "sort": "year", "descending": True},
        ).json()
        assert [row["title"] for row in dune_by_year["items"]] == [
            "Dune: Part Two",
            "Dune",
            "Jodorowsky's Dune",
        ]

        for q, expected in (
            ("spiderman", ["Spider-Man"]),
            ("interstelar", ["Interstellar"]),
        ):
            res = client.get(
                "/api/v1/library",
                headers=HEADERS,
                params={"cutoff_unmet": True, "query": q},
            ).json()
            assert [row["title"] for row in res["items"]] == expected
