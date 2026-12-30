"""Executable architecture boundaries for the Phase 1A media-claim seam."""

from __future__ import annotations

import ast
import sys
from dataclasses import fields
from itertools import pairwise
from pathlib import Path

import solarr_sdk

import solarr
import solarr_cli
import solarr_parser
import solarr_plugin_api
from solarr.media import LibraryTarget

APPLICATION_ROOT = Path(solarr.__file__).parent
REPOSITORY = Path(__file__).parents[1]
PLUGIN_API_ROOT = Path(solarr_plugin_api.__file__).parent
PARSER_ROOT = Path(solarr_parser.__file__).parent
PUBLIC_PARSER_NAMES = frozenset(solarr_parser.__all__)
# Parsers of one kind, which the root exports as modules (ADR-0095).
PUBLIC_PARSER_MODULES = {
    "audiobook_parser": frozenset(solarr_parser.audiobook_parser.__all__),
    "movie_parser": frozenset(solarr_parser.movie_parser.__all__),
    "tv_parser": frozenset(solarr_parser.tv_parser.__all__),
}

# Media-type modules own the TV/movie differences, so they alone may decide on
# owner values. Every other application source is core and must stay neutral.
MEDIA_TYPE_SOURCES = frozenset({"media/audiobook.py", "media/movie.py", "media/tv.py"})

OWNER_FIELD = "owner"


def _application_sources() -> tuple[Path, ...]:
    return tuple(sorted(APPLICATION_ROOT.rglob("*.py")))


def _relative(path: Path) -> str:
    return path.relative_to(APPLICATION_ROOT).as_posix()


def _parser_import_violations(source: str) -> tuple[str, ...]:
    violations: list[str] = []

    def report(node: ast.stmt | ast.expr, detail: str) -> None:
        violations.append(f"line {node.lineno}: {detail}")

    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.split(".")[0] == "solarr_parser":
                    report(node, f"import {alias.name}")
        elif isinstance(node, ast.ImportFrom) and node.module is not None:
            if node.module == "solarr_parser":
                for alias in node.names:
                    if alias.name == "*":
                        report(node, "star import")
                    elif alias.name not in PUBLIC_PARSER_NAMES:
                        report(node, f"non-public parser name {alias.name!r}")
            elif node.module.startswith("solarr_parser."):
                report(node, f"private parser module {node.module!r}")
        elif isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
            public = PUBLIC_PARSER_MODULES.get(node.value.id)
            if public is not None and node.attr not in public:
                report(node, f"non-public parser name '{node.value.id}.{node.attr}'")

    return tuple(violations)


