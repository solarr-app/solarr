# ADR-0015: target-local claims map releases to acquisition items

- Status: accepted (Phase 1A implemented and qualified)
- Date: 2026-08-20
- Scope: Phase 1A media model, parser-consumer coordination, movie editions,
  episode numbering, and the public-parser import rule
- Amends: PLAN.md §4.2 and ADR-0014 Decisions 2–3
- Amended by: [ADR-0095](0095-audiobook-names-in-the-parser.md): the root may
  export a module, `audiobook_parser` (Decision 7)
- Concretizes: the application pseudocode in ADRs 0010–0011

## Context

The parser now preserves several lexical interpretations of one release name
and can evaluate each plausible library target independently. It deliberately
does not know library identity, scene-number mappings, movie-edition policy, or
which target should win. The application needs a small seam that turns that
evidence into target-local claims without reintroducing a movie/TV result union
or a kind switch in core.

PLAN.md previously called a movie one `MediaItem`. That works only while the
library retains one edition. If theatrical, Director's Cut, and Final Cut files
can be monitored and upgraded independently, treating them as one item requires
a second edition-specific acquisition abstraction. The pair of abstractions
would make the real acquisition unit unclear.

The opening seam must also support one release covering several episodes,
absolute-to-canonical scene mappings, season-scoped anime aliases, dated
episodes, and two different targets making valid claims over the same release.
It must do this before storage choices make those semantics expensive to change.

## Decision 1: distinguish library targets, media items, and claims

Phase 1A implements these minimal immutable common values:

```python
@dataclass(frozen=True, slots=True)
class LibraryTarget:
    owner: str
    key: str


@dataclass(frozen=True, slots=True)
class MediaItem:
    target: LibraryTarget
    key: str


class TargetProvenance(StrEnum):
    DISCOVERED = "discovered"
    SCOPED = "scoped"


@dataclass(frozen=True, slots=True)
class TargetEvaluation:
    target: LibraryTarget
    provenance: TargetProvenance


@dataclass(frozen=True, slots=True)
class MediaClaim:
    target: LibraryTarget
    interpretation: ParsedRelease
    items: tuple[MediaItem, ...]
```

`LibraryTarget` is the title-bearing matching scope owned by one media-type
module: one series or one movie work. The common value is an opaque handle;
title, aliases, numbering records, edition records, and other rich metadata
remain inside its owning module.

`owner` is a non-blank module-registry key used only for routing and identity.
Core must never branch on its value. `key` is a non-blank opaque identity stable
within its owner. Separate target and item values prevent callers from mixing
the two identities under strict typing.

`MediaItem` is the smallest thing independently monitored, searched, acquired,
imported, and upgraded. Numbering, aliases, and scene mappings are locators for
an item; changing a locator never changes item identity.

`TargetEvaluation` retains why one target is being evaluated. `DISCOVERED`
means the module found title evidence in whole-library discovery. `SCOPED`
means queue, library-root, or equivalent provenance explicitly supplied the
target. This evidence is consumed while validating a claim and deliberately
does not survive in `MediaClaim`: the same resolution fact has the same identity
whether discovery or scope led to its evaluation. A later diagnostic trace may
record evaluations separately without widening claim identity.

`MediaClaim` is ephemeral resolution evidence. It has no persistent ID, media
kind, score, confidence, parser provenance, or acquisition verdict.

## Decision 2: a target expands to independently managed items

A TV series target expands to its episode items. Seasons and other TV groupings
remain module-owned views over those items.

A movie-work target normally expands to one unlabelled/default item. When the
user independently monitors several editions, it expands to one item per
edition. Movie collections remain module-owned groupings of movie targets.

This amends PLAN.md's original “movie → one `MediaItem`” statement. It does not
make edition a core field: core sees several ordinary opaque items belonging to
one target and applies the same acquisition machinery to each.

## Decision 3: claims are target-local, atomic, and unranked

A valid claim obeys all of these invariants:

- `items` is non-empty and contains no duplicates;
- every item belongs to `target` and appears in that target's expansion;
- one claim means the release covers every listed item conjunctively;
- one claim never crosses library targets;
- one `(target evaluation, interpretation)` pair contributes at most one claim;
  and
- several valid claims from different targets or interpretations all survive.

A multi-episode or season release is one claim over several items, not several
independent claims that could cause the same release to be grabbed repeatedly.
A movie-edition release claims exactly its matching edition item, not every item
belonging to the movie work.

The coordinator returns a `frozenset[MediaClaim]`. This makes the absence of a
global preference structural rather than a comment on tuple ordering. A
presentation adapter may sort claims deterministically; selection policy is a
later application decision and must not use module registration order or parser
candidate position across target contexts.

