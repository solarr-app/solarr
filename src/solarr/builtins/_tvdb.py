"""Official TVDB metadata provider using login-issued bearer tokens."""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from datetime import UTC, date, datetime
from itertools import count
from urllib.error import HTTPError
from urllib.parse import parse_qs, quote, urlsplit
from urllib.request import Request

from solarr_plugin_api import (
    EpisodeMetadata,
    MetadataAlternateTitle,
    MetadataCandidate,
    MetadataCastMember,
    MetadataCrewMember,
    MetadataExploreQuery,
    MetadataExternalLink,
    MetadataIdentifier,
    MetadataImage,
    MetadataKind,
    MetadataLookup,
    MetadataPerson,
    MetadataPersonCredit,
    MetadataPersonLookup,
    MetadataQuery,
    MetadataResult,
    MetadataTitleExplore,
    MetadataUpdates,
    ProbeResult,
)

from . import _tvdb_shared
from ._http import require_http_url
from ._metadata_http import (
    JsonObject,
    MetadataNotFound,
    integer_value,
    json_request,
    object_value,
    objects_value,
    string_tuple,
    text_value,
)


class TvdbRefused(Exception):
    """TheTVDB answered, but turned the key away; the message says what to do."""


_PERSONAL_REFUSALS = {
    401: "TheTVDB refused the API key or subscriber PIN saved for this source.",
    429: "TheTVDB is limiting requests made with this source's API key. Try again later.",
}
_SHARED_REFUSALS = {
    401: (
        "TheTVDB refused Solarr's shared access. "
        "Add your own TheTVDB API key under Settings → Metadata sources."
    ),
    429: (
        "Solarr's shared TheTVDB access is busy. Try again later, "
        "or add your own TheTVDB API key under Settings → Metadata sources."
    ),
}