def _owner_branch_violations(source: str) -> tuple[str, ...]:
    """Find decisions taken on media-owner values, including ones through aliases.

    Equality and membership comparisons, match patterns, and dict-literal
    dispatch are covered. The list of shapes is deliberately not exhaustive — it
    catches the ways a kind switch gets written by accident, not the ways one
    could be hidden on purpose.
    """

    owner_names: set[str] = set()
    string_names: set[str] = set()
    assignments: list[tuple[tuple[str, ...], ast.expr]] = []
    comparisons: list[ast.Compare] = []
    subscripts: list[ast.Subscript] = []
    matches: list[ast.Match] = []

    def is_owner(expression: ast.expr) -> bool:
        return (isinstance(expression, ast.Attribute) and expression.attr == OWNER_FIELD) or (
            isinstance(expression, ast.Name) and expression.id in owner_names
        )

    def is_string(expression: ast.expr) -> bool:
        if isinstance(expression, ast.Constant):
            return isinstance(expression.value, str)
        if isinstance(expression, ast.Name):
            return expression.id in string_names
        if isinstance(expression, (ast.Tuple, ast.List, ast.Set)):
            return bool(expression.elts) and all(is_string(item) for item in expression.elts)
        return False

    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Assign):
            names = tuple(target.id for target in node.targets if isinstance(target, ast.Name))
            assignments.append((names, node.value))
        elif isinstance(node, (ast.AnnAssign, ast.NamedExpr)) and node.value is not None:
            target = node.target
            assignments.append(((target.id,) if isinstance(target, ast.Name) else (), node.value))
        elif isinstance(node, ast.Compare):
            comparisons.append(node)
        elif isinstance(node, ast.Subscript):
            subscripts.append(node)
        elif isinstance(node, ast.Match):
            matches.append(node)

    # An alias may be defined after its use, so resolve names to a fixed point
    # before deciding anything.
    changed = True
    while changed:
        changed = False
        for names, value in assignments:
            if is_owner(value):
                before = len(owner_names)
                owner_names.update(names)
                changed |= len(owner_names) != before
            if is_string(value):
                before = len(string_names)
                string_names.update(names)
                changed |= len(string_names) != before

    violations: list[tuple[int, str]] = []

    for comparison in comparisons:
        operands = (comparison.left, *comparison.comparators)
        if any(
            (is_owner(left) and is_string(right)) or (is_string(left) and is_owner(right))
            for left, right in pairwise(operands)
        ):
            violations.append((comparison.lineno, "owner comparison"))

    for subscript in subscripts:
        table = subscript.value
        if not (is_owner(subscript.slice) and isinstance(table, ast.Dict)):
            continue
        if any(key is not None and is_string(key) for key in table.keys):
            violations.append((subscript.lineno, "owner dict dispatch"))

    for match in matches:
        if not is_owner(match.subject):
            continue
        for case in match.cases:
            for pattern in ast.walk(case.pattern):
                if isinstance(pattern, ast.MatchValue) and is_string(pattern.value):
                    violations.append((pattern.lineno, "owner match pattern"))

    return tuple(f"line {line}: {label}" for line, label in sorted(violations))


def test_application_imports_parser_only_through_public_package_root() -> None:
    sources = _application_sources()
    violations = {
        _relative(path): found
        for path in sources
        if (found := _parser_import_violations(path.read_text()))
    }

    assert sources
    assert not violations


def test_parser_import_gate_rejects_private_and_implicit_surfaces() -> None:
    invalid = """
import solarr_parser
from solarr_parser import *
from solarr_parser import NotPublic
from solarr_parser.types import ParsedRelease
from solarr_parser.audiobook_parser import parse
from solarr_parser import audiobook_parser
audiobook_parser._tokenize("")
audiobook_parser.parse("")
"""

    assert _parser_import_violations(invalid) == (
        "line 2: import solarr_parser",
        "line 3: star import",
        "line 4: non-public parser name 'NotPublic'",
        "line 5: private parser module 'solarr_parser.types'",
        "line 6: private parser module 'solarr_parser.audiobook_parser'",
        "line 8: non-public parser name 'audiobook_parser._tokenize'",
    )


def test_core_engine_does_not_branch_on_owner_values() -> None:
    assert OWNER_FIELD in {field.name for field in fields(LibraryTarget)}
    all_sources = _application_sources()
    assert MEDIA_TYPE_SOURCES <= {_relative(path) for path in all_sources}
    sources = tuple(path for path in all_sources if _relative(path) not in MEDIA_TYPE_SOURCES)
    violations = {
        _relative(path): found
        for path in sources
        if (found := _owner_branch_violations(path.read_text()))
    }

    assert sources
    assert not violations


def test_owner_branch_gate_follows_aliases_constants_and_membership() -> None:
    invalid = """
MOVIE_OWNER = "movie"
OWNERS = ("movie", "tv")
owner = target.owner
owner_alias = owner
if owner_alias == MOVIE_OWNER:
    pass
if target.owner in OWNERS:
    pass
handler = {"movie": 1}[target.owner]
match target.owner:
    case "tv":
        pass
"""

    assert _owner_branch_violations(invalid) == (
        "line 6: owner comparison",
        "line 8: owner comparison",
        "line 10: owner dict dispatch",
        "line 12: owner match pattern",
    )


def _import_roots(path: Path) -> frozenset[str]:
    """The packages a source imports from, its own by relative import aside."""

    roots: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, ast.Import):
            roots.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module is not None and not node.level:
            roots.add(node.module.split(".")[0])
    return frozenset(roots)


