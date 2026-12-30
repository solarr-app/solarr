# Parser test data

Five sets of language-neutral data state what the parser does. Any project can
check its own parser against them without reading Python.

| Data | States |
| --- | --- |
| `corpus/sonarr/`, `corpus/radarr/` | Upstream's fixtures, extracted byte-faithfully. Never edited by hand and never given Solarr cases. |
| `corpus/audiobook/` | What `solarr_parser.audiobook_parser` reads in audiobook names. Solarr's own cases. Format in its README. |
| `corpus_expectations.yaml` | What each upstream corpus group expects beyond its cases, and which groups and cases are not checked. |
| `regressions/` | Cases from Solarr's own bug reports. Format in its README. |
| `golden/candidates.jsonl` | Every field of every candidate for each corpus and regression input. Format in its README. |

## `corpus_expectations.yaml`

A corpus fixture states only part of an expectation. The rest is the name or
the body of the upstream test method: `should_parse_dvd_quality` lists titles,
and nothing in the fixture says "DVD". This file states that rest.

`groups` maps project, fixture and group to one entry. Every group in the
upstream corpus has one; `test_corpus.py` fails when a group is missing or stale, so
re-extracting the corpus forces a ruling on each new group.

| Key | Meaning |
| --- | --- |
| `check` | Which comparison the group's cases get. |
| `category` | Reporting bucket for the pass-rate summary. |
| `expect` | Values the check takes, in order. |
| `options` | Named values the check takes. |
| `deferred` | The group is not checked yet; the value says why. |
| `out_of_scope` | The group is never checked; the value says why. Frozen by ADR-0001. |
| `note` | Explanation for readers. |

A value written `Source.DVD`, `Resolution.R1080`, `Modifier.REMUX`,
`Detection.NAME` or `Language.FRENCH` names a member of that result type.

Checks that take values:

| `check` | `expect` / `options` |
| --- | --- |
| `quality` | `options`: the `source`, `resolution` and `modifier` every case parses to. One left out is not compared. |
| `quality_detection` | How the source and the resolution were detected. |
| `languages` | The languages every case parses to. `contain: true` allows others beside them; `absent` lists languages that must not appear. |
| `iso` | The language the case's ISO code names, or null. |
| `subtitle_language` | The subtitle language, or null. |
| `is_scene_name`, `possible_special_episode` | The boolean every case returns. |
| `season_pack` | `full`: whether the pack is a whole season. `extra`: whether it is season extras. |
| `crap`, `no_exception`, `normalize`, `absolute_simple` | The case key that holds the input, when it is not the default. |

Every other check reads all it expects from the case's own keys. The function
of the same name in `corpus_map.py` is the reference for how a check compares.

`divergent_cases` lists single cases whose upstream expectation contradicts
another group (ADR-0005). The harness expects each to fail, and fails if one
starts passing.
