"""Bounded Audiobookshelf adapter: reads activity, and starts a library scan when asked to.

A wrong "not listened to" can lead a person to delete a book somebody heard, so
what cannot be read for certain fails the snapshot or leaves a book unknown.
"""

from __future__ import annotations

import json
import math
import sys
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from http.client import HTTPResponse
from pathlib import PurePosixPath
from time import monotonic
from typing import cast
from urllib.parse import quote, urlencode, urlsplit
from urllib.request import Request

from solarr_plugin_api import (
    ActivityItem,
    ActivitySnapshot,
    ActivityTarget,
    MetadataIdentifier,
    ProbeResult,
    http_origin,
)

from ._activity import MAX_ITEMS as _MAX_ITEMS
from ._activity import MAX_USERS as _MAX_USERS
from ._activity import REQUEST_TIMEOUT as _REQUEST_TIMEOUT
from ._activity import RESPONSE_LIMIT as _RESPONSE_LIMIT
from ._activity import SCAN_BASE_TIMEOUT as _SCAN_BASE_TIMEOUT
from ._activity import SCAN_PAGE_ALLOWANCE as _SCAN_PAGE_ALLOWANCE
from ._activity import SCAN_TIMEOUT_LIMIT as _SCAN_TIMEOUT_LIMIT
from ._activity import JsonObject, json_object, text, updates_enabled
from ._http import (
    credential_urlopen_no_redirect,
    deadline_budget,
    read_capped,
    require_http_url,
)

_ITEM_PAGE_SIZE = 500
# Each session repeats its book's metadata, description included.
_SESSION_PAGE_SIZE = 250
_MAX_SESSIONS = 200_000
_SCANNING = ("library-scan", "library-match-all")
# An account's answer holds all its progress, podcast episodes too, unpaged.
_ACCOUNT_RESPONSE_LIMIT = 16 * 1024 * 1024