def test_parser_package_imports_only_the_standard_library() -> None:
    allowed = sys.stdlib_module_names | {"solarr_parser"}
    violations = {
        path.relative_to(PARSER_ROOT).as_posix(): sorted(found)
        for path in sorted(PARSER_ROOT.rglob("*.py"))
        if (found := _import_roots(path) - allowed)
    }

    assert not violations


def test_plugin_contract_package_has_no_application_or_framework_dependencies() -> None:
    forbidden = {
        "alembic",
        "fastapi",
        "pydantic",
        "solarr",
        "sqlalchemy",
        "starlette",
    }
    violations = {
        path.relative_to(PLUGIN_API_ROOT).as_posix(): sorted(_import_roots(path) & forbidden)
        for path in sorted(PLUGIN_API_ROOT.rglob("*.py"))
        if _import_roots(path) & forbidden
    }

    assert not violations


def test_the_client_packages_import_nothing_of_the_application() -> None:
    forbidden = {
        "alembic",
        "fastapi",
        "pydantic",
        "solarr",
        "solarr_parser",
        "solarr_plugin_api",
        "sqlalchemy",
        "starlette",
        "uvicorn",
    }
    roots = {
        path: _import_roots(path)
        for package in (solarr_cli, solarr_sdk)
        for path in Path(package.__file__).parent.rglob("*.py")
    }
    violations = {
        path.name: sorted(found & forbidden) for path, found in roots.items() if found & forbidden
    }

    assert not violations
    # The walk reached the code that does use the SDK.
    assert any("solarr_sdk" in found for found in roots.values())


def test_builtin_adapters_do_not_import_application_modules() -> None:
    builtins = APPLICATION_ROOT / "builtins"
    violations = {
        path.name: sorted(_import_roots(path) & {"solarr"})
        for path in sorted(builtins.rglob("*.py"))
        if _import_roots(path) & {"solarr"}
    }

    assert tuple(builtins.rglob("*.py"))
    assert not violations


