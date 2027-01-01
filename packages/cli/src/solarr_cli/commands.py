"""The ``solarr`` commands that are one request to the host, stated as data.

A thin command is a route and its arguments, so one entry gives the parser, the
request and the help together, and help cannot be left out. A command with logic
of its own (a secret's source, an offline form) stays in :mod:`solarr_cli.server`.
``tests/test_cli_sync.py`` checks this table against the host's routes.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, Protocol, cast
from urllib.parse import quote, urlencode

from solarr_sdk.models import (
    AcquisitionBody,
    AddTargetBody,
    AvailabilityBody,
    BlockReleasesBody,
    BulkEditBody,
    BulkRemovalBody,
    CleanupExclusionBody,
    CleanupScanBody,
    CompletedDownloadsBody,
    ExtraFilesBody,
    FileOrganizationApplyBody,
    FileOrganizationPreviewBody,
    FormatExportBody,
    FormatTestBody,
    GrabBody,
    LogSettingsBody,
    MediaAnalysisBody,
    MediaKindBody,
    MonitoringBody,
    NamingBody,
    NumberingBody,
    RemoveTransfersBody,
    RequestsEnabledBody,
    RssSyncBody,
    SceneNumberingBody,
    SearchSweepBody,
    SeasonPacksBody,
    SeriesAliasesBody,
    SeriesSceneNumbersBody,
    StalledDownloadsBody,
    TagAssignmentBody,
    TagBody,
    UnblockReleasesBody,
    UnmonitorDeletedBody,
    UpdateCheckBody,
)

from solarr_cli.bodies import scene_number, title_alias
from solarr_cli.output import Column, Columns, instant, size

# The CLI's wait for a request answered from the host's own state.
DEFAULT_WAIT_SECONDS = 10

# For a request that waits on plugins, a slow disk or the host's write lock: each
# indexer has 30 seconds, or its own timeout of up to 90, and a dispatch 30 more.
# Matches a search operation's five-minute deadline, since the caller here has no
# job to come back to.
PLUGIN_WAIT_SECONDS = 300


class SubparserGroup(Protocol):
    def add_parser(self, name: str, **options: Any) -> argparse.ArgumentParser: ...


def failed_entry(result: object) -> str | None:
    """Why a transfer did not start: the host answers 201 with a failed queue entry."""

    if not isinstance(result, dict):
        return None
    record = cast(dict[str, object], result)
    return str(record.get("message")) if record.get("state") == "failed" else None


def _failed_outcomes(result: object) -> str | None:
    """Every step that did not hold: the host's ``failed`` counts only unblocked entries.

    ``detached`` is a removal the client was not told about: the entry is gone, but the
    transfer may still be running and its data was not deleted. ``left_behind`` is no
    failed step: the removal held, and the printed result names the files.
    """

    outcomes = cast(dict[str, object], result).get("outcomes") if isinstance(result, dict) else None
    if not isinstance(outcomes, list):
        return None
    said: list[str] = []
    for outcome in cast(list[object], outcomes):
        if isinstance(outcome, dict):
            fields = cast(dict[str, object], outcome)
            said.extend(
                f"{fields.get('acquisition')}: {fields[step]}"
                for step in ("error", "removal_error", "detached", "search_error")
                if fields.get(step)
            )
    return "; ".join(said) or None


def _missing_ids(result: object) -> str | None:
    missing = cast(dict[str, object], result).get("missing") if isinstance(result, dict) else None
    if not isinstance(missing, list) or not missing:
        return None
    return "no blocklist entry for: " + ", ".join(str(item) for item in cast(list[object], missing))


def _detached(result: object) -> str | None:
    """A cleared entry whose client was not told, so the transfer may still be running."""

    detached = cast(dict[str, object], result).get("detached") if isinstance(result, dict) else None
    return str(detached) if detached else None


def _undeleted_file(result: object) -> str | None:
    """Why a file asked to be deleted is still there, and still tracked."""

    error = cast(dict[str, object], result).get("error") if isinstance(result, dict) else None
    return str(error) if error else None


def _failed_titles(result: object) -> str | None:
    """Each title a removal or edit did not reach, from one outcome or a list of them."""

    if not isinstance(result, dict):
        return None
    fields = cast(dict[str, object], result)
    outcomes = fields.get("outcomes", fields.get("titles", [fields]))
    if not isinstance(outcomes, list):
        return None
    said = [
        f"{entry.get('target')}: {entry['error']}"
        for entry in (
            cast(dict[str, object], outcome)
            for outcome in cast(list[object], outcomes)
            if isinstance(outcome, dict)
        )
        if entry.get("error")
    ]
    return "; ".join(said) or None


def _nothing_searched(result: object) -> str | None:
    """No candidates because a kind could not be asked, which is not "nothing matched".

    A kind with no source at all is no such failure where another was searched.
    """

    if not isinstance(result, dict):
        return None
    fields = cast(dict[str, object], result)
    unavailable = fields.get("unavailable")
    if fields.get("candidates") or not isinstance(unavailable, list) or not unavailable:
        return None
    reasons = (
        cast(dict[str, object], entry).get("reason")
        for entry in cast(list[object], unavailable)
        if isinstance(entry, dict)
        and not (fields.get("searched") and cast(dict[str, object], entry).get("no_source"))
    )
    return "; ".join(str(reason) for reason in reasons) or None


def read_json(path: str) -> object:
    """A request's JSON from a file or, for ``-``, standard input."""

    try:
        text = sys.stdin.read() if path == "-" else Path(path).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as error:
        raise ValueError(f"cannot read {path}: {error}") from None
    try:
        return cast(object, json.loads(text))
    except json.JSONDecodeError as error:
        raise ValueError(f"{path} is not JSON: {error}") from None


def _monitoring_body(fields: dict[str, object]) -> object:
    monitor = cast(list[str], fields.pop("monitor_item", []))
    unmonitor = cast(list[str], fields.pop("unmonitor_item", []))
    both = sorted(set(monitor) & set(unmonitor))
    if both:
        raise ValueError(f"both monitored and unmonitored: {', '.join(both)}")
    return {**fields, "items": {**dict.fromkeys(monitor, True), **dict.fromkeys(unmonitor, False)}}


def _bulk_edit_body(fields: dict[str, object]) -> object:
    # The host tells these apart: no profile says nothing, a null one clears it.
    if fields.pop("clear_profile", False):
        if "profile" in fields:
            raise ValueError("--profile and --clear-profile ask for different things")
        fields["profile"] = None
    return fields


def _no_tags(_fields: dict[str, object]) -> object:
    return {"tag_ids": list[int]()}


def split_title(value: str) -> tuple[str, str]:
    """OWNER/KEY's two parts, refusing anything that would address something else."""

    owner, _, key = value.partition("/")
    # The host decodes an encoded slash, so OWNER/KEY/tags would reach another route.
    if not owner.strip() or not key.strip() or "/" in key:
        raise ValueError(f"invalid title {value!r}; expected OWNER/KEY")
    return owner, key


def split_item(value: str) -> tuple[str, str, str]:
    """OWNER/KEY/ITEM's three parts, refusing anything that would address something else."""

    parts = value.split("/")
    if len(parts) != 3 or not all(part.strip() for part in parts):
        raise ValueError(f"invalid item reference {value!r}; expected OWNER/KEY/ITEM")
    owner, key, item = parts
    return owner, key, item


def _transfers_body(fields: dict[str, object]) -> object:
    """``CLIENT:HANDLE`` as the route reads it; a client key never holds a colon."""

    transfers: list[dict[str, str]] = []
    for entry in cast(list[str], fields.get("transfers", [])):
        client, separator, handle = entry.partition(":")
        if not separator or not client or not handle:
            raise ValueError(f"invalid transfer {entry!r}; expected CLIENT:HANDLE")
        transfers.append({"client": client, "handle": handle})
    return {"transfers": transfers}