If otherwise-valid release evidence conflicts—for example, two stated numbering
forms resolve to different canonical items—that interpretation contributes no
claim. Ambiguous module configuration is different: duplicate title/edition
bindings or one-to-many locator indexes are rejected when the module is
constructed or refreshed. A non-match must not hide invalid catalog data. A
real need may later justify an explicit uncertainty model.

## Decision 4: one small media-type module interface owns matching

Phase 1A implements the following structural interface with in-memory movie and
TV modules:

```python
class MediaTypeModule(Protocol):
    @property
    def owner(self) -> str: ...

    def possible_targets(
        self,
        release_value: str,
        neutral: tuple[ParsedRelease, ...],
    ) -> tuple[LibraryTarget, ...]: ...

    def parser_context(self, target: LibraryTarget) -> TitleContext: ...

    def expand(self, target: LibraryTarget) -> tuple[MediaItem, ...]: ...

    def claims(
        self,
        evaluation: TargetEvaluation,
        interpretations: tuple[ParsedRelease, ...],
    ) -> frozenset[MediaClaim]: ...
```

The common handles avoid the unsafe type erasure or casts that a heterogeneous
registry of `MediaTypeModule[TargetT]` values would require. A module rejects a
target owned by another module.

Registry and routing invariants are explicit:

- registered owner keys are non-blank and unique; duplicate registration raises
  `ValueError`;
- `possible_targets()` returns distinct targets whose owner equals the proposing
  module's owner; duplicate or foreign output raises `ValueError`;
- `parser_context()`, `expand()`, and `claims()` raise `ValueError` when given a
  target owned by another module;
- a non-empty scope naming an unregistered owner raises `LookupError` instead
  of silently dropping the target; and
- an owning module raises `LookupError` for a target key it does not know.

The coordinator accepts an optional tuple of scoped targets. Its two modes are
deliberately distinct:

- empty scope means whole-library discovery: every module's
  `possible_targets()` may propose targets, which become `DISCOVERED`
  evaluations; and
- non-empty scope means evaluate exactly those targets: core deduplicates and
  routes them to their owner as `SCOPED` evaluations and does not run unrelated
  discovery.

`possible_targets()` is library lookup, not a second release parser. It may use
source provenance, the raw value, and neutral title evidence to find plausible
title bindings. It does not synthesize interpretations or interpret numbering,
quality, or editions. After a target is proposed, its `TitleContext` goes back
through the public parser, which remains the sole owner of title-anchored
release grammar. This is what recovers numeric-title cases without duplicating
parser internals in the application.

Scope makes a target plausible but never forces a claim or filters parser
candidates. Several scoped targets still receive independent contexts. Core
uses the opaque owner key only as a registry lookup and never interprets it as
media kind. A scoped evaluation that yields no claim does not silently fall
back to discovery; the caller may make a separate unscoped request when that is
its policy.

For a release name, core:

1. calls the public `parse_candidates()` without context;
2. obtains `DISCOVERED` evaluations from every module when scope is empty, or
   constructs `SCOPED` evaluations for exactly the supplied targets;
3. calls the owning module's `parser_context()` once per target evaluation;
4. calls public `parse_candidates()` once per target context;
5. gives the complete target-local interpretation tuple to that module's
   `claims()` once;
6. validates each returned claim's target, interpretation membership, items,
   and expansion membership; and
7. unions every valid claim without choosing a winner.

Path evaluation follows the same sequence through public
`parse_path_candidates()`. Name and path entry points remain separate; no input
auto-detection is introduced.

Core does not inspect `ParsedRelease.episodes`, `edition`, interpretation shape,
or the meaning of target keys and owner values. Movie and TV modules inspect the
fields they own. `expand()` gives later core workflows ordinary items without
exposing the module's catalog records.

All module-owned target and item records are in-memory fixtures in Phase 1A.
Phase 1B backs the data used by `possible_targets()`, `parser_context()`,
`expand()`, and `claims()`—titles, aliases and scopes, editions, episodes,
numbering/scene/date indexes, and item identities—with SQLite without changing
this interface.

## Decision 5: module-local reconciliation rules

### Target identity

Every module keeps canonical-title and alias bindings for each target. It uses
the public `normalize_title()` on those bindings and on every interpretation's
`title`/`all_titles`. Receiving the complete target view is necessary because
context is monotonic: a scoped view may contain both a contextual titled reading
and an unrelated titleless neutral reading.

- Any interpretation stating a non-blank title must match one of the target's
  bindings; scope never overrides conflicting lexical evidence.
- When any interpretation in the target view names the target, titleless sibling
  interpretations do not inherit target identity and contribute no claim. This
  rejects the retained empty-title S03E03 reading for `3x3 Eyes` even when that
  target was explicitly scoped.
