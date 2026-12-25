"""How an installed Solarr application adds the commands that need its own database."""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from typing import Protocol

from solarr_cli.commands import SubparserGroup


@dataclass(frozen=True)
class Local:
    """An invocation the application answered itself, without a request."""

    #: Printed as the result, unless ``status`` says the command has already finished.
    result: object = None
    status: int | None = None
    #: Why the command failed although it has a result; printed after it, and exits 1.
    failure: str | None = None


class Host(Protocol):
    """Registered under the ``solarr_cli.host`` entry point group."""

    def add_to_parser(
        self, target: argparse._MutuallyExclusiveGroup, kinds: SubparserGroup
    ) -> None: ...

    def add_plugin_actions(self, actions: SubparserGroup) -> None:
        """Add the actions of ``solarr plugin`` that run where the host runs."""
        ...

    def execute(self, arguments: argparse.Namespace) -> Local | None:
        """Answer the invocation, or None to leave it to a request."""
        ...
