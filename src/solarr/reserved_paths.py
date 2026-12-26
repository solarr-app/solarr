"""Catch-all route paths that keep a namespace from the web client's fallback."""

from __future__ import annotations

from starlette.convertors import PathConvertor, register_url_convertor


class _AnythingConvertor(PathConvertor):
    """Starlette's ``path``, but matching line breaks as well.

    ``path`` is ``.*``, so a request for ``/api/x%0A`` would match no route in
    its namespace and be answered with the web client.
    """

    regex = "(?s:.*)"


register_url_convertor("anything", _AnythingConvertor())


def everything_under(prefix: str) -> str:
    """The route path matching whatever follows ``prefix``, as ``unrouted``."""

    return f"{prefix}/{{unrouted:anything}}"
