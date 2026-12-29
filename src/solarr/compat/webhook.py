"""The webhook notifier: Sonarr's and Radarr's upstream payloads, and Solarr's own."""

from __future__ import annotations

import json
from collections.abc import Mapping
from datetime import datetime
from http.client import HTTPMessage
from typing import IO, override
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener, urlopen

from solarr_plugin_api import (
    NOTIFIER_KIND,
    ConfigChoice,
    ConfigField,
    ImportNotificationPayload,
    NotificationEvent,
    NotificationFile,
    NotificationItem,
    NotificationLanguage,
    NotificationRelease,
    NotificationSubject,
    NotificationSubjectKind,
    NotifierDefinition,
    PluginManifest,
    ProbeResult,
    http_origin,
)


class _SameOriginRedirectHandler(HTTPRedirectHandler):
    @override
    def redirect_request(
        self,
        req: Request,
        fp: IO[bytes],
        code: int,
        msg: str,
        headers: HTTPMessage,
        newurl: str,
    ) -> Request | None:
        if http_origin(req.full_url) != http_origin(newurl):
            fp.close()
            raise ValueError("credential-bearing request refused a cross-origin redirect")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


_CREDENTIAL_OPENER = build_opener(_SameOriginRedirectHandler())


_DEFAULT_SECRET_HEADER = "X-Solarr-Webhook-Secret"


def _require_http_url(value: str, name: str) -> str:
    parsed = urlsplit(value)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError(f"{name} must be an absolute HTTP URL")
    return value


class WebhookNotifier:
    def __init__(self, configuration: Mapping[str, str]) -> None:
        self._url = _require_http_url(configuration["url"], "webhook URL")
        self._surface = configuration["surface"].lower()
        self._secret = configuration.get("secret")
        self._header = configuration.get("header", _DEFAULT_SECRET_HEADER)
        self._timeout = float(configuration.get("timeout", "10"))
        if "header" in configuration and self._secret is None:
            raise ValueError("webhook header requires a secret")
        if self._surface not in _PAYLOADS:
            raise ValueError("webhook surface must be sonarr, radarr or solarr")

    def probe(self) -> ProbeResult:
        request = Request(self._url, method="HEAD")
        try:
            with urlopen(request, timeout=self._timeout):
                pass
        except HTTPError:
            # An HTTP response proves the target is reachable even when it does
            # not implement HEAD or protects the webhook route.
            return ProbeResult(True, "webhook target reachable")
        except Exception:  # noqa: BLE001 -- probe is an error-containment boundary
            return ProbeResult(False, "webhook target probe failed")
        return ProbeResult(True, "webhook target reachable")

    def notify(self, event: NotificationEvent) -> None:
        if not isinstance(event.payload, ImportNotificationPayload):
            raise TypeError("webhook notifier requires an import notification payload")
        payload = event.payload
        # Neither upstream shape can say what an audiobook is (ADR-0090).
        if self._surface != "solarr" and payload.subject.kind is NotificationSubjectKind.AUDIOBOOK:
            return
        body = json.dumps(_PAYLOADS[self._surface](payload), separators=(",", ":")).encode()
        headers = {"Content-Type": "application/json"}
        if self._secret is not None:
            headers[self._header] = self._secret
        request = Request(self._url, data=body, headers=headers, method="POST")
        response = (
            _CREDENTIAL_OPENER.open(request, timeout=self._timeout)
            if self._secret is not None
            else urlopen(request, timeout=self._timeout)
        )
        with response:
            pass


def _base(payload: ImportNotificationPayload) -> dict[str, object]:
    return {
        "eventType": "Download",
        "instanceName": payload.instance_name,
        "applicationUrl": payload.application_url,
        "isUpgrade": payload.is_upgrade,
        "downloadClient": payload.download.client,
        "downloadClientType": payload.download.client_type,
        "downloadId": payload.download.id,
        "customFormatInfo": {
            "customFormats": [
                {"id": custom_format.id, "name": custom_format.name}
                for custom_format in payload.custom_formats
            ],
            "customFormatScore": payload.custom_format_score,
        },
    }


def _sonarr_payload(payload: ImportNotificationPayload) -> dict[str, object]:
    if payload.subject.kind is not NotificationSubjectKind.SERIES:
        raise ValueError("Sonarr webhook requires a series import notification")
    return {
        **_base(payload),
        "series": _series(payload.subject),
        "episodes": [_episode(item) for item in payload.items],
        "episodeFile": _file(payload.file, include_indexer_flags=False),
        "release": _release(payload.release, include_release_type=True),
    }


def _radarr_payload(payload: ImportNotificationPayload) -> dict[str, object]:
    if payload.subject.kind is not NotificationSubjectKind.MOVIE:
        raise ValueError("Radarr webhook requires a movie import notification")
    return {
        **_base(payload),
        "movie": _movie(payload.subject),
        "remoteMovie": _remote_movie(payload.subject),
        "movieFile": _file(payload.file, include_indexer_flags=True),
        "release": _release(payload.release, include_release_type=False),
    }


