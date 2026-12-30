"""The ``config/naming`` resource on both surfaces (ADR-0050).

Sonarr and Radarr each keep one naming configuration, id ``1``, read at
``config/naming`` and ``config/naming/{id}``, written at
``PUT config/naming/{id}`` (answered ``202`` with the stored resource), and
previewed at ``config/naming/examples``. Each surface is a window onto the
native naming settings of one library owner: the formats a client writes here
are the templates the native settings page edits, validated by the same media
module and stored in the same place.

Upstream's switches that Solarr has no second behavior for are answered as
Solarr's fixed behavior and refused when a client asks for the other one,
rather than stored and ignored: Solarr always renames imports
(``renameEpisodes``/``renameMovies`` are ``true``), and has no custom colon
replacement. ``replaceIllegalCharacters`` and ``colonReplacementFormat`` are
the owner's two character settings (ADR-0050 Decision 9).

:func:`adopt` is the same mapping read the other way round, for an upstream
database being imported (ADR-0050 Decision 8). Nothing is refused there,
because one setting Solarr cannot honour must not cost the user the import:
each one is reported instead, and a format is stored as far as Solarr can
render it.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping
from pathlib import PurePosixPath
from typing import Any, Protocol

from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import Response
from starlette.routing import Route

from solarr.library.naming import NamingRejectedError, NamingService
from solarr.media import NamingExample, TokenRule
from solarr.media._naming import (
    COLON_REPLACEMENT,
    COLON_REPLACEMENTS,
    REPLACE_ILLEGAL_CHARACTERS,
    TOKEN,
    NamingTemplateError,
    check_template,
    token_key,
)

from .kernel import Authenticate, UpstreamError, answer, bare, document, guarded, integer

__all__ = ["NamingSurface", "adopt", "routes"]

RESOURCE = "config/naming"
IDENTIFIER = 1
ACCEPTED = 202


class NamingSurface(Protocol):
    naming: NamingService


Resolve = Callable[[Request], NamingSurface]


class _Shape:
    """How one surface spells the native settings of its owner."""

    def __init__(
        self,
        owner: str,
        rename: str,
        colons: tuple[object, ...],
        formats: Mapping[str, str],
        extra: Mapping[str, object],
        examples: Mapping[str, tuple[str, str]],
        *,
        styled: bool = False,
        substitutes: Mapping[str, str] | None = None,
    ) -> None:
        self.owner = owner
        # upstream token key -> the nearest template Solarr renders, used by
        # an import for a field that cannot render the token itself
        self.substitutes = dict(substitutes or {})
        # Whether the surface carries Sonarr's numbered multi-episode style.
        self.styled = styled
        self.rename = rename
        # How the surface spells each of ``COLON_REPLACEMENTS``, in that order.
        self.colons = colons
        # upstream property -> native setting key, in upstream's property order
        self.formats = dict(formats)
        self.extra = dict(extra)
        # upstream example property -> (native example key, what part of it)
        self.examples = dict(examples)


_FILE = "file"
_FOLDER = "folder"
_SEASON = "season"

_SHAPES: Mapping[str, _Shape] = {
    "sonarr": _Shape(
        "tv",
        "renameEpisodes",
        (0, 1, 2, 3, 4),
        {
            "standardEpisodeFormat": "standard_episode",
            "dailyEpisodeFormat": "daily_episode",
            "animeEpisodeFormat": "anime_episode",
            "seriesFolderFormat": "series_folder",
            "seasonFolderFormat": "season_folder",
            "specialsFolderFormat": "specials_folder",
        },
        {"customColonReplacementFormat": ""},
        {
            "singleEpisodeExample": ("episode", _FILE),
            "multiEpisodeExample": ("multi_episode", _FILE),
            "dailyEpisodeExample": ("daily_episode", _FILE),
            "animeEpisodeExample": ("anime_episode", _FILE),
            "animeMultiEpisodeExample": ("anime_multi_episode", _FILE),
            "seriesFolderExample": ("series_folder", _FOLDER),
            "seasonFolderExample": ("episode", _SEASON),
            "specialsFolderExample": ("special_episode", _SEASON),
        },
        styled=True,
    ),
    "radarr": _Shape(
        "movie",
        "renameMovies",
        ("delete", "dash", "spaceDash", "spaceDashSpace", "smart"),
        {"standardMovieFormat": "movie_file", "movieFolderFormat": "movie_folder"},
        {},
        {
            "movieExample": ("movie", _FILE),
            "movieFolderExample": ("movie_folder", _FOLDER),
        },
        # Radarr's combined tokens, spelled with the two tokens Solarr renders.
        substitutes={
            "movietitleyear": "{Movie Title}{ (Release Year)}",
            "moviecleantitleyear": "{Movie CleanTitle}{ Release Year}",
            "movietitletheyear": "{Movie TitleThe}{ (Release Year)}",
            "moviecleantitletheyear": "{Movie CleanTitleThe}{ Release Year}",
        },
    ),
}

#: Sonarr numbers its multi-episode styles; the native setting names them.
_STYLES = ("extend", "duplicate", "repeat", "scene", "range", "prefixed_range")
_STYLE_PROPERTY = "multiEpisodeStyle"
_STYLE_SETTING = "multi_episode_style"


def routes(resolve: Resolve, authenticate: Authenticate) -> list[Route]:
    built: list[Route] = []
    for surface, shape in _SHAPES.items():

        async def read(request: Request, surface: str = surface, shape: _Shape = shape) -> Response:
            host = resolve(request)
            values = await run_in_threadpool(host.naming.values, shape.owner)
            return answer(surface, _resource(shape, values))

        async def read_one(
            request: Request, surface: str = surface, shape: _Shape = shape
        ) -> Response:
            # Upstream answers its single resource for any id.
            if _path_int(request) is None:
                return bare(surface, 404)
            return await read(request, surface, shape)

        async def update(
            request: Request, surface: str = surface, shape: _Shape = shape
        ) -> Response:
            submitted = await document(request)
            host = resolve(request)
            values = await run_in_threadpool(_save, host.naming, shape, submitted)
            return answer(surface, _resource(shape, values), ACCEPTED)

        async def examples(
            request: Request, surface: str = surface, shape: _Shape = shape
        ) -> Response:
            host = resolve(request)
            query = dict(request.query_params)
            payload = await run_in_threadpool(_examples, host.naming, shape, query)
            return answer(surface, payload)

        prefix = f"/{surface}/api/v3/{RESOURCE}"
        built.append(Route(prefix, guarded(authenticate, read), methods=["GET"]))
        built.append(Route(f"{prefix}/examples", guarded(authenticate, examples), methods=["GET"]))
        built.append(Route(f"{prefix}/{{id}}", guarded(authenticate, read_one), methods=["GET"]))
        built.append(Route(f"{prefix}/{{id}}", guarded(authenticate, update), methods=["PUT"]))
    return built


def _path_int(request: Request) -> int | None:
    raw = request.path_params.get("id")
    try:
        return int(str(raw))
    except ValueError:
        return None


def _resource(shape: _Shape, values: Mapping[str, str]) -> dict[str, object]:
    """The resource in upstream's property order, ``id`` last as upstream sends it."""

    payload: dict[str, object] = {
        shape.rename: True,
        "replaceIllegalCharacters": values[REPLACE_ILLEGAL_CHARACTERS] == "yes",
        "colonReplacementFormat": shape.colons[COLON_REPLACEMENTS.index(values[COLON_REPLACEMENT])],
    }
    payload.update(shape.extra)
    if shape.styled:
        payload[_STYLE_PROPERTY] = _STYLES.index(values[_STYLE_SETTING])
    for name, key in shape.formats.items():
        payload[name] = values[key]
    payload["id"] = IDENTIFIER
    return payload