def test_only_the_compatibility_package_speaks_upstream_vocabulary() -> None:
    # Upstream payload keys, response headers, query parameters, and versioned
    # route prefixes are compatibility detail. Core learning any of them would
    # mean the surfaces had leaked inward (ADR-0018 Decision 5).
    literals = (
        "Sonarr",
        "Radarr",
        "Kestrel",
        "X-Application-Version",
        "configContract",
        "forceSave",
        "baseUrl",
        "apiKey",
        "/api/v3",
        # Added with the slice 2.2 kernel: the query-parameter credentials the
        # ecosystem authenticates with, and upstream's own status vocabulary.
        "access_token",
        "sqLite",
        "no-cache, no-store",
        # Added with the slice 2.3 projection: upstream's own names for its
        # applications, its resources, and its payload keys. The surface names
        # are checked in lower case here and in title case above because both
        # spellings are upstream's — the applications are `Sonarr` and `Radarr`
        # in a user agent and a version header, and `sonarr`/`radarr` in a route
        # prefix and in the projection's surface column.
        "sonarr",
        "radarr",
        "episodeFile",
        "movieFile",
        "qualityprofile",
        "customformat",
        "rootfolder",
        "qualitydefinition",
        "titleSlug",
        "qualityProfileId",
        "rootFolderPath",
        "seriesId",
        "tvdbId",
        "tmdbId",
        # Added with the slice 2.5 quality surfaces: upstream's payload keys for
        # a profile, a custom format, and a quality definition's size limits.
        # The native model says all of these in its own words — `upgrade_allowed`,
        # `format_scores`, `include_when_renaming`, `minimum`/`maximum` — so a
        # core module carrying the upstream spelling means an upstream document
        # got as far as the model.
        "upgradeAllowed",
        "formatItems",
        "minFormatScore",
        "cutoffFormatScore",
        "minUpgradeFormatScore",
        "includeCustomFormatWhenRenaming",
        "implementationName",
        "selectOptions",
        "minSize",
        "maxSize",
        "preferredSize",
        "infoLink",
    )
    # Three more of upstream's spellings are deliberately absent, for the reason
    # `series`/`episode`/`movie` are. `negate` and `specifications` are the
    # native model's own field names (`formats.py`, `storage/schema.py`) as well
    # as upstream's payload keys, and `ReleaseGroupSpecification` and its
    # siblings are native *class* names that happen to match upstream's
    # implementation strings — a textual gate cannot tell either use apart, so
    # adding them would report only noise. Their compat-only halves
    # (`implementationName`, `selectOptions`, `infoLink`) are listed instead, and
    # the mapping between the two vocabularies is held in one compat module.
    # `series`, `episode`, and `movie` are deliberately *not* listed. They are
    # upstream resource names, but they are also the ordinary domain words core
    # uses for its own records — `media/tv.py` and the native API say them for
    # native reasons — so a textual gate cannot tell the two uses apart and
    # would only report noise. Their upstream-only spellings (`seriesId`,
    # `episodeFile`, `movieFile`) are listed instead, and the resource names
    # themselves are held in one compat module rather than restated in core.
    compat = APPLICATION_ROOT / "compat"
    # Migrations are frozen history and must never import application code, so
    # each one keeps its own copy of the surface and resource spellings it was
    # written against. What keeps those copies honest is behavioral, not
    # textual: `test_an_upgrade_numbers_profiles_the_way_a_fresh_host_would`
    # reads `resource='qualityprofile'` literally and compares an upgraded
    # database against a fresh one, so a migration that misspelled the resource
    # would back nothing up and fail loudly there.
    migrations = APPLICATION_ROOT / "storage" / "migrations"
    outside = {
        _relative(path): sorted(literal for literal in literals if literal in path.read_text())
        for path in _application_sources()
        if not path.is_relative_to(compat) and not path.is_relative_to(migrations)
    }
    # Negative control: a literal nothing says any more would make this gate
    # pass by vacuity, so every one of them must still live inside compat/.
    inside = "\n".join(
        path.read_text() for suffix in ("*.py", "*.json") for path in sorted(compat.rglob(suffix))
    )
    # The syncing client itself is never named in application source at all: it
    # is one client of a surface that must not know its clients.
    named = {_relative(path) for path in _application_sources() if "Prowlarr" in path.read_text()}

    assert compat.is_dir()
    assert not named
    assert [literal for literal in literals if literal not in inside] == []
    assert not {path: found for path, found in outside.items() if found}


def test_the_upstream_vocabulary_is_a_leaf_core_can_depend_on() -> None:
    """What keeps the vocabulary inside compat/ without closing an import cycle.

    ``solarr.storage`` imports ``solarr.compat.vocabulary`` so the resource
    names are stated once, in the package that owns them. That only works while
    two things hold: the vocabulary module imports nothing from the
    application, and the compat package's ``__init__`` pulls in no submodule —
    otherwise importing the leaf would drag in the transports, which import
    ``solarr.storage`` right back. Both are asserted here because the failure
    they prevent is an ``ImportError`` at start-up that no unit test reaches.
    """

    compat = APPLICATION_ROOT / "compat"
    vocabulary = compat / "vocabulary.py"

    assert vocabulary.is_file()
    # Checked as an allow-list of stdlib roots rather than a deny-list, and
    # relative imports are rejected outright: `_import_roots` leaves them out, so
    # it would miss `from .schema import X`, the very import that would close
    # the cycle.
    assert not [
        node
        for node in ast.walk(ast.parse(vocabulary.read_text()))
        if isinstance(node, ast.ImportFrom)
        and (node.level or node.module not in {"__future__", "dataclasses"})
    ]
    assert not _import_roots(vocabulary) - {"__future__", "dataclasses"}
    assert not [
        node
        for node in ast.walk(ast.parse((compat / "__init__.py").read_text()))
        if isinstance(node, ast.Import | ast.ImportFrom)
    ]


