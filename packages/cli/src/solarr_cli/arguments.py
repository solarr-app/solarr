"""Reading one parsed invocation's values, shared with the host's commands."""

from __future__ import annotations

import argparse
import getpass
import re
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import cast

from solarr_cli.errors import CliUsageError

_EPISODE = re.compile(r"S(?P<season>\d+)E(?P<number>\d+)", re.IGNORECASE)


def argument(arguments: argparse.Namespace, name: str) -> object:
    return cast(object, arguments.__dict__.get(name))


def required_string(arguments: argparse.Namespace, name: str) -> str:
    value = argument(arguments, name)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name.replace('_', '-')} must be non-blank")
    return value


def optional_string(arguments: argparse.Namespace, name: str) -> str | None:
    value = argument(arguments, name)
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name.replace('_', '-')} must be non-blank")
    return value


def optional_int(arguments: argparse.Namespace, name: str) -> int | None:
    value = argument(arguments, name)
    if value is None:
        return None
    if not isinstance(value, int):
        raise TypeError(f"{name.replace('_', '-')} must be an integer")
    return value


def strings(arguments: argparse.Namespace, name: str) -> tuple[str, ...]:
    value = argument(arguments, name)
    if not isinstance(value, list):
        raise TypeError(f"{name.replace('_', '-')} must be text")
    items = cast(list[object], value)
    if any(not isinstance(item, str) for item in items):
        raise TypeError(f"{name.replace('_', '-')} must be text")
    return tuple(cast(list[str], items))


def episode_key(specification: str) -> str:
    match = _EPISODE.fullmatch(specification)
    if match is None:
        raise ValueError(f"invalid episode {specification!r}; expected S01E02")
    return f"s{int(match.group('season')):02}e{int(match.group('number')):02}"


def parse_instant(value: str) -> datetime:
    """One stated timestamp, read as UTC when it names no offset."""

    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        raise ValueError(f"invalid timestamp {value!r}; expected ISO 8601") from None
    return parsed.replace(tzinfo=UTC) if parsed.tzinfo is None else parsed


def split_target(specification: str) -> tuple[str, str]:
    """The owner and key of ``OWNER/KEY``."""

    owner, separator, key = specification.partition("/")
    if not separator or not owner.strip() or not key.strip():
        raise ValueError(f"invalid target {specification!r}; expected OWNER/KEY")
    return owner, key


def password_from_file(path: Path) -> str:
    """A secret file's content without its trailing line break (Docker secrets end in one)."""

    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as error:
        raise CliUsageError(f"cannot read password file {path}: {error}") from None
    return text.removesuffix("\n").removesuffix("\r")


def read_password(arguments: argparse.Namespace) -> str:
    if argument(arguments, "password_stdin") is True:
        return sys.stdin.readline().removesuffix("\n").removesuffix("\r")
    password_file = argument(arguments, "password_file")
    if isinstance(password_file, Path):
        return password_from_file(password_file)
    password = getpass.getpass("Password: ")
    if getpass.getpass("Repeat password: ") != password:
        raise CliUsageError("passwords do not match")
    return password


def allowances(arguments: argparse.Namespace) -> tuple[tuple[str, bool, int | None], ...]:
    """Each ``KIND=LIMIT`` given, as its kind, whether it may be asked for, and the limit.

    ``off`` states no limit of its own.
    """

    if argument(arguments, "request") is None:
        return ()
    found: list[tuple[str, bool, int | None]] = []
    for specification in strings(arguments, "request"):
        kind, separator, limit = specification.partition("=")
        if limit in ("off", "unlimited"):
            number = None
        elif limit.isdecimal() and int(limit) > 0:
            number = int(limit)
        else:
            number = 0
        if not kind or not separator or number == 0:
            raise ValueError(
                f"invalid allowance {specification!r}; expected KIND=LIMIT, where LIMIT is "
                "1 or more, unlimited or off"
            )
        found.append((kind, limit != "off", number))
    return tuple(found)
