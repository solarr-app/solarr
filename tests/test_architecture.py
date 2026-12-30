"""Executable architecture boundaries for the Phase 1A media-claim seam."""

from __future__ import annotations

import ast
import sys
from collections.abc import Collection, Iterator, Mapping
from dataclasses import dataclass, fields
from graphlib import CycleError, TopologicalSorter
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
        if isinstance(node, ast.Import | ast.ImportFrom):
            named.extend((node.lineno, name) for name in _names_of(node, package))
    return tuple(named)


def _names_of(node: ast.Import | ast.ImportFrom, package: str) -> tuple[str, ...]:
    if isinstance(node, ast.Import):
        return tuple(alias.name for alias in node.names)
    parts = package.split(".")
    base = ".".join(parts[: len(parts) - node.level + 1]) if node.level else ""
    module = ".".join(part for part in (base, node.module) if part)
    return tuple(f"{module}.{alias.name}" for alias in node.names)


def _package_of(path: Path) -> str:
    module = _module_of(path)
    return module if path.name == "__init__.py" else module.rpartition(".")[0]


def _names_imported_by(path: Path) -> tuple[tuple[int, str], ...]:
    return _imported_names(path.read_text(), _package_of(path))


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


# The layout of ADR-0096. A package imports only from a lower layer number.
LAYERS: Mapping[str, int] = {
    "quality": 1,
    "accounts": 1,
    "media": 2,
    "files": 3,
    "policy": 4,
    "plugins": 5,
    "system": 6,
    "acquisition": 7,
    "imports": 8,
    "library": 8,
    "requests": 9,
    "compat": 9,
    "api": 10,
}

# Where each top-level module that has not moved yet will go. The pull request that
# moves one removes it here. A module named like its package needs no entry.
NOT_MOVED: Mapping[str, frozenset[str]] = {
    "quality": frozenset({"languages", "sizes"}),
    "accounts": frozenset({"preferences"}),
    "media": frozenset({"acquisition_content", "media_info"}),
    "files": frozenset({"import_publication", "item_state", "library_folders", "subtitle_files"}),
    "policy": frozenset({"decision", "formats", "profiles", "release_order", "season_packs"}),
    "plugins": frozenset(
        {
            "adapter_deadlines",
            "configuration_upgrade",
            "default_sources",
            "download_clients",
            "indexers",
            "lifecycle",
            "managed_plugins",
            "media_servers",
            "metadata",
            "notifications",
            "plugin_channel",
            "plugin_discovery",
            "plugin_results",
            "plugin_runtime",
            "provider_status",
            "provisioning",
        }
    ),
    "system": frozenset({"diagnostics", "jobs", "scheduler", "update_check"}),
    "acquisition": frozenset(
        {
            "acquisition_contract",
            "acquisition_judging",
            "acquisition_monitor",
            "availability",
            "blocklist",
            "completed_downloads",
            "rejection_retention",
            "repairs",
            "rss_sync",
            "search_operations",
            "search_sweep",
            "search_verdict",
            "stalled_downloads",
            "unused_transfers",
            "upgrades",
        }
    ),
    "imports": frozenset(
        {
            "acquisition_import",
            "acquisition_removal",
            "import_proof",
            "manual_import",
            "unit_import",
        }
    ),
    "library": frozenset(
        {
            "activity",
            "artwork",
            "catalog_refresh",
            "catalog_repair",
            "cleanup",
            "discovery",
            "file_organization",
            "library_removals",
            "library_search",
            "library_writes",
            "media_analysis",
            "media_types",
            "missing_files",
            "naming",
            "readmodel",
            "scene_numbering",
        }
    ),
    "requests": frozenset(
        {
            "request_browsing",
            "request_identity",
            "request_settings",
            "request_status",
            "title_requests",
        }
    ),
    "api": frozenset(
        {
            "api_models",
            "body_limit",
            "compression",
            "directory_listing",
            "frontend_cache",
            "import_notifications",
            "native",
            "routes",
        }
    ),
}

