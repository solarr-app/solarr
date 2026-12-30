# ADR-0095: audiobook release names are read in the parser package

- Status: accepted; implemented
- Date: 2026-12-30
- Scope: `solarr_parser.audiobook_parser`, what the application may import from the
  parser, and where the audiobook name fixtures live
- Amends: [ADR-0090](0090-media-reader-seam-and-quality-domains.md) section 1
  (`solarr-parser` is video-only) and
  [ADR-0015](0015-target-local-media-claims.md) Decision 7 (what the
  `solarr_parser` root exports)
- Builds on: [ADR-0092](0092-audiobook-acquisition.md)
- Issue: [#119](https://github.com/solarr-app/solarr/issues/119)

## Context

ADR-0090 kept audiobooks out of `solarr-parser` so that a video parser would not
carry unrelated grammar. The reader the application then grew is almost pure
parsing and already uses the parser for languages, revisions and title keys. No
other project could use it, and its cases were Python tests.

## Decision

### 1. One parser module per kind, exported by the root

```python
from solarr_parser import audiobook_parser

name = audiobook_parser.parse(title)  # AudiobookRelease | None
```

`audiobook_parser` reads what an audiobook release name states, and offers the word
and identifier helpers matching needs. Callers know the kind of name they hold, and
the module names it at every call. That matters because the root's `parse()`, which is
for video, misreads some audiobook names as an episode or a film without an error.

`parse()` and the other video functions do not know the module, so the two grammars
stay apart. Its public names are its `__all__`. The package's purity rules apply
unchanged: no dependencies, no IO, no import of `solarr`.

### 2. It reports facts

`AudiobookRelease` holds the formats and bitrates the name states, each once. The application turns
them into a quality definition and adds what the indexer says beside the name,
both in `media/_audiobook_names.py`. Which book a name is, whether to take it and
whether a download is complete also stay in the application.

The video file suffixes that rule a name out are the module's own list. The video
parser's list holds only what upstream strips from a name and is shorter.

### 3. The production vocabulary stays in the application

`media/_audiobook_productions.py` tells dramatized and full-cast productions apart.
It reads the library's titles, publishers and credits as much as names, says what
one production implies about another, and words the refusals. Its word list is
only used together with those rules, and no field of `AudiobookRelease` depends on it.

### 4. The application still imports only from the root

`audiobook_parser` is one of the root's exports, so ADR-0015's import check holds as it
is: `from solarr_parser.audiobook_parser import …` stays rejected, and with it a bare
`parse(title)` that would not say its kind. The check also rejects any
`audiobook_parser.` name that the module's `__all__` lacks.

### 5. Fixtures

The cases are YAML in `packages/parser/tests/corpus/audiobook/`. The `sonarr` and
`radarr` directories beside it stay byte-faithful extractions of upstream, and the
upstream harness and golden file read only those.

## Alternatives considered

1. **Export the names themselves from the root.** Rejected: `name_words` and
   `CREDIT_PHRASES` say nothing of audiobooks there, and the video API would grow by
   grammar it does not use.
2. **A factory or parser objects, `create_parser(kind).parse(name)`.** Rejected:
   parsing has no state or settings to hold, the kinds share few operations (video
   has candidates, title contexts and paths; audiobooks have word helpers), and a
   parser held in a variable hides the kind at the call. The application's
   `ReleaseReader` is the common interface, over readings already made alike.
3. **One `parse(name, kind=...)`.** Rejected: it takes arguments that hold for one
   kind only, and returns a union whenever the kind is not a literal.
4. **A submodule the root does not export.** Rejected: the import check would need an
   exception, and parsers would have several import roots.
5. **A package of its own.** Rejected: it would still need `solarr-parser` for
   languages and normalization, and add a version to release.
6. **Move the production word list too.** Rejected for now: it would split one rule
   set over two packages. It can follow when `AudiobookRelease` reports productions.
7. **Keep the quality id in the parser.** Rejected: the definitions and their
   bitrate limits are Solarr's policy.

## Consequences

- Other projects can read audiobook names, and check their own reader against the
  fixtures.
- A change to the reader is a change to `solarr-parser` and its version.
- The parser package now covers two unrelated grammars in one release.
