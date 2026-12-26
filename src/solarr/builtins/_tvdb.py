"""Official TVDB metadata provider using login-issued bearer tokens."""

from __future__ import annotations

import json
from collections.abc import Mapping
from datetime import date
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import Request

from solarr_plugin_api import (
    EpisodeMetadata,
    MetadataAlternateTitle,
    MetadataCandidate,
    MetadataIdentifier,
    MetadataImage,
    MetadataKind,
    MetadataLookup,
    MetadataQuery,
    MetadataResult,
    ProbeResult,
)

from ._http import require_http_url
from ._metadata_http import (
    MetadataNotFound,
    integer_value,
    json_request,
    object_value,
    objects_value,
    string_tuple,
    text_value,
)


class TvdbMetadataProvider:
    def __init__(self, configuration: Mapping[str, str]) -> None:
        self._api_key = configuration["api_key"]
        self._pin = configuration.get("pin", "")
        self._base_url = require_http_url(
            configuration.get("base_url", "https://api4.thetvdb.com/v4"), "TVDB base URL"
        ).rstrip("/")
        self._timeout = float(configuration.get("timeout", "10"))
        self._token: str | None = None

    def _login(self) -> str:
        body: dict[str, str] = {"apikey": self._api_key}
        if self._pin:
            body["pin"] = self._pin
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
        data = object_value(payload.get("data"))
        token = text_value(data.get("token")) if data is not None else ""
        if not token:
            raise ValueError("TVDB login response has no token")
        self._token = token
        return token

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
                raise
        raise RuntimeError("unreachable")  # pragma: no cover

    def probe(self) -> ProbeResult:
        try:
            self._login()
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
            title = text_value(item.get("name"))
            if tvdb_id is None or not title:
                continue
            candidates.append(
                MetadataCandidate(
                    MetadataKind.SERIES,
                    MetadataIdentifier("tvdb", str(tvdb_id)),
                    title,
                    year=integer_value(item.get("year")),
                    overview=text_value(item.get("overview")),
                    poster_url=text_value(item.get("image_url")),
                )
            )
            if len(candidates) == request.limit:
                break
        return tuple(candidates)

    def lookup(self, request: MetadataLookup) -> MetadataResult | None:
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
        title = text_value(data.get("name"))
        if not title:
            raise ValueError("TVDB series response has no name")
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
        # v4 states the series' own artwork as a single `image`. Carried here
        # because the host serves cover art from what a lookup recorded, so a
        # provider that resolves a series without one leaves it with no poster.
        poster = text_value(data.get("image"))
        return MetadataResult(
            MetadataKind.SERIES,
            title,
            tuple(identifiers),
            original_title=text_value(data.get("originalName")),
            original_language=text_value(data.get("originalLanguage")),
            year=first_aired.year if first_aired is not None else None,
            overview=text_value(data.get("overview")),
            runtime_minutes=integer_value(data.get("averageRuntime")),
            genres=string_tuple(data.get("genres")),
            alternate_titles=_aliases(data),
            status=_nested_name(data.get("status")),
            network=_network(data.get("originalNetwork")),
            original_country=_COUNTRIES.get(text_value(data.get("originalCountry")).lower(), ""),
            images=(MetadataImage("poster", poster),) if poster else (),
            episodes=tuple(
                episode
                for value in objects_value(data.get("episodes"))
                if (episode := _episode(value)) is not None
            ),
        )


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

    languages = {"", "eng", text_value(data.get("originalLanguage"))}
    return tuple(
        MetadataAlternateTitle(alias, "tvdb")
        for item in objects_value(data.get("aliases"))
        if (alias := text_value(item.get("name"))) and text_value(item.get("language")) in languages
    )


def _object_id(value: object) -> int | None:
    text = text_value(value)
    _prefix, separator, tail = text.rpartition("-")
    return integer_value(tail) if separator else None


def _episode(value: dict[str, object]) -> EpisodeMetadata | None:
    identifier = integer_value(value.get("id"))
    season = integer_value(value.get("seasonNumber"))
    number = integer_value(value.get("number"))
    if identifier is None or season is None or number is None:
        return None
    return EpisodeMetadata(
        MetadataIdentifier("tvdb", str(identifier)),
        season,
        number,
        text_value(value.get("name")),
        air_date=_date(text_value(value.get("aired"))),
        absolute_number=integer_value(value.get("absoluteNumber")),
        overview=text_value(value.get("overview")),
        runtime_minutes=integer_value(value.get("runtime")),
    )


def _nested_name(value: object) -> str:
    item = object_value(value)
    return text_value(item.get("name")) if item is not None else text_value(value)


def _network(value: object) -> str:
    item = object_value(value)
    return text_value(item.get("name")) if item is not None else ""


def _date(value: str) -> date | None:
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None
