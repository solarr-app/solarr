"""Per-account interface preferences (ADR-0062)."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from solarr.accounts.preferences import (
    LIBRARY_LAYOUTS,
    InterfacePreferences,
    InterfacePreferenceService,
    LibraryLayout,
    LibraryPageView,
    LibraryViewOptions,
    PageViews,
    QueuePageView,
    merge_patch,
)
from solarr.api.app import create_app
from solarr.host import WriteCoordinator
from solarr.storage.database import create_library_engine, migrate
from solarr.storage.preferences import InterfacePreferenceStore

KEY = "api-secret"
ORIGIN = {"Origin": "http://testserver"}
PASSWORD = "correct horse"
COOKIE = "solarr_session"
PATH = "/api/v1/session/preferences"
#: Every layout's view options at their built-in defaults.
NO_VIEWS: dict[str, Any] = {
    "table": {"columns": None},
    "list": {"facts": None},
    "poster": {"facts": None, "size": None},
}
#: Every page's remembered view, none remembered (ADR-0068).
NO_PAGES: dict[str, Any] = {
    "library": {
        "sort": None,
        "descending": None,
        "kind": None,
        "monitored": None,
        "missing_only": None,
        "cutoff_unmet": None,
    },
    "calendar": {"view": None, "kind": None, "monitored": None, "days": None},
    "queue": {"state": None, "page_size": None},
    "history": {"event": None, "page_size": None},
    "blocklist": {"page_size": None},
    "wanted": {"kind": None, "missing_only": None, "cutoff_unmet": None, "page_size": None},
    "cleanup": {
        "preset": None,
        "status": None,
        "sort": None,
        "direction": None,
        "page_size": None,
    },
    "add": {"kinds": {}},
    "requests": {"kinds": None},
}
NO_SHELL: dict[str, Any] = {"start_page": None}
NO_DISPLAY: dict[str, Any] = {
    "first_day_of_week": None,
    "date_style": None,
    "long_date_style": None,
    "hour_cycle": None,
    "relative_dates": None,
}
UNSET = {
    "version": 2,
    "library": {"default_layout": None, "views": NO_VIEWS, "views_by_kind": {}},
    "notices": {"muted": list[str]()},
    "pages": NO_PAGES,
    "shell": NO_SHELL,
    "display": NO_DISPLAY,
}


@pytest.fixture
def database(tmp_path: Path) -> Path:
    return tmp_path / "library.db"


@pytest.fixture
def client(database: Path) -> Iterator[TestClient]:
    with TestClient(create_app(database, KEY)) as client:
        created = client.post(
            "/api/v1/users",
            headers={"X-Api-Key": KEY},
            json={"username": "admin", "password": PASSWORD, "role": "admin"},
        )
        assert created.status_code == 201, created.text
        client.cookies.clear()
        yield client


def _add_user(client: TestClient, username: str, role: str) -> int:
    created = client.post(
        "/api/v1/users",
        headers={"X-Api-Key": KEY},
        json={"username": username, "password": PASSWORD, "role": role},
    )
    assert created.status_code == 201, created.text
    return created.json()["id"]


def _sign_in(client: TestClient, username: str) -> dict[str, str]:
    client.cookies.clear()
    response = client.post("/api/v1/session", json={"username": username, "password": PASSWORD})
    assert response.status_code == 200, response.text
    token = client.cookies.get(COOKIE)
    assert token
    client.cookies.clear()
    return {**ORIGIN, "Cookie": f"{COOKIE}={token}"}


def _layout(layout: str | None) -> dict[str, Any]:
    return {"version": 2, "library": {"default_layout": layout}}


def _document(layout: str | None, **views: dict[str, Any]) -> dict[str, Any]:
    """The whole answered document: ``layout`` plus the given layouts' options."""

    return {
        "version": 2,
        "library": {
            "default_layout": layout,
            "views": {**NO_VIEWS, **views},
            "views_by_kind": {},
        },
        "notices": {"muted": []},
        "pages": NO_PAGES,
        "shell": NO_SHELL,
        "display": NO_DISPLAY,
    }


def test_a_new_account_has_no_saved_layout_and_its_session_says_so(client: TestClient) -> None:
    viewer = _sign_in(client, "admin")

    assert client.get(PATH, headers=viewer).json() == UNSET
    assert client.get("/api/v1/session", headers=viewer).json()["preferences"] == UNSET


def test_any_role_saves_its_own_default_and_reads_it_back_with_the_session(
    client: TestClient,
) -> None:
    _add_user(client, "dora", "viewer")
    viewer = _sign_in(client, "dora")

    saved = client.patch(PATH, headers=viewer, json=_layout("table"))

    assert saved.status_code == 200, saved.text
    assert saved.json() == _document("table")
    assert client.get(PATH, headers=viewer).json() == _document("table")
    assert client.get("/api/v1/session", headers=viewer).json()["preferences"] == _document("table")
    # A new sign-in on another browser starts from the same saved default.
    assert client.get("/api/v1/session", headers=_sign_in(client, "dora")).json()[
        "preferences"
    ] == _document("table")

    cleared = client.patch(PATH, headers=viewer, json=_layout(None))
    assert cleared.json() == UNSET


