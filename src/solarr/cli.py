"""The commands that need the host's own database, added to ``solarr_cli``.

Everything that is a request to a running host lives in ``solarr_cli``, which finds
this module through its ``solarr_cli.host`` entry point. What is left here reads or
writes a database on this machine, or runs the host itself.
"""

from __future__ import annotations

import argparse
import copy
import gc
import os
from contextlib import suppress
from dataclasses import asdict, replace
from datetime import UTC, datetime
from functools import partial
from pathlib import Path
from typing import Any, cast

from sqlalchemy import Engine

from solarr.accounts.external import ExternalSignInSwitch
from solarr.accounts.service import (
    Account,
    AccountService,
    AllowanceChoice,
    InitialAdmin,
    RequestAllowance,
    RequestPolicy,
    Unstated,
    normalize_username,
    username_key,
    validate_password,
)
from solarr.acquisition.upgrades import ItemFileService
from solarr.api.quality.payloads import custom_format_payload as _format_json
from solarr.api.quality.payloads import quality_assignment_payload as _assignment_json
from solarr.api.quality.payloads import quality_definition_payload as _definition_json
from solarr.api.quality.payloads import quality_profile_payload as _profile_json
from solarr.api.resolve import interpretation_payload as _interpretation_json
from solarr.api.resolve import resolution_payload as _resolution_json
from solarr.api.root_folders.payloads import root_folder_payload as _root_folder_json
from solarr.api.titles.payloads import movie_payload as _movie_json
from solarr.api.titles.payloads import series_payload as _series_json
from solarr.compat.importers import (
    RADARR,
    SONARR,
    UpstreamImporter,
    report_payload,
)
from solarr.host import DatabaseLease, DatabaseOwnedError, WriteCoordinator
from solarr.imports.unit import unfinished_import
from solarr.library.catalog_repair import EpisodeNote, open_source_database, repair_catalogs
from solarr.library.media_types import OPTIONAL_OWNERS, REQUEST_DEFAULTS
from solarr.library.naming import NamingService
from solarr.library.service import LibraryDetailService, RootFolderService
from solarr.library.target_removal import TargetRemovalService
from solarr.media import (
    AUDIOBOOK_NAMING,
    DEFAULT_AUDIOBOOK_READER,
    DEFAULT_VIDEO_READER,
    MOVIE_NAMING,
    TV_NAMING,
    ClaimCoordinator,
    LibraryTarget,
    MovieRecord,
    ReleaseReader,
    TargetPresentation,
    TvRecord,
)
from solarr.media_kinds import saved_on
from solarr.plugins.managed.commands import (
    PLUGIN_ACTIONS,
    add_plugin_actions,
    execute_plugin_action,
)
from solarr.plugins.managed.records import plugins_root
from solarr.policy.formats import DEFAULT_VIDEO_KINDS, CustomFormat
from solarr.policy.profiles import CustomFormatService, QualityProfileService
from solarr.quality.definitions import (
    VIDEO_DOMAIN,
    QualityCatalog,
    QualityProfile,
    QualityProfileInUseError,
    QualityRegistry,
)
from solarr.queue import ImportUnfinishedError
from solarr.requests.settings import RequesterAllowanceDefaults, requests_saved_on
from solarr.storage.accounts import AccountStore
from solarr.storage.database import LibraryStore, create_library_engine, migrate
from solarr.storage.details import ItemMonitoringStore, TargetDetails, TargetDetailStore
from solarr.storage.files import ItemFileStore
from solarr.storage.folders import RootFolder, RootFolderStore
from solarr.storage.formats import CustomFormatStore
from solarr.storage.host_settings import HostSettingsStore
from solarr.storage.import_journal import ImportJournalStore
from solarr.storage.imports import ImportMappingStore
from solarr.storage.naming import NamingSettingsStore
from solarr.storage.quality import QualityProfileStore
from solarr.storage.requests import RequestStore
from solarr_cli import CliUsageError, Local, run
from solarr_cli.arguments import (
    allowances,
    argument,
    optional_string,
    parse_instant,
    password_from_file,
    read_password,
    required_string,
    split_target,
    strings,
)
from solarr_cli.bodies import (
    format_body,
    movie_body,
    profile_body,
    series_body,
    unmonitored_episodes,
)
from solarr_cli.commands import SERVER_ONLY, SubparserGroup, command_for
from solarr_parser import parse_candidates, parse_path_candidates

# Seconds an idle HTTP connection stays open; see ``serve``.
SERVER_KEEP_ALIVE_SECONDS = 75

_OFFLINE_READERS: dict[str, ReleaseReader] = {
    "movie": DEFAULT_VIDEO_READER,
    "tv": DEFAULT_VIDEO_READER,
    "audiobook": DEFAULT_AUDIOBOOK_READER,
}


