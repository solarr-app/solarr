"""The command line a client offers, before any host's own commands are added."""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import cast, get_args

from solarr_sdk.models import UserBodyRole

from solarr_cli.commands import (
    INSTANCE_COLLECTIONS,
    PLUGIN_WAIT_SECONDS,
    SubparserGroup,
    add_commands,
)
from solarr_cli.hosting import Host
from solarr_cli.output import FORMATS
from solarr_cli.usage import CommandParser, ProgramParser

_ROLES = get_args(UserBodyRole)
_ALLOWANCE_HELP = (
    "KIND is movie, series or audiobook, LIMIT how many a week (1 or more), unlimited or off"
)
_WATCH_INTERVAL_SECONDS = 5.0
# A year: past any real wait, and well inside what a sleep or a socket accepts.
_MOST_SECONDS = 365 * 24 * 60 * 60.0

# The parser package's vocabulary, stated here so a client does not need that package;
# tests/test_cli_sync.py holds these to it.
SOURCES = (
    "unknown",
    "cam",
    "telesync",
    "telecine",
    "workprint",
    "dvd",
    "tv",
    "webdl",
    "webrip",
    "bluray",
)
MODIFIERS = ("none", "regional", "screener", "rawhd", "brdisk", "remux")
INTERPRETATION_SHAPES = ("unnumbered", "season-episode", "absolute-episode", "dated-episode")
QUALITY_DOMAINS = ("video", "audiobook")