def test_one_account_cannot_read_or_change_another_accounts_preferences(
    client: TestClient,
) -> None:
    _add_user(client, "alice", "editor")
    _add_user(client, "bob", "viewer")
    alice = _sign_in(client, "alice")
    bob = _sign_in(client, "bob")

    assert client.patch(PATH, headers=alice, json=_layout("list")).status_code == 200
    assert client.patch(PATH, headers=bob, json=_layout("poster")).status_code == 200

    assert client.get(PATH, headers=alice).json() == _document("list")
    assert client.get(PATH, headers=bob).json() == _document("poster")
    # The document is addressed only through the caller's own session: there is
    # no route that names an account, so naming one reaches nothing.
    assert client.get(f"{PATH}/1", headers=bob).status_code in {404, 405}


def test_preferences_belong_to_accounts_so_the_api_key_and_signed_out_are_refused(
    client: TestClient,
) -> None:
    by_key = {"X-Api-Key": KEY}

    assert client.get(PATH, headers=by_key).status_code == 403
    assert client.patch(PATH, headers=by_key, json=_layout("table")).status_code == 403
    assert client.get("/api/v1/session", headers=by_key).json()["preferences"] is None
    assert client.get(PATH).status_code == 401
    assert client.patch(PATH, headers=ORIGIN, json=_layout("table")).status_code == 401


def test_a_cookie_write_from_another_origin_is_refused(client: TestClient) -> None:
    admin = _sign_in(client, "admin")

    foreign = {**admin, "Origin": "http://elsewhere"}

    assert client.patch(PATH, headers=foreign, json=_layout("table")).status_code == 403
    assert client.get(PATH, headers=admin).json() == UNSET


@pytest.mark.parametrize(
    "body",
    [
        {"version": 2, "library": {"default_layout": "grid"}},
        {"version": 2, "library": {"default_layout": "table", "columns": ["year"]}},
        {"version": 2, "library": {"default_layout": "table"}, "theme": "dark"},
        {"version": 1, "library": {"default_layout": "table"}},
        {"version": 3, "library": {"default_layout": "table"}},
        {"library": "table"},
        [],
        # Failures always show: they are not a notice one can mute.
        {"notices": {"muted": ["failed"]}},
        {"notices": {"muted": ["grabbed"], "sound": True}},
    ],
    ids=[
        "unknown-layout",
        "unknown-library-key",
        "unknown-section",
        "old-version",
        "future-version",
        "section-not-an-object",
        "not-a-document",
        "unmutable-failure",
        "unknown-notices-key",
    ],
)
def test_a_document_with_an_unknown_key_or_value_is_refused_and_nothing_changes(
    client: TestClient, body: object
) -> None:
    admin = _sign_in(client, "admin")
    assert client.patch(PATH, headers=admin, json=_layout("list")).status_code == 200

    refused = client.patch(PATH, headers=admin, json=body)

    assert refused.status_code == 422, refused.text
    assert client.get(PATH, headers=admin).json() == _document("list")


def test_removing_an_account_removes_its_preferences(client: TestClient, database: Path) -> None:
    dora = _add_user(client, "dora", "viewer")
    assert (
        client.patch(PATH, headers=_sign_in(client, "dora"), json=_layout("table")).status_code
        == 200
    )

    removed = client.delete(f"/api/v1/users/{dora}", headers={"X-Api-Key": KEY})

    assert removed.status_code == 200, removed.text
    with sqlite3.connect(database) as connection:
        rows = connection.execute("SELECT user_id FROM user_interface_preferences").fetchall()
    assert rows == []


# --- the stored document -------------------------------------------------------


@pytest.fixture
def stored(tmp_path: Path) -> tuple[InterfacePreferenceService, Path]:
    database = tmp_path / "prefs.db"
    migrate(database)
    with sqlite3.connect(database) as connection:
        connection.execute(
            "INSERT INTO users (id, username, username_key, password_hash, role, created_at,"
            " updated_at) VALUES (7, 'dora', 'dora', 'x', 'viewer', '2026-10-11', '2026-10-11')"
        )
    store = InterfacePreferenceStore(create_library_engine(database))
    return InterfacePreferenceService(store, WriteCoordinator()), database


def _known(document: object) -> InterfacePreferences:
    """A validator for the service tests: the merged layout, as stored."""

    assert isinstance(document, dict)
    fields: dict[str, object] = document
    library = fields.get("library", {})
    assert isinstance(library, dict)
    entries: dict[str, object] = library
    wanted = entries.get("default_layout")
    layout: LibraryLayout | None = next(
        (known for known in LIBRARY_LAYOUTS if known == wanted), None
    )
    assert layout == wanted
    return InterfacePreferences(library_layout=layout)


def _write_raw(database: Path, document: str) -> None:
    with sqlite3.connect(database) as connection:
        connection.execute(
            "INSERT OR REPLACE INTO user_interface_preferences (user_id, document, updated_at)"
            " VALUES (7, ?, '2026-10-11')",
            (document,),
        )