def _module_of(path: Path) -> str:
    parts = path.relative_to(APPLICATION_ROOT).with_suffix("").parts
    if parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join(("solarr", *parts))


def _imported_names(source: str, package: str) -> tuple[tuple[int, str], ...]:
    """Every dotted name an import statement in this file brings into scope.

    Relative imports are resolved against the file's own package, because
    ``from .compat import X`` means ``solarr.storage.compat`` in
    ``storage/__init__.py`` and ``solarr.compat`` in ``solarr/__init__.py`` —
    two different packages that a textual match could not tell apart. A
    ``from`` statement reports its names qualified rather than the module on
    its own, so ``from solarr.compat import vocabulary`` reads as the leaf it
    actually imports instead of as the package.
    """

    named: list[tuple[int, str]] = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            named.extend((node.lineno, alias.name) for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            parts = package.split(".")
            base = ".".join(parts[: len(parts) - node.level + 1]) if node.level else ""
            module = ".".join(part for part in (base, node.module) if part)
            named.extend((node.lineno, f"{module}.{alias.name}") for alias in node.names)
    return tuple(named)


def _names_imported_by(path: Path) -> tuple[tuple[int, str], ...]:
    package = _module_of(path)
    if path.name != "__init__.py":
        package = package.rpartition(".")[0]
    return _imported_names(path.read_text(), package)


def _compat_import_violations(names: tuple[tuple[int, str], ...]) -> tuple[str, ...]:
    leaf = "solarr.compat.vocabulary"
    return tuple(
        f"line {line}: {name}"
        for line, name in names
        if (name == "solarr.compat" or name.startswith("solarr.compat."))
        and not (name == leaf or name.startswith(f"{leaf}."))
    )


def test_compat_import_gate_reads_every_spelling_of_the_package() -> None:
    invalid = """
from solarr.compat.vocabulary import SERIES
from solarr.compat import vocabulary
from .compat import CompatibilityIndexer
import solarr.compat.library
from solarr.compat.library import movie_file_payload
from solarr.compat import kernel
from solarr import compat
import solarr.compat
"""

    assert _compat_import_violations(_imported_names(invalid, "solarr.storage")) == (
        "line 5: solarr.compat.library",
        "line 6: solarr.compat.library.movie_file_payload",
        "line 7: solarr.compat.kernel",
        "line 8: solarr.compat",
        "line 9: solarr.compat",
    )


def test_only_the_composition_root_reaches_into_compat_past_the_vocabulary() -> None:
    """The inversion is pinned to one module: the vocabulary, and nothing else.

    ``test_the_upstream_vocabulary_is_a_leaf_core_can_depend_on`` keeps the leaf
    importable from core, but on its own it says nothing about the rest of the
    package. Core reaching for any *other* compat module closes the cycle the
    leaf was carved out to avoid — the transports import ``solarr.storage``, so
    ``solarr.storage`` importing a transport back is an ``ImportError`` at
    start-up, which no unit test reaches.

    The composition root is the exception, and it is derived rather than listed.
    Mounting the transports onto the app is exactly the job of the outermost
    layer, and what makes a module outermost is that the application does not
    depend on it: ``api.py`` is imported only by ``cli.py``, and ``cli.py`` by
    nothing at all, so no import of theirs can be reached from inside compat and
    none of them can close a cycle. A module core depends on fails that test by
    construction, and an allow-list of names cannot go stale because there is
    none — the day something core imports ``api.py``, it stops being the root
    and its compat imports are reported here.
    """

    compat = APPLICATION_ROOT / "compat"
    modules = {_module_of(path): path for path in _application_sources()}

    def resolve(name: str) -> str:
        while name and name not in modules:
            name = name.rpartition(".")[0]
        return name

    importers: dict[str, set[str]] = {module: set() for module in modules}
    for module, path in modules.items():
        for _, name in _names_imported_by(path):
            target = resolve(name)
            if target and target != module:
                importers[target].add(module)
        # A package's ``__init__`` runs whenever anything inside it is imported,
        # so every module implicitly depends on its own ancestors.
        for ancestor in (parent for parent in modules if module.startswith(f"{parent}.")):
            importers[ancestor].add(module)

    reaching = {
        module: found
        for module, path in modules.items()
        if not path.is_relative_to(compat)
        and (found := _compat_import_violations(_names_imported_by(path)))
    }

    # The fixpoint runs over *every* module, not just the ones reaching into
    # compat. A clean module in the middle of the chain — `cli.py` imports
    # `mid.py` imports `api.py`, with `mid.py` importing no compat itself —
    # would otherwise never enter `root`, and `api.py` would be reported for
    # imports that are still reachable only from an entry point. That is a
    # false positive rather than a false negative, so it would fail loudly
    # instead of hiding a cycle, but it would fail for the wrong reason.
    root: set[str] = set()
    growing = True
    while growing:
        grown = {module for module in modules if importers[module] <= root}
        growing = not grown <= root
        root |= grown

    assert reaching
    assert {
        _relative(modules[module]): found
        for module, found in reaching.items()
        if module not in root
    } == {}


def test_compatibility_transports_stay_at_the_starlette_level() -> None:
    # Compatibility surfaces must reproduce upstream quirks exactly, including
    # non-RESTful ones, so they route and serialize below the native stack.
    forbidden = {"fastapi", "pydantic"}
    violations = {
        _relative(path): sorted(_import_roots(path) & forbidden)
        for path in sorted((APPLICATION_ROOT / "compat").rglob("*.py"))
        if _import_roots(path) & forbidden
    }

    assert not violations


def test_generic_host_never_imports_concrete_builtin_adapters() -> None:
    violations: list[str] = []
    for path in _application_sources():
        if path.is_relative_to(APPLICATION_ROOT / "builtins"):
            continue
        source = path.read_text()
        for node in ast.walk(ast.parse(source)):
            if isinstance(node, ast.ImportFrom) and (node.module or "").startswith(
                "solarr.builtins"
            ):
                violations.append(f"{_relative(path)}:{node.lineno}")
            if isinstance(node, ast.Import) and any(
                alias.name.startswith("solarr.builtins") for alias in node.names
            ):
                violations.append(f"{_relative(path)}:{node.lineno}")

    assert not violations


def test_the_emulated_versions_are_the_same_everywhere() -> None:
    """One version per surface, restated in three places that cannot import each other.

    `docker/**` and `tools/**` are stdlib-only and must never import Solarr, so
    the emulated Sonarr and Radarr versions are copied into the acceptance
    verifier and the spec pinner. A bump to `compat.kernel` that misses one of
    them turns a version change into an acceptance failure that reads like a
    compatibility regression, so the copies are pinned here instead.
    """

    from tools.pin_upstream_openapi import DEFAULTS

    from solarr.compat.kernel import EMULATED_VERSIONS

    verifier = ast.literal_eval(
        next(
            ast.unparse(node.value)
            for node in ast.walk(
                ast.parse((REPOSITORY / "docker" / "compat-verify" / "verify.py").read_text())
            )
            if isinstance(node, ast.Assign)
            and any(
                isinstance(target, ast.Name) and target.id == "EMULATED_VERSIONS"
                for target in node.targets
            )
        )
    )

    assert verifier == dict(EMULATED_VERSIONS)
    assert DEFAULTS == dict(EMULATED_VERSIONS)


def test_media_package_never_imports_host_composition_services() -> None:
    """``solarr.media`` stays a pure seam free of discovery/write/registry cycles."""

    forbidden = ("solarr.discovery", "solarr.library_writes", "solarr.media_types")
    media_root = APPLICATION_ROOT / "media"
    violations: dict[str, list[str]] = {}
    for path in sorted(media_root.rglob("*.py")):
        bad = [
            f"line {line}: {name}"
            for line, name in _names_imported_by(path)
            if any(name == prefix or name.startswith(f"{prefix}.") for prefix in forbidden)
        ]
        if bad:
            violations[_relative(path)] = bad

    assert not violations