def build_parser(host: Host | None) -> argparse.ArgumentParser:
    parser = ProgramParser(
        description=(
            "Manage a library of series and movies: find releases, download and import them, "
            "and keep the files in order."
        ),
        epilog=(
            "Each command has its own --help. A server command needs --server or SOLARR_URL, and SOLARR_API_KEY. Results go to "
            "standard output, as --output says. A failure prints 'error: ...' on standard error and "
            "exits 1; a usage mistake exits 2."
        ),
    )
    target = parser.add_mutually_exclusive_group()
    target.add_argument("--server", metavar="URL", help="the host to address; overrides SOLARR_URL")
    _add_output(parser, None)
    kinds = parser.add_subparsers(
        dest="kind", metavar="COMMAND", required=True, parser_class=CommandParser
    )

    if host is not None:
        host.add_to_parser(target, kinds)

    for name in ("resolve", "resolve-path"):
        command = kinds.add_parser(name, help="resolve input against the stored library")
        command.add_argument("release", help="a release title, or a file path for resolve-path")
        command.add_argument(
            "--target",
            action="append",
            default=[],
            metavar="OWNER/KEY",
            help="restrict evaluation to an exact target; repeat to compare targets",
        )

    # Accounts are managed with the API key over --server, or offline with
    # --database while the host is stopped, so a host whose last admin
    # password is lost is recovered from its own shell (ADR-0054, ADR-0066).
    # A password is prompted for or read from stdin or a file, never taken as
    # an argument where the process list and shell history would keep it.
    user = kinds.add_parser("user", help="manage web sign-in accounts")
    user_actions = user.add_subparsers(dest="action", required=True)
    user_actions.add_parser("list", help="every account")
    for name in ("add", "create"):
        # No abbreviations: ``--password`` must stay an unknown option, never a
        # prefix of ``--password-file`` that takes a secret as an argument.
        add_user = user_actions.add_parser(name, allow_abbrev=False, help="create an account")
        add_user.add_argument("username", help="the name it signs in with")
        add_user.add_argument("--role", choices=_ROLES, required=True, help="what it may do")
        _password_source(add_user)
        add_user.add_argument(
            "--request",
            action="append",
            metavar="KIND=LIMIT",
            help=f"for a requester: {_ALLOWANCE_HELP}; repeat per media kind, one left out "
            "gets its default",
        )
    set_password = user_actions.add_parser(
        "set-password", allow_abbrev=False, help="replace an account's password"
    )
    set_password.add_argument("username", help="the account")
    _password_source(set_password)
    set_role = user_actions.add_parser("set-role", help="change what an account may do")
    set_role.add_argument("username", help="the account")
    set_role.add_argument("role", choices=_ROLES, help="what it may do")
    user_actions.add_parser("remove", help="delete an account").add_argument(
        "username", help="the account"
    )
    set_requests = user_actions.add_parser(
        "set-requests", help="change what a requester may ask for, and how often"
    )
    set_requests.add_argument("username", help="the account")
    set_requests.add_argument(
        "--use-defaults",
        action="store_true",
        help="clear every per-user override (including disabled kinds) so this requester inherits "
        "all host defaults",
    )
    set_requests.add_argument(
        "--reset-kind",
        action="append",
        default=[],
        metavar="KIND",
        help="clear one media kind's per-user override so it inherits the host default; repeat "
        "per kind",
    )
    set_requests.add_argument(
        "request",
        nargs="*",
        metavar="KIND=LIMIT",
        help=f"{_ALLOWANCE_HELP}; a media kind left out keeps its allowance",
    )
    bulk_requests = user_actions.add_parser(
        "bulk-requests",
        help="atomically change or reset request allowances for several requesters",
    )
    bulk_requests.add_argument(
        "--user",
        action="append",
        required=True,
        metavar="USERNAME",
        help="a requester account to update; repeat for each requester",
    )
    bulk_requests.add_argument(
        "--use-defaults",
        action="store_true",
        help="clear every per-user override (including disabled kinds) so these requesters inherit "
        "all host defaults",
    )
    bulk_requests.add_argument(
        "--reset-kind",
        action="append",
        default=[],
        metavar="KIND",
        help="clear one media kind's per-user override so it inherits the host default; repeat "
        "per kind",
    )
    bulk_requests.add_argument(
        "request",
        nargs="*",
        metavar="KIND=LIMIT",
        help=f"{_ALLOWANCE_HELP}; a media kind left out keeps its allowance",
    )
    external_sign_in = user_actions.add_parser(
        "external-sign-in",
        help="read or set whether new media-server users can sign in automatically as requesters",
    )
    external_sign_in.add_argument(
        "state",
        nargs="?",
        choices=("on", "off"),
        help="on or off; left out, prints the current setting",
    )
    import_list = user_actions.add_parser(
        "import-list",
        help="list people from a connected media server and whether they can be imported",
    )
    import_list.add_argument(
        "--server",
        metavar="KEY",
        help="media-server instance key; optional when exactly one auth-capable server is enabled",
    )
    import_users = user_actions.add_parser(
        "import",
        help="import one or more people from a connected media server by external ID",
    )
    import_users.add_argument(
        "external_id",
        nargs="+",
        help="external user IDs printed by `solarr user import-list`",
    )
    import_users.add_argument(
        "--server",
        metavar="KEY",
        help="media-server instance key; optional when exactly one auth-capable server is enabled",
    )
    import_users.add_argument(
        "--role",
        choices=("requester", "viewer", "editor"),
        help="role for imported accounts (default: requester when requests are on, else viewer)",
    )
    import_users.add_argument(
        "--request",
        action="append",
        metavar="KIND=LIMIT",
        help=f"for a requester: {_ALLOWANCE_HELP}; repeat per media kind, one left out "
        "gets its default",
    )
    link_user = user_actions.add_parser(
        "link",
        help="link an existing non-admin local account to a media-server user",
    )
    link_user.add_argument("username", help="the existing local Solarr account")
    link_user.add_argument(
        "external_id", help="external user ID printed by `solarr user import-list`"
    )
    link_user.add_argument(
        "--server",
        metavar="KEY",
        help="media-server instance key; optional when exactly one auth-capable server is enabled",
    )
    unlink_user = user_actions.add_parser(
        "unlink",
        allow_abbrev=False,
        help="detach a linked account from its media server and set a local password",
    )
    unlink_user.add_argument("username", help="the linked Solarr account")
    _password_source(unlink_user)

    request = kinds.add_parser("request", help="what requesters asked for, and their defaults")
    request_actions = request.add_subparsers(dest="action", required=True)
    defaults = request_actions.add_parser(
        "defaults",
        help="read the root folder and quality profile requested titles are added with, "
        "or set one media kind's or one of its variants'",
    )
    defaults.add_argument(
        "request_kind",
        nargs="?",
        metavar="KIND",
        help="movie, series or audiobook, to set; left out, every media kind is read",
    )
    defaults.add_argument(
        "--variant",
        help="set the pair of one sort of title, such as anime for series; a choice "
        "left out keeps what is saved, and one never set is the media kind's own",
    )
    defaults.add_argument(
        "--clear",
        action="store_true",
        help="with --variant, clear both choices, so that the media kind's own are used",
    )
    defaults.add_argument("--root-folder", metavar="KEY", help="a path root-folder list shows")
    defaults.add_argument("--profile", metavar="KEY", help="a key quality-profile list shows")
    default_limits = request_actions.add_parser(
        "default-limits",
        help="set the host-wide default request allowances inherited by requesters",
    )
    default_limits.add_argument(
        "request",
        nargs="+",
        metavar="KIND=LIMIT",
        help=f"{_ALLOWANCE_HELP}; repeat per media kind",
    )

    profile = kinds.add_parser("quality-profile", help="manage quality profiles")
    profile_actions = profile.add_subparsers(dest="action", required=True)
    for action, action_help in (("add", "store a new profile"), ("update", "replace a profile")):
        command = profile_actions.add_parser(action, help=action_help)
        command.add_argument("key", help="its key")
        command.add_argument("--name", required=True, help="its display name")
        command.add_argument(
            "--domain",
            choices=QUALITY_DOMAINS,
            default="video" if action == "add" else None,
            help=(
                "quality domain for this profile"
                if action == "add"
                else "quality domain for this profile; omit to keep the stored domain"
            ),
        )
        command.add_argument(
            "--group",
            action="append",
            required=True,
            metavar="ID[,ID...]",
            help="one rank, worst first; comma-separated ids share the rank",
        )
        command.add_argument("--language", help="require this language; omit to accept any")
        command.add_argument(
            "--score",
            action="append",
            default=[],
            metavar="FORMAT=POINTS",
            help="score one custom format for this profile; repeat per format",
        )
        command.add_argument(
            "--min-score",
            type=int,
            default=0,
            help="reject releases scoring below this total",
        )
        command.add_argument(
            "--cutoff",
            help="stop searching once this quality is present; omit for the best allowed",
        )
        command.add_argument(
            "--cutoff-score",
            type=int,
            default=0,
            help="also require this total before the cutoff counts as met",
        )
        command.add_argument(
            "--no-upgrades",
            action="store_true",
            help="never replace a present file, whatever is offered",
        )
    _add_read_commands(profile_actions)
    profile_actions.add_parser("definitions", help="every quality a profile can rank")
    assign = profile_actions.add_parser("assign", help="select this profile for a title")
    assign.add_argument("key", help="the profile's key")
    assign.add_argument(
        "--target", required=True, metavar="OWNER/KEY", help="the title, such as tv/show-name"
    )
    profile_actions.add_parser(
        "assignment", help="which profile a title selects with"
    ).add_argument("target", metavar="OWNER/KEY", help="the title, such as tv/show-name")

    custom_format = kinds.add_parser("custom-format", help="manage custom formats")
    format_actions = custom_format.add_subparsers(dest="action", required=True)
    for action, action_help in (("add", "store a new format"), ("update", "replace a format")):
        command = format_actions.add_parser(action, help=action_help)
        command.add_argument("key", help="its key")
        command.add_argument("--name", required=True, help="its display name")
        command.add_argument(
            "--specification",
            action="append",
            required=True,
            metavar="KIND,key=value[,negate][,required]",
            help=(
                "one test; repeat, and repeats of one kind are alternatives. Kinds and keys: "
                "release-title,pattern=REGEX; release-group,pattern=REGEX; edition,pattern=REGEX; "
                "language,language=NAME; "
                f"source,source={{{','.join(SOURCES)}}}; "
                "resolution,resolution=HEIGHT; "
                f"quality-modifier,modifier={{{','.join(MODIFIERS)}}}; "
                "size,minimum=BYTES,maximum=BYTES; "
                "subtitle-language,language=NAME[,others_only=true] (others_only: the release "
                "names subtitles, none in NAME). negate inverts a test; required makes one "
                "needed even when others of its kind match"
            ),
        )
        command.add_argument(
            "--disabled",
            action="store_true",
            help="define the format without evaluating it yet",
        )
        command.add_argument(
            "--media-kind",
            action="append",
            default=[],
            metavar="KIND",
            help=(
                "a media kind whose releases it judges (solarr media-kind list); repeat; "
                "omitting it defaults to movie and TV on create and keeps the current kinds "
                "on update"
            ),
        )
    _add_read_commands(format_actions)

    acquisition = kinds.add_parser("acquisition", help="drive and inspect the acquisition queue")
    acquisition_actions = acquisition.add_subparsers(dest="action", required=True)
    start = acquisition_actions.add_parser(
        "start", help="search now and grab the best release; exits 1 if no transfer started"
    )
    start.add_argument(
        "--target", required=True, metavar="OWNER/KEY", help="the title, such as tv/show-name"
    )
    start.add_argument(
        "--item",
        action="append",
        required=True,
        metavar="KEY",
        help="one requested item; repeat for a pack covering several",
    )
    start.add_argument("--category", default="", help="the download client's category")
    acquisition_actions.add_parser("list", help="every entry in the queue")
    acquisition_actions.add_parser("show", help="one entry").add_argument(
        "key", metavar="ID", help="the entry, as acquisition list shows it"
    )
    acquisition_actions.add_parser(
        "import", help="import an entry's finished download now"
    ).add_argument("key", metavar="ID", help="the entry, as acquisition list shows it")
    # History with no id is every acquisition's, which is the audit view.
    acquisition_actions.add_parser(
        "history", help="what has happened to one entry, or with no ID to every entry"
    ).add_argument("key", nargs="?", metavar="ID", help="the entry, as acquisition list shows it")
    watch = acquisition_actions.add_parser(
        "watch",
        help=(
            "follow an entry until it is imported or failed, printing a JSON line each time its "
            "state changes and the settled entry last. Exits 1 if it failed, if it is removed, "
            "or if --timeout passes. Keeps trying once it has reached the host, so a restart "
            "does not end it"
        ),
    )
    watch.add_argument("key", metavar="ID", help="the entry, as acquisition list shows it")
    watch.add_argument(
        "--interval",
        type=_positive_seconds,
        default=_WATCH_INTERVAL_SECONDS,
        metavar="SECONDS",
        help="how often to ask the host",
    )
    watch.add_argument(
        "--timeout",
        type=_seconds,
        metavar="SECONDS",
        help=(
            "stop watching after this long, once any read in progress ends; the entry carries "
            "on. Without it, watch until settled"
        ),
    )

    unmet = kinds.add_parser("cutoff-unmet", help="items whose present file is not good enough")
    unmet.add_argument("--target", metavar="OWNER/KEY", help="only this title's")

    upgrade = kinds.add_parser(
        "upgrade",
        help=(
            "start one acquisition per unmet item; exits 1 and names any that did not start, "
            "and the rest stay started"
        ),
    )
    upgrade.add_argument("--target", metavar="OWNER/KEY", help="only this title's")
    upgrade.add_argument("--category", default="", help="the download client's category")
    upgrade.add_argument(
        "--wait",
        type=_positive_seconds,
        default=PLUGIN_WAIT_SECONDS,
        metavar="SECONDS",
        help=(
            "how long to wait for the answer. A large sweep can outlast it and carries on on "
            "the host, which acquisition list then shows"
        ),
    )

    plugins = kinds.add_parser(
        "plugin",
        help="list installed plugins and their fields"
        if host is None
        else "list installed plugins and their fields, or add, update and remove managed plugins",
    )
    plugins.add_argument(
        # ``kind`` is the subcommand's own dest, so the filter needs its own.
        "--kind",
        dest="kind_filter",
        choices=tuple(INSTANCE_COLLECTIONS),
        help="only plugins of this kind",
    )
    if host is not None:
        # Without an action ``plugin`` still asks the server; the host's actions run locally.
        host.add_plugin_actions(plugins.add_subparsers(dest="action", required=False))

    for kind_name in INSTANCE_COLLECTIONS:
        instances = kinds.add_parser(kind_name, help=f"manage {kind_name} instances")
        instance_actions = instances.add_subparsers(dest="action", required=True)
        for action, action_help in (
            ("add", "store a new one; the host checks its configuration"),
            ("update", "replace one's settings; the configuration is stated whole"),
            ("test", "contact the service with this configuration; exits 1 if it failed"),
        ):
            command = instance_actions.add_parser(action, help=action_help)
            command.add_argument("key", help="its key; test only uses it with --keep-secret")
            command.add_argument(
                "--plugin", required=True, help="the plugin's id, as plugin --kind lists it"
            )
            command.add_argument(
                "--config-file",
                metavar="PATH",
                help=(
                    "a file, or - for stdin, holding a JSON object of configuration fields, as "
                    "plugin --kind lists them; where a credential belongs"
                ),
            )
            command.add_argument(
                "--set",
                action="append",
                default=[],
                dest="settings",
                metavar="FIELD=VALUE",
                help=(
                    "one configuration field, over --config-file; repeat for each. The process "
                    "list and shell history keep it, so never a credential"
                ),
            )
            command.add_argument(
                "--config-version",
                type=int,
                default=1,
                help="the plugin's configuration-schema version this call speaks",
            )
            if action != "test":
                command.add_argument(
                    "--name",
                    help=(
                        "its display name. Unless stated, add uses the key and update keeps "
                        "the current one"
                    ),
                )
                running = command.add_mutually_exclusive_group()
                running.add_argument(
                    "--disabled", action="store_true", help="store it without running it"
                )
                if action == "update":
                    running.add_argument(
                        "--enabled",
                        action="store_true",
                        help="run it. Without this or --disabled, update keeps it as it is",
                    )
            if action != "add":
                command.add_argument(
                    "--keep-secret",
                    action="append",
                    default=[],
                    metavar="FIELD",
                    help="a secret to leave as stored, rather than state it again; repeat for each",
                )
            if action != "test" and kind_name == "indexer":
                command.add_argument(
                    "--tag-id",
                    action="append",
                    type=int,
                    metavar="ID",
                    help="a tag it applies to; repeat. Without any, update keeps the current ones",
                )
                command.add_argument(
                    "--no-tags",
                    action="store_const",
                    const=[],
                    dest="tag_id",
                    help="apply to every title rather than only tagged ones",
                )
            if action != "test" and kind_name == "notifier":
                command.add_argument(
                    "--event",
                    action="append",
                    metavar="NAME",
                    help=(
                        "an event to notify about, such as download.imported; repeat. "
                        "Without any, add notifies about all of them and update keeps the "
                        "current choice"
                    ),
                )
                command.add_argument(
                    "--no-events",
                    action="store_const",
                    const=[],
                    dest="event",
                    help="notify about nothing",
                )
        _add_read_commands(instance_actions)

    movie = kinds.add_parser("movie", help="manage movie works")
    movie_actions = movie.add_subparsers(dest="action", required=True)
    for action, action_help in (("add", "store a new movie"), ("update", "replace a movie")):
        command = movie_actions.add_parser(action, help=action_help)
        command.add_argument("key", help="its key")
        command.add_argument("--title", required=True, help="its title")
        command.add_argument("--year", type=int, help="its release year")
        command.add_argument(
            "--alias", action="append", default=[], help="another title it goes by; repeat"
        )
        command.add_argument(
            "--edition",
            action="append",
            default=[],
            metavar="KEY=ALIAS",
            help="add a named edition; repeat the key for another alias",
        )
        command.add_argument("--tmdb-id", type=int, help="its TMDB id")
        command.add_argument("--imdb-id", help="its IMDb id, such as tt0083658")
        _add_detail_arguments(command)
    _add_read_commands(movie_actions)

    root_folder = kinds.add_parser("root-folder", help="manage the directories content sits under")
    root_folder_actions = root_folder.add_subparsers(dest="action", required=True)
    # The path is the folder's key; the name is an optional label.
    for action, help_text in (
        ("add", "add a root folder at PATH"),
        ("rename", "set the folder's name; without --name, clear it"),
        ("show", "one folder"),
        ("remove", "forget a folder; the host refuses while a title uses it"),
    ):
        command = root_folder_actions.add_parser(action, help=help_text)
        command.add_argument("key", metavar="PATH", help="the folder's path on the host")
        if action in ("add", "rename"):
            command.add_argument("--name", help="an optional label shown alongside the path")
    root_folder_actions.add_parser("list", help="every folder")

    series = kinds.add_parser("series", help="manage series and canonical episodes")
    series_actions = series.add_subparsers(dest="action", required=True)
    for action, action_help in (("add", "store a new series"), ("update", "replace a series")):
        command = series_actions.add_parser(action, help=action_help)
        command.add_argument("key", help="its key")
        command.add_argument("--title", required=True, help="its title")
        command.add_argument(
            "--episode",
            action="append",
            required=True,
            metavar="S01E02",
            help="canonical episode locator; repeat for every stored episode",
        )
        command.add_argument(
            "--alias",
            action="append",
            default=[],
            metavar="[SEASON[:SCENE]=]TITLE",
            help="series-wide alias, season-scoped alias such as 4=Title, or 4:1=Title "
            "where its releases number season 4 as season 1; repeat a title for another season",
        )
        command.add_argument(
            "--preferred-shape",
            choices=INTERPRETATION_SHAPES,
            help="how to read an ambiguous release title for this series",
        )
        command.add_argument("--tvdb-id", type=int, help="its TVDB id")
        command.add_argument("--tmdb-id", type=int, help="its TMDB id")
        command.add_argument("--imdb-id", help="its IMDb id, such as tt0944947")
        _add_detail_arguments(command)
        command.add_argument(
            "--unmonitored-episode",
            action="append",
            default=[],
            metavar="S01E02",
            help="do not seek a better file for this episode; repeat per episode",
        )
        command.add_argument(
            "--episode-air-date",
            action="append",
            default=[],
            metavar="S01E02=YYYY-MM-DD",
            help="when this episode aired, which is how a dated series is matched",
        )
        command.add_argument(
            "--episode-absolute",
            action="append",
            default=[],
            metavar="S01E02=NUMBER",
            help="absolute locator; repeat the episode for a second number",
        )
        command.add_argument(
            "--episode-special-absolute",
            action="append",
            default=[],
            metavar="S01E02=NUMBER",
            help="fractional absolute locator for a special, such as 15.5",
        )
        command.add_argument(
            "--episode-daily-part",
            action="append",
            default=[],
            metavar="S01E02=PART",
            help="which part of a day's airing this is, when a day carries several",
        )
    _add_read_commands(series_actions)
    add_commands(
        kinds,
        {
            "request": request_actions,
            "acquisition": acquisition_actions,
            "custom-format": format_actions,
            "series": series_actions,
        },
    )
    _offer_output_everywhere(parser)
    return parser