def test_the_document_is_stored_versioned_with_known_keys_only(
    stored: tuple[InterfacePreferenceService, Path],
) -> None:
    service, database = stored

    service.patch(7, {"library": {"default_layout": "poster"}}, _known)

    with sqlite3.connect(database) as connection:
        (document,) = connection.execute(
            "SELECT document FROM user_interface_preferences WHERE user_id = 7"
        ).fetchone()
    assert document == (
        '{"display":{"date_style":null,"first_day_of_week":null,"hour_cycle":null,'
        '"long_date_style":null,"relative_dates":null},'
        '"library":{"default_layout":"poster","views":{"list":{"facts":null},'
        '"poster":{"facts":null,"size":null},"table":{"columns":null}},"views_by_kind":{}},'
        '"notices":{"muted":[]},"pages":{"add":{"kinds":{}},"blocklist":{"page_size":null},'
        '"calendar":{"days":null,"kind":null,"monitored":null,"view":null},'
        '"cleanup":{"direction":null,"page_size":null,"preset":null,"sort":null,"status":null},'
        '"history":{"event":null,"page_size":null},"library":{"cutoff_unmet":null,'
        '"descending":null,"kind":null,"missing_only":null,"monitored":null,"sort":null},'
        '"queue":{"page_size":null,"state":null},'
        '"requests":{"kinds":null},'
        '"wanted":{"cutoff_unmet":null,"kind":null,"missing_only":null,"page_size":null}},'
        '"shell":{"start_page":null},"version":2}'
    )


@pytest.mark.parametrize(
    ("document", "layout"),
    [
        ("not json", None),
        ("[]", None),
        ('{"version": 3, "library": {"default_layout": "table"}}', None),
        ('{"version": 2, "library": "table"}', None),
        ('{"version": 2, "library": {"default_layout": "grid"}}', None),
        # A key this version does not know is ignored; the known one still reads.
        ('{"version": 2, "library": {"default_layout": "list", "columns": []}, "x": 1}', "list"),
    ],
)
def test_an_unreadable_stored_document_reads_as_the_built_in_defaults(
    stored: tuple[InterfacePreferenceService, Path], document: str, layout: LibraryLayout | None
) -> None:
    service, database = stored
    _write_raw(database, document)

    assert service.get(7) == InterfacePreferences(library_layout=layout)


# --- merge-patch writes (RFC 7386) ----------------------------------------------


def test_a_patch_keeps_what_it_does_not_mention_and_null_resets_a_key(
    client: TestClient,
) -> None:
    admin = _sign_in(client, "admin")
    assert client.patch(PATH, headers=admin, json=_layout("table")).status_code == 200

    # An older client that knows only some keys sends only those; nothing it
    # leaves out is lost.
    for untouched in (dict[str, object](), {"version": 2}, {"library": dict[str, object]()}):
        kept = client.patch(PATH, headers=admin, json=untouched)
        assert kept.status_code == 200, kept.text
        assert kept.json() == _document("table")

    assert client.patch(PATH, headers=admin, json=_layout(None)).json() == UNSET
    assert client.patch(PATH, headers=admin, json=_layout("list")).status_code == 200
    assert client.patch(PATH, headers=admin, json={"library": None}).json() == UNSET
    assert client.get(PATH, headers=admin).json() == UNSET


def test_muted_notices_are_their_own_key_beside_the_library_default(
    client: TestClient,
) -> None:
    admin = _sign_in(client, "admin")
    assert client.patch(PATH, headers=admin, json=_layout("table")).status_code == 200

    muted = client.patch(PATH, headers=admin, json={"notices": {"muted": ["imported", "grabbed"]}})

    assert muted.status_code == 200, muted.text
    # Kept in the host's order, the library default untouched.
    assert muted.json() == {**_document("table"), "notices": {"muted": ["grabbed", "imported"]}}
    assert client.get("/api/v1/session", headers=admin).json()["preferences"] == muted.json()
    relaid = client.patch(PATH, headers=admin, json={"library": {"default_layout": "list"}})
    assert relaid.json()["notices"] == {"muted": ["grabbed", "imported"]}
    cleared = client.patch(PATH, headers=admin, json={"notices": None})
    assert cleared.json()["notices"] == {"muted": []}


def test_a_stored_muted_set_reads_only_the_notices_this_version_knows(
    stored: tuple[InterfacePreferenceService, Path],
) -> None:
    service, database = stored
    _write_raw(database, '{"version": 1, "notices": {"muted": ["failed", "imported", 3]}}')

    assert service.get(7) == InterfacePreferences(muted_notices=("imported",))


def test_merge_patch_keeps_other_keys_so_two_partial_patches_both_survive() -> None:
    # The document has one key today; later ones add siblings, and
    # each control patches only its own (ADR-0062).
    saved: object = {"version": 1, "library": {"default_layout": "table"}}

    saved = merge_patch(saved, {"library": {"views": {"table": {"columns": ["year"]}}}})
    saved = merge_patch(saved, {"notices": {"muted": ["grabbed"]}})
    saved = merge_patch(saved, {"library": {"default_layout": None}})

    assert saved == {
        "version": 1,
        "library": {"views": {"table": {"columns": ["year"]}}},
        "notices": {"muted": ["grabbed"]},
    }