class AudiobookshelfMediaServer:
    def __init__(self, configuration: Mapping[str, str]) -> None:
        self._base_url = require_http_url(
            configuration["base_url"].strip(), "Audiobookshelf base URL"
        ).rstrip("/")
        parsed = urlsplit(self._base_url)
        http_origin(self._base_url)
        if parsed.query or parsed.fragment:
            raise ValueError("Audiobookshelf base URL cannot contain a query or fragment")
        self._api_key = configuration["api_key"].strip()
        if not (self._api_key.isascii() and self._api_key.isprintable()):
            # http.client repeats a header it refuses, key and all.
            raise ValueError("Audiobookshelf API key contains characters that cannot be sent")
        self._updates = updates_enabled(configuration)

    def probe(self) -> ProbeResult:
        try:
            with deadline_budget(_REQUEST_TIMEOUT):
                account = self._object("api/me")
        except Exception:  # noqa: BLE001 -- a probe reports transport failures as a value
            return ProbeResult(False, "Audiobookshelf probe failed")
        if account.get("type") not in ("admin", "root"):
            return ProbeResult(False, "the API key must belong to an administrator")
        return ProbeResult(True, "Audiobookshelf responded")

    def snapshot(self) -> ActivitySnapshot:
        started = monotonic()
        # Each listing's first page says how long it is, and so how long the
        # rest of the scan may take.
        with deadline_budget(_SCAN_BASE_TIMEOUT):
            users = tuple(_by_id(_rows(self._object("api/users"), "users"), "user"))
            if not users:
                raise ValueError("Audiobookshelf returned no users")
            if len(users) > _MAX_USERS:
                raise ValueError("Audiobookshelf user count exceeds the scan limit")
            libraries = [
                self._listing(
                    f"api/libraries/{quote(key, safe='')}/items",
                    {"limit": _ITEM_PAGE_SIZE},
                    _ITEM_PAGE_SIZE,
                    "results",
                    _MAX_ITEMS,
                )
                for key in self._book_libraries()
            ]
            if sum(listing.total for listing in libraries) > _MAX_ITEMS:
                raise ValueError("Audiobookshelf inventory exceeds the item limit")
            sessions = self._listing(
                "api/sessions",
                {"sort": "createdAt", "itemsPerPage": _SESSION_PAGE_SIZE},
                _SESSION_PAGE_SIZE,
                "sessions",
                _MAX_SESSIONS,
            )
        pages = len(users) + sum(listing.pages for listing in (*libraries, sessions))
        budget = min(_SCAN_TIMEOUT_LIMIT, _SCAN_BASE_TIMEOUT + pages * _SCAN_PAGE_ALLOWANCE)
        with deadline_budget(started + budget - monotonic()):
            # First of all: a listen that starts later rarely changes their
            # count under the paging, and the accounts' progress still shows it.
            listened = self._all(sessions)
            books = _books([self._all(listing) for listing in libraries])
            history = _History(books)
            for user in users:
                account = self._object(f"api/users/{quote(user, safe='')}", _ACCOUNT_RESPONSE_LIMIT)
                for row in _rows(account, "mediaProgress"):
                    history.progress(row)
            for row in listened.values():
                history.session(row)
        return ActivitySnapshot(datetime.now(UTC), users, tuple(history.targets()))

    def update_library(self, paths: tuple[str, ...]) -> tuple[str, ...]:
        """Start a scan of each book library that holds one of the folders.

        Audiobookshelf answers a scan request before it acts on it, and drops
        one for a library it is already scanning, whose scan may have passed
        the new folder. So the folders of that library are returned instead.
        Its call for a single path is no use here: it does nothing, and says
        nothing, for a library whose folder watcher is off.
        """

        if not self._updates or not paths:
            return ()
        busy: list[str] = []
        wanted: set[str] = set()
        with deadline_budget(_REQUEST_TIMEOUT):
            folders = self._book_library_folders()
            scanning = self._scanning()
            for path in paths:
                holding = {
                    key
                    for key, roots in folders.items()
                    if any(PurePosixPath(path).is_relative_to(root) for root in roots)
                }
                # Audiobookshelf may see the library under another path than
                # Solarr. Then any library may hold it, so all must be free: one
                # scanned now would be the busy one next time.
                libraries = holding or set(folders)
                if scanning.isdisjoint(libraries):
                    wanted |= libraries
                else:
                    busy.append(path)
            for key in sorted(wanted):
                with self._open(f"api/libraries/{quote(key, safe='')}/scan", "POST"):
                    pass
        return tuple(busy)

    def _scanning(self) -> set[str]:
        """The libraries that drop a scan request now: a scan or a match of all books runs."""

        result: set[str] = set()
        for row in _rows(self._object("api/tasks"), "tasks"):
            task = json_object(row)
            if task is None:
                raise ValueError("Audiobookshelf returned an invalid task")
            data = json_object(task.get("data"))
            if task.get("action") in _SCANNING and not task.get("isFinished") and data:
                result.add(text(data.get("libraryId")))
        return result

    def _book_library_folders(self) -> dict[str, list[str]]:
        result: dict[str, list[str]] = {}
        for key, library in self._libraries().items():
            if text(library.get("mediaType")) == "book":
                folders = [json_object(row) for row in _rows(library, "folders")]
                paths = [text(folder.get("fullPath")) for folder in folders if folder is not None]
                result[key] = [path for path in paths if path]
        return result

    def _libraries(self) -> dict[str, JsonObject]:
        return _by_id(_rows(self._object("api/libraries"), "libraries"), "library")

    def _book_libraries(self) -> list[str]:
        result: list[str] = []
        for key, library in self._libraries().items():
            media_type = text(library.get("mediaType"))
            if not media_type:
                raise ValueError("Audiobookshelf returned an invalid library")
            if media_type == "book":
                result.append(key)
        return result

    def _listing(
        self,
        path: str,
        query: Mapping[str, str | int],
        size: int,
        key: str,
        limit: int,
    ) -> _Listing:
        """A paged listing, with its first page read."""

        listing = _Listing(path, query, key, size, math.ceil(limit / size))
        total, listing.first = self._page(listing, 0)
        if total > limit:
            raise ValueError(f"Audiobookshelf {key} exceed the item limit")
        listing.total = total
        return listing

    def _all(self, listing: _Listing) -> dict[str, JsonObject]:
        rows = list(listing.first)
        page = listing.first
        number = 1
        while len(rows) < listing.total:
            if not page or number >= listing.max_pages:
                raise ValueError(f"Audiobookshelf {listing.key} ended before their reported total")
            total, page = self._page(listing, number)
            if total != listing.total:
                raise ValueError(f"Audiobookshelf {listing.key} changed during paging")
            rows.extend(page)
            number += 1
        if len(rows) != listing.total:
            raise ValueError(f"Audiobookshelf returned more {listing.key} than it reported")
        return _by_id(rows, listing.key)

    def _page(self, listing: _Listing, number: int) -> tuple[int, list[object]]:
        query = urlencode({**listing.query, "page": number})
        root = self._object(f"{listing.path}?{query}")
        total = root.get("total")
        rows = _rows(root, listing.key)
        if not isinstance(total, int) or isinstance(total, bool) or total < 0:
            raise ValueError(f"Audiobookshelf returned an invalid {listing.key} count")
        if len(rows) > listing.size:
            raise ValueError(f"Audiobookshelf returned an inconsistent {listing.key} page")
        return total, rows

    def _object(self, path: str, limit: int = _RESPONSE_LIMIT) -> JsonObject:
        with self._open(path, "GET") as response:
            payload = read_capped(response, limit=limit, source="Audiobookshelf")
        result = json_object(json.loads(payload))
        if result is None:
            raise ValueError("Audiobookshelf returned an invalid response")
        return result

    def _open(self, path: str, method: str) -> HTTPResponse:
        request = Request(
            f"{self._base_url}/{path}",
            headers={"Accept": "application/json", "Authorization": f"Bearer {self._api_key}"},
            method=method,
        )
        return credential_urlopen_no_redirect(request, timeout=_REQUEST_TIMEOUT)