def _offline_reader(owner: str) -> ReleaseReader:
    try:
        return _OFFLINE_READERS[owner]
    except KeyError as exc:
        raise LookupError(f"unknown media type owner: {owner!r}") from exc


class _Host:
    """The ``solarr_cli`` extension point for this application."""

    def add_to_parser(
        self, target: argparse._MutuallyExclusiveGroup, kinds: SubparserGroup
    ) -> None:
        target.add_argument(
            "--database",
            type=Path,
            metavar="PATH",
            help="work on this database directly, with its host stopped; migrates it first",
        )
        serve = kinds.add_parser("serve", help="run the single-worker Solarr host")
        serve.add_argument("--host", default="127.0.0.1", help="the address to listen on")
        serve.add_argument("--port", type=int, default=8989, help="the port to listen on")
        serve.add_argument(
            "--root-path",
            default="",
            help="URL prefix removed by a reverse proxy, for example /username/solarr",
        )
        serve.add_argument(
            "--forwarded-allow-ips",
            help=(
                "comma-separated proxy addresses trusted for X-Forwarded-For; defaults to "
                "uvicorn's FORWARDED_ALLOW_IPS or 127.0.0.1"
            ),
        )
        serve.add_argument(
            "--library-root",
            type=Path,
            help="directory acquisitions import into; imports fail without it",
        )

        upstream = kinds.add_parser(
            "import", help="translate an upstream application database into this host"
        )
        upstream.add_argument(
            "source", choices=(SONARR, RADARR), help="the application it came from"
        )
        upstream.add_argument("path", type=Path, help="the upstream database file, read read-only")
        upstream.add_argument(
            "--recover-unmapped",
            action="store_true",
            help=(
                "when the import mappings were lost, reuse an unmapped quality profile or "
                "custom format with the same name and a key an earlier import of this "
                "source would have given it, instead of adding another copy; such a record "
                "is replaced by upstream's definition, so leave this off unless every "
                "same-named record came from an earlier import (each reuse is noted as "
                "'recovered')"
            ),
        )

        catalog = kinds.add_parser("catalog", help="repair series episode catalogs offline")
        catalog_actions = catalog.add_subparsers(dest="action", required=True)
        repair = catalog_actions.add_parser(
            "repair-duplicates",
            help=(
                "remove episodes a catalog refresh added in another numbering that no "
                "file, acquisition, search or blocklist entry refers to; unmonitor the rest. "
                "Like every --database command it first migrates the database"
            ),
        )
        repair_mode = repair.add_mutually_exclusive_group()
        repair_mode.add_argument("--dry-run", action="store_true", help="report only (the default)")
        repair_mode.add_argument("--apply", action="store_true", help="make the changes reported")
        repair.add_argument(
            "--restore-from",
            type=Path,
            metavar="OLDER_DB",
            help=(
                "an earlier Solarr database of the same library, read-only: put back absolute "
                "numbers the live catalog lost for episodes both hold under the same key"
            ),
        )

        parse_command = kinds.add_parser("parse", help="show neutral release-name interpretations")
        parse_command.add_argument("release", help="a release title")

    def add_plugin_actions(self, actions: SubparserGroup) -> None:
        add_plugin_actions(actions)

    def execute(self, arguments: argparse.Namespace) -> Local | None:
        try:
            return _execute_local(arguments)
        except (
            DatabaseOwnedError,
            FileExistsError,
            ImportUnfinishedError,
            QualityProfileInUseError,
        ) as error:
            raise CliUsageError(str(error)) from None


HOST = _Host()


def main(argv: list[str] | None = None) -> int:
    return run(argv, HOST)


def _execute_local(arguments: argparse.Namespace) -> Local | None:
    kind = required_string(arguments, "kind")
    if kind == "parse":
        release_value = required_string(arguments, "release")
        result: object = {
            "input": release_value,
            "interpretations": [
                _interpretation_json(item) for item in parse_candidates(release_value)
            ],
        }
        return Local(result)

    database = argument(arguments, "database")
    if kind == "plugin" and argument(arguments, "action") in PLUGIN_ACTIONS:
        if isinstance(database, Path) or isinstance(argument(arguments, "server"), str):
            raise CliUsageError(
                "solarr plugin add, installed, update, rollback, remove and check: each runs"
                " where Solarr runs, so it takes neither --server nor --database"
            )
        if argument(arguments, "kind_filter") is not None:
            raise CliUsageError(
                "--kind lists the plugins a host knows; it cannot be combined with an action"
            )
        return execute_plugin_action(arguments, os.environ)
    if kind == "serve":
        if not isinstance(database, Path):
            raise CliUsageError("--database is required for solarr serve")
        return Local(status=_serve(arguments, database))

    if kind in SERVER_ONLY and isinstance(database, Path):
        raise CliUsageError(f"solarr {kind} needs a running host; use --server")
    http_command = command_for(kind, argument(arguments, "action"))
    if http_command is not None and isinstance(database, Path):
        words = " ".join(http_command.words)
        raise CliUsageError(f"solarr {words} needs a running host; use --server")
    if kind == "catalog" and not isinstance(database, Path):
        raise CliUsageError("solarr catalog needs --database, with the host stopped")
    if not isinstance(database, Path):
        return None
    return Local(_on_database(arguments, kind, database))