def test_a_patch_that_validates_badly_after_merging_saves_nothing(
    stored: tuple[InterfacePreferenceService, Path],
) -> None:
    service, _ = stored
    service.patch(7, {"library": {"default_layout": "list"}}, _known)

    def refuse(_: object) -> InterfacePreferences:
        raise ValueError("not a document this version accepts")

    with pytest.raises(ValueError, match="not a document"):
        service.patch(7, {"library": {"default_layout": "table"}}, refuse)
    assert service.get(7) == InterfacePreferences(library_layout="list")


def test_saving_for_an_account_that_no_longer_exists_is_a_lookup_error(
    stored: tuple[InterfacePreferenceService, Path],
) -> None:
    service, _ = stored

    with pytest.raises(LookupError):
        service.patch(99, {"library": {"default_layout": "table"}}, _known)


# --- Library view options ---------------------------------------


def _views(**views: dict[str, Any]) -> dict[str, Any]:
    return {"library": {"views": views}}


def test_each_layouts_view_options_save_by_their_own_keys_and_read_back(
    client: TestClient,
) -> None:
    admin = _sign_in(client, "admin")
    assert client.patch(PATH, headers=admin, json=_layout("table")).status_code == 200

    columns = client.patch(
        PATH, headers=admin, json=_views(table={"columns": ["size", "year", "profile"]})
    )
    size = client.patch(PATH, headers=admin, json=_views(poster={"size": "large"}))
    facts = client.patch(PATH, headers=admin, json=_views(list={"facts": ["release", "rating"]}))
    poster_facts = client.patch(PATH, headers=admin, json=_views(poster={"facts": ["network"]}))

    assert columns.status_code == size.status_code == facts.status_code == 200
    # Each patch carried only its own keys; none removed another's choice.
    expected = _document(
        "table",
        table={"columns": ["size", "year", "profile"]},
        list={"facts": ["release", "rating"]},
        poster={"facts": ["network"], "size": "large"},
    )
    assert poster_facts.json() == expected
    assert client.get(PATH, headers=admin).json() == expected
    assert client.get("/api/v1/session", headers=admin).json()["preferences"] == expected
    # An empty list is a choice (show nothing more than the title); null resets.
    emptied = client.patch(PATH, headers=admin, json=_views(list={"facts": []}))
    assert emptied.json()["library"]["views"]["list"] == {"facts": []}
    reset = client.patch(PATH, headers=admin, json=_views(table={"columns": None}))
    assert reset.json()["library"]["views"]["table"] == {"columns": None}
    assert reset.json()["library"]["views"]["poster"] == {"facts": ["network"], "size": "large"}


@pytest.mark.parametrize(
    "body",
    [
        pytest.param(_views(table={"columns": ["colour"]}), id="unknown-field"),
        pytest.param(_views(table={"columns": ["title"]}), id="title-is-always-drawn"),
        pytest.param(_views(table={"columns": ["year", "year"]}), id="duplicate-field"),
        pytest.param(_views(table={"order": ["year"]}), id="unknown-table-key"),
        pytest.param(_views(poster={"size": "huge"}), id="unknown-size"),
        pytest.param(_views(grid={"facts": []}), id="unknown-layout"),
        pytest.param(_views(list={"facts": "year"}), id="facts-not-a-list"),
    ],
)
def test_view_options_with_an_unknown_key_or_value_are_refused(
    client: TestClient, body: object
) -> None:
    admin = _sign_in(client, "admin")
    saved = _views(table={"columns": ["year"]})
    assert client.patch(PATH, headers=admin, json=saved).status_code == 200

    refused = client.patch(PATH, headers=admin, json=body)

    assert refused.status_code == 422, refused.text
    assert client.get(PATH, headers=admin).json() == _document(None, table={"columns": ["year"]})


def test_stored_view_options_read_tolerantly_keeping_what_this_version_knows(
    stored: tuple[InterfacePreferenceService, Path],
) -> None:
    service, database = stored
    _write_raw(
        database,
        '{"version": 1, "library": {"views": {'
        '"table": {"columns": ["year", "colour", "year", "size"]},'
        '"list": {"facts": 3},'
        '"poster": {"facts": ["rating"], "size": "huge"}}}}',
    )

    views = service.get(7).library_views

    assert views == LibraryViewOptions(
        table_columns=("year", "size"), list_facts=None, poster_facts=("rating",)
    )


def test_a_stored_field_list_naming_only_unknown_fields_reads_as_unsaved(
    stored: tuple[InterfacePreferenceService, Path],
) -> None:
    service, database = stored
    # Written by a later version whose fields this one does not know: the
    # reader never chose an empty table, so the defaults apply. A saved empty
    # list is a choice and stays one.
    _write_raw(
        database,
        '{"version": 1, "library": {"views": {'
        '"table": {"columns": ["colour", "mood"]},'
        '"list": {"facts": []}}}}',
    )

    views = service.get(7).library_views

    assert views == LibraryViewOptions(table_columns=None, list_facts=())


