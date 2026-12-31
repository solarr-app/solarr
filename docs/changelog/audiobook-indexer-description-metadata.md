### Added

- Audiobook indexer descriptions now extract explicitly labeled running times, abridged/unabridged flags, ASINs (including Audible URLs), and expanded narrator credits (`Narrator(s):`, `Performed by:`, `Reader:`, plus BBCode-formatted fields), letting Solarr reject wrong-length or wrong-edition recordings before downloading.
- Audiobook release-name parsing now recognizes punctuated `Reader:` narrator labels alongside `Narrator:` and `Narr.`.
