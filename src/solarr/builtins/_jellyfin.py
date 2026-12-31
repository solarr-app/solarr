"""Bounded Jellyfin adapter: reads activity, and reports changed folders when asked to."""

from __future__ import annotations

import json
import logging
import math
from collections.abc import Iterable, Mapping
from datetime import UTC, datetime
from http.client import HTTPResponse
from pathlib import PurePosixPath, PureWindowsPath
from time import monotonic
from typing import cast
from urllib.error import HTTPError
from urllib.parse import urlencode, urlsplit
from urllib.request import Request

from solarr_plugin_api import (
    ActivityItem,
    ActivitySnapshot,
    ActivityTarget,
    MediaServerUser,
    MetadataIdentifier,
    ProbeResult,
    QuickConnectChallenge,
    QuickConnectState,
    http_origin,
)

from ._activity import MAX_ITEMS as _MAX_ITEMS
from ._activity import MAX_PAGES as _MAX_PAGES
from ._activity import MAX_USERS as _MAX_USERS
from ._activity import REQUEST_TIMEOUT as _REQUEST_TIMEOUT
from ._activity import RESPONSE_LIMIT as _RESPONSE_LIMIT
from ._activity import SCAN_BASE_TIMEOUT as _SCAN_BASE_TIMEOUT
from ._activity import SCAN_PAGE_ALLOWANCE as _SCAN_PAGE_ALLOWANCE
from ._activity import SCAN_TIMEOUT_LIMIT as _SCAN_TIMEOUT_LIMIT
from ._activity import JsonObject, updates_enabled
from ._activity import json_object as _object
from ._activity import text as _text
from ._http import (
    credential_urlopen_no_redirect,
    deadline_budget,
    read_response,
    require_http_url,
)

_LOGGER = logging.getLogger(__name__)

# A scan reads the inventory once overall and once per account: 7,700 items and
# 12 accounts take about 35 s.
# Without images an item with these fields is under 1 KiB (420 KiB per 500 on
# a real library), well inside the response limit; 200 pages still cover
# _MAX_ITEMS.
_PAGE_SIZE = 500
# Account sweeps request no extra fields, only ids and user data, so their
# pages can be larger and stay well inside the response limit.
_USER_PAGE_SIZE = 1000
_ITEM_TYPES = "Movie,Series,Season,Episode"
# Viewing is read for movies, episodes and series roots only; season keep tags
# come from the overall sweep. Seasons are left out of account sweeps because
# Jellyfin computes their per-account rollups slowly (11.8 s of a 15 s sweep
# on a 7,700-item library).
_USER_ITEM_TYPES = "Movie,Series,Episode"
_FIELDS = "Tags,ProviderIds,DateCreated,ParentId"
# Every inventory read names the items themselves. Jellyfin 12.4 otherwise
# shows a box set in place of the movies and series it holds in the overall
# sweep, even with the server's grouping options off. Account sweeps
# were not seen grouping; they ask too, as a precaution, since a grouped one
# would fail the scan as an inventory change.
_UNGROUPED = {"CollapseBoxSetItems": "false"}