def test_each_page_remembers_its_own_view_and_a_patch_keeps_the_other_pages(
    client: TestClient,
) -> None:
    """ADR-0068: a page's change patches only that page's section."""

    admin = _sign_in(client, "admin")
    library = {"sort": "size", "descending": True, "kind": "movie", "missing_only": True}
    first = client.patch(PATH, headers=admin, json={"pages": {"library": library}})
    assert first.status_code == 200, first.text
    calendar = client.patch(PATH, headers=admin, json={"pages": {"calendar": {"view": "month"}}})
    assert calendar.status_code == 200, calendar.text

    pages = client.get("/api/v1/session", headers=admin).json()["preferences"]["pages"]
    assert pages["library"] == {**NO_PAGES["library"], **library}
    assert pages["calendar"] == {**NO_PAGES["calendar"], "view": "month"}
    assert pages["queue"] == NO_PAGES["queue"]

    # A cleared filter is remembered as "no filter"; the rest of the page stays.
    cleared = client.patch(PATH, headers=admin, json={"pages": {"library": {"kind": None}}})
    assert cleared.json()["pages"]["library"] == {**NO_PAGES["library"], **library, "kind": None}


@pytest.mark.parametrize(
    "pages",
    [
        pytest.param({"library": {"sort": "nonsense"}}, id="unknown-sort"),
        pytest.param({"library": {"kind": "Movie Night"}}, id="not-a-host-word"),
        pytest.param({"calendar": {"view": "year"}}, id="unknown-view"),
        pytest.param({"cleanup": {"direction": "up"}}, id="unknown-direction"),
        pytest.param({"queue": {"state": "any", "page": 2}}, id="unknown-key"),
        pytest.param({"blocklist": {"target": "x"}}, id="unknown-key-on-a-page"),
        pytest.param({"tags": {"sort": "name"}}, id="unknown-page"),
        pytest.param({"queue": {"page_size": 30}}, id="page-size-not-offered"),
        pytest.param({"add": {"kinds": {"Movie Night": {}}}}, id="not-a-media-kind"),
    ],
)
def test_a_remembered_value_the_host_does_not_accept_is_refused(
    client: TestClient, pages: dict[str, Any]
) -> None:
    admin = _sign_in(client, "admin")
    refused = client.patch(PATH, headers=admin, json={"pages": pages})
    assert refused.status_code == 422, refused.text
    assert client.get(PATH, headers=admin).json() == UNSET


def test_a_stored_remembered_value_this_version_cannot_read_costs_only_itself(
    stored: tuple[InterfacePreferenceService, Path],
) -> None:
    service, database = stored
    _write_raw(
        database,
        '{"version": 1, "pages": {"library": {"sort": "size", "kind": "Not A Word",'
        ' "descending": "yes"}, "queue": {"state": "imported"}, "future": {"x": 1}}}',
    )

    assert service.get(7).pages == PageViews(
        library=LibraryPageView(sort="size"), queue=QueuePageView(state="imported")
    )


def test_add_remembers_what_each_media_kind_was_last_added_with(client: TestClient) -> None:
    """Series filed under films is what one shared default led to."""

    admin = _sign_in(client, "admin")
    series = {
        "root_folder": "/data/TV Shows",
        "profile": "hd-1080p",
        "monitor": "first_season",
        "minimum_availability": None,
        "search": True,
    }
    for kind, choices in (("series", series), ("movie", {"root_folder": "/data/Movies"})):
        saved = client.patch(
            PATH, headers=admin, json={"pages": {"add": {"kinds": {kind: choices}}}}
        )
        assert saved.status_code == 200, saved.text

    kinds = client.get(PATH, headers=admin).json()["pages"]["add"]["kinds"]
    assert kinds["series"] == series
    assert (kinds["movie"]["root_folder"], kinds["movie"]["profile"]) == ("/data/Movies", None)


def test_rows_per_page_and_the_start_page_are_remembered(client: TestClient) -> None:
    """A page size per paged list; the start page beside the pages."""

    admin = _sign_in(client, "admin")
    saved = client.patch(
        PATH,
        headers=admin,
        json={"pages": {"blocklist": {"page_size": 100}}, "shell": {"start_page": "calendar"}},
    )
    assert saved.status_code == 200, saved.text
    assert saved.json()["pages"]["blocklist"] == {"page_size": 100}
    assert saved.json()["shell"] == {"start_page": "calendar"}

    refused = client.patch(PATH, headers=admin, json={"shell": {"start_page": "settings"}})
    assert refused.status_code == 422, refused.text
    assert client.get(PATH, headers=admin).json()["shell"] == {"start_page": "calendar"}

    discover_start = client.patch(PATH, headers=admin, json={"shell": {"start_page": "discover"}})
    assert discover_start.status_code == 200, discover_start.text
    assert discover_start.json()["shell"] == {"start_page": "discover"}

    legacy_requests = client.patch(PATH, headers=admin, json={"shell": {"start_page": "requests"}})
    assert legacy_requests.status_code == 422, legacy_requests.text