def _failed_removals(result: object) -> str | None:
    outcomes = cast(dict[str, object], result).get("outcomes") if isinstance(result, dict) else None
    if not isinstance(outcomes, list):
        return None
    said = [
        f"{fields.get('client')}:{fields.get('handle')}: {fields['error']}"
        for outcome in cast(list[object], outcomes)
        if isinstance(outcome, dict) and (fields := cast(dict[str, object], outcome)).get("error")
    ]
    return "; ".join(said) or None


def _series_aliases_body(fields: dict[str, object]) -> object:
    """``[SEASON[:SCENE]=]TITLE`` as the route reads it; none clears every alias."""

    return {
        "aliases": [
            title_alias(entry).to_dict() for entry in cast(list[str], fields.get("aliases", []))
        ]
    }


def _series_scene_numbers_body(fields: dict[str, object]) -> object:
    """``EPISODE=[SxN][@ABS]`` as the route reads it; none clears every entry."""

    return {
        "scene_numbers": [
            scene_number(entry).to_dict()
            for entry in cast(list[str], fields.get("scene_numbers", []))
        ]
    }


def _title_body(fields: dict[str, object]) -> dict[str, object]:
    owner, key = split_title(str(fields.pop("target")))
    return {**fields, "target": {"owner": owner, "key": key}}


def _excluded(fields: dict[str, object]) -> object:
    return {**_title_body(fields), "excluded": True}


def _included(fields: dict[str, object]) -> object:
    return {**_title_body(fields), "excluded": False}


def _naming_values(fields: dict[str, object]) -> object:
    """``--value FIELD=VALUE`` as the settings the route reads, keeping ``=`` in a format."""

    values: dict[str, str] = {}
    for entry in cast(list[str], fields.get("values", [])):
        name, separator, value = entry.partition("=")
        if not separator or not name.strip():
            raise ValueError(f"invalid value {entry!r}; expected FIELD=VALUE")
        values[name.strip()] = value
    return {"values": values}


def _failed_imports(result: object) -> str | None:
    """Each reviewed file that was not imported; the others have been."""

    results = cast(dict[str, object], result).get("results") if isinstance(result, dict) else None
    if not isinstance(results, list):
        return None
    said = [
        f"{entry.get('path')}: {entry.get('message')}"
        for entry in (
            cast(dict[str, object], row)
            for row in cast(list[object], results)
            if isinstance(row, dict)
        )
        if entry.get("status") == "failed"
    ]
    return "; ".join(said) or None


def _refused_formats(result: object) -> str | None:
    """Each document stored nothing. A stored format that lost a condition is not one."""

    formats = cast(dict[str, object], result).get("formats") if isinstance(result, dict) else None
    if not isinstance(formats, list):
        return None
    said = [
        f"{entry.get('name')}: {entry['refusal']}"
        for entry in (
            cast(dict[str, object], row)
            for row in cast(list[object], formats)
            if isinstance(row, dict)
        )
        if entry.get("refusal")
    ]
    return "; ".join(said) or None


def failed_entries(result: object) -> str | None:
    """Each entry of a sweep whose transfer did not start; the others have."""

    if not isinstance(result, list):
        return None
    said = [
        f"{cast(dict[str, object], row).get('id')}: {reason}"
        for row in cast(list[object], result)
        if (reason := failed_entry(row)) is not None
    ]
    return "; ".join(said) or None


@dataclass(frozen=True, slots=True)
class Argument:
    """One option (``--name``) or positional (``name``), and where the host reads it."""

    name: str
    #: ``target`` is OWNER/KEY, filling both of a route's segments, and ``item`` is
    #: OWNER/KEY/ITEM, filling three; ``title-query`` is a title split into query
    #: parameters. ``file`` is a file or stdin holding JSON:
    #: the field named by ``wire``, or without one the whole body.
    where: Literal["path", "query", "body", "target", "item", "title-query", "file"]
    help: str
    metavar: str | None = None
    #: Repeatable, or for a positional one or more. Sent as a list.
    repeat: bool = False
    #: Present or absent; absent says nothing, so the host's default stands.
    flag: bool = False
    #: ``--name`` or ``--no-name``; absent says nothing, and either is sent.
    switch: bool = False
    integer: bool = False
    required: bool = False
    #: The host's name for it, when that is not the option's own.
    wire: str | None = None

    @property
    def dest(self) -> str:
        return self.name.lstrip("-").replace("-", "_")


@dataclass(frozen=True, slots=True)
class HttpCommand:
    words: tuple[str, ...]
    method: Literal["GET", "POST", "PUT", "DELETE"]
    route: str
    help: str
    arguments: tuple[Argument, ...] = ()
    wait: float = DEFAULT_WAIT_SECONDS
    #: The reason a successful answer still means the command failed, if it does.
    failure: Callable[[object], str | None] | None = None
    #: The body the route reads, when the options do not map onto it field by field.
    shape: Callable[[dict[str, object]], object] | None = None
    #: The route answers plain text, which is printed as it came rather than as JSON.
    text: bool = False
    #: The columns text output shows of a list; without them, every field that fits one.
    columns: Columns | None = None
    #: The SDK model this body is written against, which tests/test_cli_sync.py holds its
    #: arguments to. Not applied when sending: the host judges values, and a model would
    #: refuse one a newer host accepts. Unset when the caller supplies the document whole.
    model: type[object] | None = None


def scope(where: Literal["query", "body"]) -> tuple[Argument, ...]:
    """Which title and items a search or a grab is for."""

    return (
        Argument(
            "--target",
            where,
            "the title, such as movie/blade-runner or tv/show-name",
            metavar="OWNER/KEY",
            required=True,
        ),
        Argument(
            "--item",
            where,
            "one requested item, as movie show or series show lists it; "
            "repeat for a pack covering several",
            metavar="KEY",
            repeat=True,
            required=True,
            wire="items",
        ),
    )


_CATEGORY_HELP = "the download client's category"
_TARGET_FILTER = Argument(
    "--target", "query", "only this title, such as tv/show-name", metavar="OWNER/KEY"
)
_PAGING = (
    Argument("--page", "query", "which page, from 1", integer=True),
    Argument(
        "--page-size", "query", "entries on a page; the host limits it", metavar="N", integer=True
    ),
)
_ACQUISITION = Argument(
    "acquisition_id", "path", "the queue entry, as acquisition list shows it", metavar="ID"
)
_OPERATION = Argument("operation_id", "path", "the operation search start printed", metavar="ID")
_REMOVAL = Argument("removal_id", "path", "the removal start printed", metavar="ID")
_TITLE_HELP = "the title, such as movie/blade-runner or tv/show-name, as library list shows it"
_TITLE = Argument("target", "target", _TITLE_HELP, metavar="OWNER/KEY")
_TITLES_TO_REMOVE = (
    Argument("targets", "body", _TITLE_HELP, metavar="OWNER/KEY", repeat=True),
    Argument("--delete-files", "body", "also delete their managed files", flag=True),
)
_ITEM = Argument("item", "item", "the item, such as tv/show-name/s01e02", metavar="OWNER/KEY/ITEM")
_TAG = Argument("tag_id", "path", "the tag, as tag list shows it", metavar="ID", integer=True)
_MEDIA_KIND_HELP = "the media kind: movie or series, not tv"
_MEDIA_KIND = Argument("--media-kind", "query", f"only this kind: {_MEDIA_KIND_HELP}", wire="kind")
_SURFACE = Argument(
    "surface",
    "body",
    "the application the documents come from or are for, sonarr or radarr: they number "
    "their sources differently, so the host never guesses",
    metavar="APPLICATION",
)
_MANUAL_IMPORT_FILE = Argument(
    "--file",
    "file",
    "a file, or - for stdin, holding a JSON object of folder and files, each file a path, "
    "a target and its item_keys, and paths naming every file of an item of several; "
    "scan names them",
    metavar="PATH",
    required=True,
)
_ORGANIZATION = Argument(
    "organization_id",
    "path",
    "the proposal, as file-organization preview or list prints it",
    metavar="ID",
)
_SCAN = Argument("scan_id", "path", "the scan, as cleanup start or scans prints it", metavar="ID")
_OWNER = Argument("owner", "path", "whose names, such as movie or tv; naming show lists them")
_KIND = Argument("owner", "path", "the kind, as media-kind list shows its id")
_NAMING_VALUE = Argument(
    "--value",
    "body",
    "one setting, as naming show lists its fields; repeat for each. Others keep their value",
    metavar="FIELD=VALUE",
    repeat=True,
    required=True,
    wire="values",
)
_ENABLED = Argument("--enabled", "body", "whether it runs", switch=True, required=True)
_SAVE_WHOLE = "; the host reads every field, so all are required"