- When no interpretation in the view names the target, a `SCOPED` evaluation may
  claim titleless interpretations because external provenance supplied identity.
  A `DISCOVERED` evaluation contributes no claims.
- Context is monotonic, so an unrelated neutral interpretation retained in a
  target view fails these identity rules rather than becoming a claim.
- Within one target, each normalized binding maps to exactly one optional season
  scope. A release may state several bindings only when they agree on scope.
  The same normalized alias may belong to different targets and yield competing
  claims.

Module construction or refresh rejects blank keys, duplicate item keys,
ambiguous normalized title or edition bindings, and locator indexes that map one
key to alternative item sets. An omitted claim is reserved for ordinary
non-matches or conflicting facts stated by a release.

### TV module

The TV module owns canonical episode records and indexes for standard
season/episode numbers, absolute and special-absolute numbers, dated episodes,
explicit scene mappings, and title aliases.

An alias may carry an optional season scope in application data. Only its text
is projected into `TitleContext.aliases`; its scope participates later in
`claims()`. `None` means series-wide. Sentinel numbers such as Medusa's `-1` do
not cross the module seam.

TV claims follow these rules:

- every number stated by a multi-episode interpretation must resolve; partial
  claims are invalid;
- standard and absolute locators stated together must resolve to the same
  canonical item tuple or produce no claim;
- scene conversion is explicit module data, never arithmetic in core;
- fractional special-absolute values remain exact keys and are never truncated;
- a dated locator matches the configured date and `daily_part` exactly;
  `daily_part == 0` means unspecified, not wildcard; and
- item order inside a multi-item claim is canonical episode order, not ranking.

### Movie module

The movie module owns edition items and normalized edition aliases. At most one
item per target is the unlabelled/default edition.

Movie claims follow these rules:

- no stated edition maps only to the default item;
- a stated edition maps only to its normalized matching item;
- a stated but unconfigured edition does not fall back to default;
- one release claims exactly one edition item per movie target in Phase 1A;
- a stated year mismatch vetoes the claim; and
- a parsed external ID mismatch vetoes the claim.

Same-title remakes without distinguishing evidence may yield competing claims
for different targets. The coordinator preserves them.

## Decision 6: Phase 1A scenario contract

The in-memory tracer and focused tests use this table. Keys are illustrative
opaque fixture identities, not a storage schema.

| Case | Mode | Input and target data | Expected claims |
|---|---|---|---|
| Neutral discovery | `DISCOVERED` (empty scope) | `Movie.Title.2019.1080p.BluRay-GROUP`; movie target `movie/movie-title-2019` with one default item | Neutral candidates discover the target; its contextual unnumbered interpretation produces exactly the default-item claim |
| Conventional episode | `DISCOVERED` (empty scope) | `Show.Name.S01E02.1080p.WEB-DL-GROUP`; TV target `tv/show-name` | One claim containing canonical item S01E02 |
| Numeric anime title + scene exception | `DISCOVERED` (empty scope) | `[Group] 3x3 Eyes - 05 [720p].mkv`; target `tv/3x3-eyes`, preferred absolute; explicit fixture mapping scene absolute 5 → canonical S01E04 | Raw-name binding discovers the target despite the neutral empty title. The contextual `3x3 Eyes`, absolute-5 interpretation claims S01E04; the neutral empty-title S03E03 interpretation claims nothing |
| Season-scoped alias | `DISCOVERED` (empty scope) | `[Group] Diamond is Unbreakable - 01 [720p].mkv`; alias belongs to `tv/jojos-bizarre-adventure` with season scope 4 and absolute 1 → S04E01 | One claim for S04E01; alias text enters `TitleContext`, season scope does not |
| Multi-edition movie | `DISCOVERED` (empty scope) | `Blade.Runner.1982.1080p.BluRay-GROUP`, `Blade.Runner.1982.Directors.Cut.1080p.BluRay-GROUP`, and `Blade.Runner.1982.Final.Cut.1080p.BluRay-GROUP`; one movie target with theatrical, Director's Cut, and Final Cut items | Each input claims only its corresponding item; `expand()` returns all three; an unknown stated edition produces no claim |
| Daily show | `DISCOVERED` (empty scope) | `The.Daily.Show.2015.09.07.Part2.HDTV.x264-GROUP`; dated target has separate default and part-2 items | Only the dated interpretation claims the exact part-2 item; the unnumbered year interpretation is not claimed by that TV target |
| Cross-target ambiguity | `DISCOVERED` (empty scope) | `Series.2009.416.HDTV-LOL`; TV target binding `Series 2009`; movie target has canonical binding `Series`, release year `2009`, display label `Series (2009)`, and `TitleContext("Series", preferred_shape=UNNUMBERED)` | Claim set retains TV S04E16 and the movie's default item; neither is primary |
| Multi-item path | `SCOPED` (only `Total Series`) | `Season 2/E05-06 - Episode Title HDTV-720p Proper`; TV target `Total Series` | Scope permits the titleless primary interpretation, which produces one atomic claim containing canonical S02E05 and S02E06. Any other path interpretation that fully reconciles remains a separate claim, never one claim per item |
| Third module | `DISCOVERED` (empty scope) | `Shared.Title.2024.1080p.WEB-DL-GROUP`; register an in-memory fake module under owner `test` with target `test/shared-title` and one item | The unchanged coordinator returns the fake module's claim; coordinator source contains no owner literals or owner-value comparisons |

