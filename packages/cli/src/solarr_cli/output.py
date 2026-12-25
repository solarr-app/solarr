"""Printing a result: the host's JSON for a program, or a text layout for a person.

JSON is the stable format. The text layout may change in any release, so nothing
should read it back.
"""

from __future__ import annotations

import argparse
import json
import sys
import unicodedata
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import cast

FORMATS = ("json", "text")
_NOTHING = "-"
_EMPTY = "Nothing to show."
_INDENT = "  "

type _Row = dict[str, object]


def wants_text(arguments: argparse.Namespace) -> bool:
    """What ``--output`` says, and without it whether a person is reading."""

    chosen: object = arguments.__dict__.get("output")
    if chosen is None:
        # Python leaves no stream at all for a caller's `>&-`.
        return sys.stdout is not None and sys.stdout.isatty()
    return chosen == "text"


def print_json(result: object) -> None:
    print(json.dumps(result, sort_keys=True), flush=True)


def print_text(text: str) -> None:
    """Print ``text``, spelling out what the terminal's encoding cannot carry.

    The command has already done its work, so a title in another script must not
    end it in an error.
    """

    encoding = getattr(sys.stdout, "encoding", None) or "utf-8"
    print(text.encode(encoding, "backslashreplace").decode(encoding), flush=True)


@dataclass(frozen=True, slots=True)
class Column:
    """One column of a table, and the field it shows; ``release.title`` is a nested one."""

    header: str
    field: str
    show: Callable[[object], str] | None = None

    def cell(self, row: _Row) -> str:
        value: object = row
        for name in self.field.split("."):
            value = cast(_Row, value).get(name) if isinstance(value, dict) else None
        if self.show is not None and value is not None:
            return _printable(self.show(value))
        return _nested_cell(value) if _is_nested(value) else _scalar(value)


@dataclass(frozen=True, slots=True)
class Columns:
    """The columns chosen for one command's list, and which field of the answer holds it."""

    columns: tuple[Column, ...]
    rows: str = "items"


def size(value: object) -> str:
    """Bytes, as a person reads them."""

    if not isinstance(value, int | float):
        return str(value)
    amount = float(value)
    for unit in ("B", "KiB", "MiB", "GiB"):
        if abs(amount) < 1024:
            return f"{amount:.0f} {unit}" if unit == "B" else f"{amount:.1f} {unit}"
        amount /= 1024
    return f"{amount:.1f} TiB"


def instant(value: object) -> str:
    """An ISO time to the second, in the zone the host gave it."""

    try:
        return datetime.fromisoformat(str(value)).isoformat(" ", "seconds")
    except ValueError:
        return str(value)


def as_text(result: object, chosen: Columns | None = None) -> str:
    """Lists as tables, and a single item as ``name: value`` lines."""

    if isinstance(result, dict):
        answer = cast(_Row, result)
        listed = answer.get(chosen.rows if chosen else "items")
        if isinstance(listed, list) and (chosen or _is_page(answer)):
            columns = chosen.columns if chosen else None
            return "\n".join((*_listing(cast(list[object], listed), columns), *_paging(answer)))
        return "\n".join(_fields(answer)) or _EMPTY
    if isinstance(result, list):
        return "\n".join(_listing(cast(list[object], result), chosen.columns if chosen else None))
    return _scalar(result)


def _is_page(answer: _Row) -> bool:
    return all(name in answer for name in ("page", "pages", "total"))


def _paging(answer: _Row) -> tuple[str, ...]:
    pages = answer.get("pages")
    if not isinstance(pages, int) or not _is_page(answer):
        return ()
    if pages <= 1 and answer["page"] == 1:
        return ()
    return ("", f"Page {answer['page']} of {pages}, {answer['total']} in total.")


def _listing(entries: Sequence[object], columns: Sequence[Column] | None) -> list[str]:
    if not entries:
        return [_EMPTY]
    rows = [cast(_Row, entry) for entry in entries if isinstance(entry, dict)]
    if len(rows) != len(entries):
        return [_nested_cell(entry) if _is_nested(entry) else _scalar(entry) for entry in entries]
    if columns is None:
        columns = _flat_columns(rows)
    return _table(rows, columns) if columns else _blocks(rows)


def _flat_columns(rows: Sequence[_Row]) -> list[Column]:
    """Every field that fits a cell and that some row has a value for.

    A field with structure of its own is left to ``show`` or to JSON.
    """

    names = dict.fromkeys(name for row in rows for name in row)
    return [
        Column(_printable(name).upper(), name)
        for name in names
        if not any(_is_nested(row.get(name)) for row in rows)
        and any(_scalar(row.get(name)) != _NOTHING for row in rows)
    ]


def _table(rows: Sequence[_Row], columns: Sequence[Column]) -> list[str]:
    lines = [[column.header for column in columns]]
    lines += [[column.cell(row) for column in columns] for row in rows]
    widths = [max(_width(line[index]) for line in lines) for index in range(len(columns))]
    return [
        _INDENT.join(
            cell + " " * (width - _width(cell)) for cell, width in zip(line, widths, strict=True)
        ).rstrip()
        for line in lines
    ]


def _fields(item: _Row) -> list[str]:
    lines: list[str] = []
    for name, value in item.items():
        label = _printable(name)
        if not _is_nested(value):
            lines.append(f"{label}: {_scalar(value)}")
            continue
        if isinstance(value, dict):
            inner = _fields(cast(_Row, value))
        else:
            entries = cast(list[object], value)
            rows = [cast(_Row, entry) for entry in entries if isinstance(entry, dict)]
            # One item is shown whole, so a list in it that a table would cut is not one.
            whole = len(rows) == len(entries) and any(
                _is_nested(field) for row in rows for field in row.values()
            )
            inner = _blocks(rows) if whole else _listing(entries, None)
        lines.append(f"{label}:")
        lines += _indented(inner)
    return lines


def _blocks(rows: Sequence[_Row]) -> list[str]:
    lines: list[str] = []
    for index, row in enumerate(rows):
        if index:
            lines.append("")
        lines += _fields(row) or [_NOTHING]
    return lines


def _indented(lines: Iterable[str]) -> list[str]:
    return [f"{_INDENT}{line}" if line else line for line in lines]


def _is_nested(value: object) -> bool:
    """Whether a value has structure of its own, rather than fitting on a line."""

    if isinstance(value, dict):
        return bool(value)
    return isinstance(value, list) and any(
        isinstance(entry, dict | list) for entry in cast(list[object], value)
    )


def _nested_cell(value: object) -> str:
    return json.dumps(value, sort_keys=True)


def _scalar(value: object) -> str:
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, list):
        return ", ".join(_scalar(entry) for entry in cast(list[object], value)) or _NOTHING
    if value is None or isinstance(value, dict):
        return _NOTHING
    return _printable(str(value)) or _NOTHING


def _printable(value: str) -> str:
    """One line a terminal only displays.

    Release names come from indexers, and an escape sequence in one would act on
    the terminal; JSON escapes them already.
    """

    return "".join(
        character if character.isprintable() else character.encode("unicode_escape").decode("ascii")
        for character in " ".join(value.split())
    )


def _width(value: str) -> int:
    """The terminal cells ``value`` takes: a wide character two, a combining one none."""

    if value.isascii():
        return len(value)
    return sum(
        0
        if unicodedata.combining(character)
        else 2
        if unicodedata.east_asian_width(character) in ("W", "F")
        else 1
        for character in value
    )