class JellyfinMediaServer:
    def __init__(self, configuration: Mapping[str, str]) -> None:
        self._base_url = require_http_url(
            configuration["base_url"].strip(), "Jellyfin base URL"
        ).rstrip("/")
        parsed = urlsplit(self._base_url)
        http_origin(self._base_url)
        if parsed.query or parsed.fragment:
            raise ValueError("Jellyfin base URL cannot contain a query or fragment")
        self._api_key = configuration["api_key"].strip()
        if any(character in self._api_key for character in ('"', "\\")) or any(
            ord(character) < 32 or ord(character) == 127 for character in self._api_key
        ):
            raise ValueError("Jellyfin API key cannot contain quoted-header control characters")
        self._updates = updates_enabled(configuration)
        here = configuration.get("map_from", "").strip()
        there = configuration.get("map_to", "").strip()
        if bool(here) != bool(there):
            raise ValueError("a folder mapping needs the folder in Solarr and in Jellyfin")
        server_path = PureWindowsPath if "\\" in there else PurePosixPath
        self._mapping = (PurePosixPath(here), server_path(there)) if here else None

    def probe(self) -> ProbeResult:
        try:
            with deadline_budget(_REQUEST_TIMEOUT):
                if not isinstance(self._request("System/Info"), dict):
                    raise TypeError("Jellyfin system information must be an object")
        except Exception:  # noqa: BLE001 -- a probe reports transport failures as a value
            return ProbeResult(False, "Jellyfin probe failed")
        return ProbeResult(True, "Jellyfin responded")

    def snapshot(self) -> ActivitySnapshot:
        started = monotonic()
        with deadline_budget(_SCAN_BASE_TIMEOUT):
            users = self._users()
            total = self._total()
        budget = scan_budget(total, len(users))
        with deadline_budget(started + budget - monotonic()):
            global_items = self._items(None)
            per_user = {user_id: self._items(user_id) for user_id in users}
        return _snapshot(users, global_items, per_user)

    def update_library(self, paths: tuple[str, ...]) -> tuple[str, ...]:
        """Report the folders as changed, which Jellyfin reads again in its own time.

        Jellyfin refreshes the nearest folder it knows, so a new title is found
        through its library's folder.
        """

        if self._updates and paths:
            updates = [{"Path": self._mapped(path), "UpdateType": "Modified"} for path in paths]
            with (
                deadline_budget(_REQUEST_TIMEOUT),
                self._open("Library/Media/Updated", {"Updates": updates}),
            ):
                pass
        return ()

    def list_users(self) -> tuple[MediaServerUser, ...]:
        with deadline_budget(_REQUEST_TIMEOUT):
            payload = self._request("Users")
        if not isinstance(payload, list):
            raise TypeError("Jellyfin users response must be an array")
        result: list[MediaServerUser] = []
        seen: set[str] = set()
        for value in cast(list[object], payload):
            item = _object(value)
            user_id = _text(item.get("Id")) if item is not None else ""
            username = _text(item.get("Name")) if item is not None else ""
            if not user_id or not username:
                raise ValueError("Jellyfin returned an invalid user")
            if user_id in seen:
                raise ValueError("Jellyfin returned duplicate users")
            seen.add(user_id)
            policy = _object(item.get("Policy")) if item is not None else None
            disabled = policy is not None and policy.get("IsDisabled") is True
            result.append(MediaServerUser(user_id, username, disabled=disabled))
        if len(result) > _MAX_USERS:
            raise ValueError("Jellyfin user count exceeds the scan limit")
        return tuple(result)

    def authenticate_user(self, username: str, password: str) -> MediaServerUser | None:
        if not username.strip() or not password:
            return None
        with deadline_budget(_REQUEST_TIMEOUT):
            try:
                payload = self._client_json(
                    "Users/AuthenticateByName",
                    {"Username": username, "Pw": password},
                    method="POST",
                )
            except HTTPError as error:
                error.close()
                if error.code == 401:
                    return None
                raise RuntimeError(f"Jellyfin authentication returned HTTP {error.code}") from None
            return self._finish_auth(payload)

    def quick_connect_enabled(self) -> bool:
        with deadline_budget(_REQUEST_TIMEOUT):
            payload = self._client_json("QuickConnect/Enabled", method="GET")
        if not isinstance(payload, bool):
            raise TypeError("Jellyfin Quick Connect status must be a boolean")
        return payload

    def start_quick_connect(self) -> QuickConnectChallenge:
        with deadline_budget(_REQUEST_TIMEOUT):
            payload = self._client_json("QuickConnect/Initiate", method="POST")
        root = _object(payload)
        secret = _text(root.get("Secret")) if root is not None else ""
        code = _text(root.get("Code")) if root is not None else ""
        if not secret or not code:
            raise ValueError("Jellyfin returned an invalid Quick Connect challenge")
        return QuickConnectChallenge(secret, code)

    def check_quick_connect(self, secret: str) -> QuickConnectState:
        if not secret.strip():
            return "expired"
        query = urlencode({"secret": secret})
        with deadline_budget(_REQUEST_TIMEOUT):
            try:
                payload = self._client_json(f"QuickConnect/Connect?{query}", method="GET")
            except HTTPError as error:
                error.close()
                if error.code == 404:
                    return "expired"
                raise RuntimeError(
                    f"Jellyfin Quick Connect check returned HTTP {error.code}"
                ) from None
        root = _object(payload)
        if root is None:
            raise ValueError("Jellyfin returned an invalid Quick Connect status")
        return "authenticated" if root.get("Authenticated") is True else "pending"

    def complete_quick_connect(self, secret: str) -> MediaServerUser | None:
        if not secret.strip():
            return None
        with deadline_budget(_REQUEST_TIMEOUT):
            try:
                payload = self._client_json(
                    "Users/AuthenticateWithQuickConnect",
                    {"Secret": secret},
                    method="POST",
                )
            except HTTPError as error:
                error.close()
                if error.code in (401, 404):
                    return None
                raise RuntimeError(
                    f"Jellyfin Quick Connect sign-in returned HTTP {error.code}"
                ) from None
            return self._finish_auth(payload)

    def _finish_auth(self, payload: object) -> MediaServerUser | None:
        user, token = _parse_auth_result(payload)
        try:
            self._logout_token(token)
        finally:
            token = ""
        return None if user.disabled else user

    def _logout_token(self, token: str) -> None:
        if not token:
            return
        try:
            with self._open_client("Sessions/Logout", token=token, method="POST"):
                pass
        except HTTPError as error:
            error.close()
            _LOGGER.debug("Jellyfin session logout returned HTTP %s", error.code)
        except Exception as error:  # noqa: BLE001 -- best-effort logout must not break sign-in
            _LOGGER.debug("Jellyfin session logout failed: %s", type(error).__name__)

    def _mapped(self, path: str) -> str:
        if self._mapping is None:
            return path
        here, there = self._mapping
        own = PurePosixPath(path)
        return str(there / own.relative_to(here)) if own.is_relative_to(here) else path

    def _total(self) -> int:
        query = {
            "Recursive": "true",
            "IncludeItemTypes": _ITEM_TYPES,
            "Limit": 0,
            "EnableTotalRecordCount": "true",
            **_UNGROUPED,
        }
        root = _object(self._request(f"Items?{urlencode(query)}"))
        total = _integer(root.get("TotalRecordCount")) if root is not None else None
        if total is None or total < 0:
            raise ValueError("Jellyfin returned an invalid item count")
        if total > _MAX_ITEMS:
            raise ValueError("Jellyfin inventory exceeds the item limit")
        return total

    def _users(self) -> tuple[str, ...]:
        payload = self._request("Users")
        if not isinstance(payload, list):
            raise TypeError("Jellyfin users response must be an array")
        result: list[str] = []
        for value in cast(list[object], payload):
            item = _object(value)
            user_id = _text(item.get("Id")) if item is not None else ""
            if not user_id:
                raise ValueError("Jellyfin returned an invalid user")
            result.append(user_id)
        if not result:
            raise ValueError("Jellyfin returned no users")
        if len(result) > _MAX_USERS:
            raise ValueError("Jellyfin user count exceeds the scan limit")
        if len(result) != len(set(result)):
            raise ValueError("Jellyfin returned duplicate users")
        return tuple(result)

    def _items(self, user_id: str | None) -> dict[str, JsonObject]:
        result: dict[str, JsonObject] = {}
        expected_total: int | None = None
        start = 0
        page_size = _PAGE_SIZE if user_id is None else _USER_PAGE_SIZE
        for _page in range(_MAX_PAGES):
            query: dict[str, str | int] = {
                "Recursive": "true",
                "IncludeItemTypes": _ITEM_TYPES if user_id is None else _USER_ITEM_TYPES,
                "StartIndex": start,
                "Limit": page_size,
                "EnableImages": "false",
                "EnableTotalRecordCount": "true",
                **_UNGROUPED,
            }
            if user_id is None:
                query["Fields"] = _FIELDS
            else:
                query["UserId"] = user_id
                query["EnableUserData"] = "true"
            payload = self._request(f"Items?{urlencode(query)}")
            root = _object(payload)
            values = root.get("Items") if root is not None else None
            total = _integer(root.get("TotalRecordCount")) if root is not None else None
            if not isinstance(values, list) or total is None or total < 0:
                raise ValueError("Jellyfin returned an invalid item page")
            if total > _MAX_ITEMS:
                raise ValueError("Jellyfin inventory exceeds the item limit")
            if expected_total is None:
                expected_total = total
            elif total != expected_total:
                raise ValueError("Jellyfin inventory changed during paging")
            page = cast(list[object], values)
            if len(page) > page_size or start + len(page) > total:
                raise ValueError("Jellyfin returned an inconsistent item page")
            for value in page:
                item = _object(value)
                if item is None:
                    raise ValueError("Jellyfin returned an invalid or duplicate item")
                item_id = _text(item.get("Id"))
                if not item_id or item_id in result:
                    raise ValueError("Jellyfin returned an invalid or duplicate item")
                result[item_id] = item
            start += len(page)
            if start == total:
                return result
            if not page:
                raise ValueError("Jellyfin inventory ended before its reported total")
        raise ValueError("Jellyfin inventory exceeds the page limit")

    def _request(self, path: str) -> object:
        with self._open(path) as response:
            payload = read_response(response, limit=_RESPONSE_LIMIT)
        if len(payload) > _RESPONSE_LIMIT:
            raise ValueError("Jellyfin response exceeds the size limit")
        return cast(object, json.loads(payload))

    def _open(self, path: str, body: object = None) -> HTTPResponse:
        """A read, or a write when there is a ``body``."""

        headers = {
            "Accept": "application/json",
            "Authorization": f'MediaBrowser Token="{self._api_key}"',
        }
        if body is not None:
            headers["Content-Type"] = "application/json"
        request = Request(
            f"{self._base_url}/{path.lstrip('/')}",
            data=None if body is None else json.dumps(body).encode(),
            headers=headers,
            method="GET" if body is None else "POST",
        )
        return credential_urlopen_no_redirect(request, timeout=_REQUEST_TIMEOUT)

    def _client_json(self, path: str, body: object = None, *, method: str) -> object:
        with self._open_client(path, body=body, method=method) as response:
            payload = read_response(response, limit=_RESPONSE_LIMIT)
        if len(payload) > _RESPONSE_LIMIT:
            raise ValueError("Jellyfin response exceeds the size limit")
        return cast(object, json.loads(payload))

    def _open_client(
        self,
        path: str,
        body: object = None,
        *,
        token: str | None = None,
        method: str | None = None,
    ) -> HTTPResponse:
        """A user-auth or Quick Connect request carrying no admin API key."""

        headers = {
            "Accept": "application/json",
            "Authorization": _client_auth_header(token),
        }
        if body is not None:
            headers["Content-Type"] = "application/json"
        chosen_method = method if method is not None else ("GET" if body is None else "POST")
        request = Request(
            f"{self._base_url}/{path.lstrip('/')}",
            data=None if body is None else json.dumps(body).encode(),
            headers=headers,
            method=chosen_method,
        )
        return credential_urlopen_no_redirect(request, timeout=_REQUEST_TIMEOUT)