class TvdbMetadataProvider:
    def __init__(self, configuration: Mapping[str, str]) -> None:
        self._api_key = configuration.get("api_key", "").strip()
        self._pin = configuration.get("pin", "").strip()
        self._refusals = _PERSONAL_REFUSALS
        if not self._api_key:
            self._api_key = _tvdb_shared.SHARED_API_KEY
            # A PIN belongs to the personal key it was saved with.
            self._pin = ""
            self._refusals = _SHARED_REFUSALS
        if not self._api_key:
            raise ValueError("a TheTVDB API key is required")
        self._base_url = require_http_url(
            configuration.get("base_url", "https://api4.thetvdb.com/v4"), "TVDB base URL"
        ).rstrip("/")
        self._timeout = float(configuration.get("timeout", "10"))
        self._token: str | None = None

    def _login(self) -> str:
        body: dict[str, str] = {"apikey": self._api_key}
        if self._pin:
            body["pin"] = self._pin
        try:
            payload = json_request(
                Request(
                    f"{self._base_url}/login",
                    data=json.dumps(body).encode(),
                    headers={"Accept": "application/json", "Content-Type": "application/json"},
                    method="POST",
                ),
                timeout=self._timeout,
                credentialed=True,
            )
        except HTTPError as error:
            raise self._refusal(error) from None
        data = object_value(payload.get("data"))
        token = text_value(data.get("token")) if data is not None else ""
        if not token:
            raise ValueError("TVDB login response has no token")
        self._token = token
        return token

    def _refusal(self, error: HTTPError) -> Exception:
        """What to tell a person about a refused key, or the error itself."""

        message = self._refusals.get(error.code)
        return error if message is None else TvdbRefused(message)

    def _request(self, path: str) -> dict[str, object]:
        for attempt in (0, 1):
            token = self._token or self._login()
            try:
                return json_request(
                    Request(
                        f"{self._base_url}/{path.lstrip('/')}",
                        headers={"Accept": "application/json", "Authorization": f"Bearer {token}"},
                    ),
                    timeout=self._timeout,
                    credentialed=True,
                )
            except HTTPError as error:
                if error.code == 401:
                    self._token = None
                    if attempt == 0:
                        continue
                raise self._refusal(error) from None
        raise RuntimeError("unreachable")  # pragma: no cover

    def probe(self) -> ProbeResult:
        try:
            self._login()
        except TvdbRefused as refused:
            return ProbeResult(False, str(refused))
        except Exception:  # noqa: BLE001 -- adapter probe contains its transport errors
            return ProbeResult(False, "TVDB probe failed")
        return ProbeResult(True, "TVDB responded")

    def search(self, request: MetadataQuery) -> tuple[MetadataCandidate, ...]:
        if request.kind is not MetadataKind.SERIES:
            return ()
        try:
            payload = self._request(
                f"search?query={quote(request.term, safe='')}&type=series&limit={request.limit}"
            )
        except MetadataNotFound:
            return ()
        candidates: list[MetadataCandidate] = []
        for item in objects_value(payload.get("data")):
            # v4 search answers with the id as text and, for some records, only
            # under `objectID` as `series-<id>`; both spellings mean one series.
            tvdb_id = integer_value(item.get("tvdb_id")) or _object_id(item.get("objectID"))
            name = text_value(item.get("name"))
            title = text_value((object_value(item.get("translations")) or {}).get(_ENGLISH)) or name
            if tvdb_id is None or not title:
                continue
            candidates.append(
                MetadataCandidate(
                    MetadataKind.SERIES,
                    MetadataIdentifier("tvdb", str(tvdb_id)),
                    title,
                    year=integer_value(item.get("year")),
                    original_title=_original_title(name, title),
                    overview=text_value((object_value(item.get("overviews")) or {}).get(_ENGLISH))
                    or text_value(item.get("overview")),
                    poster_url=text_value(item.get("image_url")),
                )
            )
            if len(candidates) == request.limit:
                break
        # TVDB also matches loosely on translations, and lists those hits among or
        # above the title asked for: "frieren" answers a dozen German "Frieden" first.
        candidates.sort(key=lambda candidate: _distance(request.term, candidate))
        return tuple(candidates)

    def lookup(self, request: MetadataLookup) -> MetadataResult | None:
        """The series with its English titles and descriptions, where TVDB has them.

        A translation request that fails, or answers without data, fails the
        lookup: answering with the original titles would let a brief outage
        replace the English ones a library already stores. TVDB says it has no
        English title with a 404 for the series and a null name for an episode.
        """

        if request.kind is not MetadataKind.SERIES or request.identifier.namespace != "tvdb":
            return None
        try:
            payload = self._request(
                f"series/{quote(request.identifier.value, safe='')}/extended?meta=episodes"
            )
        except MetadataNotFound:
            return None
        data = object_value(payload.get("data"))
        if data is None:
            raise ValueError("TVDB series response has no data")
        name = text_value(data.get("name"))
        if not name:
            raise ValueError("TVDB series response has no name")
        # TVDB describes a series and its episodes in the series' original language.
        english: JsonObject = {}
        english_episodes: dict[int, JsonObject] = {}
        if text_value(data.get("originalLanguage")) != _ENGLISH:
            english = self._english_series(request.identifier.value)
            english_episodes = self._english_episodes(request.identifier.value)
        title = _translated("name", english, data)
        tvdb_id = integer_value(data.get("id"))
        identifiers = [
            MetadataIdentifier(
                "tvdb", str(tvdb_id) if tvdb_id is not None else request.identifier.value
            )
        ]
        for remote in objects_value(data.get("remoteIds")):
            source = text_value(remote.get("sourceName")).lower()
            value = text_value(remote.get("id"))
            namespace = {"themoviedb.com": "tmdb", "imdb": "imdb"}.get(source)
            if namespace and value:
                identifiers.append(MetadataIdentifier(namespace, value))
        first_aired = _date(text_value(data.get("firstAired")))
        # v4 states the series' own artwork as a single `image`, and landscape
        # backgrounds live under `artworks` with `type == 3`.
        images: list[MetadataImage] = []
        poster = text_value(data.get("image"))
        if poster:
            images.append(MetadataImage("poster", poster))
        fanart = _fanart(data.get("artworks"))
        if fanart:
            images.append(MetadataImage("fanart", fanart))
        return MetadataResult(
            MetadataKind.SERIES,
            title,
            tuple(identifiers),
            original_title=_original_title(name, title),
            original_language=text_value(data.get("originalLanguage")),
            year=first_aired.year if first_aired is not None else None,
            overview=_translated("overview", english, data),
            runtime_minutes=integer_value(data.get("averageRuntime")),
            genres=string_tuple(data.get("genres")),
            alternate_titles=_aliases(data),
            status=_nested_name(data.get("status")),
            network=_network(data.get("originalNetwork")),
            original_country=_COUNTRIES.get(text_value(data.get("originalCountry")).lower(), ""),
            images=tuple(images),
            trailer_id=_trailer_id(data.get("trailers")),
            episodes=tuple(
                episode
                for value in objects_value(data.get("episodes"))
                if (episode := _episode(value, english_episodes)) is not None
            ),
        )

    def explore_title(self, request: MetadataExploreQuery) -> MetadataTitleExplore | None:
        if request.kind is not MetadataKind.SERIES:
            return None
        tvdb_value = next(
            (item.value for item in request.identifiers if item.namespace == "tvdb"), None
        )
        if not tvdb_value:
            return None
        try:
            payload = self._request(f"series/{quote(tvdb_value, safe='')}/extended")
        except MetadataNotFound:
            return None
        data = object_value(payload.get("data"))
        if data is None:
            return None
        raw_characters = sorted(
            objects_value(data.get("characters")),
            key=lambda item: integer_value(item.get("sort")) or 9999,
        )
        cast: list[MetadataCastMember] = []
        crew: list[MetadataCrewMember] = []
        seen_cast: set[int] = set()
        seen_crew: set[tuple[int, str]] = set()
        crew_roles = {"Creator", "Director", "Writer", "Showrunner", "Executive Producer"}
        for item in raw_characters:
            person_id = integer_value(item.get("peopleId"))
            name = text_value(item.get("personName"))
            if person_id is None or person_id <= 0 or not name:
                continue
            people_type = text_value(item.get("peopleType"))
            image = _artwork_url(
                text_value(item.get("personImgURL")) or text_value(item.get("image"))
            )
            if people_type == "Actor":
                if person_id in seen_cast or len(cast) >= 20:
                    continue
                seen_cast.add(person_id)
                cast.append(
                    MetadataCastMember(
                        MetadataIdentifier("tvdb", str(person_id)),
                        name,
                        character=text_value(item.get("name")),
                        image_url=image,
                    )
                )
            elif people_type in crew_roles:
                if (person_id, people_type) in seen_crew or len(crew) >= 8:
                    continue
                seen_crew.add((person_id, people_type))
                crew.append(
                    MetadataCrewMember(
                        MetadataIdentifier("tvdb", str(person_id)),
                        name,
                        people_type,
                        image_url=image,
                    )
                )
        series_id = integer_value(data.get("id"))
        page_id = str(series_id) if series_id is not None and series_id > 0 else tvdb_value
        links: list[MetadataExternalLink] = [
            MetadataExternalLink("tvdb", f"https://thetvdb.com/dereferrer/series/{page_id}")
        ]
        for remote in objects_value(data.get("remoteIds")):
            source = text_value(remote.get("sourceName")).lower()
            value = text_value(remote.get("id"))
            if source == "imdb" and _IMDB_TITLE_ID.fullmatch(value):
                links.append(MetadataExternalLink("imdb", f"https://www.imdb.com/title/{value}/"))
            elif source == "themoviedb.com" and value.isdigit():
                links.append(MetadataExternalLink("tmdb", f"https://www.themoviedb.org/tv/{value}"))
        return MetadataTitleExplore(
            cast=tuple(cast),
            crew=tuple(crew),
            external_links=tuple(links),
            original_language=text_value(data.get("originalLanguage")),
            original_country=_COUNTRIES.get(text_value(data.get("originalCountry")).lower(), ""),
        )

    def lookup_person(self, request: MetadataPersonLookup) -> MetadataPerson | None:
        if request.identifier.namespace != "tvdb":
            return None
        try:
            payload = self._request(f"people/{quote(request.identifier.value, safe='')}/extended")
        except MetadataNotFound:
            return None
        data = object_value(payload.get("data"))
        if data is None:
            return None
        name = text_value(data.get("name"))
        if not name:
            return None
        person_id = integer_value(data.get("id"))
        page_id = (
            str(person_id) if person_id is not None and person_id > 0 else request.identifier.value
        )
        biography = _english_biography(data.get("biographies"))
        links: list[MetadataExternalLink] = [
            MetadataExternalLink("tvdb", f"https://thetvdb.com/dereferrer/people/{page_id}")
        ]
        for remote in objects_value(data.get("remoteIds")):
            source = text_value(remote.get("sourceName")).lower()
            value = text_value(remote.get("id"))
            if source == "imdb" and _IMDB_NAME_ID.fullmatch(value):
                links.append(MetadataExternalLink("imdb", f"https://www.imdb.com/name/{value}/"))
        grouped: dict[tuple[str, str], tuple[MetadataCandidate, str, list[str]]] = {}
        for item in objects_value(data.get("characters")):
            series_id = integer_value(item.get("seriesId"))
            if series_id is None or series_id <= 0:
                continue
            series_obj = object_value(item.get("series"))
            title = text_value(item.get("seriesName")) or (
                text_value(series_obj.get("name")) if series_obj is not None else ""
            )
            if not title:
                continue
            series_key = str(series_id)
            people_type = text_value(item.get("peopleType"))
            dept = "cast" if people_type == "Actor" or not people_type else "crew"
            role = text_value(item.get("name")) if dept == "cast" else people_type
            key = (dept, series_key)
            existing = grouped.get(key)
            if existing is None:
                poster = (
                    _artwork_url(text_value(series_obj.get("image")))
                    if series_obj is not None
                    else ""
                )
                first_aired = (
                    _date(text_value(series_obj.get("firstAired")))
                    if series_obj is not None
                    else None
                )
                candidate = MetadataCandidate(
                    MetadataKind.SERIES,
                    MetadataIdentifier("tvdb", series_key),
                    title,
                    year=first_aired.year if first_aired is not None else None,
                    poster_url=poster,
                )
                grouped[key] = (candidate, dept, [role] if role else [])
            elif role and role not in existing[2]:
                existing[2].append(role)
        credits = tuple(
            MetadataPersonCredit(
                candidate,
                "cast" if dept == "cast" else "crew",
                role=", ".join(roles),
            )
            for candidate, dept, roles in grouped.values()
        )
        return MetadataPerson(
            identifier=MetadataIdentifier("tvdb", page_id),
            name=name,
            biography=biography,
            birthday=_date(text_value(data.get("birth"))),
            deathday=_date(text_value(data.get("death"))),
            place_of_birth=text_value(data.get("birthPlace")),
            image_url=_artwork_url(text_value(data.get("image"))),
            external_links=tuple(links),
            credits=credits,
        )

    def updated_since(self, since: datetime) -> MetadataUpdates:
        """Series identifiers TheTVDB reports modified since ``since``.

        Pages are bounded so a very wide window falls back to per-title
        refreshes instead of downloading tens of thousands of update records.
        """

        aware = since.replace(tzinfo=UTC) if since.tzinfo is None else since.astimezone(UTC)
        epoch = int(aware.timestamp())
        if epoch < 0:
            return MetadataUpdates(None)
        ids: set[int] = set()
        for page in range(_MAX_UPDATE_PAGES):
            try:
                payload = self._request(f"updates?since={epoch}&type=series&page={page}")
            except MetadataNotFound:
                if page == 0:
                    return MetadataUpdates(())
                return MetadataUpdates(None)
            items = objects_value(payload.get("data"))
            before = len(ids)
            for item in items:
                entity_type = text_value(item.get("entityType")).lower()
                if entity_type and entity_type != "series":
                    continue
                record_id = integer_value(item.get("recordId"))
                if record_id is not None and record_id > 0:
                    ids.add(record_id)
                merge_to = integer_value(item.get("mergeToId"))
                if merge_to is not None and merge_to > 0:
                    ids.add(merge_to)
            links = object_value(payload.get("links"))
            has_next = links is not None and bool(links.get("next"))
            if not has_next or (not items and len(ids) == before):
                return MetadataUpdates(
                    tuple(MetadataIdentifier("tvdb", str(item)) for item in sorted(ids))
                )
        return MetadataUpdates(None)

    def _english_series(self, series: str) -> JsonObject:
        """The series' English title and description, empty when TVDB has neither."""

        try:
            payload = self._request(f"series/{quote(series, safe='')}/translations/{_ENGLISH}")
        except MetadataNotFound:
            return {}
        return _translation(payload)

    def _english_episodes(self, series: str) -> dict[int, JsonObject]:
        """English episode records by episode id, read page by page.

        Pages are counted rather than followed: the next page's link names
        TVDB's own host, which a configured proxy address must not leave.
        """

        episodes: dict[int, JsonObject] = {}
        for page in count():
            try:
                payload = self._request(
                    f"series/{quote(series, safe='')}/episodes/default/{_ENGLISH}?page={page}"
                )
            except MetadataNotFound:
                if page == 0:
                    break
                # Past its last page TVDB answers an empty one, never a 404.
                raise ValueError("TVDB episode translations ended early") from None
            data = _translation(payload)
            listed = {
                identifier: value
                for value in objects_value(data.get("episodes"))
                if (identifier := integer_value(value.get("id"))) is not None
            }
            # A page that adds nothing ends the list whatever its links say.
            if listed.keys() <= episodes.keys():
                break
            episodes |= listed
            links = object_value(payload.get("links"))
            if links is not None and not links.get("next"):
                break
        return episodes