def _settings(
    name: str, reads: str, *fields: Argument, model: type[object]
) -> tuple[HttpCommand, HttpCommand]:
    """Reading and saving one settings document, which the host replaces whole."""

    route = f"/api/v1/settings/{name}"
    return (
        HttpCommand(("settings", name), "GET", route, reads),
        HttpCommand(
            ("settings", f"set-{name}"),
            "PUT",
            route,
            f"save what settings {name} shows{_SAVE_WHOLE}",
            fields,
            wait=PLUGIN_WAIT_SECONDS,
            model=model,
        ),
    )


COMMANDS = (
    HttpCommand(
        ("release", "search"),
        "GET",
        "/api/v1/releases",
        "list what the automatic search would consider, grabbing nothing",
        scope("query"),
        wait=PLUGIN_WAIT_SECONDS,
        columns=Columns(
            (
                Column("ID", "id"),
                Column("ACCEPTED", "accepted"),
                Column("GRABBABLE", "grabbable"),
                Column("QUALITY", "quality"),
                Column("SCORE", "format_score"),
                Column("SIZE", "size", size),
                Column("SEEDERS", "seeders"),
                Column("INDEXER", "indexer_name"),
                Column("TITLE", "title"),
                Column("REASON", "reason"),
            ),
        ),
    ),
    HttpCommand(
        ("release", "grab"),
        "POST",
        "/api/v1/releases/grab",
        "grab one release from a search by its id; exits 1 if the transfer could not start",
        (
            Argument(
                "candidate",
                "body",
                "the candidate id returned by solarr release search",
                metavar="CANDIDATE",
            ),
            Argument("--category", "body", _CATEGORY_HELP),
        ),
        model=GrabBody,
        wait=PLUGIN_WAIT_SECONDS,
        failure=failed_entry,
    ),
    HttpCommand(
        ("custom-format", "test"),
        "POST",
        "/api/v1/custom-formats/test",
        "explain one release against the stored formats, storing nothing",
        (
            Argument("title", "body", "the release name", metavar="RELEASE"),
            Argument("--profile", "body", "score the matches under this profile", metavar="KEY"),
            Argument(
                "--size", "body", "the size a size specification tests", "BYTES", integer=True
            ),
            Argument(
                "--media-kind", "body", "explain only the formats judging this media kind", "KIND"
            ),
        ),
        model=FormatTestBody,
    ),
    HttpCommand(
        ("search", "start"),
        "POST",
        "/api/v1/search-operations",
        "search in the background and grab the best release; prints the operation to follow",
        (*scope("body"), Argument("--category", "body", _CATEGORY_HELP)),
        model=AcquisitionBody,
    ),
    HttpCommand(
        ("search", "show"),
        "GET",
        "/api/v1/search-operations/{operation_id}",
        "one operation's state and outcome",
        (_OPERATION,),
    ),
    HttpCommand(
        ("search", "cancel"),
        "POST",
        "/api/v1/search-operations/{operation_id}/cancel",
        "stop one operation; it may need a moment to finish",
        (_OPERATION,),
    ),
    HttpCommand(
        ("blocklist", "list"),
        "GET",
        "/api/v1/blocklist",
        "blocked releases, newest first",
        (_TARGET_FILTER, *_PAGING),
        columns=Columns(
            (
                Column("ID", "id"),
                Column("BLOCKED", "created", instant),
                Column("TARGET", "target"),
                Column("ITEMS", "item_summary"),
                Column("INDEXER", "indexer_name"),
                Column("RELEASE", "release_title"),
                Column("REASON", "reason"),
            ),
        ),
    ),
    HttpCommand(
        ("download-transfer", "unused"),
        "GET",
        "/api/v1/download-transfers/unused",
        "finished downloads in each client's own category that no library file uses; "
        "unlisted names each client that could not be read, and why",
        wait=PLUGIN_WAIT_SECONDS,
    ),
    HttpCommand(
        ("download-transfer", "remove"),
        "POST",
        "/api/v1/download-transfers/remove",
        "remove each download from its client with its data, after checking it is still "
        "unused; exits 1 if any was left, and the JSON says why",
        (
            Argument(
                "transfers",
                "body",
                "CLIENT:HANDLE, as download-transfer unused shows them",
                metavar="TRANSFER",
                repeat=True,
            ),
        ),
        wait=PLUGIN_WAIT_SECONDS,
        shape=_transfers_body,
        failure=_failed_removals,
        model=RemoveTransfersBody,
    ),
    HttpCommand(
        ("blocklist", "add"),
        "POST",
        "/api/v1/blocklist",
        "block the release of each queue entry; exits 1 if any step failed, and the JSON "
        "says which. Not safe to repeat with --remove or --search, which would act again",
        (
            Argument(
                "acquisitions",
                "body",
                "the queue entries, as acquisition list shows them",
                metavar="ID",
                repeat=True,
            ),
            Argument("--reason", "body", "why, shown with the entry"),
            Argument("--remove", "body", "also clear the entry and cancel its transfer", flag=True),
            Argument(
                "--delete-data",
                "body",
                "with --remove, also delete the transfer's data, an imported one's too",
                flag=True,
            ),
            Argument("--search", "body", "also search again for the same items", flag=True),
            Argument("--category", "body", _CATEGORY_HELP),
        ),
        wait=PLUGIN_WAIT_SECONDS,
        failure=_failed_outcomes,
        model=BlockReleasesBody,
    ),
    HttpCommand(
        ("blocklist", "remove"),
        "DELETE",
        "/api/v1/blocklist/{entry_id}",
        "forget one entry; the next search may choose its release again",
        (Argument("entry_id", "path", "the entry, as blocklist list shows it", metavar="ID"),),
    ),
    HttpCommand(
        ("blocklist", "unblock"),
        "POST",
        "/api/v1/blocklist/unblock",
        "forget several entries; exits 1 and names any id no entry answered to",
        (
            Argument(
                "ids",
                "body",
                "the entries, as blocklist list shows them",
                metavar="ID",
                repeat=True,
            ),
        ),
        failure=_missing_ids,
        model=UnblockReleasesBody,
    ),
    HttpCommand(
        ("acquisition", "retry"),
        "POST",
        "/api/v1/acquisitions/{acquisition_id}/retry",
        "search and grab again for the same items, as a new entry; exits 1 if it failed",
        (_ACQUISITION, Argument("--category", "query", _CATEGORY_HELP)),
        wait=PLUGIN_WAIT_SECONDS,
        failure=failed_entry,
    ),
    HttpCommand(
        ("acquisition", "download"),
        "GET",
        "/api/v1/acquisitions/{acquisition_id}/download",
        "read an entry's live transfer from the download client, changing nothing",
        (
            _ACQUISITION,
            Argument("--details", "query", "include the transfer's telemetry", flag=True),
        ),
        wait=PLUGIN_WAIT_SECONDS,
    ),
    HttpCommand(
        ("acquisition", "reconcile"),
        "POST",
        "/api/v1/acquisitions/reconcile",
        "report duplicate legacy active transfers; changes nothing without --apply",
        (Argument("--apply", "query", "make the changes reported", flag=True),),
        wait=PLUGIN_WAIT_SECONDS,
    ),
    HttpCommand(
        ("queue",),
        "GET",
        "/api/v1/queue",
        "the durable queue, newest first",
        (
            Argument(
                "--state",
                "query",
                "only this state: grabbed, imported or failed; repeat for several",
                repeat=True,
            ),
            _TARGET_FILTER,
            Argument(
                "--current",
                "query",
                "drop failures that grabbed nothing or have since been grabbed again",
                flag=True,
            ),
            *_PAGING,
        ),
        columns=Columns(
            (
                Column("ID", "id"),
                Column("STATE", "state"),
                Column("TARGET", "target"),
                Column("ITEMS", "item_summary"),
                Column("QUALITY", "quality"),
                Column("RELEASE", "release.title"),
                Column("MESSAGE", "message"),
            ),
        ),
    ),
    HttpCommand(
        ("health",),
        "GET",
        "/api/v1/diagnostics/health",
        "the latest result of every host, storage and provider check",
        columns=Columns(
            (
                Column("STATUS", "status"),
                Column("STALE", "stale"),
                Column("CHECK", "component"),
                Column("KEY", "key"),
                Column("CHECKED", "checked_at", instant),
                Column("MESSAGE", "message"),
                Column("GUIDANCE", "guidance"),
            ),
            rows="checks",
        ),
    ),
    HttpCommand(
        ("status",),
        "GET",
        "/api/v1/diagnostics/status",
        "the host's version, start time, data directory and disk space",
    ),
    HttpCommand(
        ("updates",),
        "GET",
        "/api/v1/diagnostics/updates",
        "this version and each newer release; --output json adds their notes",
        columns=Columns(
            (
                Column("RELEASE", "version"),
                Column("PUBLISHED", "published_at", instant),
                Column("NOTES", "url"),
            ),
            rows="releases",
        ),
    ),
    HttpCommand(
        ("logs",),
        "GET",
        "/api/v1/diagnostics/entries",
        "redacted host log entries, newest first",
        (
            Argument("--level", "query", "this level and above: info, warning or error"),
            Argument("--component", "query", "only this component"),
            *_PAGING,
        ),
        columns=Columns(
            (
                Column("TIME", "time", instant),
                Column("LEVEL", "level"),
                Column("COMPONENT", "component"),
                Column("MESSAGE", "message"),
            ),
        ),
    ),
    HttpCommand(
        ("acquisition", "remove"),
        "DELETE",
        "/api/v1/acquisitions/{acquisition_id}",
        "clear one queue entry and cancel its transfer; exits 1 if the client was not told, "
        "since the transfer may still be running",
        (
            _ACQUISITION,
            Argument(
                "--delete-data",
                "query",
                "also delete the transfer's data, an imported one's too; deleted_data says if it did",
                flag=True,
            ),
        ),
        wait=PLUGIN_WAIT_SECONDS,
        failure=_detached,
    ),
    HttpCommand(
        ("metadata", "search"),
        "GET",
        "/api/v1/metadata/search",
        "find titles to add, with the kind, namespace and id library add takes; "
        "exits 1 if nothing matched because a kind could not be searched",
        (
            Argument("query", "query", "what to search for", metavar="TERM"),
            Argument("--media-kind", "query", _MEDIA_KIND_HELP, wire="kind"),
            Argument("--limit", "query", "the most results to answer with", "N", integer=True),
        ),
        wait=PLUGIN_WAIT_SECONDS,
        failure=_nothing_searched,
    ),
    HttpCommand(
        ("library", "list"),
        "GET",
        "/api/v1/library",
        "every media kind's titles in one paged list",
        (
            Argument("--media-kind", "query", _MEDIA_KIND_HELP, wire="kind"),
            Argument("--query", "query", "only titles matching this text", metavar="TEXT"),
            Argument("--monitored", "query", "only monitored, or unmonitored, titles", switch=True),
            Argument("--missing-only", "query", "only titles with missing items", flag=True),
            Argument("--cutoff-unmet", "query", "only titles below their cutoff", flag=True),
            Argument(
                "--numbering-suggested",
                "query",
                "only titles whose metadata suggests another numbering; library show names it",
                flag=True,
            ),
            Argument(
                "--tag-id",
                "query",
                "only titles with this tag, as tag list shows it; repeat for several",
                metavar="ID",
                repeat=True,
                integer=True,
            ),
            Argument("--sort", "query", "a sortable field; the host names them if refused"),
            Argument("--descending", "query", "the sort's direction", switch=True),
            *_PAGING,
        ),
        columns=Columns(
            (
                Column("TARGET", "target"),
                Column("TITLE", "title"),
                Column("YEAR", "year"),
                Column("MONITORED", "monitored"),
                Column("PROFILE", "quality_profile"),
                Column("ITEMS", "item_count"),
                Column("FILES", "file_count"),
                Column("MISSING", "missing_count"),
                Column("SIZE", "size_on_disk", size),
            ),
        ),
    ),
    HttpCommand(
        ("library", "show"),
        "GET",
        "/api/v1/library/{owner}/{key}",
        "one title and its items, of any media kind",
        (_TITLE,),
    ),
    HttpCommand(
        ("library", "resolve"),
        "GET",
        "/api/v1/library/resolve",
        "resolve one external identifier to its native identity, library target and refusals",
        (
            Argument("--media-kind", "query", _MEDIA_KIND_HELP, required=True, wire="kind"),
            Argument(
                "--namespace",
                "query",
                "the external identifier's namespace, such as tmdb or tvdb",
                required=True,
            ),
            Argument("--value", "query", "the external identifier's value", required=True),
        ),
        wait=PLUGIN_WAIT_SECONDS,
    ),
    HttpCommand(
        ("library", "media"),
        "GET",
        "/api/v1/library/{owner}/{key}/media",
        "what is inside each of a title's files",
        (_TITLE,),
        wait=PLUGIN_WAIT_SECONDS,
    ),
    HttpCommand(
        ("library", "add"),
        "POST",
        "/api/v1/library",
        "add one title metadata search found; repeating it answers with the same title",
        (
            Argument("--media-kind", "body", "the kind search printed", required=True, wire="kind"),
            Argument("--namespace", "body", "the namespace search printed", required=True),
            Argument("--id", "body", "the id search printed", required=True),
            Argument(
                "--root-folder",
                "body",
                "the root folder's path, as root-folder list shows it",
                metavar="PATH",
                required=True,
            ),
            Argument(
                "--profile",
                "body",
                "the quality profile, as quality-profile list shows it",
                metavar="KEY",
                required=True,
            ),
            Argument("--monitored", "body", "watch the title, which is the default", switch=True),
            Argument(
                "--monitor",
                "body",
                "which episodes of a series to watch: all, future, recent, first_season, "
                "latest_season or pilot; the default is every one and the specials",
                metavar="CHOICE",
            ),
            Argument("--path", "body", "its folder; the default is one under the root folder"),
            Argument(
                "--minimum-availability",
                "body",
                "the release stage automatic acquisition waits for",
                metavar="STAGE",
            ),
            Argument(
                "--numbering",
                "body",
                "how a series' releases and files are numbered: standard, daily or anime; "
                "the default is what its metadata suggests",
                metavar="CHOICE",
            ),
        ),
        wait=PLUGIN_WAIT_SECONDS,
        model=AddTargetBody,
    ),
    HttpCommand(
        ("library", "refresh"),
        "POST",
        "/api/v1/library/{owner}/{key}/refresh",
        "read a title's catalog and metadata again from its provider",
        (_TITLE,),
        wait=PLUGIN_WAIT_SECONDS,
    ),
    HttpCommand(
        ("library", "availability"),
        "PUT",
        "/api/v1/library/{owner}/{key}/availability",
        "set the release stage automatic acquisition waits for; the host names the stages",
        (
            _TITLE,
            Argument("minimum", "body", "the stage, as library show lists them", metavar="STAGE"),
        ),
        model=AvailabilityBody,
    ),
    HttpCommand(
        ("library", "numbering"),
        "PUT",
        "/api/v1/library/{owner}/{key}/numbering",
        "set how a series' releases and files are numbered; renames no file",
        (
            _TITLE,
            Argument(
                "numbering", "body", "standard, daily or anime, as library show lists", "CHOICE"
            ),
        ),
        model=NumberingBody,
    ),
    HttpCommand(
        ("library", "monitoring"),
        "PUT",
        "/api/v1/library/{owner}/{key}/monitoring",
        "change what the host watches for a title and its items; anything unnamed stays as it is",
        (
            _TITLE,
            Argument("--monitored", "body", "watch the title, or stop", switch=True),
            Argument(
                "--monitor-item",
                "body",
                "watch this item, as library show lists it; repeat for several",
                metavar="KEY",
                repeat=True,
            ),
            Argument(
                "--unmonitor-item",
                "body",
                "stop watching this item; repeat for several",
                metavar="KEY",
                repeat=True,
            ),
            Argument(
                "--preset",
                "body",
                "instead of the above, watch all items, missing items, a series' future "
                "episodes (unaired or undated, no specials) or none",
                metavar="all|missing|future|none",
            ),
        ),
        shape=_monitoring_body,
        model=MonitoringBody,
    ),
    HttpCommand(
        ("library", "bulk-edit"),
        "POST",
        "/api/v1/library/bulk-edit",
        "apply one monitoring value, profile or numbering to many titles; exits 1 and names any it "
        "did not reach",
        (
            Argument(
                "--target",
                "body",
                f"{_TITLE_HELP}; repeat for several",
                metavar="OWNER/KEY",
                repeat=True,
                required=True,
                wire="targets",
            ),
            Argument("--monitored", "body", "watch these titles, or stop", switch=True),
            Argument("--profile", "body", "assign this quality profile", metavar="KEY"),
            Argument(
                "--clear-profile", "body", "go back to the default quality profile", flag=True
            ),
            Argument(
                "--numbering",
                "body",
                "number these series as standard, daily or anime",
                metavar="CHOICE",
            ),
        ),
        wait=PLUGIN_WAIT_SECONDS,
        failure=_failed_titles,
        shape=_bulk_edit_body,
        model=BulkEditBody,
    ),
    HttpCommand(
        ("library", "tags"),
        "GET",
        "/api/v1/library/{owner}/{key}/tags",
        "the tags assigned to a title",
        (_TITLE,),
    ),
    HttpCommand(
        ("library", "set-tags"),
        "PUT",
        "/api/v1/library/{owner}/{key}/tags",
        "replace a title's tags with exactly these",
        (
            _TITLE,
            Argument(
                "tag_ids",
                "body",
                "the tags, as tag list shows them",
                metavar="ID",
                repeat=True,
                integer=True,
            ),
        ),
        model=TagAssignmentBody,
    ),
    HttpCommand(
        ("library", "clear-tags"),
        "PUT",
        "/api/v1/library/{owner}/{key}/tags",
        "remove every tag from a title",
        (_TITLE,),
        shape=_no_tags,
        model=TagAssignmentBody,
    ),
    HttpCommand(
        ("item-file", "list"),
        "GET",
        "/api/v1/item-files",
        "the files the host knows of",
        (_TARGET_FILTER,),
        columns=Columns(
            (
                Column("TARGET", "target"),
                Column("ITEM", "item"),
                Column("PATH", "path"),
                Column("QUALITY", "quality"),
                Column("SIZE", "size"),
                Column("SCORE", "format_score"),
                Column("RELEASE", "release_title"),
                Column("ACQUISITION", "acquisition"),
            ),
        ),
    ),
    HttpCommand(
        ("item-file", "show"),
        "GET",
        "/api/v1/item-files/{owner}/{key}/{item}",
        "one item's file",
        (_ITEM,),
    ),
    HttpCommand(
        ("item-file", "forget"),
        "DELETE",
        "/api/v1/item-files/{owner}/{key}/{item}",
        "stop tracking one item's file, which stays on disk unless --delete-file. Exits 1 "
        "if it could not be deleted",
        (
            _ITEM,
            Argument(
                "--delete-file",
                "query",
                "also delete the file and its subtitles from disk",
                flag=True,
            ),
        ),
        wait=PLUGIN_WAIT_SECONDS,
        failure=_undeleted_file,
    ),
    HttpCommand(
        ("library", "remove"),
        "DELETE",
        "/api/v1/library/{owner}/{key}",
        "remove one title; its files stay unless --delete-files. Exits 1 if it was not removed",
        (
            _TITLE,
            Argument("--delete-files", "query", "also delete its managed files", flag=True),
        ),
        wait=PLUGIN_WAIT_SECONDS,
        failure=_failed_titles,
    ),
    HttpCommand(
        ("library", "bulk-remove"),
        "POST",
        "/api/v1/library/remove",
        "remove many titles; their files stay unless --delete-files. Exits 1 and names any "
        "not removed",
        _TITLES_TO_REMOVE,
        wait=PLUGIN_WAIT_SECONDS,
        failure=_failed_titles,
        model=BulkRemovalBody,
    ),
    HttpCommand(
        ("removal", "start"),
        "POST",
        "/api/v1/library-removals",
        "remove titles in the background; their files stay unless --delete-files. Prints the "
        "removal to follow",
        _TITLES_TO_REMOVE,
        model=BulkRemovalBody,
    ),
    HttpCommand(
        ("removal", "show"),
        "GET",
        "/api/v1/library-removals/{removal_id}",
        "how far one removal is. Exits 1 and names any title that could not be removed",
        (_REMOVAL,),
        failure=_failed_titles,
    ),
    HttpCommand(
        ("removal", "list"),
        "GET",
        "/api/v1/library-removals",
        "removals still running and the newest finished ones since the host started",
        columns=Columns(
            (
                Column("ID", "id"),
                Column("STATE", "state"),
                Column("STARTED", "created", instant),
                Column("TITLES", "total"),
                Column("REMOVED", "removed"),
                Column("FAILED", "failed"),
            ),
        ),
    ),
    HttpCommand(
        ("series", "aliases"),
        "GET",
        "/api/v1/series/{key}/aliases",
        "the other titles a series goes by, each with the season it names, if any",
        (Argument("key", "path", "the series, as series list shows it", metavar="KEY"),),
    ),
    HttpCommand(
        ("series", "set-aliases"),
        "PUT",
        "/api/v1/series/{key}/aliases",
        "replace a series' other titles with exactly these; none clears them. A release "
        "named by a season's title then belongs to that season",
        (
            Argument("key", "path", "the series, as series list shows it", metavar="KEY"),
            Argument(
                "--alias",
                "body",
                "a title for the whole series, SEASON=TITLE for one season, or "
                "SEASON:SCENE=TITLE where its releases number that season as SCENE; "
                "repeat for each, and repeat a title to give it several seasons, as in "
                "2:1=Title and 5:2=Title",
                metavar="[SEASON[:SCENE]=]TITLE",
                repeat=True,
                wire="aliases",
            ),
        ),
        shape=_series_aliases_body,
        model=SeriesAliasesBody,
    ),
    HttpCommand(
        ("series", "scene-numbers"),
        "GET",
        "/api/v1/series/{key}/scene-numbers",
        "how release names number a series' episodes where they differ from TVDB",
        (Argument("key", "path", "the series, as series list shows it", metavar="KEY"),),
    ),
    HttpCommand(
        ("series", "set-scene-numbers"),
        "PUT",
        "/api/v1/series/{key}/scene-numbers",
        "replace how release names number a series' episodes with exactly these; none clears "
        "them. A release named by an episode's scene numbers is then that episode",
        (
            Argument("key", "path", "the series, as series list shows it", metavar="KEY"),
            Argument(
                "--scene",
                "body",
                "an episode's scene SEASONxNUMBER, @ABSOLUTE number, or both "
                "(s01e14=2x1@14); repeat for each",
                metavar="EPISODE=[SxN][@ABS]",
                repeat=True,
                wire="scene_numbers",
            ),
        ),
        shape=_series_scene_numbers_body,
        model=SeriesSceneNumbersBody,
    ),
    HttpCommand(("tag", "list"), "GET", "/api/v1/tags", "every tag"),
    HttpCommand(
        ("media-kind", "list"),
        "GET",
        "/api/v1/media-kinds",
        "the media kinds this host has, whether each is on, and which can be switched off",
    ),
    HttpCommand(
        ("media-kind", "enable"),
        "PUT",
        "/api/v1/media-kinds/{owner}",
        "switch an optional media kind on",
        (_KIND,),
        shape=lambda _fields: {"enabled": True},
        model=MediaKindBody,
    ),
    HttpCommand(
        ("media-kind", "disable"),
        "PUT",
        "/api/v1/media-kinds/{owner}",
        "switch an optional media kind off; nothing is deleted",
        (_KIND,),
        shape=lambda _fields: {"enabled": False},
        model=MediaKindBody,
    ),
    HttpCommand(
        ("tag", "add"),
        "POST",
        "/api/v1/tags",
        "create a tag",
        (Argument("label", "body", "its name", metavar="LABEL"),),
        model=TagBody,
    ),
    HttpCommand(
        ("tag", "rename"),
        "PUT",
        "/api/v1/tags/{tag_id}",
        "rename a tag, keeping what it is assigned to",
        (_TAG, Argument("label", "body", "its new name", metavar="LABEL")),
        model=TagBody,
    ),
    HttpCommand(
        ("tag", "remove"),
        "DELETE",
        "/api/v1/tags/{tag_id}",
        "delete a tag; the host refuses while anything uses it",
        (_TAG,),
    ),
    HttpCommand(
        ("quality-size", "list"),
        "GET",
        "/api/v1/quality-sizes",
        "every media kind's size limits per quality, in MB per minute",
    ),
    HttpCommand(
        ("quality-size", "set"),
        "PUT",
        "/api/v1/quality-sizes",
        "store limits, leaving other qualities as they are; a refused entry changes nothing",
        (
            Argument(
                "--file",
                "file",
                "a file, or - for stdin, holding a JSON list of kind, definition, minimum and "
                "optional maximum and preferred. quality-size list prints this shape. No "
                "maximum, or 0, is unlimited; a null preferred prefers the largest, and no "
                "preferred keeps the current one. Name only rows you are changing: a stored "
                "row stops following upstream's default until it is reset",
                metavar="PATH",
                required=True,
            ),
        ),
    ),
    HttpCommand(
        ("quality-size", "reset"),
        "DELETE",
        "/api/v1/quality-sizes/{kind}/{definition}",
        "go back to the captured upstream default for one quality",
        (
            Argument(
                "media_kind",
                "path",
                "the media kind, as quality-size list shows it",
                metavar="KIND",
                wire="kind",
            ),
            Argument("definition", "path", "the quality, as quality-size list shows it"),
        ),
    ),
    HttpCommand(
        ("quality-size", "reset-all"),
        "DELETE",
        "/api/v1/quality-sizes",
        "go back to the captured upstream defaults for every media kind and quality",
    ),
    HttpCommand(
        ("overview",),
        "GET",
        "/api/v1/overview",
        "the host at a glance: what is true, and what needs a person",
        wait=PLUGIN_WAIT_SECONDS,
    ),
    HttpCommand(
        ("wanted",),
        "GET",
        "/api/v1/wanted",
        "every item a person should act on, named and explained",
        (
            _MEDIA_KIND,
            Argument("--missing-only", "query", "leave out items that only want better", flag=True),
            Argument("--cutoff-unmet", "query", "leave out items with no file", flag=True),
            _TARGET_FILTER,
            *_PAGING,
        ),
        wait=PLUGIN_WAIT_SECONDS,
        columns=Columns(
            (
                Column("TARGET", "target"),
                Column("ITEM", "item"),
                Column("LABEL", "label"),
                Column("NAME", "name"),
                Column("DATED", "dated"),
                Column("REASON", "reason"),
            ),
        ),
    ),
    HttpCommand(
        ("wanted-titles",),
        "GET",
        "/api/v1/wanted-titles",
        "how many items each title still wants",
        (
            _MEDIA_KIND,
            Argument("--missing-only", "query", "leave out items that only want better", flag=True),
            Argument("--cutoff-unmet", "query", "leave out items with no file", flag=True),
            *_PAGING,
        ),
        wait=PLUGIN_WAIT_SECONDS,
    ),
    HttpCommand(
        ("history",),
        "GET",
        "/api/v1/history",
        "what has happened to acquisitions, newest first",
        (
            Argument("--state", "query", "only this state: grabbed, imported or failed"),
            _TARGET_FILTER,
            *_PAGING,
        ),
        wait=PLUGIN_WAIT_SECONDS,
        columns=Columns(
            (
                Column("RECORDED", "recorded", instant),
                Column("ENTRY", "acquisition"),
                Column("STATE", "state"),
                Column("TITLE", "title"),
                Column("ITEMS", "item_summary"),
                Column("QUALITY", "quality"),
                Column("RELEASE", "release_title"),
                Column("MESSAGE", "message"),
            ),
        ),
    ),
    HttpCommand(
        ("calendar",),
        "GET",
        "/api/v1/calendar",
        "everything dated inside a window, earliest first",
        (
            Argument(
                "--start", "query", "the first day, as YYYY-MM-DD", metavar="DATE", required=True
            ),
            Argument(
                "--end", "query", "the last day, as YYYY-MM-DD", metavar="DATE", required=True
            ),
            _MEDIA_KIND,
            Argument("--monitored", "query", "only watched items, or only unwatched", switch=True),
        ),
        wait=PLUGIN_WAIT_SECONDS,
    ),
    HttpCommand(
        ("indexer-status",),
        "GET",
        "/api/v1/indexer-status",
        "indexers that have failed since they last recovered, and whether searches skip them",
    ),
    HttpCommand(
        ("search", "list"),
        "GET",
        "/api/v1/search-operations",
        "the titles' active searches and their newest finished ones",
        (
            Argument(
                "--target",
                "query",
                "one title, such as tv/show-name; repeat for several",
                metavar="OWNER/KEY",
                repeat=True,
            ),
            Argument(
                "--limit",
                "query",
                "how many finished ones of each --target; nothing without one",
                metavar="N",
                integer=True,
            ),
        ),
    ),
    HttpCommand(
        ("manual-import", "scan"),
        "GET",
        "/api/v1/manual-import",
        "read every media file below a folder on the host and what each could be, writing nothing",
        (Argument("folder", "query", "the folder, as the host sees it", metavar="PATH"),),
        wait=PLUGIN_WAIT_SECONDS,
    ),
    HttpCommand(
        ("manual-import", "preview"),
        "POST",
        "/api/v1/manual-import/preview",
        "check a reviewed selection and name each destination, writing nothing",
        (_MANUAL_IMPORT_FILE,),
        wait=PLUGIN_WAIT_SECONDS,
    ),
    HttpCommand(
        ("manual-import", "run"),
        "POST",
        "/api/v1/manual-import",
        "import each reviewed file; exits 1 and names any that failed, and the rest stay "
        "imported. Safe to repeat. A slow read of a large file can outlast the wait",
        (_MANUAL_IMPORT_FILE,),
        wait=PLUGIN_WAIT_SECONDS,
        failure=_failed_imports,
    ),
    HttpCommand(
        ("file-organization", "list"),
        "GET",
        "/api/v1/file-organization",
        "a title's organization proposals, newest first",
        (
            Argument("title", "title-query", _TITLE_HELP, metavar="OWNER/KEY"),
            Argument("--limit", "query", "how many", metavar="N", integer=True),
        ),
    ),
    HttpCommand(
        ("file-organization", "show"),
        "GET",
        "/api/v1/file-organization/{organization_id}",
        "one proposal's entries and how far it has got",
        (_ORGANIZATION,),
    ),
    HttpCommand(
        ("file-organization", "preview"),
        "POST",
        "/api/v1/file-organization/preview",
        "propose new names for a title's files under the naming settings, moving nothing",
        (Argument("target", "body", _TITLE_HELP, metavar="OWNER/KEY"),),
        wait=PLUGIN_WAIT_SECONDS,
        shape=_title_body,
        model=FileOrganizationPreviewBody,
    ),
    HttpCommand(
        ("file-organization", "apply"),
        "POST",
        "/api/v1/file-organization/{organization_id}/apply",
        "move the chosen entries in the background; file-organization show follows it",
        (
            _ORGANIZATION,
            Argument(
                "--entry",
                "body",
                "one ready entry, as preview printed it; repeat for each",
                metavar="ID",
                repeat=True,
                required=True,
                wire="entry_ids",
            ),
        ),
        wait=PLUGIN_WAIT_SECONDS,
        model=FileOrganizationApplyBody,
    ),
    HttpCommand(
        ("file-organization", "retry"),
        "POST",
        "/api/v1/file-organization/{organization_id}/retry",
        "try a finished proposal's failed entries again",
        (_ORGANIZATION,),
        wait=PLUGIN_WAIT_SECONDS,
    ),
    HttpCommand(
        ("naming", "show"),
        "GET",
        "/api/v1/naming",
        "each owner's naming settings, their fields and example names",
    ),
    HttpCommand(
        ("naming", "preview"),
        "POST",
        "/api/v1/naming/{owner}/preview",
        "example names under these settings, saving nothing",
        (_OWNER, _NAMING_VALUE),
        shape=_naming_values,
        model=NamingBody,
    ),
    HttpCommand(
        ("naming", "set"),
        "PUT",
        "/api/v1/naming/{owner}",
        "save naming settings; later imports and proposals use them, and nothing on disk moves",
        (_OWNER, _NAMING_VALUE),
        shape=_naming_values,
        wait=PLUGIN_WAIT_SECONDS,
        model=NamingBody,
    ),
    HttpCommand(
        ("cleanup", "start"),
        "POST",
        "/api/v1/cleanup/scans",
        "ask a media server in the background what nobody has played; cleanup show follows it. "
        "It deletes nothing",
        (
            Argument(
                "--instance",
                "body",
                "the media server, as media-server list shows it",
                metavar="KEY",
                required=True,
                wire="instance_key",
            ),
            Argument(
                "--age-days",
                "body",
                "how long since it was added before a title counts",
                metavar="N",
                integer=True,
            ),
        ),
        model=CleanupScanBody,
    ),
    HttpCommand(("cleanup", "scans"), "GET", "/api/v1/cleanup/scans", "every kept scan"),
    HttpCommand(
        ("cleanup", "show"),
        "GET",
        "/api/v1/cleanup/scans/{scan_id}",
        "one scan's state and what it found",
        (_SCAN,),
    ),
    HttpCommand(
        ("cleanup", "candidates"),
        "GET",
        "/api/v1/cleanup/candidates",
        "what a finished scan found, one page at a time",
        (
            Argument(
                "scan_id", "query", "the scan, as cleanup start or scans prints it", metavar="ID"
            ),
            Argument("--preset", "query", "which titles: all, movies, series, anime or audiobooks"),
            Argument(
                "--status",
                "query",
                "which verdict: candidate unless stated, or excluded, protected, watched, young, "
                "unknown, unmatched, ambiguous, stale, unavailable or all",
            ),
            Argument("--sort", "query", "the column to order by: title, age or size"),
            Argument("--direction", "query", "asc or desc"),
            Argument("--offset", "query", "rows to skip", metavar="N", integer=True),
            Argument("--limit", "query", "rows on a page", metavar="N", integer=True),
        ),
        wait=PLUGIN_WAIT_SECONDS,
    ),
    HttpCommand(
        ("cleanup", "exclude"),
        "PUT",
        "/api/v1/cleanup/exclusions",
        "keep a title out of every later cleanup review",
        (Argument("target", "body", _TITLE_HELP, metavar="OWNER/KEY"),),
        shape=_excluded,
        wait=PLUGIN_WAIT_SECONDS,
        model=CleanupExclusionBody,
    ),
    HttpCommand(
        ("cleanup", "include"),
        "PUT",
        "/api/v1/cleanup/exclusions",
        "let an excluded title be reviewed again",
        (Argument("target", "body", _TITLE_HELP, metavar="OWNER/KEY"),),
        shape=_included,
        wait=PLUGIN_WAIT_SECONDS,
        model=CleanupExclusionBody,
    ),
    HttpCommand(
        ("custom-format", "translate"),
        "POST",
        "/api/v1/custom-formats/translate",
        "say what upstream format documents would become, storing nothing",
        (
            _SURFACE,
            Argument(
                "--file",
                "file",
                "a file, or - for stdin, holding a JSON list of upstream custom formats",
                metavar="PATH",
                required=True,
                wire="documents",
            ),
        ),
    ),
    HttpCommand(
        ("custom-format", "import"),
        "POST",
        "/api/v1/custom-formats/import",
        "store upstream format documents; exits 1 and names any refused, and the rest stay "
        "stored. One that lost a condition is stored switched off, which the JSON says",
        (
            _SURFACE,
            Argument(
                "--file",
                "file",
                "a file, or - for stdin, holding a JSON list of upstream custom formats",
                metavar="PATH",
                required=True,
                wire="documents",
            ),
            Argument("--replace", "body", "overwrite a stored format of the same name", flag=True),
        ),
        failure=_refused_formats,
        wait=PLUGIN_WAIT_SECONDS,
    ),
    HttpCommand(
        ("custom-format", "export"),
        "POST",
        "/api/v1/custom-formats/export",
        "write stored formats out as upstream documents, and what each could not carry",
        (
            _SURFACE,
            Argument(
                "--key",
                "body",
                "one format, or every format if none is named; repeat for several",
                repeat=True,
                wire="keys",
            ),
        ),
        model=FormatExportBody,
    ),
    *_settings(
        "rss-sync",
        "RSS sync of each indexer's recent releases, and its last pass",
        _ENABLED,
        Argument(
            "--interval-minutes", "body", "between passes", metavar="N", integer=True, required=True
        ),
        model=RssSyncBody,
    ),
    *_settings(
        "search-sweep",
        "the periodic search for missing and below-cutoff items, and its last pass",
        _ENABLED,
        Argument(
            "--interval-hours", "body", "between passes", metavar="N", integer=True, required=True
        ),
        Argument(
            "--budget", "body", "searches in one pass", metavar="N", integer=True, required=True
        ),
        model=SearchSweepBody,
    ),
    *_settings(
        "stalled-downloads",
        "whether a download stalled past the timeout is failed and replaced",
        _ENABLED,
        Argument(
            "--timeout-minutes",
            "body",
            "how long without progress counts as stalled",
            metavar="N",
            integer=True,
            required=True,
        ),
        model=StalledDownloadsBody,
    ),
    *_settings(
        "completed-downloads",
        "whether an imported download leaves its client, with its data, once the client is done",
        Argument("--remove", "body", "whether to remove them", switch=True, required=True),
        model=CompletedDownloadsBody,
    ),
    *_settings(
        "extra-files",
        "whether an import places the release's subtitle files beside the video",
        Argument(
            "--import-extra-files", "body", "whether to place them", switch=True, required=True
        ),
        Argument(
            "--extensions",
            "body",
            "which files count, comma-separated, such as srt, ass",
            metavar="LIST",
            required=True,
        ),
        model=ExtraFilesBody,
    ),
    *_settings(
        "season-packs",
        "how many of a season pack's episodes it must add or improve to be grabbed automatically",
        Argument(
            "--upgrade",
            "body",
            "all of them, a threshold share, or any one: all, threshold or any",
            metavar="MODE",
            required=True,
        ),
        Argument(
            "--threshold",
            "body",
            "percent of the episodes that threshold asks for, 1 to 100",
            metavar="PERCENT",
            integer=True,
            required=True,
        ),
        model=SeasonPacksBody,
    ),
    *_settings(
        "unmonitor-deleted",
        "whether an item whose file is deleted outside Solarr stops being monitored",
        _ENABLED,
        model=UnmonitorDeletedBody,
    ),
    *_settings(
        "scene-numbering",
        "whether TV series add and refresh fetch scene numbering from TheXEM",
        _ENABLED,
        model=SceneNumberingBody,
    ),
    *_settings(
        "update-check",
        "whether the host asks GitHub for newer releases when updates are read",
        _ENABLED,
        model=UpdateCheckBody,
    ),
    *_settings(
        "media-analysis",
        "whether managed files are analysed, and the ffprobe found",
        _ENABLED,
        model=MediaAnalysisBody,
    ),
    HttpCommand(
        ("diagnostics", "run-health"),
        "POST",
        "/api/v1/diagnostics/health",
        "run every health check in the background, or join a run in progress; health reads them",
    ),
    HttpCommand(
        ("diagnostics", "logging"),
        "GET",
        "/api/v1/diagnostics/logging",
        "the saved log level and the log files present",
    ),
    HttpCommand(
        ("diagnostics", "set-logging"),
        "PUT",
        "/api/v1/diagnostics/logging",
        "save the log level; it applies at once and after a restart",
        (Argument("level", "body", "info or debug"),),
        model=LogSettingsBody,
    ),
    HttpCommand(
        ("diagnostics", "log-file"),
        "GET",
        "/api/v1/diagnostics/log-files/{name}",
        "print one log file as plain text, not JSON",
        (Argument("name", "path", "the file, as diagnostics logging lists it"),),
        wait=PLUGIN_WAIT_SECONDS,
        text=True,
    ),
    HttpCommand(
        ("request", "enable"),
        "PUT",
        "/api/v1/requests/enabled",
        "switch requests on (if a media server is connected, check `solarr user external-sign-in`)",
        shape=lambda _fields: {"enabled": True},
        model=RequestsEnabledBody,
    ),
    HttpCommand(
        ("request", "disable"),
        "PUT",
        "/api/v1/requests/enabled",
        "switch requests off; nothing is deleted",
        shape=lambda _fields: {"enabled": False},
        model=RequestsEnabledBody,
    ),
    HttpCommand(
        ("request", "list"),
        "GET",
        "/api/v1/requests",
        "what requesters asked for, newest first, and what became of it",
        columns=Columns(
            (
                Column("ID", "id"),
                Column("BY", "username"),
                Column("TITLE", "title"),
                Column("YEAR", "year"),
                Column("PART", "part_label"),
                Column("KIND", "kind"),
                Column("STATUS", "status"),
                Column("REQUESTED", "requested_at", instant),
            )
        ),
    ),
    HttpCommand(
        ("request", "remove"),
        "DELETE",
        "/api/v1/requests/{request_id}",
        "remove one request from the list; library monitoring and weekly limits stay as they are",
        (Argument("request_id", "path", "the request, as request list shows it", metavar="ID"),),
    ),
)