@dataclass
class _Listing:
    path: str
    query: Mapping[str, str | int]
    key: str
    size: int
    max_pages: int
    total: int = 0
    first: list[object] = field(default_factory=list[object])

    @property
    def pages(self) -> int:
        return math.ceil(self.total / self.size)


@dataclass(frozen=True)
class _Book:
    id: str
    media_id: str
    title: str
    asin: str
    added: datetime
    keep: bool
    audio: bool
    absent: bool


@dataclass
class _Evidence:
    """What rows of one strength are about, before it spreads to other copies."""

    books: set[str] = field(default_factory=set[str])
    #: ASINs that sessions name, casefolded.
    asins: set[str] = field(default_factory=set[str])


class _History:
    """Which books any account's progress or anybody's session is about.

    A row says its book was heard, or, where a position is null, that nothing
    is known. ``targets`` carries both to the other copies of a recording.
    """

    def __init__(self, books: list[_Book]) -> None:
        self._books = books
        self._by_item = {book.id: book for book in books}
        self._by_media = {book.media_id: book for book in books}
        if len(self._by_media) != len(books):
            raise ValueError("Audiobookshelf returned a duplicate media id")
        self._by_asin: dict[str, list[_Book]] = {}
        self._by_title: dict[str, list[_Book]] = {}
        for book in books:
            if book.asin:
                self._by_asin.setdefault(book.asin.casefold(), []).append(book)
            if book.title:
                self._by_title.setdefault(book.title.casefold(), []).append(book)
        self._heard = _Evidence()
        self._unknown = _Evidence()
        #: A session that may have played a book, and nothing identifies which.
        self._unattributed = False

    def progress(self, value: object) -> None:
        row = json_object(value)
        if row is None:
            raise ValueError("Audiobookshelf returned an invalid progress row")
        if row.get("mediaItemType") == "podcastEpisode":
            return
        where = (
            f"progress {text(row.get('id'))}"
            if text(row.get("id"))
            else f"progress for item {text(row.get('libraryItemId') or row.get('mediaItemId'))}"
        )
        finished = _boolean(row, "isFinished")
        # Audiobookshelf stores no finish date for an unfinished book, and no
        # ebook position for one never read.
        finished_at = row.get("finishedAt")
        if finished_at is not None:
            _number(row, "finishedAt", where)
        # It does store the null position a client sends.
        position = _position(row, "currentTime", where)
        share = _position(row, "progress", where)
        ebook = None
        if row.get("ebookProgress") is not None:
            ebook = _number(row, "ebookProgress", where)
        book = self._joined(row.get("libraryItemId"), row.get("mediaItemId"))
        title = _optional_text(row, "displayTitle")
        if finished or finished_at is not None or position or share or ebook:
            evidence = self._heard
        elif position is None or share is None:
            evidence = self._unknown
        else:
            return
        # An item the key's account may not see, or one that is gone.
        about = [book] if book is not None else self._by_title.get(title.casefold(), [])
        evidence.books.update(match.id for match in about)

    def session(self, row: JsonObject) -> None:
        if row.get("mediaType") == "podcast":
            return
        where = f"session {text(row.get('id'))}"
        # Audiobookshelf writes a time listened of zero as null.
        listened = _position(row, "timeListening", where)
        position = _position(row, "currentTime", where)
        book = self._joined(row.get("libraryItemId"), row.get("bookId"))
        metadata = row.get("mediaMetadata")
        described = json_object(metadata)
        if metadata is not None and described is None:
            raise ValueError("Audiobookshelf returned invalid session metadata")
        asin = _optional_text(described, "asin") if described is not None else ""
        title = _optional_text(described, "title") if described is not None else ""
        if listened or position:
            evidence = self._heard
        elif position is None:
            evidence = self._unknown
        else:
            return
        # The item may since have been matched to another recording.
        if asin:
            evidence.asins.add(asin.casefold())
        if book is not None:
            evidence.books.add(book.id)
        elif asin or title:
            # The item was removed, and may have been added again under new ids.
            same = [
                *self._by_asin.get(asin.casefold(), ()),
                *self._by_title.get(title.casefold(), ()),
            ]
            evidence.books.update(match.id for match in same)
        else:
            self._unattributed = True

    def _joined(self, item_id: object, media_id: object) -> _Book | None:
        for value in (item_id, media_id):
            if value is not None and not isinstance(value, str):
                raise ValueError("Audiobookshelf returned an invalid item reference")
        by_item = self._by_item.get(item_id) if isinstance(item_id, str) else None
        if by_item is not None:
            return by_item
        return self._by_media.get(media_id) if isinstance(media_id, str) else None

    def targets(self) -> list[ActivityTarget]:
        heard = self._spread(self._heard)
        unknown = self._spread(self._unknown)
        targets: list[ActivityTarget] = []
        for book in self._books:
            if not book.audio:
                continue
            watched: bool | None = book.id in heard
            if book.absent or (not watched and (book.id in unknown or self._unattributed)):
                watched = None
            targets.append(_target(book, watched))
        return targets

    def _spread(self, evidence: _Evidence) -> set[str]:
        """Every book that may be a recording these rows are about."""

        # A copy that states no ASIN may be any recording of its title, so it
        # counts for all of them: matching by ASIN would never see it.
        unidentified = {
            book.title.casefold()
            for book in self._books
            if book.id in evidence.books and not book.asin
        }
        found = evidence.books | {
            book.id for title in unidentified for book in self._by_title.get(title, ())
        }
        asins = evidence.asins | {book.asin.casefold() for book in self._books if book.id in found}
        return found | {book.id for asin in asins for book in self._by_asin.get(asin, ())}


