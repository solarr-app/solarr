# ADR-0036: how a target's items divide is a media-type facet, stated on the presentation

- Status: accepted
- Date: 2026-08-24
- Scope: `solarr.media.presentation`, `TvModule`, `MovieModule`, native
  `/api/v1` target detail read, the browser's target page
- Builds on: ADR-0015 (the claim seam), ADR-0026 (host-owned target facts),
  ADR-0031 (owned primitives), ADR-0035 (monitoring is one stated write)

## Context

A target's detail page rendered its items as one flat, client-paginated table,
fifty rows at a time. That is the right shape for a film with two editions and
the wrong shape for a series with three hundred episodes: the eight episodes
without files are somewhere across six pages, and the operation a person
actually performs — "search this season", "stop watching this season" — has no
control at all, because there is nothing on the page that corresponds to a
season.

Upstream has a season header per season, with its own monitor and search. It can
afford one: Sonarr's series page knows it is looking at a series. Solarr's
target page does not, and must not learn — a `kind` branch in the page is the
same mistake as `if is_tv:` in the engine, one layer further out, and it would
have to be repeated for every media type a plugin adds.

Something has to know, though. Only the TV module knows that its items fall
into seasons, that season zero is the ecosystem's spelling of "specials", and
which season each episode is in. That is exactly the shape of fact
`TargetPresentation` already carries one level up: `kind`, `title`, `ordering`
are the module's answers, and core filters, sorts and pages them without
reading any of them.

## Decision

1. **Grouping is stated on the item presentation, not asked for separately.**
   `ItemPresentation` gains `group: ItemGroup | None`, and `ItemGroup` is a
   frozen `(key, kind, number, label, order)`. A module that divides its
   targets fills it in as it builds the presentation it already builds; one
   that does not leaves it null and its items read as a single list. This is
   preferred over an `item_group(item)` method on the module protocol: a second
   dispatch would make every read surface do a per-item lookup against the
   module it just finished asking for a presentation, and would let the two
   answers disagree — a group whose items the presentation does not carry, or
   an item ordered inside a group that ordered it differently. One answer, one
   round trip, and the group travels with the ordering it has to agree with.

2. **The machine-readable half and the words travel together.** `kind` and
   `number` are what a division *is* (`season`, `3`); `label` is the module's
   own heading for the same fact (`"Season 3"`). A client that knows the kind
   renders the number in its reader's language; one that has never seen the kind
   shows `label` rather than inventing a heading or dropping the section. That is
   the contract `kind` on `TargetPresentation` already has, and it is what lets a
   plugin introduce a division nobody has translated yet without its items
   disappearing from the page. Putting only words on the wire would make every
   heading permanently English; putting only numbers would make an untranslated
   division unrenderable.

3. **The TV module divides by season, and season zero is specials.** A season
   reads as `key="season-3"`, `kind="season"`, `number=3`, `label="Season 3"`;
   season zero reads as `key="specials"`, `kind="specials"`, `number=None`,
   `label="Specials"`, because zero is a numbering convention rather than a
   season a reader would name that way. Every source the module is fed from —
   TheTVDB, the compatibility importers, upstream's own database — files
   specials under season zero, so the convention is recognised here rather than
   in each reader. `order` is the season number, specials included, so the
   sections read in the same order as the episodes inside them: this module
   already orders items by `(season, number)`, and a heading order that
   disagreed would put a reader's second section above their first.

4. **The movie module divides into nothing.** Its editions are alternative cuts
   of one work, not a run split into parts. A single invented group would put a
   heading and a collapse control over one row.

5. **Core carries the group; it never states or interprets one.**
   `item_presentation_payload` projects it, `ItemRowResponse.group` declares it
   as `ItemGroupResponse | null`, and `readmodel` passes the presentation
   through as it already did. Nothing outside `solarr/media/` constructs an
   `ItemGroup`, and the `test_architecture` owner-branch gate is untouched
   because no new owner value is read anywhere.

6. **The browser sections when the host divided, and pages when it did not.**
   The target page groups items by `group.key`, orders the sections by
   `group.order` with the undivided items in a trailing neutral section, and
   renders each as a disclosure (`frontend/src/ui/disclosure.tsx`, wrapping
   React Aria per ADR-0031 Decision 3) whose header states the division, its
   file count, and its tone. A section with something still wanted opens by
   default and a complete one starts closed — the point of sectioning a long run
   is that the incomplete parts are the ones on screen when the page loads. Where
   no item carries a group, the existing flat paged table is what renders,
   unchanged. Neither branch reads a media kind.

7. **A section's monitoring is one write.** The per-section checkbox states a
   value for every item it holds in a single `PUT .../monitoring`, because "stop
   watching this season" is a single editorial act (ADR-0035 Decision 6). A
   burst of per-item requests would let a reader see half of it and would make
   the section's own derived state flicker through values nobody chose. Its
   select-all checkbox feeds the same selection the search and grab controls
   already act on, so sectioning added a control rather than a second mechanism.

## Consequences

- `ItemRowResponse.group` is a new nullable field on the target detail read.
  It is additive, and `tests/test_native_contract.py` asserts the item field set
  so a projection that forgot it fails at the boundary rather than as a missing
  heading in the browser.
- A three-hundred-episode series is now navigable without paging: every section
  is on the page, headed, and collapsed unless it needs a person. The client
  page bound stays for the ungrouped case, which is the case that still needs it.
- A media type can change how it divides its targets — or start dividing them —
  without a frontend change, as long as the client already translates the kind.
  An untranslated kind renders the host's heading, which is a visible
  integration gap rather than a hidden one.
- `ItemGroup.key` is unique only within its target, which is all core matches on.
  It is not an identity and nothing is keyed on it in storage.
- Not decided here: acting on a section beyond monitoring and selection.
  A per-section "search this season" would be a single acquisition over a
  season's items, and the host's search-query contract takes items rather than
  groups, so it is expressible today by choosing the section and searching.
  A season-pack-aware search is a Phase 4 acquisition question, not a
  presentation one.

## Rejected alternatives

- **A `season` field on the core `ItemRow`.** It states one media type's
  vocabulary in a place every media type has to pass through, and the next
  media type with a division — a book's volumes, a concert's sets — would either
  misuse `season` or add a second field beside it. It is `if is_tv:` written as
  a schema.
- **The frontend inferring groups from item labels.** `S03E07` is parseable, and
  that is the trap: the client would be re-implementing a parser it does not
  own, against a label the module is free to change, and would silently produce
  no sections the moment a module labelled its items any other way. The host
  knows the answer; guessing it in the browser makes the label load-bearing.
- **A kind branch in the target page.** One `if kind === 'series'` today, one
  per media type forever, in the layer furthest from the knowledge.
- **An `item_group(item)` method on the module protocol.** Rejected for the
  reasons in Decision 1: a second dispatch that can disagree with the
  presentation it accompanies.
- **A single group for a movie's editions.** Uniformity in the wire shape bought
  at the cost of a heading and a collapse control over one row. Null is the
  honest answer, and the client's two branches are both simple.