def _client_auth_header(token: str | None = None) -> str:
    header = 'MediaBrowser Client="Solarr", Device="Solarr", DeviceId="solarr", Version="1.0"'
    if token is None:
        return header
    if any(character in token for character in ('"', "\\")) or any(
        ord(character) < 32 or ord(character) == 127 for character in token
    ):
        raise ValueError("Jellyfin access token contains invalid header characters")
    return f'{header}, Token="{token}"'


def _parse_auth_result(payload: object) -> tuple[MediaServerUser, str]:
    root = _object(payload)
    if root is None:
        raise ValueError("Jellyfin returned an invalid authentication response")
    token = _text(root.get("AccessToken"))
    user = _object(root.get("User"))
    user_id = _text(user.get("Id")) if user is not None else ""
    username = _text(user.get("Name")) if user is not None else ""
    if not token or not user_id or not username:
        raise ValueError("Jellyfin returned an incomplete authentication response")
    policy = _object(user.get("Policy")) if user is not None else None
    disabled = policy is not None and policy.get("IsDisabled") is True
    return MediaServerUser(user_id, username, disabled=disabled), token


def scan_budget(total: int, users: int) -> float:
    pages = math.ceil(total / _PAGE_SIZE) + users * math.ceil(total / _USER_PAGE_SIZE)
    return min(_SCAN_TIMEOUT_LIMIT, _SCAN_BASE_TIMEOUT + pages * _SCAN_PAGE_ALLOWANCE)