# CLI kind to native collection. The kind is also the plugin-kind query value,
# so one mapping serves both the instance commands and plugin discovery.
INSTANCE_COLLECTIONS = {
    "indexer": "indexers",
    "download-client": "download-clients",
    "metadata-provider": "metadata-providers",
    "notifier": "notifiers",
    "media-server": "media-servers",
}

# Surfaces that only a running host can answer: the queue, the upgrade loop,
# and every plugin instance live in the host process, not in the database
# alone, so an offline invocation is refused rather than half-served.
SERVER_ONLY = frozenset(
    {
        "acquisition",
        "item-file",
        "cutoff-unmet",
        "upgrade",
        "plugin",
        "release",
        "request",
        *INSTANCE_COLLECTIONS,
    }
)

# A group the table creates itself; others come from the parser in ``solarr_cli.parser``.
_GROUP_HELP = {
    "release": "search by hand and grab a chosen release",
    "search": "run and follow automatic search operations",
    "blocklist": "inspect and change the release blocklist",
    "download-transfer": "find and remove finished downloads no library file uses",
    "metadata": "find titles the host's providers know",
    "item-file": "inspect and forget present item files",
    "library": "work with titles of any media kind",
    "removal": "remove titles in the background and follow it",
    "tag": "manage tags",
    "media-kind": "the media kinds this host runs",
    "quality-size": "manage size limits per quality",
    "manual-import": "import files a person has reviewed from a folder on the host",
    "file-organization": "rename a title's files under the naming settings",
    "naming": "read and change how files and folders are named",
    "cleanup": "review what nobody has played",
    "settings": "read and change the host's scheduled and import settings",
    "diagnostics": "run health checks, and read and set logging",
}