def _solarr_payload(payload: ImportNotificationPayload) -> dict[str, object]:
    """One shape for every kind, in Solarr's own words."""

    subject = payload.subject
    return {
        "eventType": "import",
        "kind": subject.kind.value,
        "title": subject.title,
        "authors": list(subject.authors),
        "narrators": list(subject.narrators),
        "year": subject.year or None,
        "path": subject.path,
        "files": list(payload.file.files),
        "quality": payload.file.quality,
        "release": payload.release.title,
        "indexer": payload.release.indexer,
        "downloadClient": payload.download.client,
        "isUpgrade": payload.is_upgrade,
    }


_PAYLOADS = {"sonarr": _sonarr_payload, "radarr": _radarr_payload, "solarr": _solarr_payload}


def _series(subject: NotificationSubject) -> dict[str, object]:
    return {
        "id": subject.id,
        "title": subject.title,
        "titleSlug": subject.title_slug,
        "path": subject.path,
        "tvdbId": _integer_identifier(subject, "tvdb"),
        "tvMazeId": _integer_identifier(subject, "tvmaze"),
        "tmdbId": _integer_identifier(subject, "tmdb"),
        "imdbId": subject.identifiers.get("imdb", ""),
        "type": subject.series_type,
        "year": subject.year,
        "genres": list(subject.genres),
        "tags": list(subject.tags),
        "originalLanguage": _language(subject.original_language),
        "originalCountry": subject.original_country,
    }


def _episode(item: NotificationItem) -> dict[str, object]:
    return {
        "id": item.id,
        "episodeNumber": item.number,
        "seasonNumber": item.season_number,
        "title": item.title,
        "overview": item.overview,
        "airDate": item.air_date,
        "airDateUtc": _iso(item.air_date_utc) if item.air_date_utc is not None else None,
        "seriesId": item.subject_id,
        "tvdbId": _item_integer_identifier(item, "tvdb"),
        "finaleType": item.finale_type,
    }


def _movie(subject: NotificationSubject) -> dict[str, object]:
    return {
        "id": subject.id,
        "title": subject.title,
        "year": subject.year,
        "filePath": None,
        "releaseDate": subject.release_date,
        "folderPath": subject.path,
        "tmdbId": _integer_identifier(subject, "tmdb"),
        "imdbId": subject.identifiers.get("imdb", ""),
        "overview": subject.overview,
        "genres": list(subject.genres),
        "tags": list(subject.tags),
        "originalLanguage": _language(subject.original_language),
    }


def _remote_movie(subject: NotificationSubject) -> dict[str, object]:
    return {
        "tmdbId": _integer_identifier(subject, "tmdb"),
        "imdbId": subject.identifiers.get("imdb", ""),
        "title": subject.title,
        "year": subject.year,
    }


def _file(value: NotificationFile, *, include_indexer_flags: bool) -> dict[str, object]:
    payload: dict[str, object] = {
        "id": value.id,
        "relativePath": value.relative_path,
        "path": value.path,
        "quality": value.quality,
        "qualityVersion": value.quality_version,
        "releaseGroup": value.release_group,
        "sceneName": value.scene_name,
        "size": value.size,
        "dateAdded": _iso(value.date_added),
        "languages": [_language(language) for language in value.languages],
        "sourcePath": value.source_path,
    }
    if include_indexer_flags:
        payload["indexerFlags"] = ", ".join(value.indexer_flags)
    return payload


def _release(value: NotificationRelease, *, include_release_type: bool) -> dict[str, object]:
    payload: dict[str, object] = {
        "releaseTitle": value.title,
        "indexer": value.indexer,
        "size": value.size,
        "indexerFlags": list(value.indexer_flags),
    }
    if include_release_type:
        payload["releaseType"] = value.release_type
    return payload


def _integer_identifier(subject: NotificationSubject, namespace: str) -> int:
    return int(subject.identifiers.get(namespace, "0"))


def _item_integer_identifier(item: NotificationItem, namespace: str) -> int:
    return int(item.identifiers.get(namespace, "0"))


def _language(value: NotificationLanguage | None) -> object:
    if value is None:
        return None
    return {"id": value.id, "name": value.name}


def _iso(value: datetime) -> str:
    return value.isoformat().replace("+00:00", "Z")


definition = NotifierDefinition(
    PluginManifest(
        "org.solarr.webhook",
        1,
        "1.0.0",
        1,
        frozenset({"probe", "notify", "webhook", "movie", "series", "audiobook"}),
        (
            ConfigField(
                "url",
                label="URL",
                help="Where each notification is posted.",
                example="https://example.com/hooks/solarr",
            ),
            ConfigField(
                "surface",
                label="Payload format",
                help="Which application's webhook body the receiver expects.",
                choices=(
                    ConfigChoice("sonarr", "Sonarr"),
                    ConfigChoice("radarr", "Radarr"),
                    ConfigChoice("solarr", "Solarr"),
                ),
            ),
            ConfigField(
                "secret",
                False,
                secret=True,
                destination_fields=("url",),
                label="Shared secret",
                help="Sent in a header so the receiver can tell the post came from here.",
            ),
            ConfigField(
                "header",
                False,
                label="Secret header",
                help="The header the shared secret is sent in. Only used with a shared secret.",
                default=_DEFAULT_SECRET_HEADER,
            ),
            ConfigField(
                "timeout",
                False,
                label="Timeout",
                help="Seconds to wait for an answer.",
                default="10",
            ),
        ),
        kind=NOTIFIER_KIND,
        display_name="Webhook",
    ),
    WebhookNotifier,
)