def _snapshot(
    users: tuple[str, ...],
    global_items: Mapping[str, JsonObject],
    per_user: Mapping[str, Mapping[str, JsonObject]],
) -> ActivitySnapshot:
    movies: list[ActivityTarget] = []
    series_rows: dict[str, JsonObject] = {}
    seasons: dict[str, tuple[str, JsonObject]] = {}
    episodes: dict[str, list[JsonObject]] = {}
    for item_id, item in global_items.items():
        kind = _text(item.get("Type"))
        if kind == "Movie":
            movies.append(_movie(item_id, item, users, per_user))
        elif kind == "Series":
            series_rows[item_id] = item
        elif kind not in {"Season", "Episode"}:
            raise ValueError("Jellyfin returned an unexpected item type")
    for item_id, item in global_items.items():
        kind = _text(item.get("Type"))
        if kind == "Season":
            series_id = _text(item.get("SeriesId")) or _text(item.get("ParentId"))
            if not series_id or series_id not in series_rows:
                raise ValueError("Jellyfin returned an orphan season")
            seasons[item_id] = (series_id, item)
    for item in global_items.values():
        if _text(item.get("Type")) == "Episode":
            direct_series = _text(item.get("SeriesId"))
            parent_id = _text(item.get("ParentId"))
            parent_series = seasons.get(parent_id, ("", item))[0]
            if direct_series and parent_series and direct_series != parent_series:
                raise ValueError("Jellyfin returned an ambiguous episode hierarchy")
            series_id = direct_series or parent_series
            if not series_id or series_id not in series_rows:
                raise ValueError("Jellyfin returned an orphan episode")
            episodes.setdefault(series_id, []).append(item)
    global_ids = set(global_items)
    if any(set(items) - global_ids for items in per_user.values()):
        raise ValueError("Jellyfin inventory changed between account sweeps")
    targets = [*movies]
    for series_id, root in series_rows.items():
        target_seasons = [row for owner, row in seasons.values() if owner == series_id]
        targets.append(
            _series(series_id, root, target_seasons, episodes.get(series_id, []), users, per_user)
        )
    return ActivitySnapshot(datetime.now(UTC), users, tuple(targets))