def test_the_agenda_length_and_first_weekday_are_remembered(client: TestClient) -> None:
    """The agenda's days with the calendar's view; the week start for display."""

    admin = _sign_in(client, "admin")
    saved = client.patch(
        PATH,
        headers=admin,
        json={"pages": {"calendar": {"days": 30}}, "display": {"first_day_of_week": 1}},
    )
    assert saved.status_code == 200, saved.text
    assert saved.json()["pages"]["calendar"]["days"] == 30
    assert saved.json()["display"] == {**NO_DISPLAY, "first_day_of_week": 1}

    for refused in (
        {"pages": {"calendar": {"days": 365}}},
        {"display": {"first_day_of_week": 0}},
        {"display": {"first_day_of_week": True}},
    ):
        answer = client.patch(PATH, headers=admin, json=refused)
        assert answer.status_code == 422, (refused, answer.text)


def test_date_and_time_display_is_saved_and_read_tolerantly(client: TestClient) -> None:
    """Date styles, the clock and relative dates, each null until chosen."""

    admin = _sign_in(client, "admin")
    chosen = {"date_style": "long", "long_date_style": "long", "hour_cycle": "h23"}
    saved = client.patch(PATH, headers=admin, json={"display": {**chosen, "relative_dates": False}})
    assert saved.status_code == 200, saved.text
    assert saved.json()["display"] == {**NO_DISPLAY, **chosen, "relative_dates": False}
    # One key at a time: clearing the clock leaves the date styles.
    cleared = client.patch(PATH, headers=admin, json={"display": {"hour_cycle": None}})
    assert cleared.json()["display"]["date_style"] == "long"
    assert cleared.json()["display"]["hour_cycle"] is None

    for refused in (
        {"display": {"date_style": "full"}},
        {"display": {"hour_cycle": "h24"}},
        {"display": {"relative_dates": "sometimes"}},
    ):
        answer = client.patch(PATH, headers=admin, json=refused)
        assert answer.status_code == 422, (refused, answer.text)


def test_requests_page_remembers_selected_media_kinds(
    client: TestClient, stored: tuple[InterfacePreferenceService, Path]
) -> None:
    """Multiple chosen media kinds on Requests are saved, cleared and read tolerantly."""

    admin = _sign_in(client, "admin")
    saved = client.patch(
        PATH, headers=admin, json={"pages": {"requests": {"kinds": ["movie", "series"]}}}
    )
    assert saved.status_code == 200, saved.text
    assert saved.json()["pages"]["requests"] == {"kinds": ["movie", "series"]}
    assert client.get(PATH, headers=admin).json()["pages"]["requests"] == {
        "kinds": ["movie", "series"]
    }

    for refused in (
        {"pages": {"requests": {"kinds": []}}},
        {"pages": {"requests": {"kinds": ["movie", "movie"]}}},
        {"pages": {"requests": {"kinds": ["Not A Word"]}}},
    ):
        answer = client.patch(PATH, headers=admin, json=refused)
        assert answer.status_code == 422, (refused, answer.text)

    cleared = client.patch(PATH, headers=admin, json={"pages": {"requests": {"kinds": None}}})
    assert cleared.status_code == 200, cleared.text
    assert cleared.json()["pages"]["requests"] == {"kinds": None}

    service, database = stored
    _write_raw(
        database,
        '{"version": 1, "pages": {"requests": {"kinds": ["movie", "Not A Word", "movie", 123, "series"]}}}',
    )
    assert service.get(7).pages.requests.kinds == ("movie", "series")


# --- Per-kind Library view options -------------------------------------------


def test_library_views_by_kind_patches_independently_and_resets_with_null(
    client: TestClient,
) -> None:
    admin = _sign_in(client, "admin")

    first = client.patch(
        PATH,
        headers=admin,
        json={
            "library": {
                "views_by_kind": {"audiobook": {"poster": {"facts": ["author", "runtime"]}}}
            }
        },
    )
    assert first.status_code == 200, first.text

    second = client.patch(
        PATH,
        headers=admin,
        json={"library": {"views_by_kind": {"movie": {"poster": {"facts": []}}}}},
    )
    assert second.status_code == 200, second.text
    saved = second.json()["library"]["views_by_kind"]
    assert saved["audiobook"]["poster"] == {"facts": ["author", "runtime"], "size": None}
    assert saved["movie"]["poster"] == {"facts": [], "size": None}

    # Sibling field patch keeps existing facts; table/list/poster merge independently.
    sized = client.patch(
        PATH,
        headers=admin,
        json={
            "library": {
                "views_by_kind": {
                    "audiobook": {"poster": {"size": "small"}, "table": {"columns": ["narrator"]}}
                }
            }
        },
    )
    assert sized.status_code == 200, sized.text
    assert sized.json()["library"]["views_by_kind"]["audiobook"]["poster"] == {
        "facts": ["author", "runtime"],
        "size": "small",
    }
    assert sized.json()["library"]["views_by_kind"]["audiobook"]["table"] == {
        "columns": ["narrator"]
    }

    # Resetting one key leaves sibling keys and other kinds untouched.
    reset_facts = client.patch(
        PATH,
        headers=admin,
        json={"library": {"views_by_kind": {"audiobook": {"poster": {"facts": None}}}}},
    )
    assert reset_facts.status_code == 200, reset_facts.text
    after_reset = reset_facts.json()["library"]["views_by_kind"]
    assert after_reset["audiobook"]["poster"] == {"facts": None, "size": "small"}
    assert after_reset["movie"]["poster"] == {"facts": [], "size": None}
    assert (
        client.get("/api/v1/session", headers=admin).json()["preferences"]["library"][
            "views_by_kind"
        ]
        == after_reset
    )

    # Setting a kind entry to null removes that kind entry while keeping others.
    removed = client.patch(
        PATH, headers=admin, json={"library": {"views_by_kind": {"audiobook": None}}}
    )
    assert removed.status_code == 200, removed.text
    assert list(removed.json()["library"]["views_by_kind"]) == ["movie"]

    # Setting views_by_kind to null clears every per-kind override.
    cleared = client.patch(PATH, headers=admin, json={"library": {"views_by_kind": None}})
    assert cleared.status_code == 200, cleared.text
    assert cleared.json()["library"]["views_by_kind"] == {}