def _changes(shape: _Shape, submitted: Mapping[str, Any]) -> dict[str, str]:
    """The native settings a submitted resource states, refusing what Solarr cannot do.

    An omitted property keeps its stored value, the convention every other
    write on these surfaces follows.
    """

    rename = submitted.get(shape.rename)
    if rename is not None and rename is not True:
        raise UpstreamError(
            f"{shape.rename} must be true: Solarr always renames imported files",
            property_name=shape.rename,
        )
    changes: dict[str, str] = {}
    replace = submitted.get("replaceIllegalCharacters")
    if replace is not None:
        if not isinstance(replace, bool):
            raise UpstreamError(
                "'replaceIllegalCharacters' must be true or false",
                property_name="replaceIllegalCharacters",
            )
        changes[REPLACE_ILLEGAL_CHARACTERS] = "yes" if replace else "no"
    if "colonReplacementFormat" in submitted:
        colon = _colon(shape, submitted["colonReplacementFormat"])
        if colon is None:
            raise UpstreamError(
                "colonReplacementFormat must be one of "
                f"{', '.join(str(value) for value in shape.colons)}: Solarr has no custom "
                "colon replacement",
                property_name="colonReplacementFormat",
            )
        changes[COLON_REPLACEMENT] = colon
    custom = submitted.get("customColonReplacementFormat")
    if "customColonReplacementFormat" in shape.extra and custom not in (None, ""):
        raise UpstreamError(
            "customColonReplacementFormat is not supported: Solarr has no custom colon replacement",
            property_name="customColonReplacementFormat",
        )
    if shape.styled and _STYLE_PROPERTY in submitted:
        style = integer(submitted[_STYLE_PROPERTY])
        if style is None or not 0 <= style < len(_STYLES):
            raise UpstreamError(
                f"'{_STYLE_PROPERTY}' must be between 0 and {len(_STYLES) - 1}",
                property_name=_STYLE_PROPERTY,
            )
        changes[_STYLE_SETTING] = _STYLES[style]
    for name, key in shape.formats.items():
        if name not in submitted:
            continue
        value = submitted[name]
        if not isinstance(value, str):
            raise UpstreamError(f"'{name}' must not be empty.", property_name=name)
        changes[key] = value
    return changes


