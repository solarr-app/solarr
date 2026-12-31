"""Keyless Audible public catalog metadata provider.

Audible exposes catalog search and product lookups without credentials across
per-marketplace hosts (``api.audible.<region>``). Each configured instance
owns one marketplace region and tags emitted identifiers with ``<region>:<asin>``
so a multi-region host can route lookups directly to the matching instance.
"""

from __future__ import annotations

import math
import re
from collections.abc import Mapping
from datetime import UTC, date, datetime
from html import unescape
from urllib.parse import quote
from urllib.request import Request

from solarr_plugin_api import (
    DiscoveryFeed,
    MetadataAlternateTitle,
    MetadataCandidate,
    MetadataCollection,
    MetadataCollectionDetail,
    MetadataCredit,
    MetadataCrewMember,
    MetadataDiscoveryPage,
    MetadataDiscoveryQuery,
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
    MetadataRating,
    MetadataResult,
    MetadataTitleExplore,
    ProbeResult,
)

from ._http import require_http_url
from ._metadata_http import (
    JsonObject,
    MetadataNotFound,
    float_value,
    integer_value,
    json_request,
    object_value,
    objects_value,
    string_tuple,
    text_value,
)

AUDIBLE_REGIONS: tuple[tuple[str, str], ...] = (
    ("com", "United States (audible.com)"),
    ("co.uk", "United Kingdom (audible.co.uk)"),
    ("ca", "Canada (audible.ca)"),
    ("com.au", "Australia (audible.com.au)"),
    ("de", "Germany (audible.de)"),
    ("fr", "France (audible.fr)"),
    ("it", "Italy (audible.it)"),
    ("es", "Spain (audible.es)"),
    ("co.jp", "Japan (audible.co.jp)"),
    ("in", "India (audible.in)"),
    ("com.br", "Brazil (audible.com.br)"),
)
_REGION_CODES = frozenset(code for code, _label in AUDIBLE_REGIONS)
_SEARCH_GROUPS = "contributors,product_desc,product_attrs,media,series,rating"
_LOOKUP_GROUPS = (
    "contributors,product_desc,product_extended_attrs,product_attrs,"
    "media,rating,series,category_ladders,product_details"
)
_IMAGE_SIZES = "500,1000,2400"
_MAX_PAGE_SIZE = 50
_FEED_SORTS: dict[DiscoveryFeed, str] = {
    DiscoveryFeed.TRENDING: "BestSellers",
    DiscoveryFeed.POPULAR: "BestSellers",
    DiscoveryFeed.UPCOMING: "-ReleaseDate",
    DiscoveryFeed.TOP_RATED: "AvgRating",
}
_PODCAST_CONTENT_TYPES = frozenset({"show", "episode", "podcast"})
_TAGS = re.compile(r"<[^>]+>")