def _movie(
    item_id: str,
    item: JsonObject,
    users: tuple[str, ...],
    per_user: Mapping[str, Mapping[str, JsonObject]],
) -> ActivityTarget:
    watched = _watched(item_id, users, per_user)
    if _unsafe_member(item):
        watched = None
    keep = _keep(item)
    added = _instant(item.get("DateCreated"))
    member = ActivityItem(item_id, (), watched, added, keep)
    return ActivityTarget(item_id, "movie", _identifiers(item), (member,), watched, added, keep)


def _series(
    item_id: str,
    root: JsonObject,
    seasons: list[JsonObject],
    episode_rows: list[JsonObject],
    users: tuple[str, ...],
    per_user: Mapping[str, Mapping[str, JsonObject]],
) -> ActivityTarget:
    season_keep = {_text(row.get("Id")): _keep(row) for row in seasons}
    copies: dict[tuple[int, int], list[ActivityItem]] = {}
    for episode in episode_rows:
        episode_id = _text(episode.get("Id"))
        season = _integer(episode.get("ParentIndexNumber"))
        first = _integer(episode.get("IndexNumber"))
        last = _integer(episode.get("IndexNumberEnd"))
        if not episode_id or season is None or first is None or season < 0 or first < 0:
            raise ValueError("Jellyfin returned an episode without a valid locator")
        if last is None:
            last = first
        if last < first or last - first > 100:
            raise ValueError("Jellyfin returned an invalid episode range")
        watched = _watched(episode_id, users, per_user)
        if _unsafe_member(episode):
            watched = None
        keep = (
            _keep(root) or season_keep.get(_text(episode.get("ParentId")), False) or _keep(episode)
        )
        added = _instant(episode.get("DateCreated"))
        for number in range(first, last + 1):
            copies.setdefault((season, number), []).append(
                ActivityItem(episode_id, (season, number), watched, added, keep)
            )
    # Jellyfin lists each file as its own episode, so a household keeping two
    # releases of an episode has two rows at one locator. They are one member:
    # viewing either counts, a keep tag on either protects, and the newest
    # date added applies.
    members = [_merge_copies(rows) for rows in copies.values()]
    activity = [_watched(item_id, users, per_user), *(item.watched for item in members)]
    watched = _combine_activity(activity)
    relevant_dates = (
        _instant(root.get("DateCreated")),
        *(_instant(row.get("DateCreated")) for row in seasons),
        *(item.added for item in members),
    )
    keep = _keep(root) or any(_keep(row) for row in seasons) or any(item.keep for item in members)
    return ActivityTarget(
        item_id,
        "series",
        _identifiers(root),
        tuple(members),
        watched,
        _latest_complete(relevant_dates),
        keep,
    )