The first four parser categories required by ADR-0011—neutral, movie,
conventional episode, and absolute episode—are therefore present alongside the
path and hostile application cases.

The per-interpretation loops in ADRs 0010–0011 are conceptual ownership
pseudocode. This ADR's batch `claims(evaluation, interpretations)` operation is
normative: it preserves the same one-target view while allowing the module to
prevent titleless neutral siblings from borrowing contextual title identity.

## Decision 7: Phase 1A ordering and public-import gate

ADR-0014's original sequencing is clarified and amended:

1. characterize the named scenarios through `solarr_parser` package-root
   exports;
2. use this ADR's walkthrough and expected claims as the accepted design;
3. implement the common values, generic coordinator, and pure in-memory movie
   and TV modules;
4. pass the scenario tests and baseline local gates; then
5. let Phase 1B persist the module-owned target, item, and lookup data and add
   migrations and SQLite execution behind the already-tested seam.

Phase 1A adds a local AST architecture test over `src/solarr/**/*.py`. Application
source may use only explicit `from solarr_parser import Name` imports where each
name is present in `solarr_parser.__all__`. It rejects star imports,
`import solarr_parser`, and every `solarr_parser.*` submodule import. A clean
wheel is insufficient enforcement because private submodules are packaged too.

> Amended by ADR-0095: a root export may be a module, `audiobook_parser`. Of it an
> application source may use only what its own `__all__` names.

A generic-coordinator test registers a third fake owner and obtains its claim
without changing coordinator code. A second AST rule over coordinator source
rejects comparisons or match patterns between owner values and string literals,
including indirect known-owner constants. Generic registry lookup and equality
between a target owner and its module owner remain allowed.

When root application tests are created, `tests` is added to basedpyright's
strict include set. Phase 1A introduces no SQLAlchemy, FastAPI, plugin, or IO
dependency.

## Rejected and deferred alternatives

1. **Use `MovieItem | EpisodeItem`.** Core would repeatedly narrow the union and
   reproduce the media-kind branches this seam exists to prevent.
2. **Put optional edition and episode fields on one common item.** This creates
   representable but invalid states in the authoritative library model.
3. **Keep one movie item and attach edition only to claims or files.** Several
   editions could not be monitored and upgraded independently without another
   hidden acquisition-unit abstraction.
4. **Emit one claim per covered item.** This loses release atomicity and can grab
   or import a multi-episode release more than once.
5. **Return several speculative claims from one target/interpretation.** No
   consumer yet justifies a second ambiguity model. Invalid ambiguous indexes
   fail module construction; conflicting release facts produce no claim.
6. **Use module-specific generic target types.** A heterogeneous strict-typed
   registry would require erased types, unsafe casts, or a kind union in core.
7. **Rank claims globally.** Different target contexts have no honest common
   parser rank (ADRs 0010–0011); acquisition selection is a later policy.
8. **Put season scope or scene maps in `TitleContext`.** They are application
   numbering policy, not the lexical title evidence the parser accepts.
9. **Design storage with the claim seam.** Persistence would obscure whether the
   value model works and belongs exclusively to Phase 1B.

## Consequences and acceptance gates

- A third media type can participate by providing the same four operations;
  core gains no new kind branch.
- Multi-edition movies and multi-episode releases use the same target→items
  relationship without pretending they have the same metadata.
- Claim sets preserve ambiguity but do not decide acquisition.
- Phase 1A is deliberately pure and in-memory; passing it authorizes Phase 1B,
  not broader Phase 1C acquisition work.
- Focused contract tests reject blank common keys; empty, duplicate,
  cross-target, or out-of-expansion claim items; claims carrying an
  interpretation outside their target view; duplicate proposed targets;
  duplicate/unknown/foreign owners; ambiguous title/edition bindings and
  locator indexes; conflicting standard/absolute facts; scoped nonblank title
  conflicts; and partial multi-item resolution.
- The scenario table, invariant tests, public-import and owner-branch
  architecture tests, full suite, strict basedpyright, Ruff checks, and lock
  check are the Phase 1A local gate.
