# ADR-0010: preserve ambiguous release interpretations as candidates

- Status: accepted (the global-hint interface is superseded by ADR-0011; the
  candidate model remains accepted)
- Date: 2026-08-18
- Scope: `packages/parser/` public interface; amends ADR-0001 Decisions
  1, 3, and 4 and ADR-0006 Decisions 1–2

## Context

ADR-0001 correctly states that a release name cannot reliably distinguish a
movie from an episode, then exposes only one `ParsedRelease`. `parse()` runs
the absolute, episode, and movie implementations and uses private arbitration
to retain one reading. `ParseHints` was reserved for the library facts that
could sharpen that arbitration, but is currently ignored.

The throwaway Phase 1 consumer spike demonstrated
both limits of a single result:

- `known_titles=("3x3 Eyes",)` can protect the numeric title in
  `[Group] 3x3 Eyes - 01 [720p].mkv` and recover absolute episode 1 instead of
  the unhinted empty-title S03E03 reading.
- `Series.2009.416.HDTV-LOL` supports an episode interpretation (`Series 2009`,
  S04E16) and a movie interpretation (`Series`, year 2009). If both titles are
  in the library, both media-type modules have a valid claim; hints cannot
  honestly discard either one.

A probe over 2,535 unique input-like strings in the current corpus found 587
(23.2%) for which more than one private implementation produced a reading,
with at most three today. Ambiguity is common enough to model, but raw
implementation provenance, numeric confidence, and scoring weights have no
proven consumer and should not become public interface.

## Decision 1: two candidate companions, homogeneous results

Add two pure companion functions:

```python
def parse_candidates(
    release_title: str,
    *,
    context: TitleContext | None = None,
) -> tuple[ParsedRelease, ...]: ...


def parse_path_candidates(
    path: str,
    *,
    context: TitleContext | None = None,
) -> tuple[ParsedRelease, ...]: ...
```

> Amended by ADR-0011: the original signatures took a global `ParseHints`.
> The signatures above show the accepted replacement: keyword-only context
> scoped to one library target. Everything else in this decision stands.

A candidate is an ordinary `ParsedRelease`. There is no candidate wrapper,
movie/episode union, media-kind discriminator, confidence score, evidence
code, or parser-implementation name. The `Episodes` facet remains the only TV
numbering shape, and application media-type modules claim the facts they
understand.

`parse()` and `parse_path()` remain the common-caller interface and return the
first candidate, or `None` for an empty tuple. Whole-library intake must use
the candidate companions; treating the convenience result as authoritative is
a caller error.

## Decision 2: candidate contract

For both release names and paths:

- malformed or unrecognizable string input returns `()` and never raises;
- `parse_candidates(value)[0] == parse(value)` whenever candidates exist, with
  the equivalent invariant for paths;
- omitting context and passing `context=None` are identical, and their primary
  interpretation is byte-for-byte the pre-candidate result;
- results are structurally deduplicated immutable tuples in deterministic
  best-first order;
- only position zero means "primary"; tail position is not confidence;
- candidate membership may expand as parser knowledge improves and is not
  stable across package versions;
- the existing global garbage and invalid-daily guards apply before private
  proposals become public release interpretations; a partial regex match alone
  is not a candidate; and
- wrong Python argument types remain outside the typed contract and may raise
  ordinary `TypeError`; ambiguity never raises an exception.

Target context is monotonic:

```python
set(parse_candidates(name)) <= set(parse_candidates(name, context=context))
```

It may add an interpretation or change ordering for its own title group, but
never removes a neutral interpretation. ADR-0011 adds the target-locality
constraint and defines the structural shape preference.

## Decision 3: hints provide evidence, not verdicts

> Superseded by ADR-0011. The text below records the original `ParseHints`
> decision; the accepted replacement is one target-scoped `TitleContext` per
> parse call, with a structural interpretation-shape preference.

`known_titles` contains titles and aliases only—no catalog IDs, years, seasons,
or media kinds. Matching is case-insensitive and separator-insensitive at
token boundaries. Blank and normalized-duplicate titles are ignored, and
caller tuple order has no effect.