def _colon(shape: _Shape, value: object) -> str | None:
    """The native colon setting a surface's value names, or None for none Solarr has.

    Each surface sends its own spelling; the database stores the enum's
    number on both, so a number is read on both too.
    """

    if isinstance(value, str) and not value.lstrip("-").isdigit():
        spelled = {str(spelling).casefold(): index for index, spelling in enumerate(shape.colons)}
        index = spelled.get(value.casefold())
    else:
        index = integer(value)
    if index is None or not 0 <= index < len(COLON_REPLACEMENTS):
        return None
    return COLON_REPLACEMENTS[index]


def _refusal(shape: _Shape, error: NamingRejectedError) -> UpstreamError:
    properties = {key: name for name, key in shape.formats.items()}
    properties[_STYLE_SETTING] = _STYLE_PROPERTY
    properties[REPLACE_ILLEGAL_CHARACTERS] = "replaceIllegalCharacters"
    properties[COLON_REPLACEMENT] = "colonReplacementFormat"
    key, message = min(error.problems.items())
    name = properties.get(key, key)
    return UpstreamError(f"{name}: {message}", property_name=name)


def _save(naming: NamingService, shape: _Shape, submitted: Mapping[str, Any]) -> dict[str, str]:
    changes = _changes(shape, submitted)
    try:
        naming.save(shape.owner, changes)
    except NamingRejectedError as error:
        raise _refusal(shape, error) from None
    return naming.values(shape.owner)


def _examples(
    naming: NamingService, shape: _Shape, query: Mapping[str, str]
) -> dict[str, str | None]:
    """Upstream's samples: of the stored settings, or of the query's when it names an id.

    Upstream previews the query's own formats only when it carries a non-zero
    ``id`` — the settings page sends its draft that way — and otherwise
    answers for what is stored. A sample the settings cannot render is null.
    """

    changes: dict[str, str] = {}
    if _query_id(query):
        submitted: dict[str, Any] = dict(query)
        if _STYLE_PROPERTY in submitted:
            try:
                submitted[_STYLE_PROPERTY] = int(submitted[_STYLE_PROPERTY])
            except ValueError:
                raise UpstreamError(
                    f"'{_STYLE_PROPERTY}' must be a number", property_name=_STYLE_PROPERTY
                ) from None
        # Query strings carry the character switch as text; the preview
        # renders with it like the stored settings would.
        replace = submitted.get("replaceIllegalCharacters")
        if isinstance(replace, str) and replace.casefold() in ("true", "false"):
            submitted["replaceIllegalCharacters"] = replace.casefold() == "true"
        changes = _changes(shape, _without_switches(shape, submitted))
    preview = naming.preview(shape.owner, changes)
    rendered = {example.key: example for example in preview.examples}
    return {
        name: _example_part(rendered.get(key), part) for name, (key, part) in shape.examples.items()
    }


def _without_switches(shape: _Shape, submitted: Mapping[str, Any]) -> dict[str, Any]:
    # The rename switch has one value here and the id selects nothing; a
    # preview neither stores nor validates them.
    ignored = {shape.rename, "id"}
    ignored.update(shape.extra)
    return {name: value for name, value in submitted.items() if name not in ignored}


