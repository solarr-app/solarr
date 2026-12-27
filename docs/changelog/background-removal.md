### Added

- Library removals run in the background on the host. `/api/v1/library-removals` starts
  and follows them, and `solarr removal start`, `show` and `list` do the same from the
  command line.

### Changed

- Searching a selection in Wanted clears it once the searches start. Only titles whose
  search was refused stay selected.

### Fixed

- Removing large series with their files no longer times out. The removal continues on the
  host while its progress follows you from page to page.
- The rest of Solarr stays responsive while a title's files are deleted.
- Selections in the library and in Downloads clear as soon as a removal starts, so you can
  select more titles and act on them while it runs.