#: TVDB names languages by their ISO 639-2 code.
_ENGLISH = "eng"
#: Cap `/updates` pagination so a wide window falls back to per-title checks.
_MAX_UPDATE_PAGES = 20


#: TVDB v4 states ``originalCountry`` as a lowercase ISO 3166-1 alpha-3 code;
#: the contract carries alpha-2. Every officially assigned code is listed; any
#: other value is reported as unknown rather than guessed.
_COUNTRIES: dict[str, str] = {
    "abw": "AW",
    "afg": "AF",
    "ago": "AO",
    "aia": "AI",
    "ala": "AX",
    "alb": "AL",
    "and": "AD",
    "are": "AE",
    "arg": "AR",
    "arm": "AM",
    "asm": "AS",
    "ata": "AQ",
    "atf": "TF",
    "atg": "AG",
    "aus": "AU",
    "aut": "AT",
    "aze": "AZ",
    "bdi": "BI",
    "bel": "BE",
    "ben": "BJ",
    "bes": "BQ",
    "bfa": "BF",
    "bgd": "BD",
    "bgr": "BG",
    "bhr": "BH",
    "bhs": "BS",
    "bih": "BA",
    "blm": "BL",
    "blr": "BY",
    "blz": "BZ",
    "bmu": "BM",
    "bol": "BO",
    "bra": "BR",
    "brb": "BB",
    "brn": "BN",
    "btn": "BT",
    "bvt": "BV",
    "bwa": "BW",
    "caf": "CF",
    "can": "CA",
    "cck": "CC",
    "che": "CH",
    "chl": "CL",
    "chn": "CN",
    "civ": "CI",
    "cmr": "CM",
    "cod": "CD",
    "cog": "CG",
    "cok": "CK",
    "col": "CO",
    "com": "KM",
    "cpv": "CV",
    "cri": "CR",
    "cub": "CU",
    "cuw": "CW",
    "cxr": "CX",
    "cym": "KY",
    "cyp": "CY",
    "cze": "CZ",
    "deu": "DE",
    "dji": "DJ",
    "dma": "DM",
    "dnk": "DK",
    "dom": "DO",
    "dza": "DZ",
    "ecu": "EC",
    "egy": "EG",
    "eri": "ER",
    "esh": "EH",
    "esp": "ES",
    "est": "EE",
    "eth": "ET",
    "fin": "FI",
    "fji": "FJ",
    "flk": "FK",
    "fra": "FR",
    "fro": "FO",
    "fsm": "FM",
    "gab": "GA",
    "gbr": "GB",
    "geo": "GE",
    "ggy": "GG",
    "gha": "GH",
    "gib": "GI",
    "gin": "GN",
    "glp": "GP",
    "gmb": "GM",
    "gnb": "GW",
    "gnq": "GQ",
    "grc": "GR",
    "grd": "GD",
    "grl": "GL",
    "gtm": "GT",
    "guf": "GF",
    "gum": "GU",
    "guy": "GY",
    "hkg": "HK",
    "hmd": "HM",
    "hnd": "HN",
    "hrv": "HR",
    "hti": "HT",
    "hun": "HU",
    "idn": "ID",
    "imn": "IM",
    "ind": "IN",
    "iot": "IO",
    "irl": "IE",
    "irn": "IR",
    "irq": "IQ",
    "isl": "IS",
    "isr": "IL",
    "ita": "IT",
    "jam": "JM",
    "jey": "JE",
    "jor": "JO",
    "jpn": "JP",
    "kaz": "KZ",
    "ken": "KE",
    "kgz": "KG",
    "khm": "KH",
    "kir": "KI",
    "kna": "KN",
    "kor": "KR",
    "kwt": "KW",
    "lao": "LA",
    "lbn": "LB",
    "lbr": "LR",
    "lby": "LY",
    "lca": "LC",
    "lie": "LI",
    "lka": "LK",
    "lso": "LS",
    "ltu": "LT",
    "lux": "LU",
    "lva": "LV",
    "mac": "MO",
    "maf": "MF",
    "mar": "MA",
    "mco": "MC",
    "mda": "MD",
    "mdg": "MG",
    "mdv": "MV",
    "mex": "MX",
    "mhl": "MH",
    "mkd": "MK",
    "mli": "ML",
    "mlt": "MT",
    "mmr": "MM",
    "mne": "ME",
    "mng": "MN",
    "mnp": "MP",
    "moz": "MZ",
    "mrt": "MR",
    "msr": "MS",
    "mtq": "MQ",
    "mus": "MU",
    "mwi": "MW",
    "mys": "MY",
    "myt": "YT",
    "nam": "NA",
    "ncl": "NC",
    "ner": "NE",
    "nfk": "NF",
    "nga": "NG",
    "nic": "NI",
    "niu": "NU",
    "nld": "NL",
    "nor": "NO",
    "npl": "NP",
    "nru": "NR",
    "nzl": "NZ",
    "omn": "OM",
    "pak": "PK",
    "pan": "PA",
    "pcn": "PN",
    "per": "PE",
    "phl": "PH",
    "plw": "PW",
    "png": "PG",
    "pol": "PL",
    "pri": "PR",
    "prk": "KP",
    "prt": "PT",
    "pry": "PY",
    "pse": "PS",
    "pyf": "PF",
    "qat": "QA",
    "reu": "RE",
    "rou": "RO",
    "rus": "RU",
    "rwa": "RW",
    "sau": "SA",
    "sdn": "SD",
    "sen": "SN",
    "sgp": "SG",
    "sgs": "GS",
    "shn": "SH",
    "sjm": "SJ",
    "slb": "SB",
    "sle": "SL",
    "slv": "SV",
    "smr": "SM",
    "som": "SO",
    "spm": "PM",
    "srb": "RS",
    "ssd": "SS",
    "stp": "ST",
    "sur": "SR",
    "svk": "SK",
    "svn": "SI",
    "swe": "SE",
    "swz": "SZ",
    "sxm": "SX",
    "syc": "SC",
    "syr": "SY",
    "tca": "TC",
    "tcd": "TD",
    "tgo": "TG",
    "tha": "TH",
    "tjk": "TJ",
    "tkl": "TK",
    "tkm": "TM",
    "tls": "TL",
    "ton": "TO",
    "tto": "TT",
    "tun": "TN",
    "tur": "TR",
    "tuv": "TV",
    "twn": "TW",
    "tza": "TZ",
    "uga": "UG",
    "ukr": "UA",
    "umi": "UM",
    "ury": "UY",
    "usa": "US",
    "uzb": "UZ",
    "vat": "VA",
    "vct": "VC",
    "ven": "VE",
    "vgb": "VG",
    "vir": "VI",
    "vnm": "VN",
    "vut": "VU",
    "wlf": "WF",
    "wsm": "WS",
    "yem": "YE",
    "zaf": "ZA",
    "zmb": "ZM",
    "zwe": "ZW",
}