_BY_WORDS = {command.words: command for command in COMMANDS}


def command_for(kind: str, action: object) -> HttpCommand | None:
    """The table's entry for a parsed invocation, if the table owns it."""

    words = (kind, action) if isinstance(action, str) else (kind,)
    return _BY_WORDS.get(words)


def add_arguments(parser: argparse.ArgumentParser, arguments: Sequence[Argument]) -> None:
    for argument in arguments:
        options: dict[str, Any] = {"help": argument.help}
        positional = not argument.name.startswith("-")
        if argument.metavar is not None:
            options["metavar"] = argument.metavar
        if argument.integer:
            options["type"] = int
        if argument.flag:
            options["action"] = "store_true"
        elif argument.switch:
            options["action"] = argparse.BooleanOptionalAction
        elif argument.repeat and positional:
            options["nargs"] = "+"
        elif argument.repeat:
            options["action"] = "append"
        if argument.required:
            options["required"] = True
        parser.add_argument(argument.name, **options)


def add_commands(kinds: SubparserGroup, groups: Mapping[str, SubparserGroup]) -> None:
    """Add every command, into the given action groups or ones made for it."""

    known = dict(groups)
    for command in COMMANDS:
        if len(command.words) == 1:
            parser = kinds.add_parser(command.words[0], help=command.help)
        else:
            kind, action = command.words
            if kind not in known:
                group = kinds.add_parser(kind, help=_GROUP_HELP[kind])
                known[kind] = group.add_subparsers(dest="action", required=True)
            parser = known[kind].add_parser(action, help=command.help)
        add_arguments(parser, command.arguments)