def test_library_views_by_kind_accepts_new_fields_and_rejects_invalid_kind_or_field(
    client: TestClient,
) -> None:
    admin = _sign_in(client, "admin")

    shared = client.patch(
        PATH,
        headers=admin,
        json=_views(
            table={"columns": ["author", "narrator", "runtime"]},
            list={"facts": ["author", "runtime"]},
            poster={"facts": ["narrator"]},
        ),
    )
    assert shared.status_code == 200, shared.text
    assert shared.json()["library"]["views"]["table"] == {
        "columns": ["author", "narrator", "runtime"]
    }

    per_kind = client.patch(
        PATH,
        headers=admin,
        json={
            "library": {
                "views_by_kind": {
                    "audiobook": {
                        "table": {"columns": ["author", "narrator", "runtime"]},
                        "list": {"facts": ["author", "runtime"]},
                        "poster": {"facts": ["narrator", "runtime"]},
                    }
                }
            }
        },
    )
    assert per_kind.status_code == 200, per_kind.text

    for invalid in (
        {"library": {"views_by_kind": {"BAD KIND": {"poster": {"facts": ["author"]}}}}},
        {"library": {"views_by_kind": {"BAD KIND": None}}},
        {"library": {"views_by_kind": {"audiobook": {"poster": {"facts": ["bogus"]}}}}},
        {"library": {"views_by_kind": {"audiobook": {"poster": {"facts": ["year", "year"]}}}}},
        {"library": {"views_by_kind": {"audiobook": {"grid": {"facts": []}}}}},
        {"library": {"views_by_kind": {f"kind_{i}": {} for i in range(17)}}},
    ):
        refused = client.patch(PATH, headers=admin, json=invalid)
        assert refused.status_code == 422, (invalid, refused.text)


def test_stored_library_views_by_kind_read_tolerantly_and_preserve_empty_lists(
    stored: tuple[InterfacePreferenceService, Path],
) -> None:
    service, database = stored
    _write_raw(
        database,
        '{"version": 1, "library": {"views_by_kind": {'
        '"audiobook": {"poster": {"facts": ["author", "bogus", "author", "runtime"], "size": "huge"},'
        '"table": {"columns": ["bogus"]}, "list": {"facts": []}},'
        '"BAD KIND": {"poster": {"facts": ["year"]}},'
        '"movie": "not-an-object"}}}',
    )

    assert service.get(7).library_views_by_kind == {
        "audiobook": LibraryViewOptions(
            table_columns=None,
            list_facts=(),
            poster_facts=("author", "runtime"),
            poster_size=None,
        )
    }


def test_direct_patch_null_on_views_by_kind_preserves_legacy_views(client: TestClient) -> None:
    admin = _sign_in(client, "admin")
    seeded = client.patch(
        PATH,
        headers=admin,
        json={
            "library": {
                "views": {"poster": {"facts": ["rating"]}},
                "views_by_kind": {"audiobook": {"poster": {"facts": ["author", "runtime"]}}},
            }
        },
    )
    assert seeded.status_code == 200, seeded.text

    cleared = client.patch(
        PATH,
        headers=admin,
        json={"library": {"views_by_kind": {"audiobook": {"poster": None}}}},
    )
    assert cleared.status_code == 200, cleared.text
    library = cleared.json()["library"]
    assert library["views_by_kind"]["audiobook"]["poster"] == {"facts": None, "size": None}
    assert library["views"]["poster"] == {"facts": ["rating"], "size": None}