class AudibleMetadataProvider:
    def __init__(self, configuration: Mapping[str, str]) -> None:
        region = configuration.get("region", "com").strip().casefold()
        if region not in _REGION_CODES:
            allowed = ", ".join(code for code, _label in AUDIBLE_REGIONS)
            raise ValueError(f"Audible region must be one of: {allowed}")
        self._region = region
        self._base_url = require_http_url(
            configuration.get("base_url", f"https://api.audible.{region}"),
            "Audible base URL",
        ).rstrip("/")
        self._timeout = float(configuration.get("timeout", "10"))

    def _get(self, path: str) -> JsonObject:
        request = Request(
            f"{self._base_url}/{path.lstrip('/')}",
            headers={"Accept": "application/json"},
        )
        return json_request(request, timeout=self._timeout)

    def probe(self) -> ProbeResult:
        try:
            self._get("1.0/catalog/products?num_results=1&products_sort_by=Relevance")
        except Exception:  # noqa: BLE001 -- adapter probe contains its transport errors
            return ProbeResult(False, "Audible probe failed")
        return ProbeResult(True, "Audible responded")

    def search(self, request: MetadataQuery) -> tuple[MetadataCandidate, ...]:
        if request.kind is not MetadataKind.AUDIOBOOK:
            return ()
        try:
            payload = self._get(
                "1.0/catalog/products"
                f"?response_groups={_SEARCH_GROUPS}"
                f"&image_sizes={_IMAGE_SIZES}"
                f"&num_results={request.limit}"
                "&products_sort_by=Relevance"
                f"&keywords={quote(request.term, safe='')}"
            )
        except MetadataNotFound:
            return ()
        candidates = self._candidates(objects_value(payload.get("products")), request.limit)
        return candidates

    def browse(self, request: MetadataDiscoveryQuery) -> MetadataDiscoveryPage:
        if request.kind is not MetadataKind.AUDIOBOOK:
            return MetadataDiscoveryPage(())
        sort_by = _FEED_SORTS[request.feed]
        num_results = min(request.limit, _MAX_PAGE_SIZE)
        api_page = request.page - 1
        try:
            payload = self._get(
                "1.0/catalog/products"
                f"?response_groups={_SEARCH_GROUPS}"
                f"&image_sizes={_IMAGE_SIZES}"
                f"&num_results={num_results}"
                f"&page={api_page}"
                f"&products_sort_by={sort_by}"
            )
        except MetadataNotFound:
            return MetadataDiscoveryPage(())
        products = objects_value(payload.get("products"))
        total_results = integer_value(payload.get("total_results"))
        has_more = (
            bool(products)
            and total_results is not None
            and request.page * num_results < total_results
        )
        if request.feed is DiscoveryFeed.UPCOMING:
            # Latest release first: once a page reaches what is already out, so is all after it.
            today = datetime.now(UTC).date()
            released = [(product, _release_date(product)) for product in products]
            has_more = has_more and all(day is None or day > today for _, day in released)
            products = tuple(
                product for product, day in released if day is not None and day > today
            )
        return MetadataDiscoveryPage(self._candidates(products, request.limit), has_more=has_more)

    def _candidates(
        self, products: tuple[JsonObject, ...], limit: int
    ) -> tuple[MetadataCandidate, ...]:
        candidates: list[MetadataCandidate] = []
        for product in products:
            if _is_podcast(product):
                continue
            asin = text_value(product.get("asin"))
            title = text_value(product.get("title"))
            if not asin or not title:
                continue
            released = _release_date(product)
            credits = _credits(product)
            rating = _rating(product.get("rating"))
            rating_value = (
                rating.value
                if rating is not None and (rating.value > 0 or rating.votes > 0)
                else None
            )
            candidates.append(
                MetadataCandidate(
                    MetadataKind.AUDIOBOOK,
                    MetadataIdentifier("audible", f"{self._region}:{asin}"),
                    title,
                    year=released.year if released is not None else None,
                    overview=_plain_text(
                        product.get("publisher_summary") or product.get("merchandising_summary")
                    ),
                    poster_url=_largest_image(product.get("product_images")),
                    authors=tuple(credit.name for credit in credits if credit.role == "author"),
                    narrators=tuple(credit.name for credit in credits if credit.role == "narrator"),
                    abridged=_abridged(product.get("format_type")),
                    rating=rating_value,
                )
            )
            if len(candidates) == limit:
                break
        return tuple(candidates)

    def lookup(self, request: MetadataLookup) -> MetadataResult | None:
        if request.kind is not MetadataKind.AUDIOBOOK:
            return None
        if request.identifier.namespace != "audible":
            return None
        asin = _match_region_asin(request.identifier.value, self._region)
        if asin is None:
            return None
        try:
            payload = self._get(
                f"1.0/catalog/products/{quote(asin, safe='')}"
                f"?response_groups={_LOOKUP_GROUPS}"
                f"&image_sizes={_IMAGE_SIZES}"
            )
        except MetadataNotFound:
            return None
        product = object_value(payload.get("product"))
        if product is None or _is_podcast(product):
            return None
        title = text_value(product.get("title"))
        if not title:
            # How Audible answers, with 200, for an ASIN it does not know here.
            return None
        product_asin = text_value(product.get("asin"))
        if not product_asin:
            raise ValueError("Audible product response has no asin")
        released = _release_date(product)
        poster = _largest_image(product.get("product_images"))
        runtime = integer_value(product.get("runtime_length_min"))
        rating = _rating(product.get("rating"))
        subtitle = text_value(product.get("subtitle"))
        return MetadataResult(
            MetadataKind.AUDIOBOOK,
            title,
            (MetadataIdentifier("audible", f"{self._region}:{product_asin}"),),
            alternate_titles=(
                (MetadataAlternateTitle(f"{title}: {subtitle}", "audible"),) if subtitle else ()
            ),
            original_language=text_value(product.get("language")),
            year=released.year if released is not None else None,
            overview=_plain_text(
                product.get("publisher_summary") or product.get("merchandising_summary")
            ),
            runtime_minutes=runtime if runtime is not None and runtime >= 0 else None,
            genres=_genres(product.get("category_ladders")),
            images=(MetadataImage("poster", poster),) if poster else (),
            ratings=(rating,) if rating is not None else (),
            collection=_series_collection(product.get("series"), self._region),
            credits=_credits(product),
            publisher=text_value(product.get("publisher_name")),
            release_date=released,
            abridged=_abridged(product.get("format_type")),
        )

    def explore_title(self, request: MetadataExploreQuery) -> MetadataTitleExplore | None:
        if request.kind is not MetadataKind.AUDIOBOOK:
            return None
        asin: str | None = None
        for identifier in request.identifiers:
            if identifier.namespace != "audible":
                continue
            asin = _match_region_asin(identifier.value, self._region)
            if asin is not None:
                break
        if asin is None:
            return None
        try:
            payload = self._get(
                f"1.0/catalog/products/{quote(asin, safe='')}"
                f"?response_groups={_LOOKUP_GROUPS},relationships"
                f"&image_sizes={_IMAGE_SIZES}"
            )
        except MetadataNotFound:
            return None
        product = object_value(payload.get("product"))
        if product is None or _is_podcast(product) or not text_value(product.get("title")):
            return None
        product_asin = text_value(product.get("asin")) or asin
        crew: list[MetadataCrewMember] = []
        for credit in _credits(product):
            if credit.role not in ("author", "narrator"):
                continue
            person_id = _person_identifier(self._region, credit.role, credit.name)
            if person_id is None:
                continue
            crew.append(
                MetadataCrewMember(
                    person_id,
                    credit.name,
                    "Author" if credit.role == "author" else "Narrator",
                )
            )
        similar = self._similar(product_asin)
        collection = self._series_detail(product.get("series"))
        links = (
            MetadataExternalLink(
                "audible", f"https://www.audible.{self._region}/pd/{quote(product_asin, safe='')}"
            ),
        )
        return MetadataTitleExplore(
            crew=tuple(crew),
            collection=collection,
            similar=similar,
            external_links=links,
            original_language=text_value(product.get("language")),
        )

    def _similar(self, asin: str) -> tuple[MetadataCandidate, ...]:
        try:
            payload = self._get(
                f"1.0/catalog/products/{quote(asin, safe='')}/sims"
                f"?response_groups={_SEARCH_GROUPS}"
                f"&image_sizes={_IMAGE_SIZES}"
                "&num_results=20"
            )
        except (MetadataNotFound, OSError, ValueError):
            return ()
        return self._candidates(objects_value(payload.get("products")), 20)

    def _series_detail(self, value: object) -> MetadataCollectionDetail | None:
        series_collection = _series_collection(value, self._region)
        if series_collection is None:
            return None
        series_asin = _match_region_asin(series_collection.identifier.value, self._region)
        if series_asin is None:
            return None
        try:
            payload = self._get(
                f"1.0/catalog/products/{quote(series_asin, safe='')}?response_groups=relationships"
            )
        except (MetadataNotFound, OSError, ValueError):
            return None
        parent = object_value(payload.get("product"))
        if parent is None:
            return None
        children: list[tuple[tuple[int, float, str], str]] = []
        seen_asins: set[str] = set()
        for rel in objects_value(parent.get("relationships")):
            if (
                text_value(rel.get("relationship_type")) != "series"
                or text_value(rel.get("relationship_to_product")) != "child"
            ):
                continue
            child_asin = text_value(rel.get("asin"))
            if not child_asin or child_asin in seen_asins:
                continue
            seen_asins.add(child_asin)
            children.append((_series_sort_key(rel.get("sort")), child_asin))
        children.sort(key=lambda entry: entry[0])
        ordered_asins = [child_asin for _, child_asin in children[:20]]
        if not ordered_asins:
            return None
        try:
            batch = self._get(
                "1.0/catalog/products"
                f"?asins={quote(','.join(ordered_asins), safe=',')}"
                f"&response_groups={_SEARCH_GROUPS}"
                f"&image_sizes={_IMAGE_SIZES}"
                "&products_sort_by=Relevance"
            )
        except (MetadataNotFound, OSError, ValueError):
            return None
        by_asin = {
            candidate.identifier.value.split(":", 1)[-1]: candidate
            for candidate in self._candidates(objects_value(batch.get("products")), 20)
        }
        items = tuple(by_asin[child] for child in ordered_asins if child in by_asin)
        if not items:
            return None
        return MetadataCollectionDetail(
            series_collection.title, series_collection.identifier, items=items
        )

    def lookup_person(self, request: MetadataPersonLookup) -> MetadataPerson | None:
        if request.identifier.namespace != "audible":
            return None
        parts = request.identifier.value.split(":", 2)
        if len(parts) != 3:
            return None
        region, role_kind, raw_name = parts
        name = raw_name.strip()
        if region.casefold() != self._region or role_kind not in ("author", "narrator") or not name:
            return None
        try:
            payload = self._get(
                "1.0/catalog/products"
                f"?response_groups={_SEARCH_GROUPS}"
                f"&image_sizes={_IMAGE_SIZES}"
                "&num_results=50"
                "&products_sort_by=Relevance"
                f"&{role_kind}={quote(name, safe='')}"
            )
        except MetadataNotFound:
            return None
        candidates = self._candidates(objects_value(payload.get("products")), 50)
        if not candidates:
            return None
        role_label = "Author" if role_kind == "author" else "Narrator"
        credits = tuple(
            MetadataPersonCredit(candidate, "crew", role=role_label) for candidate in candidates
        )
        return MetadataPerson(
            identifier=request.identifier,
            name=name,
            known_for=role_label,
            credits=credits,
        )