def _movie_record(arguments: argparse.Namespace) -> MovieRecord:
    """The record this invocation states, read the way the route reads the same body."""

    from solarr.api.titles.routes import MovieBody, _movie

    return _movie(MovieBody.model_validate(movie_body(arguments).to_dict()))


def _tv_record(arguments: argparse.Namespace) -> TvRecord:
    from solarr.api.titles.routes import SeriesBody, _series

    return _series(SeriesBody.model_validate(series_body(arguments).to_dict()))


def _quality_profile(
    arguments: argparse.Namespace, *, default_domain: str = VIDEO_DOMAIN
) -> QualityProfile:
    from solarr.api.quality.routes import ProfileBody, _profile

    body = ProfileBody.model_validate(profile_body(arguments).to_dict())
    return _profile(body, required_string(arguments, "key"), default_domain=default_domain)


def _media_kinds() -> tuple[str, ...]:
    """The kinds a running host would list, without composing one."""

    from solarr.library.media_types import BUILTIN_OWNERS

    return BUILTIN_OWNERS


def _custom_format(
    arguments: argparse.Namespace, kept: frozenset[str] = DEFAULT_VIDEO_KINDS
) -> CustomFormat:
    from solarr.api.quality.routes import FormatBody, _format

    body = FormatBody.model_validate(format_body(arguments).to_dict())
    return _format(body, required_string(arguments, "key"), kept)


def _target_details(arguments: argparse.Namespace, target: LibraryTarget) -> TargetDetails:
    added = optional_string(arguments, "added")
    return TargetDetails(
        target,
        optional_string(arguments, "path"),
        argument(arguments, "unmonitored") is not True,
        parse_instant(added) if added is not None else None,
        optional_string(arguments, "root_folder"),
    )


def _target(specification: str) -> LibraryTarget:
    return LibraryTarget(*split_target(specification))


def _execute_format(arguments: argparse.Namespace, formats: CustomFormatService) -> object:
    action = required_string(arguments, "action")
    if action == "add":
        return _format_json(formats.add(_custom_format(arguments)))
    if action == "update":
        held = formats.get(required_string(arguments, "key"))
        return _format_json(formats.replace(_custom_format(arguments, held.media_kinds)))
    if action == "list":
        return [_format_json(item) for item in formats.list()]
    key = required_string(arguments, "key")
    if action == "show":
        return _format_json(formats.get(key))
    formats.remove(key)
    return {"key": key, "removed": True}


def _execute_profile(arguments: argparse.Namespace, profiles: QualityProfileService) -> object:
    action = required_string(arguments, "action")
    if action == "definitions":
        return [
            _definition_json(item)
            for domain in profiles.domains
            for item in profiles.registry_for(domain).definitions
        ]
    if action == "add":
        return _profile_json(profiles.add(_quality_profile(arguments)))
    if action == "update":
        key = required_string(arguments, "key")
        held = profiles.get(key)
        return _profile_json(
            profiles.replace(_quality_profile(arguments, default_domain=held.domain))
        )
    if action == "list":
        return [_profile_json(profile) for profile in profiles.list()]
    if action == "assignment":
        target = _target(required_string(arguments, "target"))
        return _assignment_json(target, profiles.assignment(target), profiles.effective(target))
    key = required_string(arguments, "key")
    if action == "assign":
        target = _target(required_string(arguments, "target"))
        profiles.assign(target, key)
        return _assignment_json(target, profiles.assignment(target), profiles.effective(target))
    if action == "show":
        return _profile_json(profiles.get(key))
    profiles.remove(key)
    return {"key": key, "removed": True}


def _resolve(
    arguments: argparse.Namespace, store: LibraryStore, engine: Engine, *, path: bool
) -> object:
    release_value = required_string(arguments, "release")
    scope = tuple(_target(value) for value in strings(arguments, "target"))
    settings = HostSettingsStore(engine)
    # As the host does: a kind that is off claims nothing.
    modules = tuple(
        module
        for module in (
            store.movie_module("movie"),
            store.tv_module("tv"),
            store.audiobook_module("audiobook"),
        )
        if module.owner not in OPTIONAL_OWNERS or saved_on(settings, module.owner)
    )
    coordinator = ClaimCoordinator(modules)
    by_owner = {module.owner: module for module in modules}

    def presentation(target: LibraryTarget) -> TargetPresentation:
        return by_owner[target.owner].presentation(target)

    if path:
        neutral = parse_path_candidates(release_value)
        claims = coordinator.resolve_path(release_value, scope=scope)
        return _resolution_json(
            release_value, neutral, claims, mode="path", presentation=presentation
        )
    neutral = parse_candidates(release_value)
    claims = coordinator.resolve(release_value, scope=scope)
    return _resolution_json(release_value, neutral, claims, mode="name", presentation=presentation)


