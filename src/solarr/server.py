"""The ASGI server a host runs under ``solarr serve``."""

from __future__ import annotations

import socket
from typing import override

from uvicorn import Config, Server

from solarr.changefeed import ChangeFeed


class HostServer(Server):
    """uvicorn's server, ending the host's change feeds as shutdown begins.

    uvicorn's shutdown waits for every open connection before it runs the
    application's own shutdown, and a browser holds its change feed open for
    as long as the page is: a stop waited until the service manager killed the
    process, and the host's services never stopped. Closing the
    feeds first lets each stream finish as an ordinary response. Any other
    long-lived HTTP response must likewise end itself when the host shuts
    down; ``solarr serve``'s graceful-shutdown timeout cancels whatever does
    not.
    """

    def __init__(self, config: Config, changes: ChangeFeed) -> None:
        super().__init__(config)
        self._changes = changes

    @override
    async def shutdown(self, sockets: list[socket.socket] | None = None) -> None:
        self._changes.close()
        await super().shutdown(sockets)