def _aliases(data: Mapping[str, object]) -> tuple[MetadataAlternateTitle, ...]:
    """Aliases in English or the series' original language.

    Popular series carry dozens of translated aliases; every one becomes a
    claim binding and a search term, while releases are named in English or
    the original language (ADR-0054). An alias with no stated language is kept.
    """

    languages = {"", _ENGLISH, text_value(data.get("originalLanguage"))}
    return tuple(
        MetadataAlternateTitle(alias, "tvdb")
        for item in objects_value(data.get("aliases"))
        if (alias := text_value(item.get("name"))) and text_value(item.get("language")) in languages
    )


def _distance(term: str, candidate: MetadataCandidate) -> int:
    """0 for a title that is the term, 1 for one that holds it, 2 for any other."""

    wanted = _folded(term)
    titles = (_folded(candidate.title), _folded(candidate.original_title))
    if wanted in titles:
        return 0
    return 1 if any(wanted in title for title in titles) else 2


def _folded(text: str) -> str:
    return " ".join(text.casefold().split())


def _object_id(value: object) -> int | None:
    text = text_value(value)
    _prefix, separator, tail = text.rpartition("-")
    return integer_value(tail) if separator else None


def _translation(payload: Mapping[str, object]) -> JsonObject:
    data = object_value(payload.get("data"))
    if data is None:
        raise ValueError("TVDB translation response has no data")
    return data