def _add_output(parser: argparse.ArgumentParser, default: str | None) -> None:
    parser.add_argument(
        "-o",
        "--output",
        choices=FORMATS,
        default=default,
        help=(
            "json, the host's answer on one line and the only stable format, or text, a layout "
            "for reading that may change and leaves nested detail out of tables. Default: text "
            "on a terminal, json otherwise"
        ),
    )


def _offer_output_everywhere(parser: argparse.ArgumentParser) -> None:
    """Take ``--output`` after a command's words too, where a person adds it."""

    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction):
            for command in cast("dict[str, argparse.ArgumentParser]", action.choices).values():
                # Without a default of its own, so one given before the command stands.
                _add_output(command, argparse.SUPPRESS)
                _offer_output_everywhere(command)


def _seconds(value: str) -> float:
    try:
        seconds = float(value)
    except ValueError:
        raise argparse.ArgumentTypeError(f"{value!r} is not a number of seconds") from None
    # float() accepts nan, inf and 1e308, which a comparison or a sleep then mishandles.
    if not 0 <= seconds <= _MOST_SECONDS:
        raise argparse.ArgumentTypeError(f"{value!r} is not a number of seconds")
    return seconds


def _positive_seconds(value: str) -> float:
    seconds = _seconds(value)
    if seconds == 0:
        raise argparse.ArgumentTypeError("must be above zero")
    return seconds


def _add_read_commands(actions: SubparserGroup) -> None:
    actions.add_parser("show", help="one, by its key").add_argument("key", help="its key")
    actions.add_parser("remove", help="delete one, by its key").add_argument("key", help="its key")
    actions.add_parser("list", help="every one")


def _add_detail_arguments(command: argparse.ArgumentParser) -> None:
    """The host-owned facts about a target, settable wherever one is written."""

    command.add_argument("--path", help="where this target's files live on disk")
    command.add_argument(
        "--root-folder", metavar="PATH", help="the path of the root folder it sits under"
    )
    command.add_argument(
        "--unmonitored", action="store_true", help="do not seek better files for this target"
    )
    command.add_argument(
        "--added",
        metavar="TIMESTAMP",
        help="when it entered the library, ISO 8601; the host stamps now by default",
    )


def _password_source(command: argparse.ArgumentParser) -> None:
    source = command.add_mutually_exclusive_group()
    source.add_argument(
        "--password-stdin", action="store_true", help="read the password from standard input"
    )
    source.add_argument(
        "--password-file", type=Path, metavar="PATH", help="read the password from this file"
    )
