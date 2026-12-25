"""The ``solarr`` command: parse an invocation, answer it, print the result."""

from __future__ import annotations

import argparse
import os
import sys
from importlib.metadata import entry_points
from typing import cast

from solarr_cli.arguments import argument
from solarr_cli.errors import CliUsageError
from solarr_cli.hosting import Host
from solarr_cli.output import as_text, print_json, print_text, wants_text
from solarr_cli.parser import build_parser
from solarr_cli.server import PlainText, command_columns, command_failure, execute_server


def _installed_host() -> Host | None:
    for entry in entry_points(group="solarr_cli.host"):
        return cast(Host, entry.load())
    return None


def main(argv: list[str] | None = None) -> int:
    return run(argv, _installed_host())


def run(argv: list[str] | None, host: Host | None) -> int:
    """Answer one invocation, with ``host``'s own commands added when there is one."""

    try:
        status = _run(argv, host)
        # Here, while a reader that has gone can still be answered for. Python leaves
        # no stream at all for a caller's `>&-`, where print quietly does nothing.
        if sys.stdout is not None:
            sys.stdout.flush()
    except KeyboardInterrupt:
        return 130
    except BrokenPipeError:
        # `| head` has what it wanted. Python would complain again flushing at exit.
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        return 141
    return status


def _run(argv: list[str] | None, host: Host | None) -> int:
    arguments = build_parser(host).parse_args(argv)
    try:
        local = host.execute(arguments) if host is not None else None
        if local is not None and local.status is not None:
            return local.status
        result = local.result if local is not None else _request(arguments, host)
    except (CliUsageError, LookupError, TypeError, ValueError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    if isinstance(result, PlainText):
        if sys.stdout is not None:
            sys.stdout.buffer.write(result)
        return 0
    if wants_text(arguments):
        print_text(as_text(result, command_columns(arguments)))
    else:
        print_json(result)
    failure = local.failure if local is not None else command_failure(arguments, result)
    if failure is not None:
        print(f"error: {failure}", file=sys.stderr)
        return 1
    return 0


def _request(arguments: argparse.Namespace, host: Host | None) -> object:
    server_value = argument(arguments, "server")
    server = server_value if isinstance(server_value, str) else os.environ.get("SOLARR_URL")
    if not server:
        raise CliUsageError(
            "--server, SOLARR_URL, or explicit --database is required"
            if host is not None
            else "--server or SOLARR_URL is required"
        )
    api_key = os.environ.get("SOLARR_API_KEY")
    if not api_key:
        raise CliUsageError(
            "SOLARR_API_KEY is required for server commands; an admin finds the "
            "host's key in Settings > General"
        )
    return execute_server(arguments, server, api_key)