def test_v1_preferences_upgrade_on_read_and_persist_as_v2_on_unrelated_patch(
    client: TestClient, database: Path
) -> None:
    admin = _sign_in(client, "admin")
    assert (
        client.put(
            "/api/v1/requests/enabled", headers={"X-Api-Key": KEY}, json={"enabled": True}
        ).status_code
        == 200
    )
    requester_id = _add_user(client, "raya", "requester")
    requester = _sign_in(client, "raya")
    raw_v1 = (
        '{"version":1,'
        '"library":{"default_layout":"table",'
        '"views":{"table":{"columns":null},"list":{"facts":null},"poster":{"facts":[],"size":"small"}},'
        '"views_by_kind":{"audiobook":{"poster":{"facts":[]}}}},'
        '"notices":{"muted":["grabbed"]},'
        '"pages":{"add":{"kinds":{"movie":{"root_folder":"/data/Movies","profile":"hd","monitor":"movie_only","minimum_availability":"released","search":true}}},'
        '"requests":{"kinds":["movie"]}},'
        '"shell":{"start_page":"requests"},'
        '"display":{"hour_cycle":"h23"}}'
    )
    with sqlite3.connect(database) as connection:
        connection.execute(
            "INSERT OR REPLACE INTO user_interface_preferences (user_id, document, updated_at)"
            " VALUES (1, ?, '2026-10-11'), (?, ?, '2026-10-11')",
            (raw_v1, requester_id, raw_v1),
        )

    read = client.get(PATH, headers=admin)
    assert read.status_code == 200, read.text
    body = read.json()
    assert body["version"] == 2
    assert body["shell"] == {"start_page": "discover"}
    assert body["library"]["default_layout"] == "table"
    assert body["library"]["views"]["poster"] == {"facts": [], "size": "small"}
    assert body["library"]["views_by_kind"]["audiobook"]["poster"] == {"facts": [], "size": None}
    assert body["notices"] == {"muted": ["grabbed"]}
    assert body["display"]["hour_cycle"] == "h23"
    assert body["pages"]["add"]["kinds"]["movie"]["root_folder"] == "/data/Movies"
    assert body["pages"]["requests"] == {"kinds": ["movie"]}

    patched = client.patch(PATH, headers=admin, json={"display": {"date_style": "short"}})
    assert patched.status_code == 200, patched.text
    assert patched.json()["version"] == 2
    assert patched.json()["shell"] == {"start_page": "discover"}
    assert patched.json()["display"]["hour_cycle"] == "h23"
    assert patched.json()["display"]["date_style"] == "short"

    with sqlite3.connect(database) as connection:
        (persisted_text,) = connection.execute(
            "SELECT document FROM user_interface_preferences WHERE user_id = 1"
        ).fetchone()
    persisted = json.loads(persisted_text)
    assert persisted["version"] == 2
    assert persisted["shell"] == {"start_page": "discover"}
    assert persisted["library"]["default_layout"] == "table"
    assert persisted["library"]["views"]["poster"] == {"facts": [], "size": "small"}
    assert persisted["library"]["views_by_kind"]["audiobook"]["poster"] == {
        "facts": [],
        "size": None,
    }
    assert persisted["notices"] == {"muted": ["grabbed"]}
    assert persisted["display"]["hour_cycle"] == "h23"
    assert persisted["display"]["date_style"] == "short"
    assert persisted["pages"]["add"]["kinds"]["movie"]["root_folder"] == "/data/Movies"
    assert persisted["pages"]["requests"] == {"kinds": ["movie"]}

    requester_read = client.get(PATH, headers=requester)
    assert requester_read.status_code == 200, requester_read.text
    assert requester_read.json()["version"] == 2
    assert requester_read.json()["shell"] == {"start_page": "discover"}
    assert requester_read.json()["pages"]["add"] == {"kinds": {}}


def test_v2_preferences_handle_explicit_library_malformed_shell_missing_sections_and_future_version_3(
    client: TestClient, stored: tuple[InterfacePreferenceService, Path]
) -> None:
    service, database = stored

    _write_raw(database, '{"version": 1, "shell": {"start_page": "library"}}')
    assert service.get(7).start_page == "library"

    _write_raw(database, '{"version": 2, "shell": {"start_page": "discover"}}')
    assert service.get(7).start_page == "discover"

    _write_raw(database, '{"version": 1, "shell": {"start_page": null}}')
    assert service.get(7).start_page is None

    _write_raw(database, '{"version": 1, "shell": "bad", "library": {"default_layout": "list"}}')
    assert service.get(7) == InterfacePreferences(library_layout="list", start_page=None)

    _write_raw(database, '{"version": 1}')
    assert service.get(7) == InterfacePreferences()

    _write_raw(
        database,
        '{"version": 3, "library": {"default_layout": "table"}, "shell": {"start_page": "calendar"}}',
    )
    assert service.get(7) == InterfacePreferences()

    _write_raw(database, '{"version": true, "library": {"default_layout": "table"}}')
    assert service.get(7) == InterfacePreferences()

    admin = _sign_in(client, "admin")
    saved = client.patch(PATH, headers=admin, json={"shell": {"start_page": "discover"}})
    assert saved.status_code == 200, saved.text
    assert saved.json()["version"] == 2
    assert saved.json()["shell"] == {"start_page": "discover"}
    assert (
        client.patch(PATH, headers=admin, json={"shell": {"start_page": "requests"}}).status_code
        == 422
    )
    assert client.patch(PATH, headers=admin, json={"version": 1}).status_code == 422
