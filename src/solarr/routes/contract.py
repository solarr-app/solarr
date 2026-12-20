"""The refusals and credentials the native OpenAPI document declares.

FastAPI documents what a route accepts and what it answers on success, and 422
for a parameter or body it validates. A route's other refusals are raised in
its body, so a generated client knew none of them. Once the document is built,
this adds to each native operation:

- the credentials it takes: either security scheme, or none as well for a
  route open to anonymous callers or to the first-run setup;
- 401 where a credential is required; 403 where a permission or an account is,
  or where a change can arrive by cookie from another page (the Origin check);
- 413 where it takes a body (the body limit answers it in plain text);
- each status its endpoint raises: a ``status.HTTP_4xx/5xx`` constant it or
  a route helper it calls names, and through
  :func:`~solarr.routes.kernel.problem` 422 for a ``TypeError`` or
  ``ValueError`` it catches, 404 for a ``LookupError`` and 409 for any other
  exception.

Read from the endpoint's code and the ``solarr.routes`` helpers it reaches
(module functions by name, ``build_router`` closures by cell), so a new route
is declared without a list to keep in step. A refusal's ``detail`` is a
sentence, or an object whose ``code`` names the refusal for a client to act on.
"""

from __future__ import annotations

import builtins
import re
from collections.abc import Callable, Iterator
from contextlib import suppress
from http import HTTPStatus
from types import CellType, CodeType, FunctionType
from typing import Any, override

from fastapi import FastAPI, HTTPException
from fastapi.routing import APIRoute, iter_route_contexts
from starlette.exceptions import HTTPException as StarletteHTTPException

from solarr.routes.kernel import access_of, problem

PROBLEM = "Problem"
CODED_DETAIL = "CodedProblemDetail"
_PROBLEM_REF = f"#/components/schemas/{PROBLEM}"
_HELPERS = "solarr.routes"
_UNSAFE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})
_STATUS_NAME = re.compile(r"HTTP_([45]\d\d)_[A-Z_]+")
#: Raised directly with their own status, which the status constant declares.
_NOT_PROBLEMS = (HTTPException, StarletteHTTPException)
_UNAUTHORIZED, _FORBIDDEN, _NOT_FOUND, _CONFLICT, _UNPROCESSABLE = 401, 403, 404, 409, 422
#: Fixed rather than ``HTTPStatus.phrase``, whose wording changes between
#: Python versions (422, 413), so the checked-in document does not.
_DESCRIPTIONS = {
    _UNAUTHORIZED: "No credential, or a wrong one.",
    _FORBIDDEN: "The credential lacks a permission, or the change came from another page.",
    _NOT_FOUND: "Nothing the request names is held.",
    _CONFLICT: "The request conflicts with what the host holds.",
    _UNPROCESSABLE: "The request is invalid.",
}


class NativeApp(FastAPI):
    """The host application, whose OpenAPI document declares its refusals."""

    @override
    def openapi(self) -> dict[str, Any]:
        if self.openapi_schema is None:
            # The generator caches what it returns; it is completed in place, once.
            declare(self, super().openapi())
        assert self.openapi_schema is not None
        return self.openapi_schema


def declare(app: FastAPI, document: dict[str, Any]) -> None:
    schemas: dict[str, Any] = document.setdefault("components", {}).setdefault("schemas", {})
    schemas[PROBLEM] = {
        "description": "Why the host refused a request.",
        "properties": {
            "detail": {
                "anyOf": [{"type": "string"}, {"$ref": f"#/components/schemas/{CODED_DETAIL}"}],
                "title": "Detail",
            }
        },
        "required": ["detail"],
        "title": PROBLEM,
        "type": "object",
    }
    schemas[CODED_DETAIL] = {
        "additionalProperties": True,
        "description": (
            "A refusal a client can act on: ``code`` names it, and the other fields"
            " are the ones that code states (a conflicting operation, a name taken)."
        ),
        "properties": {"code": {"title": "Code", "type": "string"}},
        "required": ["code"],
        "title": CODED_DETAIL,
        "type": "object",
    }
    paths: dict[str, Any] = document.get("paths", {})
    for context in iter_route_contexts(app.routes):
        route = context.original_route
        if not isinstance(route, APIRoute) or not route.include_in_schema:
            continue
        # The route as mounted: a router included with a prefix or its own
        # dependencies is declared under that path and those dependencies.
        item = paths.get(context.path_format or route.path_format)
        if item is None:
            continue
        access = access_of(context)
        raised = raised_statuses(route.endpoint)
        methods: set[str] = context.methods or route.methods or set()
        for method in methods:
            operation: dict[str, Any] | None = item.get(method.lower())
            if operation is None:
                continue
            statuses: set[int] = set(raised)
            if access is not None:
                if access.anonymous or access.first_run:
                    alternatives: list[dict[str, list[str]]] = operation.get("security", [])
                    # An empty requirement is the alternative of sending none.
                    anonymous: dict[str, list[str]] = {}
                    operation["security"] = [anonymous, *alternatives]
                if not access.anonymous:
                    statuses.add(_UNAUTHORIZED)
                if access.permission is not None or access.users_only or method in _UNSAFE_METHODS:
                    statuses.add(_FORBIDDEN)
            responses: dict[str, Any] = operation.setdefault("responses", {})
            if "requestBody" in operation:
                responses.setdefault(
                    "413",
                    {
                        "content": {"text/plain": {"schema": {"type": "string"}}},
                        "description": "The body is over the host's limit.",
                    },
                )
            for code in sorted(statuses):
                _declare_status(responses, code)