def _translated(field: str, english: JsonObject, original: JsonObject) -> str:
    """One text in English, or in the original language when not translated."""

    return text_value(english.get(field)) or text_value(original.get(field))


def _original_title(name: str, title: str) -> str:
    """The original-language name, stated only where the shown title differs."""

    return name if name != title else ""


def _episode(value: JsonObject, english: Mapping[int, JsonObject]) -> EpisodeMetadata | None:
    identifier = integer_value(value.get("id"))
    season = integer_value(value.get("seasonNumber"))
    number = integer_value(value.get("number"))
    if identifier is None or season is None or number is None:
        return None
    return EpisodeMetadata(
        MetadataIdentifier("tvdb", str(identifier)),
        season,
        number,
        _translated("name", english.get(identifier, {}), value),
        air_date=_date(text_value(value.get("aired"))),
        absolute_number=integer_value(value.get("absoluteNumber")),
        overview=_translated("overview", english.get(identifier, {}), value),
        runtime_minutes=integer_value(value.get("runtime")),
        image_url=_artwork_url(text_value(value.get("image"))),
    )


def _artwork_url(value: str) -> str:
    """An episode's image, which TVDB states as an address or as a path on its artwork host."""

    return f"https://artworks.thetvdb.com{value}" if value.startswith("/") else value


