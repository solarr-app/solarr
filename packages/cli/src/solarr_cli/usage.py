"""How ``solarr`` presents its commands: grouped in its help, suggested after a typo."""

from __future__ import annotations

import argparse
from difflib import get_close_matches
from typing import Any, override

# The areas of the table in docs/cli.md, in its order; tests/test_cli_help.py holds them
# to it. Names the application's own commands too, which a client alone leaves out.
AREAS: dict[str, tuple[str, ...]] = {
    "Host": ("serve",),
    "Library": (
        "movie",
        "series",
        "root-folder",
        "metadata",
        "library",
        "removal",
        "media-kind",
        "tag",
        "item-file",
        "manual-import",
        "file-organization",
        "cleanup",
        "catalog",
    ),
    "Acquisition": (
        "acquisition",
        "upgrade",
        "cutoff-unmet",
        "release",
        "search",
        "queue",
        "blocklist",
        "download-transfer",
        "wanted",
        "wanted-titles",
        "history",
        "calendar",
        "overview",
    ),
    "Diagnostics": ("health", "status", "updates", "logs", "diagnostics", "indexer-status"),
    "Configuration": (
        "quality-profile",
        "custom-format",
        "indexer",
        "download-client",
        "metadata-provider",
        "notifier",
        "media-server",
        "plugin",
        "quality-size",
        "naming",
        "settings",
        "user",
        "request",
    ),
    "Migration": ("import",),
    "Parsing": ("resolve", "resolve-path", "parse"),
}


class CommandParser(argparse.ArgumentParser):
    """A parser that answers a mistyped command briefly, with the closest one it has."""

    @override
    def _check_value(self, action: argparse.Action, value: Any) -> None:
        # argparse would print every command here, and has no public hook for it.
        if not isinstance(action, argparse._SubParsersAction) or value in action.choices:
            super()._check_value(action, value)
            return
        message = f"{self.prog}: error: unknown command {value!r}."
        close = get_close_matches(str(value).lower(), action.choices, n=1)
        if close:
            message += f" Did you mean {close[0]!r}?"
        self.exit(2, f"{message}\nRun '{self.prog} --help' for the commands.\n")


class ProgramParser(CommandParser):
    """The top-level parser, whose help groups the commands by area."""

    @override
    def format_help(self) -> str:
        formatter = self._get_formatter()
        formatter.add_usage(self.usage, self._actions, self._mutually_exclusive_groups)
        formatter.add_text(self.description)
        rows = {
            row.dest: row
            for action in self._actions
            if isinstance(action, argparse._SubParsersAction)
            for row in action._choices_actions
        }
        for area, names in AREAS.items():
            _add_section(formatter, area, [rows.pop(name) for name in names if name in rows])
        # An application newer than this client may add a command it has no area for.
        _add_section(formatter, "Other", list(rows.values()))
        _add_section(formatter, "options", self._get_optional_actions())
        formatter.add_text(self.epilog)
        return formatter.format_help()


def _add_section(
    formatter: argparse.HelpFormatter, heading: str, actions: list[argparse.Action]
) -> None:
    formatter.start_section(heading)
    formatter.add_arguments(actions)
    formatter.end_section()
