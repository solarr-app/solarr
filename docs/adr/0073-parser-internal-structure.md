# ADR-0073: Parser internals: proposals, one vocabulary and seam-owned arbitration

Status: accepted (2026-11-10).
Builds on: ADR-0001 (public API), ADR-0006 (path parsing), ADR-0010 (candidates),
ADR-0011 (target-scoped context).

## Problem

The public contract of `solarr-parser` was settled, but the code behind it had
drifted from the structure ADR-0010 describes:

- The seam module did five jobs in 900 lines.
- `_tokens` existed to stop vocabulary being hand-copied, yet "is there an
  episode marker" was answered by private patterns in six modules, and token
  boundaries, year patterns and tag words were each defined several times.
- Recognizers returned strings without positions, so assembly searched the raw
  name again for what a recognizer had already located.
- The episode recognizer was a cascade of cascades, and nothing recorded which
  pattern had produced a reading.
- The absolute recognizer rejected its own reading when it saw an air date: a
  decision between recognizers taken inside one of them.

None of this changes what a caller sees. It decides where a change goes.

## Decision 1: one module per responsibility behind the seam

| Module | Owns |
| --- | --- |
| `_episodes`, `_absolute`, `_movie` | Recognizers. Each reads one numbering shape and knows nothing of the others. |
| `_arbitration` | Every decision between recognizers. |
| `_interpretations` | The seam: garbage gate, proposal collection, the compatibility primary. |
| `_assemble` | Turning a proposal into a `ParsedRelease`. |
| `_anchor` | Readings a caller-proven title adds (ADR-0011). |
| `_rank` | Candidate order. |
| `_path_candidates` | ADR-0006 composition of file and folder readings. |
| `_tokens`, `_markers` | Shared vocabulary (Decision 3). |
| `api` | Signatures, contract documentation and compositions of public functions. No rules or patterns. |
| `types` | Result types. Imports nothing else from the package. |

`_absolute` still calls `_episodes.parse_standard_marker`. That is composition,
not arbitration: an anime name can state `S01E05` beside its absolute number,
and the absolute reading carries both.

## Decision 2: recognizers return proposals with a rule name and a title offset

`EpisodeParse`, `AbsoluteParse` and `MovieParse` carry `rule`, the name of the
rule that read them. Episode and absolute proposals also carry `title_end`, the
offset where the title region ends. The episode recognizer is one ordered table
of named rule functions; the first that reads the name wins, and a rule that
must stop the cascade returns a sentinel.

Rule names are provenance, not contract. They are private, may be renamed, and
are not on `ParsedRelease`: two readings that state the same facts are the same
candidate whichever rule found them, and ADR-0010 deduplicates structurally.
`_interpretations.trace()` lists each neutral reading beside its rule, and
`tests/test_rules.py` fails when a declared rule reads no known name.

A movie proposal carries `year_end`, the offset behind its year token, and
`year_follows_title`. Assembly uses these instead of searching the raw name:
`title_end` bounds the search for alternative titles, `year_follows_title`
decides whether the year enters the matching key, and `year_end` is where the
seam looks for a second number. A title-only reading under a title context is
built by `_movie.title_only_reading`, so it gets its edition by the
recognizer's rules.

The year of a series title is still read from the title string
(`Series 2011`), which is where it is stated; no position is involved.

*Rejected:* one `Proposal` type for all three recognizers. Their facts differ
(a movie has a year and an edition, an anime reading a hash), and a union type
would put optional fields on every reading to save three small dataclasses.

*Rejected:* returning every reading a recognizer could justify instead of its
first match. That changes the candidate set, which is public behavior and needs
its own decision against the corpus.

## Decision 3: vocabulary has one home, and differences are declared

`_tokens` holds data several modules need: token boundaries, year patterns,
season words, extension sets, website prefixes, release tags and technical
tokens. A consumer that needs more extends the base set where it uses it.

`_markers` holds the detection-only views of numbering: patterns that answer
whether a name carries a marker, as opposed to extracting it. They differ on
purpose, since each question tolerates different noise, and each states its
reason beside the pattern. Extraction patterns stay in the recognizer that owns
them.

The two title cleaners (`_episodes._clean_title`, `_movie._clean_title`) stay
separate. A series title and a movie title end differently and are cleaned by
different upstream rules; merging them would be a behavior change.

## Decision 4: every expectation is language-neutral data

`tests/corpus_expectations.yaml` states what each corpus group expects beyond
its cases, which groups are deferred or out of scope, and which single cases
diverge. It replaces the tables in `corpus_map.py`, which now holds only the
Python that implements each check.

`tests/regressions/` fixtures share one documented schema and one runner.
`tests/golden/candidates.jsonl` records every field of every candidate for each
corpus and regression input. The corpus adapters check the few facts upstream
asserts; the golden file shows any other output that moves, and makes a
behavior-preserving refactor checkable. An intended change regenerates it and
is reviewed as a diff.

## Consequences

- A new marker spelling is added in `_markers` or `_tokens` and is visible to
  every module that asks about markers.
- A new episode shape is a rule function and a table row.
- The refactor commits changed no parse result. Three fixes rode on the new
  positions, each with a regression fixture and a reviewed golden diff:
  alternative titles no longer include text behind the numbering; a movie's
  matching key includes its year whatever precedes the title; an
  anchored title-only reading states its edition.
- Alternative titles no longer carry a bare year, path components or half a
  bracket pair. The alias region still ends at the last season token
  found in the raw name, not at a span a recognizer states: the pieces are
  cleaned of what the split cut off, which the golden file shows is enough
  for every corpus name.
- The two title keys that disagreed are one:
  [ADR-0004](0004-parse-series-name-public-api.md) left that open until the
  upstream source was checked, and upstream has a single function.
