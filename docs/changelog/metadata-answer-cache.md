### Changed

- Solarr asks TMDB, TheTVDB and TVmaze less often. A search repeated within 5 minutes,
  or a title looked up by an app and then added, is answered from memory. Refreshing a
  title still fetches it anew.

### Fixed

- After you add, change or remove a metadata source, a search you already made is asked
  again instead of showing what the previous sources found.