def _apply_details(
    arguments: argparse.Namespace,
    details: LibraryDetailService,
    target: LibraryTarget,
    *,
    created: bool,
) -> None:
    """Store what this invocation says about a target."""

    details.record(_target_details(arguments, target), created=created)


def _execute_catalog(arguments: argparse.Namespace, engine: Engine) -> object:
    applied = argument(arguments, "apply") is True
    restore_from = argument(arguments, "restore_from")
    source = open_source_database(restore_from) if isinstance(restore_from, Path) else None
    try:
        repairs = repair_catalogs(engine, apply=applied, source=source)
    finally:
        if source is not None:
            source.dispose()

    def notes(values: tuple[EpisodeNote, ...]) -> list[dict[str, object]]:
        rows: list[dict[str, object]] = []
        for note in values:
            row: dict[str, object] = {"key": note.key, "season": note.season, "number": note.number}
            if note.detail:
                row["detail"] = note.detail
            rows.append(row)
        return rows

    return {
        "applied": applied,
        "removed": sum(len(repair.removed) for repair in repairs),
        "kept": sum(len(repair.kept) for repair in repairs),
        "unmonitored": sum(len(repair.unmonitored) for repair in repairs),
        "restored": sum(len(repair.restored) for repair in repairs),
        "conflicts": sum(len(repair.conflicts) for repair in repairs),
        "new": sum(repair.new for repair in repairs),
        "series": [
            {
                "target": f"{repair.target.owner}/{repair.target.key}",
                "title": repair.title,
                "numbering": repair.numbering,
                "basis": repair.basis,
                "removed": len(repair.removed),
                "kept": notes(repair.kept),
                "unmonitored": notes(repair.unmonitored),
                "new": repair.new,
                "removed_acquisitions": len(repair.acquisitions),
                "removed_searches": len(repair.searches),
                "restored": len(repair.restored),
                "conflicts": notes(repair.conflicts),
                "dates_differ": repair.dates_differ,
                "dates_only_in_source": repair.dates_only_in_source,
                "skipped": repair.skipped,
            }
            for repair in repairs
        ],
    }


def _execute_root_folder(arguments: argparse.Namespace, folders: RootFolderService) -> object:
    action = required_string(arguments, "action")
    if action == "list":
        return [_root_folder_json(folder) for folder in folders.list()]
    key = required_string(arguments, "key")
    if action == "add":
        return _root_folder_json(
            folders.add(RootFolder(None, key, optional_string(arguments, "name")))
        )
    if action == "rename":
        return _root_folder_json(folders.rename(key, optional_string(arguments, "name")))
    if action == "show":
        return _root_folder_json(folders.get(key))
    return {"key": folders.remove(key), "removed": True}


def _execute(
    arguments: argparse.Namespace,
    store: LibraryStore,
    folders: RootFolderService,
    details: LibraryDetailService,
    removals: TargetRemovalService,
    writes: WriteCoordinator,
) -> object:
    kind = required_string(arguments, "kind")
    action = required_string(arguments, "action")
    key = optional_string(arguments, "key")

    if kind == "root-folder":
        return _execute_root_folder(arguments, folders)

    if kind == "movie":
        if action in ("add", "update"):
            movie = _movie_record(arguments)

            def write_movie() -> None:
                store.add_movie(movie) if action == "add" else store.replace_movie(movie)
                _apply_details(arguments, details, movie.target, created=action == "add")

            # One write, as the route does it: a refused path saves nothing.
            writes.run(write_movie)
            return _movie_json(movie, details.get(movie.target))
        if action == "list":
            return [
                _movie_json(record, details.get(record.target))
                for record in store.movie_records("movie")
            ]
        if key is None:
            raise ValueError("key is required")
        target = LibraryTarget("movie", key)
        if action == "show":
            return _movie_json(store.movie_record(target), details.get(target))
        removals.remove(target, store.remove_movie)
        return {"kind": kind, "key": key, "removed": True}

    if action in ("add", "update"):
        record = _tv_record(arguments)

        def write_tv() -> None:
            nonlocal record
            if action == "update" and record.preferred_shape is None:
                # No --preferred-shape keeps the numbering, as the route does (ADR-0098).
                held = store.tv_record(record.target)
                record = replace(record, preferred_shape=held.preferred_shape)
            store.add_tv(record) if action == "add" else store.replace_tv(record)
            _apply_details(arguments, details, record.target, created=action == "add")
            unmonitored = unmonitored_episodes(arguments)
            for episode in record.episodes:
                item_key = episode.item.key
                if action == "add" or item_key in unmonitored:
                    details.monitor_item(
                        record.target, item_key, monitored=item_key not in unmonitored
                    )

        writes.run(write_tv)
        return _series_view(record, details)
    if action == "list":
        return [_series_view(record, details) for record in store.tv_records("tv")]
    if key is None:
        raise ValueError("key is required")
    target = LibraryTarget("tv", key)
    if action == "show":
        return _series_view(store.tv_record(target), details)
    removals.remove(target, store.remove_tv)
    return {"kind": kind, "key": key, "removed": True}