def _match_region_asin(value: str, region: str) -> str | None:
    if ":" not in value:
        asin = value.strip()
        return asin or None
    prefix, asin = value.split(":", 1)
    if prefix.strip().casefold() != region:
        return None
    stripped = asin.strip()
    return stripped or None


def _is_podcast(product: JsonObject) -> bool:
    delivery = text_value(product.get("content_delivery_type")).casefold()
    if "podcast" in delivery:
        return True
    return text_value(product.get("content_type")).casefold() in _PODCAST_CONTENT_TYPES


def _credits(product: JsonObject) -> tuple[MetadataCredit, ...]:
    credits: list[MetadataCredit] = []
    seen: set[tuple[str, str]] = set()

    def add(role: str, name: str) -> None:
        key = (role, name)
        if not role or not name or key in seen:
            return
        seen.add(key)
        credits.append(MetadataCredit(role, name))

    for name in string_tuple(product.get("authors")):
        add("author", name)
    for name in string_tuple(product.get("narrators")):
        add("narrator", name)
    for item in objects_value(product.get("contributors")):
        add(text_value(item.get("role")).casefold(), text_value(item.get("name")))
    return tuple(credits)


def _largest_image(value: object) -> str:
    images = object_value(value)
    if images is None:
        return ""
    best_size = -1
    best_url = ""
    for key, raw_url in images.items():
        if not (key.isascii() and key.isdigit()):
            continue
        url = text_value(raw_url)
        size = int(key)
        if url and size > best_size:
            best_size = size
            best_url = url
    return best_url