def _declare_status(responses: dict[str, Any], code: int) -> None:
    key = str(code)
    held = responses.get(key)
    if held is None:
        responses[key] = {
            "content": {"application/json": {"schema": {"$ref": _PROBLEM_REF}}},
            "description": _DESCRIPTIONS.get(code) or HTTPStatus(code).phrase,
        }
        return
    # 422 is already the validation error; the endpoint's own refusal says why
    # in one sentence instead.
    content = held.setdefault("content", {}).setdefault("application/json", {})
    schema = content.get("schema")
    # A fresh reference each time: one dict shared by every response would
    # make an edit to one an edit to all of them.
    if schema is None:
        content["schema"] = {"$ref": _PROBLEM_REF}
    elif schema.get("$ref") != _PROBLEM_REF and not any(
        member.get("$ref") == _PROBLEM_REF for member in schema.get("anyOf", ())
    ):
        content["schema"] = {"anyOf": [schema, {"$ref": _PROBLEM_REF}]}


def raised_statuses(endpoint: Callable[..., Any]) -> set[int]:
    """The refusal statuses an endpoint, and the route helpers it calls, raise."""

    found: set[int] = set()
    _scan(endpoint, found, set())
    return found


def _scan(function: Callable[..., Any], found: set[int], seen: set[CodeType]) -> None:
    code = getattr(function, "__code__", None)
    if not isinstance(code, CodeType) or code in seen:
        return
    seen.add(code)
    names = set(_names(code))
    found.update(int(match[1]) for name in names if (match := _STATUS_NAME.fullmatch(name)))
    cells: tuple[CellType, ...] = getattr(function, "__closure__", None) or ()
    closure: dict[str, object] = {}
    for name, cell in zip(code.co_freevars, cells, strict=True):
        # A cell is empty until the enclosing function assigns it.
        with suppress(ValueError):
            closure[name] = cell.cell_contents
    scope: dict[str, object] = {
        **vars(builtins),
        **getattr(function, "__globals__", {}),
        **closure,
    }
    if "problem" in names:
        found.update(_problem_statuses(names, scope))
    for name in names | closure.keys():
        helper = scope.get(name)
        if (
            isinstance(helper, FunctionType)
            and helper is not problem
            and helper.__module__.startswith(_HELPERS)
        ):
            _scan(helper, found, seen)


def _problem_statuses(names: set[str], scope: dict[str, object]) -> set[int]:
    """What :func:`~solarr.routes.kernel.problem` answers for the exceptions named."""

    found: set[int] = set()
    for name in names:
        kind = scope.get(name)
        if not isinstance(kind, type) or not issubclass(kind, Exception):
            continue
        if issubclass(kind, _NOT_PROBLEMS):
            continue
        # The order problem() decides in: 422 wins over 404.
        if issubclass(kind, (TypeError, ValueError)):
            found.add(_UNPROCESSABLE)
        elif issubclass(kind, LookupError):
            found.add(_NOT_FOUND)
        else:
            found.add(_CONFLICT)
    return found


def _names(code: CodeType) -> Iterator[str]:
    yield from code.co_names
    for constant in code.co_consts:
        if isinstance(constant, CodeType):
            yield from _names(constant)