def request_for(command: HttpCommand, arguments: argparse.Namespace) -> tuple[str, object | None]:
    """The path, with its query, and the JSON body this invocation asks for."""

    path = command.route
    query: dict[str, object] = {}
    body: dict[str, object] = {}
    values = vars(arguments)
    for argument in command.arguments:
        value: object = values.get(argument.dest)
        if value is None or (value is False and not argument.switch):
            continue
        name = argument.wire or argument.dest
        if argument.where == "file":
            if argument.wire is None:
                return path, read_json(str(value))
            body[name] = read_json(str(value))
        elif argument.where == "target":
            owner, key = split_title(str(value))
            path = path.replace("{owner}", quote(owner, safe=""))
            path = path.replace("{key}", quote(key, safe=""))
        elif argument.where == "item":
            for segment, part in zip(("owner", "key", "item"), split_item(str(value)), strict=True):
                path = path.replace(f"{{{segment}}}", quote(part, safe=""))
        elif argument.where == "title-query":
            query["owner"], query["key"] = split_title(str(value))
        elif argument.where == "path":
            if not str(value).strip():
                # A blank segment would address a different route, or none.
                raise ValueError(f"{argument.metavar or argument.name} must not be blank")
            path = path.replace(f"{{{name}}}", quote(str(value), safe=""))
        elif argument.where == "query":
            query[name] = value
        else:
            body[name] = value
    if query:
        path = f"{path}?{urlencode(query, doseq=True)}"
    if command.shape is not None:
        return path, command.shape(body)
    sends_body = any(item.where in ("body", "file") for item in command.arguments)
    return path, body if sends_body else None