def _abridged(value: object) -> bool | None:
    kind = text_value(value).casefold()
    if kind == "abridged":
        return True
    if kind == "unabridged":
        return False
    return None


def _rating(value: object) -> MetadataRating | None:
    overall = object_value((object_value(value) or {}).get("overall_distribution"))
    if overall is None:
        return None
    score = float_value(overall.get("average_rating"))
    if score is None:
        raw_display = text_value(overall.get("display_average_rating"))
        if raw_display:
            try:
                score = float(raw_display)
            except ValueError:
                score = None
    if score is None or not math.isfinite(score) or score < 0:
        return None
    votes = max(0, integer_value(overall.get("num_ratings")) or 0)
    return MetadataRating("audible", round(min(10.0, score * 2.0), 4), votes)


def _series_collection(value: object, region: str) -> MetadataCollection | None:
    for item in objects_value(value):
        title = text_value(item.get("title"))
        asin = text_value(item.get("asin"))
        if title and asin:
            return MetadataCollection(
                title,
                MetadataIdentifier("audible", f"{region}:{asin}"),
                position=text_value(item.get("sequence")),
            )
    return None


def _genres(value: object) -> tuple[str, ...]:
    genres: list[str] = []
    seen: set[str] = set()
    for ladder in objects_value(value):
        for entry in objects_value(ladder.get("ladder")):
            name = text_value(entry.get("name"))
            folded = name.casefold()
            if name and folded not in seen:
                seen.add(folded)
                genres.append(name)
    return tuple(genres)


def _release_date(product: JsonObject) -> date | None:
    for field in ("release_date", "issue_date", "publication_datetime"):
        parsed = _date(text_value(product.get(field)))
        if parsed is not None:
            return parsed
    return None


def _date(value: str) -> date | None:
    if not value:
        return None
    candidate = value.split("T", 1)[0] if "T" in value else value
    try:
        return date.fromisoformat(candidate)
    except ValueError:
        return None


def _plain_text(value: object) -> str:
    return unescape(_TAGS.sub("", text_value(value))).strip()


def _person_identifier(region: str, role_kind: str, name: str) -> MetadataIdentifier | None:
    clean = name.replace("/", " ").strip()
    if not clean:
        return None
    value = f"{region}:{role_kind}:{clean}"
    if len(value) > 256:
        return None
    return MetadataIdentifier("audible", value)


def _series_sort_key(value: object) -> tuple[int, float, str]:
    text = text_value(value).strip()
    try:
        return (0, float(text), text)
    except ValueError:
        return (1, 0.0, text)