ENTRY_POINTS = frozenset({"cli", "server", "tracer"})
#: Shared modules that import ``solarr.media``, so not for the layers at or below it.
MEDIA_AWARE = frozenset({"changefeed", "events", "queue"})
SHARED = MEDIA_AWARE | {
    "",
    "_version",
    "bounded_fetch",
    "host",
    "log_text",
    "managed_paths",
    "media_kinds",
    "reserved_paths",
    "timestamps",
    "transaction",
}
#: What ``storage`` never needs a record or a port from.
CLOSED_TO_STORAGE = frozenset({"plugins", "imports", "requests", "compat", "api"})
VOCABULARY = "solarr.compat.vocabulary"


@dataclass(frozen=True, slots=True)
class _Import:
    line: int
    name: str
    deferred: bool
    """Inside a function, so it does not run when the module is imported."""


def _runtime_imports(source: str, package: str) -> tuple[_Import, ...]:
    """Every import that can run: those for the type checker alone are left out."""

    def under(node: ast.AST, deferred: bool) -> Iterator[_Import]:
        if isinstance(node, ast.Import | ast.ImportFrom):
            for name in _names_of(node, package):
                yield _Import(node.lineno, name, deferred)
            return
        children: Collection[ast.AST] = tuple(ast.iter_child_nodes(node))
        if isinstance(node, ast.If) and ast.unparse(node.test) in {
            "TYPE_CHECKING",
            "typing.TYPE_CHECKING",
        }:
            children = node.orelse
        inner = deferred or isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef)
        for child in children:
            yield from under(child, inner)

    return tuple(under(ast.parse(source), False))


def _owner_of(module: str) -> str:
    """The package this module is in, or will be in; its own name when it has none."""

    top = module.split(".")[1] if "." in module else ""
    for package, waiting in NOT_MOVED.items():
        if top in waiting:
            return package
    return top


def _may_import(importer: str, imported: str) -> bool:
    """Whether ADR-0096 lets one application module import another."""

    source, target = _owner_of(importer), _owner_of(imported)
    if source == target or source in ENTRY_POINTS:
        return True
    if source == "builtins":
        return False
    if imported == VOCABULARY:
        return True
    if source in MEDIA_AWARE:
        return target in SHARED or target == "media"
    if source in SHARED:
        return target in SHARED - MEDIA_AWARE
    if source == "storage":
        return target in SHARED or (target in LAYERS and target not in CLOSED_TO_STORAGE)
    layer = LAYERS[source]
    above_media = layer > LAYERS["media"]
    if target == "storage" or target in MEDIA_AWARE:
        return above_media
    return target in SHARED or (target in LAYERS and LAYERS[target] < layer)


def _module_named(name: str, modules: Collection[str]) -> str:
    """The module that answers for a dotted name, or an empty string outside this package."""

    while name and name not in modules:
        name = name.rpartition(".")[0]
    return name


def _import_cycle(imports: Mapping[str, Collection[str]]) -> tuple[str, ...]:
    """One cycle in what importing each module runs, or nothing.

    Importing ``solarr.a.b`` first runs ``solarr.a``, so an import from another
    package depends on that package's ``__init__`` too. A module's own package is
    already running by then, and re-exporting from it is no cycle.
    """

    graph: dict[str, set[str]] = {}
    for module, targets in imports.items():
        needed = graph.setdefault(module, set())
        for target in targets:
            name = target
            while name:
                if name in imports and not f"{module}.".startswith(f"{name}."):
                    needed.add(name)
                name = name.rpartition(".")[0]
    try:
        TopologicalSorter(graph).prepare()
    except CycleError as error:
        return tuple(error.args[1])
    return ()


def test_every_application_module_has_a_place_in_the_layout() -> None:
    placed = set(LAYERS) | set(SHARED) | ENTRY_POINTS | {"storage", "builtins"}
    modules = {_module_of(path) for path in _application_sources()}
    tops = {module.split(".")[1] for module in modules if "." in module}

    assert {module for module in modules if _owner_of(module) not in placed} == set()
    # A module that moved must leave the list, or a new one of that name is misjudged.
    assert {name for waiting in NOT_MOVED.values() for name in waiting} - tops == set()


