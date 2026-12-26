### Changed

- Compatibility lookups for movies and series already in the library (`tmdb:<id>` and
  `tvdb:<id>`) now answer from stored metadata instead of asking TMDB, TheTVDB or TVmaze
  again.
- Simultaneous metadata searches or lookups for the same question now share a single
  outbound request.