def _query_id(query: Mapping[str, str]) -> bool:
    try:
        return int(query.get("id", "0")) != 0
    except ValueError:
        return False


def _example_part(example: NamingExample | None, part: str) -> str | None:
    if example is None:
        return None
    path = PurePosixPath(example.path)
    if part == _FILE:
        return path.stem if path.suffix else path.name
    if part == _SEASON:
        return path.parts[1]
    return path.name


# -- adopting an upstream database's naming (ADR-0050 Decision 8) -------------

#: A literal ``[...]`` or ``(...)`` group, tokens inside it included.
_GROUP = re.compile(r"\[(?:[^\[\]{}]|\{[^{}]*\})*\]|\((?:[^(){}]|\{[^{}]*\})*\)")
#: ``{tmdb-{TmdbId}}``: a wrapper upstream has no tag for, so it writes the
#: braces literally around the value.
_LITERAL_WRAPPER = re.compile(r"(?<!\{)\{([a-z]+-)(\{[^{}]+\})\}(?!\})", re.IGNORECASE)
#: Where something was removed, with the separators around it.
_REMOVED = "\x00"
_STRANDED = re.compile(r"[ ._-]*\x00(?:[ ._-]*\x00)*[ ._-]*")
#: Upstream's ``ColonReplacementFormat`` members, in their numbering order.
_COLONS = ("Delete", "Dash", "SpaceDash", "SpaceDashSpace", "Smart", "Custom")


def adopt(naming: NamingService, surface: str, settings: Mapping[str, object]) -> list[str]:
    """Store an upstream database's naming as the owner's settings; say what was lost.

    ``settings`` is upstream's stored naming config under the resource's
    property names, with the database's values (``0``/``1`` for switches,
    numbers for enums). Nothing is refused: a switch Solarr has no second
    behavior for, a token it cannot render, a format it cannot store, and a
    setting saved in Solarr that upstream's replaces become returned notes;
    everything else is saved.
    """

    shape = _SHAPES[surface]
    notes: list[str] = []
    if settings.get(shape.rename) in (0, False):
        notes.append(f"{shape.rename} is off upstream: Solarr always renames imported files")
    accepted: dict[str, str] = {}
    replace = settings.get("replaceIllegalCharacters")
    if replace is not None:
        accepted[REPLACE_ILLEGAL_CHARACTERS] = "no" if replace in (0, False) else "yes"
    if "colonReplacementFormat" in settings:
        raw = settings["colonReplacementFormat"]
        colon = _colon(shape, raw)
        if colon is not None:
            accepted[COLON_REPLACEMENT] = colon
        else:
            index = integer(raw)
            label = _COLONS[index] if index is not None and 0 <= index < len(_COLONS) else raw
            if label == "Custom":
                label = f"Custom ({settings.get('customColonReplacementFormat')!r})"
            notes.append(
                f"colonReplacementFormat {label} is not supported: Solarr keeps "
                f"{COLON_REPLACEMENTS[0]}"
            )
    if shape.styled and _STYLE_PROPERTY in settings:
        style = integer(settings[_STYLE_PROPERTY])
        if style is not None and 0 <= style < len(_STYLES):
            accepted[_STYLE_SETTING] = _STYLES[style]
        else:
            notes.append(f"{_STYLE_PROPERTY} {settings[_STYLE_PROPERTY]!r} is not one Solarr knows")
    fields = {field.key: field for field in naming.config(shape.owner).fields}
    for name, key in shape.formats.items():
        text = settings.get(name)
        if not isinstance(text, str) or not text.strip():
            continue
        reduced, lost = _renderable(text, fields[key].tokens, shape.substitutes)
        candidates = [(text, list[str]())]
        if reduced != text:
            candidates.append((reduced, lost))
        problem = ""
        for candidate, losses in candidates:
            problems = naming.preview(shape.owner, {**accepted, key: candidate}).problems
            if not problems:
                accepted[key] = candidate
                if losses:
                    notes.append(
                        f"{name}: Solarr cannot render {', '.join(losses)}; stored {candidate!r}"
                    )
                break
            problem = problems.get(key) or min(problems.values())
        else:
            if lost:
                problem = f"Solarr cannot render {', '.join(lost)}; without them: {problem}"
            notes.append(f"{name} {text!r} was not adopted ({problem}); Solarr's is kept")
    saved = naming.stored(shape.owner)
    try:
        naming.save(shape.owner, accepted)
    except NamingRejectedError as error:
        notes.append(f"naming was not adopted: {error}")
        return notes
    properties = {key: name for name, key in shape.formats.items()}
    properties[_STYLE_SETTING] = _STYLE_PROPERTY
    properties[REPLACE_ILLEGAL_CHARACTERS] = "replaceIllegalCharacters"
    properties[COLON_REPLACEMENT] = "colonReplacementFormat"
    for key, value in accepted.items():
        if key in saved and saved[key] != value:
            notes.append(
                f"{properties[key]}: replaced Solarr's saved {saved[key]!r} with {value!r}"
            )
    return notes


