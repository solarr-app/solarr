### Fixed

- Preserve container-level `LANGUAGE` tags when probing audio files and fall back to them (normalized to ISO 639-2) when an audio-only file's stream language is unset or `und`, so library media info, `{MediaInfo AudioLanguages}` naming tokens, and audiobook language verification recognize the book's language.