def _series_view(record: TvRecord, details: LibraryDetailService) -> dict[str, object]:
    return _series_json(record, details.get(record.target), details.monitored_items(record.target))


def _quality_profiles(
    engine: Engine, writes: WriteCoordinator, formats: CustomFormatService
) -> QualityProfileService:
    registry = QualityRegistry()
    return QualityProfileService(
        registry,
        QualityProfileStore(engine),
        writes,
        formats,
        catalog=QualityCatalog.default(registry),
        reader_for=_offline_reader,
    )


def _execute_import(arguments: argparse.Namespace, engine: Engine, store: LibraryStore) -> object:
    """Run one upstream import, offline only.

    There is no server form: the upstream file is on the machine holding it,
    and a host that accepted a path over HTTP would be reading a path it cannot
    see.
    """

    path = argument(arguments, "path")
    if not isinstance(path, Path):
        raise CliUsageError("path is required for solarr import")
    writes = WriteCoordinator()
    formats = CustomFormatService(CustomFormatStore(engine), writes, _media_kinds)
    importer = UpstreamImporter(
        store,
        _quality_profiles(engine, writes, formats),
        formats,
        ItemFileService(ItemFileStore(engine), writes),
        ImportMappingStore(engine),
        RootFolderService(RootFolderStore(engine), writes),
        LibraryDetailService(
            TargetDetailStore(engine),
            ItemMonitoringStore(engine),
            writes,
            importing=partial(unfinished_import, ImportJournalStore(engine)),
        ),
        NamingService(
            {"movie": MOVIE_NAMING, "tv": TV_NAMING, "audiobook": AUDIOBOOK_NAMING},
            NamingSettingsStore(engine),
            writes,
        ),
        recover_unmapped=argument(arguments, "recover_unmapped") is True,
    )
    return report_payload(importer.run(required_string(arguments, "source"), path))


SERVE_GC_THRESHOLDS = (50_000, 20, 100)
#: How long a stop waits for open responses before cancelling them: under the
#: 15 s a service manager (and a deploy script) gives a process before its
#: kill, so the host's own shutdown always runs.
SERVE_GRACEFUL_SHUTDOWN_SECONDS = 10


def _offline_accounts(engine: Engine) -> AccountService:
    """Accounts as the host keeps them, allowances included, without composing one."""

    settings = HostSettingsStore(engine)
    writes = WriteCoordinator()
    allowance_defaults = RequesterAllowanceDefaults(
        settings,
        writes,
        {
            kind.value: RequestAllowance(kind.value, default.allowed, default.weekly_limit)
            for kind, default in REQUEST_DEFAULTS.values()
        },
    )
    return AccountService(
        AccountStore(engine),
        writes,
        requests=RequestPolicy(
            RequestStore(engine),
            allowance_defaults.all_limits,
            lambda: allowance_defaults.for_kinds(
                tuple(
                    kind.value
                    for owner, (kind, _default) in REQUEST_DEFAULTS.items()
                    if owner not in OPTIONAL_OWNERS or saved_on(settings, owner)
                )
            ),
            enabled=lambda: requests_saved_on(settings),
        ),
    )


def _user_payload(accounts: AccountService, account: Account) -> dict[str, object]:
    """An account as the native API answers it, so both paths print the same."""

    def when(moment: datetime) -> str:
        return moment.astimezone(UTC).isoformat().replace("+00:00", "Z")

    effective, uses_defaults = accounts.effective_allowances(account)
    return {
        "id": account.id,
        "username": account.username,
        "role": account.role,
        "created_at": when(account.created_at),
        "updated_at": when(account.updated_at),
        "requests": None if effective is None else [asdict(entry) for entry in effective],
        "uses_default_requests": uses_defaults,
        "auth_source": "external" if account.is_external else "local",
        "auth_server_key": account.auth_server_key,
        "auth_server_name": (
            accounts.server_display_name(account.auth_server_key) if account.is_external else None
        ),
        "auth_server_available": (
            accounts.server_available(account.auth_server_key) if account.is_external else None
        ),
        "external_user_id": account.external_user_id,
    }


