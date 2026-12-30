"""Custom formats in and out as upstream documents, over the native API.

These exist because the alternative shipped once already: the translation was
written a second time in the browser, and two implementations of one mapping
that must agree forever will not. PLAN.md §Phase 3 puts the repair in the
native surface, so what is asserted here is the surface — the routes, the
report they answer with, and the ADR-0022 Decision 1 rule that a format which
lost a condition is stored switched off.

The behaviour that separates these routes from the compat write is the one
worth stating plainly: a document this host cannot fully express is translated
into a *report*, never into a refusal of every other document beside it.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from solarr.api.app import create_app

HEADERS = {"X-Api-Key": "api-secret"}

#: One document per expressible specification kind, as upstream writes them.
#: Radarr's source numbering is used because it is the bijective one; Sonarr's
#: deliberate two-ids-to-one case is pinned separately below.
EVERY_KIND: dict[str, Any] = {
    "name": "Everything",
    "includeCustomFormatWhenRenaming": True,
    "specifications": [
        {
            "name": "x265",
            "implementation": "ReleaseTitleSpecification",
            "negate": False,
            "required": True,
            "fields": [{"name": "value", "value": "x265"}],
        },
        {
            "name": "Not FraMeSToR",
            "implementation": "ReleaseGroupSpecification",
            "negate": True,
            "required": False,
            "fields": [{"name": "value", "value": "FraMeSToR"}],
        },
        {
            "name": "IMAX",
            "implementation": "EditionSpecification",
            "fields": [{"name": "value", "value": "IMAX"}],
        },
        {
            "name": "English",
            "implementation": "LanguageSpecification",
            "fields": [{"name": "value", "value": 1}],
        },
        {
            "name": "1080p",
            "implementation": "ResolutionSpecification",
            "fields": [{"name": "value", "value": 1080}],
        },
        {
            "name": "Bluray",
            "implementation": "SourceSpecification",
            "fields": [{"name": "value", "value": 8}],
        },
        {
            "name": "Remux",
            "implementation": "QualityModifierSpecification",
            "fields": [{"name": "value", "value": 5}],
        },
        {
            "name": "Size",
            "implementation": "SizeSpecification",
            "fields": [{"name": "min", "value": 2.0}, {"name": "max", "value": 10.0}],
        },
    ],
}


def test_a_translation_writes_nothing_and_says_what_would_happen(tmp_path: Path) -> None:
    """The preview a person backs out of, which storing-as-you-go destroys.

    This is the whole reason translating is a route of its own. A reader handed
    a guide wants to know what it will cost them before it costs them, and a
    route that has already written by the time it reports has spent the
    decision it was supposed to inform.

    The conditions come back in the shape the ordinary per-format write
    accepts, so a caller stores exactly what it previewed rather than
    re-sending the document and trusting it to translate the same way twice.
    """

    app = create_app(tmp_path / "library.db", "api-secret")
    document: dict[str, Any] = {
        "name": "Mixed",
        "specifications": [
            {
                "name": "x265",
                "implementation": "ReleaseTitleSpecification",
                "negate": True,
                "required": True,
                "fields": [{"name": "value", "value": "x265"}],
            },
            {
                "name": "Freeleech",
                "implementation": "IndexerFlagSpecification",
                "fields": [{"name": "value", "value": 1}],
            },
        ],
    }

    with TestClient(app) as client:
        preview = client.post(
            "/api/v1/custom-formats/translate",
            headers=HEADERS,
            json={"surface": "radarr", "documents": [document]},
        )
        after = client.get("/api/v1/custom-formats", headers=HEADERS)
        # What the preview said it would become, stored through the ordinary
        # per-format route rather than through the document again.
        row = preview.json()["formats"][0]
        written = client.post(
            "/api/v1/custom-formats",
            headers=HEADERS,
            json={
                "key": row["key"],
                "name": row["name"],
                "specifications": row["specifications"],
                "enabled": row["enabled"],
                "include_when_renaming": row["include_when_renaming"],
            },
        )
        stored = client.get("/api/v1/custom-formats/mixed", headers=HEADERS)

    assert preview.status_code == 200
    # Nothing was written by the preview itself.
    assert after.json() == []
    assert row["name"] == "Mixed"
    assert row["key"] == "mixed"
    assert row["conflict"] is False
    # It would arrive switched off, and the preview says so before the fact.
    assert row["enabled"] is False
    assert row["losses"] == [
        {"implementation": "IndexerFlagSpecification", "reason": "unknown-implementation"}
    ]
    # The native shape, flags and all, ready to hand to the write.
    assert row["specifications"] == [
        {
            "kind": "release-title",
            "parameters": {"pattern": "x265"},
            "negate": True,
            "required": True,
            "label": "x265",
        }
    ]
    assert written.status_code == 201
    assert stored.json()["enabled"] is False
    assert stored.json()["specifications"] == row["specifications"]


def test_a_translation_says_which_names_are_already_taken(tmp_path: Path) -> None:
    """A conflict is a fact the preview shows, not a failure it reports.

    The caller decides what an occupied key means — replace, rename, skip — and
    nothing in the document can tell a re-imported guide apart from a name two
    applications happen to share. So the preview states it and stops there.
    """

    app = create_app(tmp_path / "library.db", "api-secret")
    document: dict[str, Any] = {
        "name": "Taken",
        "specifications": [
            {
                "name": "x265",
                "implementation": "ReleaseTitleSpecification",
                "fields": [{"name": "value", "value": "x265"}],
            }
        ],
    }

    with TestClient(app) as client:
        fresh = client.post(
            "/api/v1/custom-formats/translate",
            headers=HEADERS,
            json={"surface": "radarr", "documents": [document]},
        )
        client.post(
            "/api/v1/custom-formats/import",
            headers=HEADERS,
            json={"surface": "radarr", "documents": [document]},
        )
        again = client.post(
            "/api/v1/custom-formats/translate",
            headers=HEADERS,
            json={"surface": "radarr", "documents": [document]},
        )

    assert fresh.json()["formats"][0]["conflict"] is False
    assert again.json()["formats"][0]["conflict"] is True
    # Still fully translatable — the conflict is about the name, not the
    # conditions, so it stays enabled and loses nothing.
    assert again.json()["formats"][0]["enabled"] is True
    assert again.json()["formats"][0]["losses"] == []


def test_a_file_that_collides_with_itself_is_previewed_as_it_will_be_stored(
    tmp_path: Path,
) -> None:
    """Two documents slugging to one key: the preview must say so, as the write will.

    A file listing one name twice is a real thing to hand a route that accepts
    an array, and the two halves of it are not the same document — the second
    is a conflict by the time the first has been written. A preview that
    snapshots the library once and never grows it reports both as free, then
    the write refuses the second, and the reader is told two different answers
    to one question.

    The preview grows its own set exactly where the write grows its own, and
    only for documents that would actually be stored: one that expresses
    nothing is never written, so it never occupies the key it would have taken.
    """

    app = create_app(tmp_path / "library.db", "api-secret")

    def document(name: str, pattern: str) -> dict[str, Any]:
        return {
            "name": name,
            "specifications": [
                {
                    "name": "pattern",
                    "implementation": "ReleaseTitleSpecification",
                    "fields": [{"name": "value", "value": pattern}],
                }
            ],
        }

    # Two spellings of one name slug to one key, which is how this arrives in
    # practice rather than as a literal duplicate.
    documents: list[dict[str, Any]] = [
        document("Anime Dual Audio", "first"),
        document("anime dual audio", "second"),
    ]

    with TestClient(app) as client:
        preview = client.post(
            "/api/v1/custom-formats/translate",
            headers=HEADERS,
            json={"surface": "radarr", "documents": documents},
        )
        imported = client.post(
            "/api/v1/custom-formats/import",
            headers=HEADERS,
            json={"surface": "radarr", "documents": documents},
        )

    projected = preview.json()["formats"]
    assert [row["key"] for row in projected] == ["anime-dual-audio", "anime-dual-audio"]
    # The first is free; the second collides with the first, not with the
    # library as it stood before the batch began.
    assert [row["conflict"] for row in projected] == [False, True]
    # And that is exactly what the write does with the same file.
    actual = imported.json()["formats"]
    assert [row["stored"] for row in actual] == [True, False]
    assert actual[1]["refusal"] == "already-stored"
    assert [row["conflict"] for row in projected] == [
        row["replaced"] or not row["stored"] for row in actual
    ]


def test_a_document_that_expresses_nothing_does_not_reserve_its_key(
    tmp_path: Path,
) -> None:
    """Only a document that would be stored occupies the key it would take.

    A format with no expressible condition is never written, so a later
    document sharing its name is not colliding with anything. Growing the
    preview's set unconditionally would invent a conflict the write never has.
    """

    app = create_app(tmp_path / "library.db", "api-secret")
    documents: list[dict[str, Any]] = [
        {
            "name": "Shared Name",
            "specifications": [
                {
                    "name": "Freeleech",
                    "implementation": "IndexerFlagSpecification",
                    "fields": [{"name": "value", "value": 1}],
                }
            ],
        },
        {
            "name": "Shared Name",
            "specifications": [
                {
                    "name": "pattern",
                    "implementation": "ReleaseTitleSpecification",
                    "fields": [{"name": "value", "value": "x265"}],
                }
            ],
        },
    ]

    with TestClient(app) as client:
        preview = client.post(
            "/api/v1/custom-formats/translate",
            headers=HEADERS,
            json={"surface": "radarr", "documents": documents},
        )
        imported = client.post(
            "/api/v1/custom-formats/import",
            headers=HEADERS,
            json={"surface": "radarr", "documents": documents},
        )

    projected = preview.json()["formats"]
    assert [row["conflict"] for row in projected] == [False, False]
    actual = imported.json()["formats"]
    assert actual[0]["refusal"] == "nothing-expressible"
    # The second is stored, because nothing ever occupied the name.
    assert actual[1]["stored"] is True


def test_the_preview_and_the_import_cannot_disagree(tmp_path: Path) -> None:
    """One translation behind both routes, asserted rather than assumed.

    The combined import is the preview plus a write. If they were two readings
    of a document they would drift, and the drift would only ever show up in
    someone's library — so the two answers are compared here directly.
    """

    app = create_app(tmp_path / "library.db", "api-secret")

    with TestClient(app) as client:
        preview = client.post(
            "/api/v1/custom-formats/translate",
            headers=HEADERS,
            json={"surface": "radarr", "documents": [EVERY_KIND]},
        )
        imported = client.post(
            "/api/v1/custom-formats/import",
            headers=HEADERS,
            json={"surface": "radarr", "documents": [EVERY_KIND]},
        )
        stored = client.get("/api/v1/custom-formats/everything", headers=HEADERS)

    projected = preview.json()["formats"][0]
    actual = imported.json()["formats"][0]
    assert actual["key"] == projected["key"]
    assert actual["enabled"] == projected["enabled"]
    assert actual["losses"] == projected["losses"]
    assert actual["specifications"] == len(projected["specifications"])
    # And what landed is what the preview showed, condition for condition.
    assert stored.json()["specifications"] == projected["specifications"]


def test_a_nameless_document_is_refused_by_its_own_token(tmp_path: Path) -> None:
    """A document with no name has no key, so there is nothing to store it as."""

    app = create_app(tmp_path / "library.db", "api-secret")

    with TestClient(app) as client:
        imported = client.post(
            "/api/v1/custom-formats/import",
            headers=HEADERS,
            json={"surface": "radarr", "documents": [{"specifications": []}]},
        )

    row = imported.json()["formats"][0]
    assert imported.json()["stored"] == 0
    assert row["refusal"] == "nameless"
    assert row["key"] == ""


def test_a_document_stores_what_it_can_and_names_what_it_cannot(tmp_path: Path) -> None:
    """A partly expressible format is imported, reported, and left switched off.

    This is ADR-0022 Decision 1 as a route. What survives the translation is a
    weaker test than the one its author wrote — it no longer excludes what the
    dropped condition excluded — so storing it enabled would silently score the
    library with something nobody asked for. It is stored, it is named, and it
    is off.
    """

    app = create_app(tmp_path / "library.db", "api-secret")
    document: dict[str, Any] = {
        "name": "Mixed",
        "specifications": [
            {
                "name": "x265",
                "implementation": "ReleaseTitleSpecification",
                "fields": [{"name": "value", "value": "x265"}],
            },
            # No concept of an indexer flag here, and none is invented.
            {
                "name": "Freeleech",
                "implementation": "IndexerFlagSpecification",
                "fields": [{"name": "value", "value": 1}],
            },
            # A language id the parser has no language for.
            {
                "name": "Klingon",
                "implementation": "LanguageSpecification",
                "fields": [{"name": "value", "value": 9999}],
            },
        ],
    }

    with TestClient(app) as client:
        imported = client.post(
            "/api/v1/custom-formats/import",
            headers=HEADERS,
            json={"surface": "radarr", "documents": [document]},
        )
        stored = client.get("/api/v1/custom-formats/mixed", headers=HEADERS)

    assert imported.status_code == 200
    report = imported.json()
    assert (report["stored"], report["refused"], report["disabled"]) == (1, 0, 1)
    row = report["formats"][0]
    assert row["name"] == "Mixed"
    assert row["key"] == "mixed"
    assert row["stored"] is True
    assert row["specifications"] == 1
    # The two failures are different facts and stay apart: one has no
    # counterpart at all, the other has one and named a value we cannot map.
    # Tokens, never sentences — the browser renders these in its own language.
    assert row["losses"] == [
        {"implementation": "IndexerFlagSpecification", "reason": "unknown-implementation"},
        {"implementation": "LanguageSpecification", "reason": "unmappable-value"},
    ]
    # Stored disabled, because it lost a condition (ADR-0022 Decision 1).
    assert row["enabled"] is False
    assert stored.json()["enabled"] is False
    assert [item["kind"] for item in stored.json()["specifications"]] == ["release-title"]


def test_one_unexpressible_condition_does_not_refuse_the_whole_guide(tmp_path: Path) -> None:
    """Thirty-nine formats and a report, not zero formats and an error.

    The compat write path refuses a document it cannot fully express, and it is
    right to — a client posting one format is about to record the ``201`` as
    agreement with what it sent. A person importing a forty-format guide is in
    the opposite situation, and refusing all forty over one condition is the
    behaviour ADR-0022 Decision 1 exists to rule out.
    """

    app = create_app(tmp_path / "library.db", "api-secret")
    documents: list[dict[str, Any]] = [
        {
            "name": f"Format {index:02d}",
            "specifications": [
                {
                    "name": "pattern",
                    "implementation": "ReleaseTitleSpecification",
                    "fields": [{"name": "value", "value": f"pattern-{index}"}],
                }
            ],
        }
        for index in range(39)
    ]
    documents.append(
        {
            "name": "Freeleech Only",
            "specifications": [
                {
                    "name": "Freeleech",
                    "implementation": "IndexerFlagSpecification",
                    "fields": [{"name": "value", "value": 1}],
                }
            ],
        }
    )

    with TestClient(app) as client:
        imported = client.post(
            "/api/v1/custom-formats/import",
            headers=HEADERS,
            json={"surface": "radarr", "documents": documents},
        )
        listed = client.get("/api/v1/custom-formats", headers=HEADERS)

    assert imported.status_code == 200
    report = imported.json()
    assert (report["stored"], report["refused"]) == (39, 1)
    # Nothing was lost from the thirty-nine, so none of them is switched off.
    assert report["disabled"] == 0
    assert len(listed.json()) == 39
    refused = report["formats"][-1]
    assert refused["name"] == "Freeleech Only"
    assert refused["stored"] is False
    assert refused["refusal"] == "nothing-expressible"
    assert refused["losses"] == [
        {"implementation": "IndexerFlagSpecification", "reason": "unknown-implementation"}
    ]


def test_a_format_survives_a_round_trip_through_the_document(tmp_path: Path) -> None:
    """Export then import returns the same eight conditions, values and flags.

    All eight expressible kinds in one format, so a mapping that drifts in
    either direction fails here rather than in someone's library. ``negate``
    and ``required`` travel too: they are the difference between a preference
    and a veto.
    """

    app = create_app(tmp_path / "library.db", "api-secret")

    with TestClient(app) as client:
        first = client.post(
            "/api/v1/custom-formats/import",
            headers=HEADERS,
            json={"surface": "radarr", "documents": [EVERY_KIND]},
        )
        original = client.get("/api/v1/custom-formats/everything", headers=HEADERS)
        exported = client.post(
            "/api/v1/custom-formats/export",
            headers=HEADERS,
            json={"surface": "radarr", "keys": ["everything"]},
        )
        document = exported.json()["formats"][0]["document"]
        client.delete("/api/v1/custom-formats/everything", headers=HEADERS)
        again = client.post(
            "/api/v1/custom-formats/import",
            headers=HEADERS,
            json={"surface": "radarr", "documents": [document]},
        )
        restored = client.get("/api/v1/custom-formats/everything", headers=HEADERS)

    assert first.json()["formats"][0]["specifications"] == 8
    # Nothing was lost in either direction, so nothing is switched off and no
    # note is reported anywhere along the way.
    assert first.json()["disabled"] == 0
    assert exported.json()["formats"][0]["losses"] == []
    assert again.json()["formats"][0]["losses"] == []
    assert again.json()["disabled"] == 0
    assert restored.json()["specifications"] == original.json()["specifications"]
    assert restored.json()["enabled"] is True
    assert [item["kind"] for item in restored.json()["specifications"]] == [
        "release-title",
        "release-group",
        "edition",
        "language",
        "resolution",
        "source",
        "quality-modifier",
        "size",
    ]
    # The two flags that make a condition a veto rather than a preference.
    assert restored.json()["specifications"][0]["required"] is True
    assert restored.json()["specifications"][1]["negate"] is True


def test_a_stored_value_this_surface_cannot_number_is_named_not_dropped(
    tmp_path: Path,
) -> None:
    """An export says what it had to leave out, rather than shipping a lie.

    The parser knows languages upstream does not number. Writing that condition
    with no value would make the document say "matches everything", which is
    the opposite of what the stored condition says, so it is left out and named
    instead — and the rest of the format still exports.
    """

    app = create_app(tmp_path / "library.db", "api-secret")

    with TestClient(app) as client:
        created = client.post(
            "/api/v1/custom-formats",
            headers=HEADERS,
            json={
                "key": "unnumbered",
                "name": "Unnumbered",
                "specifications": [
                    {"kind": "release-title", "parameters": {"pattern": "x265"}},
                    {"kind": "language", "parameters": {"language": "latvian"}},
                ],
            },
        )
        exported = client.post(
            "/api/v1/custom-formats/export",
            headers=HEADERS,
            json={"surface": "radarr", "keys": ["unnumbered"]},
        )

    assert created.status_code == 201
    row = exported.json()["formats"][0]
    # The export-side loss is its own token: the condition is expressible here
    # and simply has no id on the application being written for.
    assert row["losses"] == [
        {"implementation": "LanguageSpecification", "reason": "unnumbered-value"}
    ]
    assert [item["implementation"] for item in row["document"]["specifications"]] == [
        "ReleaseTitleSpecification"
    ]


def test_the_surface_is_required_and_decides_what_a_source_id_means(tmp_path: Path) -> None:
    """The same document read against the two applications is two formats.

    Sonarr and Radarr number their sources differently — id 6 is television to
    one and Bluray to the other — so a surface is demanded rather than
    defaulted. A document translated against the wrong one is wrong in a way
    nothing downstream can detect, which is why it is not a guess this host
    is willing to make.
    """

    app = create_app(tmp_path / "library.db", "api-secret")
    document: dict[str, Any] = {
        "name": "Source Six",
        "specifications": [
            {
                "name": "Source",
                "implementation": "SourceSpecification",
                "fields": [{"name": "value", "value": 6}],
            }
        ],
    }

    with TestClient(app) as client:
        radarr = client.post(
            "/api/v1/custom-formats/import",
            headers=HEADERS,
            json={"surface": "radarr", "documents": [document]},
        )
        stored_radarr = client.get("/api/v1/custom-formats/source-six", headers=HEADERS)
        sonarr = client.post(
            "/api/v1/custom-formats/import",
            headers=HEADERS,
            json={"surface": "sonarr", "documents": [document]},
        )
        unknown = client.post(
            "/api/v1/custom-formats/import",
            headers=HEADERS,
            json={"surface": "plex", "documents": [document]},
        )

    # Id 6 is television to Radarr and Bluray to Sonarr. Same document, same
    # field, two different stored conditions.
    assert stored_radarr.json()["specifications"][0]["parameters"]["source"] == "tv"
    assert radarr.json()["formats"][0]["key"] == "source-six"
    assert radarr.json()["stored"] == 1
    with TestClient(create_app(tmp_path / "second.db", "api-secret")) as other:
        assert (
            other.post(
                "/api/v1/custom-formats/import",
                headers=HEADERS,
                json={"surface": "sonarr", "documents": [document]},
            ).status_code
            == 200
        )
        sonarr_stored = other.get("/api/v1/custom-formats/source-six", headers=HEADERS)
    assert sonarr_stored.json()["specifications"][0]["parameters"]["source"] == "bluray"
    # Into the same library the second one is a name collision, not a second
    # format: nothing in the document says which of the two it is.
    assert sonarr.json()["stored"] == 0
    assert sonarr.json()["formats"][0]["refusal"] == "already-stored"
    # A surface this host does not emulate is refused outright.
    assert unknown.status_code == 422


def test_an_existing_key_is_refused_unless_the_caller_asks_to_replace(tmp_path: Path) -> None:
    """Re-importing a guide does not quietly overwrite an edited format.

    A person who tuned a format by hand and then re-imported the guide it came
    from should be told, not silently reverted. Replacing is available and has
    to be asked for.
    """

    app = create_app(tmp_path / "library.db", "api-secret")
    document: dict[str, Any] = {
        "name": "Repeated",
        "specifications": [
            {
                "name": "pattern",
                "implementation": "ReleaseTitleSpecification",
                "fields": [{"name": "value", "value": "first"}],
            }
        ],
    }
    edited: dict[str, Any] = {
        **document,
        "specifications": [
            {
                "name": "pattern",
                "implementation": "ReleaseTitleSpecification",
                "fields": [{"name": "value", "value": "second"}],
            }
        ],
    }

    with TestClient(app) as client:
        client.post(
            "/api/v1/custom-formats/import",
            headers=HEADERS,
            json={"surface": "radarr", "documents": [document]},
        )
        refused = client.post(
            "/api/v1/custom-formats/import",
            headers=HEADERS,
            json={"surface": "radarr", "documents": [edited]},
        )
        untouched = client.get("/api/v1/custom-formats/repeated", headers=HEADERS)
        replaced = client.post(
            "/api/v1/custom-formats/import",
            headers=HEADERS,
            json={"surface": "radarr", "documents": [edited], "replace": True},
        )
        overwritten = client.get("/api/v1/custom-formats/repeated", headers=HEADERS)

    assert refused.json()["stored"] == 0
    assert refused.json()["formats"][0]["refusal"] == "already-stored"
    assert refused.json()["formats"][0]["key"] == "repeated"
    assert untouched.json()["specifications"][0]["parameters"]["pattern"] == "first"
    assert replaced.json()["formats"][0]["replaced"] is True
    assert overwritten.json()["specifications"][0]["parameters"]["pattern"] == "second"


def test_a_guide_document_may_carry_its_fields_as_a_bare_value_bag(tmp_path: Path) -> None:
    """Both serializations upstream produces are real inputs.

    Its own API and database emit a list of ``{name, value}`` objects; many
    published guide documents carry the values directly instead. Neither is
    more correct, and a file is not worth refusing over which one it chose.
    """

    app = create_app(tmp_path / "library.db", "api-secret")

    with TestClient(app) as client:
        imported = client.post(
            "/api/v1/custom-formats/import",
            headers=HEADERS,
            json={
                "surface": "radarr",
                "documents": [
                    {
                        "name": "Bare Fields",
                        "specifications": [
                            {
                                "name": "x265",
                                "implementation": "ReleaseTitleSpecification",
                                "fields": {"value": "x265"},
                            }
                        ],
                    }
                ],
            },
        )
        stored = client.get("/api/v1/custom-formats/bare-fields", headers=HEADERS)

    assert imported.json()["stored"] == 1
    assert stored.json()["specifications"][0]["parameters"]["pattern"] == "x265"


def test_a_document_lands_on_the_stored_format_of_its_name_whatever_its_key(
    tmp_path: Path,
) -> None:
    """A name is what a document and a stored format share, not a derived key.

    A format stored under a key its name no longer slugs to (an explicit key,
    or one derived before accents were transliterated) is still the format a
    document of that name describes. Previewed as new, its per-format write
    would be refused for repeating a name the library already has.
    """

    app = create_app(tmp_path / "library.db", "api-secret")
    title = {
        "name": "x265",
        "implementation": "ReleaseTitleSpecification",
        "fields": [{"name": "value", "value": "x265"}],
    }
    old = [{"kind": "release-title", "parameters": {"pattern": "old"}}]
    with TestClient(app) as client:
        created = client.post(
            "/api/v1/custom-formats",
            headers=HEADERS,
            json={"key": "s-rie", "name": "Série", "specifications": old},
        )
        assert created.status_code == 201
        documents = [
            {"name": " SÉRIE ", "specifications": [title]},
            {"name": "Ångström", "specifications": [title]},
        ]
        preview = client.post(
            "/api/v1/custom-formats/translate",
            headers=HEADERS,
            json={"surface": "radarr", "documents": documents},
        ).json()["formats"]
        imported = client.post(
            "/api/v1/custom-formats/import",
            headers=HEADERS,
            json={"surface": "radarr", "documents": documents, "replace": True},
        ).json()["formats"]
        stored = client.get("/api/v1/custom-formats", headers=HEADERS).json()

    assert [(item["key"], item["conflict"]) for item in preview] == [
        ("s-rie", True),
        ("angstrom", False),
    ]
    assert [(item["key"], item["replaced"]) for item in imported] == [
        ("s-rie", True),
        ("angstrom", False),
    ]
    assert [item["key"] for item in stored] == ["s-rie", "angstrom"]
    assert stored[0]["specifications"][0]["parameters"] == {"pattern": "x265"}