def _renderable(
    text: str, rules: tuple[TokenRule, ...], substitutes: Mapping[str, str]
) -> tuple[str, list[str]]:
    """``text`` reduced to what ``rules`` render, and what was given up for it.

    A token the field cannot render is replaced by its substitute when it has
    one, and dropped otherwise. A literal ``[...]``/``(...)`` group goes with
    it when nothing renderable is left inside: ``[{Original Title}bit]``
    leaves no ``[bit]``. Only the separators a removal strands are tidied:
    one of them is kept between what remains, none at an edge.
    """

    lost: list[str] = []

    def renders(token: str) -> bool:
        try:
            check_template(token, rules)
        except NamingTemplateError:
            return False
        return True

    def unsupported(match: re.Match[str]) -> bool:
        return match.group("escaped") is None and not renders(match.group(0))

    def literal_wrapper(match: re.Match[str]) -> str:
        if TOKEN.fullmatch(match.group(0)):
            return match.group(0)
        return f"{{{{{match.group(1)}{match.group(2)}}}}}"

    def substitute(match: re.Match[str]) -> str:
        replacement = substitutes.get(token_key(match.group("token") or ""))
        if replacement is None or not unsupported(match):
            return match.group(0)
        restyled = _restyle(replacement, match)
        if not renders(restyled):
            return match.group(0)
        lost.append(f"{match.group(0)} (as {restyled})")
        return restyled

    def drop_group(match: re.Match[str]) -> str:
        tokens = [token for token in TOKEN.finditer(match.group(0)) if token.group("token")]
        if not tokens or not all(unsupported(token) for token in tokens):
            return match.group(0)
        lost.append(match.group(0))
        return _REMOVED

    def drop_token(match: re.Match[str]) -> str:
        if not unsupported(match):
            return match.group(0)
        lost.append(match.group(0))
        return _REMOVED

    reduced = TOKEN.sub(substitute, _LITERAL_WRAPPER.sub(literal_wrapper, text))
    reduced = TOKEN.sub(drop_token, _GROUP.sub(drop_group, reduced))

    def tidy(match: re.Match[str]) -> str:
        before, after = reduced[: match.start()], reduced[match.end() :]
        if not before or not after or before[-1] in "[(" or after[0] in ")]":
            return ""
        run = match.group(0)
        left, right = run.partition(_REMOVED)[0], run.rpartition(_REMOVED)[2]
        # The run that separates more: one with a non-space separator, else
        # the longer; the one before the removal on a tie.
        return max((left, right), key=lambda side: (bool(side.strip()), len(side)))

    return _STRANDED.sub(tidy, reduced), lost


def _restyle(replacement: str, original: re.Match[str]) -> str:
    """``replacement``'s tokens spelled the way ``original`` was.

    The original's case and in-name separator carry over to every token, and
    a separator also replaces the spaces of the substitute's own affixes, as
    upstream's separator replaces every space of the value; the original's
    prefix opens the first token and its suffix closes the last.
    """

    name = original.group("token")
    separator = original.group("separator") or ""
    pieces = list(TOKEN.finditer(replacement))
    built: list[str] = []
    for index, piece in enumerate(pieces):
        token, prefix, suffix = piece.group("token"), piece.group("prefix"), piece.group("suffix")
        if separator.strip():
            token, prefix, suffix = (
                part.replace(" ", separator) for part in (token, prefix, suffix)
            )
        if all(not character.isalpha() or character.islower() for character in name):
            token = token.lower()
        elif all(not character.isalpha() or character.isupper() for character in name):
            token = token.upper()
        if index == 0:
            prefix = original.group("prefix") + prefix
        if index == len(pieces) - 1:
            suffix += original.group("suffix")
        built.append(f"{{{prefix}{token}{suffix}}}")
    return "".join(built)