A known title lexically present at the start of the release title (after an
optional leading group) is protected from numbering-marker scans. Requiring
the title position prevents an episode title or technical tag from becoming a
false library anchor. The implementation carries the real source span through
parsing; it must not use the prototype's placeholder substitution or overwrite
parsed text with caller-owned metadata. Overlapping titles are evaluated
independently, so a longer title cannot erase a shorter title that supports a
different interpretation.

`anime=True` prefers interpretations with absolute or special-absolute
numbering. `anime=False` orders standard-numbered interpretations before
unnumbered interpretations and absolute-numbered interpretations last. `None`
is neutral. Numbering preference never filters.

Ranking is relational rather than a published numeric score:

1. an exact normalized known-title or alias match;
2. compatibility with the `anime` preference;
3. the existing heuristic primary, preserving compatibility; and
4. a canonical ordering of public `ParsedRelease` field values.

Known-title evidence outranks numbering-style preference because library
identity is more specific. Remaining ranking weights and proposal provenance
stay private implementation details.

## Decision 4: paths keep an explicit seam

`parse_path_candidates()` remains separate from `parse_candidates()`. A
`containing_folder=` parameter or path auto-detection would mix two input
contracts and weaken ADR-0006's decision that folders contribute named facts,
not text.

The implementation obtains filename and containing-folder proposals, then
creates only the interpretations justified by ADR-0006's named rules: batch
member, file-owned season, folder-supplied season, file numbering, folder
numbering, and fallback. It must not expose an unrestricted Cartesian product.
The existing first-match order remains the neutral primary order; other valid
path interpretations may remain as candidates.

## Decision 5: one private interpretation module owns ambiguity

A private interpretation module owns proposal collection, contextual-title span
protection, full `ParsedRelease` assembly, structural deduplication, ranking,
compatibility-primary selection, and ADR-0006 path composition. Absolute,
episode, and movie parsing remain implementation details behind that seam.

This dependency is entirely in-process: pure computation over immutable
values. No port or adapter is justified inside `solarr_parser`; the package
itself is the stable seam consumed by the application.

Phase 1 evaluates one target context at a time and keeps target ownership
outside the parser (ADR-0011):

```python
for media_module in media_type_modules:
    for target in media_module.possible_targets(name):
        context = media_module.parser_context(target)
        for interpretation in parse_candidates(name, context=context):
            if (claim := media_module.claim(target, interpretation)) is not None:
                claims.append(claim)
```

Core handles zero, one, or several claims without branching on media type.
The movie and TV modules own their claim rules and library access.

## Rejected alternatives

1. **Make hints authoritative and keep only one result.** Works when one title
   is in scope, but loses a valid claim when different library entries match
   different interpretations.
2. **Return public evidence objects, source spans, diagnostics, or confidence.**
   Useful for a future diagnostic interface, but currently widens the contract
   with implementation vocabulary no consumer has requested.
3. **Add `containing_folder` to `parse_candidates`.** Saves one function but
   conflates release text with path context and makes invalid argument
   combinations part of the interface.
4. **Change `parse()` to return a result wrapper or tuple.** Breaks the simple
   caller for information it often does not need.
5. **Return `ParsedMovie | ParsedEpisode` or tag candidates with media kind.**
   Reintroduces the branching ADR-0001 and the core-engine rules prohibit.

## Consequences and acceptance gates

- ADR-0001's rejected "parallel movie/episode results" is narrowed: parallel
  media-specific types remain rejected, while homogeneous facet-based release
  interpretations are accepted because the consumer spike proved the need.
- ADR-0011's one-target `TitleContext` replaces the original global-hint
  interface before 0.1; the homogeneous candidate model is unchanged.
- The common caller stays source-compatible and keeps current neutral output.
- Candidate callers accept extra parsing work and candidate-set evolution.
- Contract tests must pin monotonic and target-local context, deterministic
  ordering, deduplication, both spike cases, and the primary-projection
  invariants.
- The full corpus must remain unchanged through neutral `parse()` and
  `parse_path()`; strict basedpyright and repository ruff checks remain green.
- The randomized no-raise/performance smoke test must be repeated for all four
  parsing entry points.
- Implementation confirmed these invariants against the full corpus and the
  throwaway prototype was deleted. The package version remains
  `0.1.0.dev0` until the separate release step.
