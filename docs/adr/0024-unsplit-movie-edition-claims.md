# ADR-0024: an unsplit movie claims edition-tagged releases as itself

- Status: accepted
- Date: 2026-08-22
- Scope: movie-module claim behavior for releases carrying an edition the
  library does not name
- Amends: ADR-0015 Decision 2 (clarifies; no invariant changes)

## Context

ADR-0015 Decision 2 says a movie work "normally expands to one
unlabelled/default item", and that "a movie-edition release claims exactly its
matching edition item". The implementation read the second sentence strictly:
`_movie_item` returned the default item only for releases stating *no*
edition, and looked any stated edition up in the record's named editions.

Dogfooding on a real 437-movie library showed what that strictness means in
practice: `Spaceballs 1987 REMASTERED 1080p BluRay ...` — a grab the user's
real Radarr actually made — produced zero claims, because the library holds
one default Spaceballs item and no edition named "REMASTERED". Release names
carry edition tags constantly (REMASTERED, Extended, Director's Cut, IMAX),
and imported libraries have no named editions at all, so a strict reading
makes large parts of a normal library permanently unclaimable. Radarr's own
behavior is the baseline expectation here: a movie is one thing unless the
user splits it.

## Decision

When a movie work expands to **only its unlabelled default item** — no named
editions — a release stating any edition claims that default item. The work
is not split by edition, so every edition of the movie *is* the movie.

The moment the library names editions for a work, strict routing applies
exactly as ADR-0015 wrote it: a release stating an edition claims its
matching named edition or nothing. `Blade.Runner.1982.IMAX...` against a
library holding theatrical/directors/final editions still claims nothing,
and that stays pinned by test.

All other claim gates (title identity, year, TMDB/IMDb id agreement) are
unaffected.

## Consequences

- Imported libraries — which arrive with a single default edition per movie —
  claim real-world releases immediately; the Spaceballs case is pinned by
  tests at the module and importer levels.
- A user who later splits a work into named editions tightens matching for
  that work only, by supplying the names — no global mode, no configuration.
- The known cost: an unsplit work accepts an edition the user might not have
  wanted (a REMASTERED grab for someone who wanted theatrical). That is
  upstream parity, and the remedy is the same as upstream's — split the work
  into named editions.