def _allowance_choices(arguments: argparse.Namespace) -> list[AllowanceChoice]:
    # ``off`` states no limit, so the stored one stays.
    return [
        AllowanceChoice(kind, allowed, limit if allowed else Unstated.LIMIT)
        for kind, allowed, limit in allowances(arguments)
    ]


def _request_mutation_choices(
    arguments: argparse.Namespace,
) -> tuple[list[AllowanceChoice] | None, list[str] | None, bool]:
    use_defaults = argument(arguments, "use_defaults") is True
    reset_kinds = list(strings(arguments, "reset_kind")) or None
    changed = _allowance_choices(arguments) or None
    if use_defaults and (changed is not None or reset_kinds is not None):
        raise CliUsageError("cannot combine --use-defaults with --reset-kind or KIND=LIMIT")
    if not use_defaults and changed is None and reset_kinds is None:
        raise CliUsageError("give --use-defaults, --reset-kind KIND, or at least one KIND=LIMIT")
    return changed, reset_kinds, use_defaults


def _user_offline(
    arguments: argparse.Namespace,
    accounts: AccountService,
    external_switch: ExternalSignInSwitch | None = None,
) -> object:
    """``solarr --database PATH user ...`` with the host stopped (ADR-0066).

    The same rules as the native API: the first account must be an admin and
    the last admin is never removed or demoted.
    """

    action = required_string(arguments, "action")
    if action == "list":
        return [_user_payload(accounts, account) for account in accounts.list()]
    if action == "external-sign-in":
        if external_switch is None:
            raise CliUsageError("external sign-in settings are unavailable")
        state = optional_string(arguments, "state")
        if state is not None:
            external_switch.set_auto_create(state == "on")
        return {"auto_create": external_switch.auto_create()}
    if action in ("import-list", "import", "link"):
        raise CliUsageError(f"user {action} requires a running host (--server)")
    if action == "bulk-requests":
        usernames = list(strings(arguments, "user"))
        seen_keys: set[str] = set()
        target_ids: list[int] = []
        for raw_name in usernames:
            key = username_key(raw_name)
            if key is None:
                raise LookupError(f"unknown user: {raw_name!r}")
            if key in seen_keys:
                raise CliUsageError(f"duplicate user: {raw_name!r}")
            seen_keys.add(key)
            found = accounts.find(raw_name)
            if found is None:
                raise LookupError(f"unknown user: {raw_name!r}")
            target_ids.append(found.id)
        changed, reset_kinds, use_defaults = _request_mutation_choices(arguments)
        updated = accounts.bulk_update_requests(
            target_ids,
            requests=changed,
            reset_request_kinds=reset_kinds,
            reset_all_requests=use_defaults,
        )
        return [_user_payload(accounts, account) for account in updated]
    username = required_string(arguments, "username")
    if action in ("add", "create"):
        asked = _allowance_choices(arguments)
        return _user_payload(
            accounts,
            accounts.create(
                username,
                read_password(arguments),
                required_string(arguments, "role"),
                requests=asked or None,
            ),
        )
    account = accounts.find(username)
    if account is None:
        raise LookupError(f"unknown user: {username!r}")
    if action == "remove":
        accounts.remove(account.id)
        return {"id": account.id, "removed": True}
    if action == "set-role":
        role = required_string(arguments, "role")
        return _user_payload(accounts, accounts.update(account.id, role=role))
    if action == "set-requests":
        changed, reset_kinds, use_defaults = _request_mutation_choices(arguments)
        return _user_payload(
            accounts,
            accounts.update(
                account.id,
                requests=changed,
                reset_request_kinds=reset_kinds,
                reset_all_requests=use_defaults,
            ),
        )
    if action == "unlink":
        password = read_password(arguments)
        return _user_payload(accounts, accounts.unlink_external(account.id, password))
    password = read_password(arguments)
    return _user_payload(accounts, accounts.update(account.id, password=password))


#: Environment variables that seed the first administrator at ``serve``.
ADMIN_USERNAME_ENVIRONMENT = "SOLARR_ADMIN_USERNAME"
ADMIN_PASSWORD_ENVIRONMENT = "SOLARR_ADMIN_PASSWORD"
ADMIN_PASSWORD_FILE_ENVIRONMENT = "SOLARR_ADMIN_PASSWORD_FILE"