def _target(book: _Book, watched: bool | None) -> ActivityTarget:
    identifiers = (MetadataIdentifier("asin", book.asin),) if book.asin else ()
    member = ActivityItem(book.id, (), watched, book.added, book.keep)
    return ActivityTarget(
        book.id, "audiobook", identifiers, (member,), watched, book.added, book.keep
    )


def _books(libraries: list[dict[str, JsonObject]]) -> list[_Book]:
    rows: dict[str, JsonObject] = {}
    for items in libraries:
        if rows.keys() & items.keys():
            raise ValueError("Audiobookshelf returned a duplicate item id")
        rows.update(items)
    return [_book(key, row) for key, row in rows.items()]


def _book(item_id: str, row: JsonObject) -> _Book:
    media = json_object(row.get("media"))
    metadata = json_object(media.get("metadata")) if media is not None else None
    tags = media.get("tags") if media is not None else None
    if media is None or metadata is None or not isinstance(tags, list):
        raise ValueError("Audiobookshelf returned an invalid item")
    media_id = text(media.get("id"))
    if not media_id:
        raise ValueError("Audiobookshelf returned an invalid item")
    where = f"item {item_id}"
    added = _number(row, "addedAt", where)
    try:
        added_at = datetime.fromtimestamp(added / 1000, UTC)
    except (OverflowError, ValueError, OSError):
        raise _invalid_number("addedAt", where) from None
    return _Book(
        item_id,
        media_id,
        _optional_text(metadata, "title"),
        _optional_text(metadata, "asin"),
        added_at,
        any(text(tag).casefold() == "keep" for tag in cast(list[object], tags)),
        _number(media, "numAudioFiles", where) > 0,
        # Both are read, so that a malformed one is never skipped.
        any([_boolean(row, "isMissing"), _boolean(row, "isInvalid")]),
    )


