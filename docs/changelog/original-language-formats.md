### Fixed

- A release that names no language now counts as being in its title's original
  language, as in Sonarr and Radarr. Custom formats with a language condition, such
  as TRaSH's *Anime Dual Audio*, match it, and so does a profile's required
  language. Films use this at once; a series does after its next metadata refresh,
  which happens within 30 days or when you refresh it yourself.

### Added

- The custom format test finds the title a release name belongs to and shows when
  it used that title's original language.
