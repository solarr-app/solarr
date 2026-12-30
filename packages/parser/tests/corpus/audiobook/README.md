# Audiobook release names

Language-neutral cases for `solarr_parser.audiobook_parser`. They are Solarr's own; the
directories beside this one are extracted from upstream.

Every file has the same top level:

| Key | Meaning |
| --- | --- |
| `source` | Where the cases come from. |
| `check` | Which of the contracts below every case in the file states. |
| `groups` | Groups by name, each with a `note` saying what its `cases` show. |

A key that a case leaves out states nothing.

## `check: release_name`

What the release name `name` states.

| Key | Expected |
| --- | --- |
| `reads` | Whether the name has an audiobook reading. False for a film, an episode or an e-book. |
| `formats` | The audio formats in small letters, in the order written. |
| `bitrates` | The bitrates in kbit/s, in the order written. |
| `languages` | The languages, by the parser's names for them. |
| `revision` | 2 for a proper or repack, else 1. |
| `abridged` | True, false, or null when the name does not say or says both. |
| `narrators` | The people a credit names, in order. |
| `year`, `group`, `asin`, `isbn` | The value, or null. |
| `runtimeMinutes` | The running time, or null. |
| `runtimeRounding` | How many minutes the real one may be off. |
| `unexplained` | The words no rule explains, folded and joined by spaces: title, author and what is unknown. |

## `check: words`

How `text` is split into words.

| Key | Expected |
| --- | --- |
| `words` | The folded words. |
| `initials` | Those of them written as initials. |
| `written` | The words as written. |
| `gaps` | What stands before each word, back to the word before it. |

## `check: identifiers`

The `asin` and `isbn` that `text` states, or null.