def _rows(root: JsonObject, key: str) -> list[object]:
    rows = root.get(key)
    if not isinstance(rows, list):
        raise TypeError(f"Audiobookshelf returned an invalid {key} list")
    return cast(list[object], rows)


def _by_id(values: list[object], what: str) -> dict[str, JsonObject]:
    result: dict[str, JsonObject] = {}
    for value in values:
        row = json_object(value)
        key = text(row.get("id")) if row is not None else ""
        if row is None or not key:
            raise ValueError(f"Audiobookshelf returned an invalid {what} entry")
        if key in result:
            raise ValueError(f"Audiobookshelf returned a duplicate {what} id")
        result[key] = row
    return result


def _number(row: JsonObject, key: str, where: str) -> float:
    value = row.get(key)
    if (
        not isinstance(value, int | float)
        or isinstance(value, bool)
        # Also refuses NaN, infinity and an integer too large for a float.
        or not 0 <= value <= sys.float_info.max
    ):
        raise _invalid_number(key, where)
    return float(value)


def _position(row: JsonObject, key: str, where: str) -> float | None:
    """A number upstream may hold as null; an absent one is still refused."""

    if key in row and row[key] is None:
        return None
    return _number(row, key, where)


def _invalid_number(key: str, where: str) -> ValueError:
    # Upstream stores what clients send, so say which row to repair.
    return ValueError(f"Audiobookshelf returned an invalid number: {key} of {where}")


def _boolean(row: JsonObject, key: str) -> bool:
    value = row.get(key)
    if not isinstance(value, bool):
        raise TypeError(f"Audiobookshelf returned an invalid {key}")
    return value


def _optional_text(row: JsonObject, key: str) -> str:
    value = row.get(key)
    if value is not None and not isinstance(value, str):
        raise ValueError(f"Audiobookshelf returned an invalid {key}")
    return text(value)