def _initial_admin() -> InitialAdmin | None:
    """The first administrator the environment asks for, validated before the host starts."""

    username = os.environ.get(ADMIN_USERNAME_ENVIRONMENT) or None
    # Taken out of the environment once read, so nothing this process starts
    # or reports later (a plugin, a crash dump of os.environ) still holds it.
    password = os.environ.pop(ADMIN_PASSWORD_ENVIRONMENT, None) or None
    password_file = os.environ.get(ADMIN_PASSWORD_FILE_ENVIRONMENT) or None
    if username is None and password is None and password_file is None:
        return None
    if password is not None and password_file is not None:
        raise CliUsageError(
            f"set {ADMIN_PASSWORD_ENVIRONMENT} or {ADMIN_PASSWORD_FILE_ENVIRONMENT}, not both"
        )
    if username is None:
        raise CliUsageError(
            f"{ADMIN_USERNAME_ENVIRONMENT} is required with {ADMIN_PASSWORD_ENVIRONMENT} "
            f"or {ADMIN_PASSWORD_FILE_ENVIRONMENT}"
        )
    if password_file is not None:
        password = password_from_file(Path(password_file))
    if password is None:
        raise CliUsageError(
            f"{ADMIN_USERNAME_ENVIRONMENT} needs {ADMIN_PASSWORD_ENVIRONMENT} "
            f"or {ADMIN_PASSWORD_FILE_ENVIRONMENT}"
        )
    try:
        normalize_username(username)
    except ValueError as error:
        raise CliUsageError(f"{ADMIN_USERNAME_ENVIRONMENT}: {error}") from None
    try:
        validate_password(password)
    except ValueError as error:
        source = (
            ADMIN_PASSWORD_ENVIRONMENT if password_file is None else ADMIN_PASSWORD_FILE_ENVIRONMENT
        )
        raise CliUsageError(f"{source}: {error}") from None
    return InitialAdmin(username, password)


def _serve(arguments: argparse.Namespace, database: Path) -> int:
    # Unset or empty, the host uses the key it generated (ADR-0066).
    api_key = os.environ.get("SOLARR_API_KEY") or None
    initial_admin = _initial_admin()
    # ``[::1]``, as a port mapping writes it, names the same address.
    host = required_string(arguments, "host").removeprefix("[").removesuffix("]")
    port = argument(arguments, "port")
    if not isinstance(port, int) or not 1 <= port <= 65535:
        raise CliUsageError("port must be between 1 and 65535")
    root_path_value = argument(arguments, "root_path")
    if not isinstance(root_path_value, str):
        raise CliUsageError("root path must be text")
    root_path = root_path_value
    if root_path and (
        not root_path.startswith("/")
        or root_path.endswith("/")
        or "?" in root_path
        or "#" in root_path
    ):
        raise CliUsageError("root path must be empty or start with '/' and have no trailing '/'")
    # ``--library-root`` is parsed with ``type=Path``, so argparse yields Path | None.
    library_root = cast("Path | None", argument(arguments, "library_root"))
    forwarded_allow_ips = argument(arguments, "forwarded_allow_ips")
    if forwarded_allow_ips is not None and not isinstance(forwarded_allow_ips, str):
        raise CliUsageError("forwarded allow ips must be text")
    try:
        plugins_dir = plugins_root(os.environ)
    except ValueError as error:
        raise CliUsageError(str(error)) from None
    from uvicorn import Config
    from uvicorn.config import LOGGING_CONFIG

    from solarr.api.app import create_app
    from solarr.changefeed import ChangeFeed
    from solarr.files.library_folders import library_umask
    from solarr.server import HostServer
    from solarr.system.diagnostics import DEFAULT_HEALTH_CHECK_INTERVAL

    # A host holds its library's modules and metadata for the life of the
    # process, a few hundred thousand objects. With CPython's default
    # thresholds each list read allocates enough to trigger a full collection
    # that walks all of them, about 60 ms of a 130 ms read on a 576-title
    # library. Collecting young objects less often keeps request
    # garbage out of the old generation; reference counting still frees it.
    # Measured on CPython 3.12; 3.14's incremental collector reads these
    # thresholds differently, so re-measure when the runtime moves.
    gc.set_threshold(*SERVE_GC_THRESHOLDS)
    # Keep database, WAL/SHM, lock, and log files private to the service user
    # on bare metal; restore on exit so in-process tests do not leak umask.
    # Library folders keep the umask the host was started with.
    configured_umask = _library_umask(os.environ.get("SOLARR_LIBRARY_UMASK", ""))
    previous_umask = os.umask(0o077)
    folders = library_umask(previous_umask if configured_umask is None else configured_umask)
    try:
        app = create_app(
            database,
            api_key,
            library_root,
            public_origin=os.environ.get("SOLARR_PUBLIC_ORIGIN"),
            plugins_dir=plugins_dir,
            health_check_interval=DEFAULT_HEALTH_CHECK_INTERVAL,
            log_directory=database.parent / "logs",
            scheduled_tasks=True,
            initial_admin=initial_admin,
            web_url=_web_url(host, port, root_path),
        )
        # The compatibility surfaces emulate upstream's own ``Server`` header, so
        # the ASGI server must not prepend its own.
        config = Config(
            app,
            host=host,
            port=port,
            workers=1,
            server_header=False,
            root_path=root_path,
            # Outlive the web client's 5 s polls: at uvicorn's 5 s default the
            # server can close an idle connection just as a browser reuses it for
            # a write, which Firefox reports as a NetworkError without retrying.
            timeout_keep_alive=SERVER_KEEP_ALIVE_SECONDS,
            # Sign-in throttling counts client addresses; behind a proxy on
            # another host they are only real when that proxy is trusted here.
            forwarded_allow_ips=forwarded_allow_ips,
            # A response still open this long after a stop began (a client that
            # stopped reading, a slow upstream fetch) is cancelled, so the host's
            # own shutdown still runs before a service manager's kill.
            timeout_graceful_shutdown=SERVE_GRACEFUL_SHUTDOWN_SECONDS,
            log_config=_server_log_config(LOGGING_CONFIG),
        )
        changes = app.state.change_feed
        if not isinstance(changes, ChangeFeed):
            raise TypeError("the application exposes no change feed to end at shutdown")
        # As ``uvicorn.run`` does for one worker, with the host's own server. A
        # startup failure exits with uvicorn's own status from inside ``run``.
        with folders, suppress(KeyboardInterrupt):
            HostServer(config, changes).run()
    finally:
        os.umask(previous_umask)
    return 0