def _nested_name(value: object) -> str:
    item = object_value(value)
    return text_value(item.get("name")) if item is not None else text_value(value)


def _network(value: object) -> str:
    item = object_value(value)
    return text_value(item.get("name")) if item is not None else ""


_YOUTUBE_ID = re.compile(r"[A-Za-z0-9_-]{11}")
_YOUTUBE_HOSTS = frozenset(
    {
        "youtube.com",
        "www.youtube.com",
        "m.youtube.com",
        "youtube-nocookie.com",
        "www.youtube-nocookie.com",
    }
)


def _fanart(value: object) -> str:
    best_url = ""
    best_score = 0
    for item in objects_value(value):
        if integer_value(item.get("type")) != 3:
            continue
        url = text_value(item.get("image"))
        if not url:
            continue
        score = integer_value(item.get("score")) or 0
        if not best_url or score > best_score:
            best_url = url
            best_score = score
    return best_url


def _youtube_id(url: str) -> str:
    if not url:
        return ""
    parsed = urlsplit(url)
    if parsed.scheme.lower() not in {"http", "https"}:
        return ""
    hostname = (parsed.hostname or "").lower()
    candidate = ""
    if hostname in _YOUTUBE_HOSTS:
        if parsed.path == "/watch":
            candidate = parse_qs(parsed.query).get("v", [""])[0]
        elif parsed.path.startswith("/embed/"):
            candidate = parsed.path.removeprefix("/embed/").split("/", 1)[0]
    elif hostname in {"youtu.be", "www.youtu.be"}:
        candidate = parsed.path.lstrip("/").split("/", 1)[0]
    return candidate if _YOUTUBE_ID.fullmatch(candidate) else ""


def _trailer_id(value: object) -> str:
    fallback = ""
    for item in objects_value(value):
        video_id = _youtube_id(text_value(item.get("url")))
        if not video_id:
            continue
        if text_value(item.get("language")) == _ENGLISH:
            return video_id
        if not fallback:
            fallback = video_id
    return fallback


def _date(value: str) -> date | None:
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


_IMDB_TITLE_ID = re.compile(r"tt\d+")
_IMDB_NAME_ID = re.compile(r"nm\d+")


def _english_biography(value: object) -> str:
    fallback = ""
    for item in objects_value(value):
        text = text_value(item.get("biography"))
        if not text:
            continue
        if text_value(item.get("language")) == _ENGLISH:
            return text
        if not fallback:
            fallback = text
    return fallback