def test_application_packages_import_only_from_lower_layers() -> None:
    modules = {_module_of(path): path for path in _application_sources()}
    violations = {
        _relative(path): found
        for module, path in modules.items()
        if (
            found := tuple(
                f"line {one.line}: {one.name}"
                for one in _runtime_imports(path.read_text(), _package_of(path))
                if (target := _module_named(one.name, modules)) and not _may_import(module, target)
            )
        )
    }

    assert violations == {}


def test_the_layer_gate_rejects_each_kind_of_wrong_import() -> None:
    allowed = (
        ("solarr.api", "solarr.compat.writes"),
        ("solarr.library_writes", "solarr.upgrades"),
        ("solarr.blocklist", "solarr.storage.blocklist"),
        ("solarr.storage.blocklist", "solarr.blocklist"),
        ("solarr.storage.projection", VOCABULARY),
        ("solarr.queue", "solarr.media"),
        ("solarr.cli", "solarr.api"),
    )
    refused = (
        ("solarr.diagnostics", "solarr.api"),
        ("solarr.manual_import", "solarr.library"),
        ("solarr.media.tv", "solarr.storage"),
        ("solarr.accounts", "solarr.events"),
        ("solarr.storage.jobs", "solarr.plugins.registry"),
        ("solarr.storage.projection", "solarr.compat.kernel"),
        ("solarr.transaction", "solarr.storage"),
        ("solarr.transaction", "solarr.events"),
        ("solarr.media_kinds", "solarr.media"),
        ("solarr.builtins.tmdb", VOCABULARY),
        ("solarr.library", "solarr.cli"),
        ("solarr.library", "solarr.builtins.tmdb"),
    )

    # A name that no longer has a place would be refused for that reason alone.
    placed = set(LAYERS) | SHARED | ENTRY_POINTS | {"storage", "builtins"}
    assert {_owner_of(name) for pair in allowed + refused for name in pair} <= placed
    assert [pair for pair in allowed if not _may_import(*pair)] == []
    assert [pair for pair in refused if _may_import(*pair)] == []


def test_no_application_modules_import_each_other_in_a_cycle() -> None:
    modules = {_module_of(path): path for path in _application_sources()}
    imports = {
        module: {
            _module_named(one.name, modules)
            for one in _runtime_imports(path.read_text(), _package_of(path))
            if not one.deferred
        }
        for module, path in modules.items()
    }

    assert _import_cycle(imports) == ()


def test_packages_do_not_reexport_their_modules() -> None:
    """A re-export makes importing one module of a package load all of them (ADR-0096)."""

    keeps_exports = {"__init__.py", "host/__init__.py", "media/__init__.py"}
    not_emptied = {"plugins/__init__.py"}
    importing = {
        _relative(path)
        for path in _application_sources()
        if path.name == "__init__.py" and _runtime_imports(path.read_text(), _package_of(path))
    }

    assert importing == keeps_exports | not_emptied


def test_the_cycle_gate_counts_another_packages_init_but_not_its_own() -> None:
    reexporting = {"a": ["a.one"], "a.one": [], "a.two": ["b.leaf"], "b": [], "b.leaf": []}

    assert _import_cycle(reexporting) == ()
    assert _import_cycle({**reexporting, "a.one": ["a.two"], "b.leaf": ["a.one"]}) != ()
    # b.leaf needs nothing of a, but importing it runs b, which does.
    assert _import_cycle({**reexporting, "a.one": ["b.leaf"], "b": ["a.one"]}) != ()


def test_the_import_reader_separates_what_runs_at_import() -> None:
    source = """
from typing import TYPE_CHECKING
from .near import one
if TYPE_CHECKING:
    from solarr.types_only import two
else:
    from solarr.otherwise import three
def late():
    from solarr.late import four
class Body:
    import solarr.body
"""

    assert [(one.name, one.deferred) for one in _runtime_imports(source, "solarr.pkg")] == [
        ("typing.TYPE_CHECKING", False),
        ("solarr.pkg.near.one", False),
        ("solarr.otherwise.three", False),
        ("solarr.late.four", True),
        ("solarr.body", False),
    ]