def _merge_copies(rows: list[ActivityItem]) -> ActivityItem:
    if len(rows) == 1:
        return rows[0]
    return ActivityItem(
        min(row.id for row in rows),
        rows[0].locator,
        _combine_activity(row.watched for row in rows),
        _latest_complete(tuple(row.added for row in rows)),
        any(row.keep for row in rows),
    )


def _watched(
    item_id: str,
    users: tuple[str, ...],
    per_user: Mapping[str, Mapping[str, JsonObject]],
) -> bool | None:
    return _combine_activity(
        _user_activity(per_user.get(user_id, {}).get(item_id)) for user_id in users
    )


def _user_activity(item: JsonObject | None) -> bool | None:
    data = _object(item.get("UserData")) if item is not None else None
    if data is None:
        return None
    played = data.get("Played")
    play_count = _integer(data.get("PlayCount"))
    last_played = data.get("LastPlayedDate")
    position = _integer(data.get("PlaybackPositionTicks"))
    if played is True or (play_count is not None and play_count > 0):
        return True
    if _instant(last_played) is not None:
        return True
    if last_played is not None:
        return None
    if position is not None and position > 0:
        return True
    if played is False and play_count == 0 and last_played is None and position == 0:
        return False
    return None


def _combine_activity(values: Iterable[bool | None]) -> bool | None:
    activity = tuple(values)
    if any(value is True for value in activity):
        return True
    if activity and all(value is False for value in activity):
        return False
    return None


def _identifiers(item: JsonObject) -> tuple[MetadataIdentifier, ...]:
    providers = _object(item.get("ProviderIds"))
    if providers is None:
        return ()
    return tuple(
        MetadataIdentifier(namespace.casefold(), value.strip())
        for namespace, raw in sorted(providers.items())
        if namespace.strip() and isinstance(raw, str) and (value := raw.strip())
    )


def _keep(item: JsonObject) -> bool:
    tags = item.get("Tags")
    return isinstance(tags, list) and any(
        isinstance(value, str) and value.strip().casefold() == "keep"
        for value in cast(list[object], tags)
    )


def _unsafe_member(item: JsonObject) -> bool:
    return _text(item.get("LocationType")) != "FileSystem"


def _instant(value: object) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.strip())
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return None
    return parsed.astimezone(UTC)


def _latest_complete(values: tuple[datetime | None, ...]) -> datetime | None:
    if any(value is None for value in values):
        return None
    return max(cast(tuple[datetime, ...], values), default=None)


def _integer(value: object) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None