def _library_umask(text: str) -> int | None:
    """``SOLARR_LIBRARY_UMASK`` as octal; None when it is not set."""

    if not text.strip():
        return None
    try:
        mask = int(text.strip(), 8)
    except ValueError:
        mask = -1
    if not 0 <= mask <= 0o777:
        raise CliUsageError("SOLARR_LIBRARY_UMASK must be an octal umask such as 022")
    return mask


def _web_url(host: str, port: int, root_path: str) -> str:
    """Where an operator opens this host's web UI, for its startup messages."""

    public_origin = os.environ.get("SOLARR_PUBLIC_ORIGIN")
    if public_origin:
        return f"{public_origin}{root_path}/"
    shown = "<this host's address>" if host in ("0.0.0.0", "::", "") else host
    if ":" in shown and not shown.startswith("<"):
        shown = f"[{shown}]"
    return f"http://{shown}:{port}{root_path}/"


def _server_log_config(base: dict[str, Any]) -> dict[str, Any]:
    """Uvicorn's own logging, with credentials redacted from every line.

    Clients put the API key in the query string, which the access log would
    otherwise write verbatim; the server's error log can quote a request too.
    """

    config = copy.deepcopy(base)
    config["filters"] = {
        **config.get("filters", {}),
        "credentials": {"()": "solarr.log_text.CredentialFilter"},
    }
    for handler in config["handlers"].values():
        handler["filters"] = [*handler.get("filters", []), "credentials"]
    return config


def _on_database(arguments: argparse.Namespace, kind: str, database: Path) -> object:
    with DatabaseLease(database):
        migrate(database)
        engine = create_library_engine(database)
        store = LibraryStore(engine=engine)
        try:
            if kind in ("resolve", "resolve-path"):
                result = _resolve(arguments, store, engine, path=kind == "resolve-path")
            elif kind == "import":
                result = _execute_import(arguments, engine, store)
            elif kind == "catalog":
                result = _execute_catalog(arguments, engine)
            elif kind == "user":
                writes = WriteCoordinator()
                external_switch = ExternalSignInSwitch(HostSettingsStore(engine), writes)
                result = _user_offline(arguments, _offline_accounts(engine), external_switch)
            elif kind in ("quality-profile", "custom-format"):
                # An offline invocation is the only writer, so it owns
                # the coordinator for the duration of the command.
                writes = WriteCoordinator()
                formats = CustomFormatService(CustomFormatStore(engine), writes, _media_kinds)
                result = (
                    _execute_format(arguments, formats)
                    if kind == "custom-format"
                    else _execute_profile(
                        arguments,
                        _quality_profiles(engine, writes, formats),
                    )
                )
            else:
                writes = WriteCoordinator()
                journal = ImportJournalStore(engine)
                details = LibraryDetailService(
                    TargetDetailStore(engine),
                    ItemMonitoringStore(engine),
                    writes,
                    importing=partial(unfinished_import, journal),
                )
                profiles = _quality_profiles(
                    engine,
                    writes,
                    CustomFormatService(CustomFormatStore(engine), writes, _media_kinds),
                )
                result = _execute(
                    arguments,
                    store,
                    RootFolderService(RootFolderStore(engine), writes),
                    details,
                    TargetRemovalService(
                        profiles,
                        ItemFileService(ItemFileStore(engine), writes),
                        details,
                        RootFolderService(RootFolderStore(engine), writes),
                        writes,
                        importing=partial(unfinished_import, journal),
                    ),
                    writes,
                )
        finally:
            store.close()
    return result


if __name__ == "__main__":
    raise SystemExit(main())
