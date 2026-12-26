### Added

- TheTVDB works without an API key of your own, using a key Solarr ships, so anime
  gets its absolute episode numbers with no account. Your own key replaces it. A new
  Solarr starts with TheTVDB beside TMDB and TVmaze. An existing one gains nothing by
  itself: add TheTVDB under **Settings → Metadata sources** and leave the key empty.

### Changed

- Search on the **Add** page offers a title once when two metadata sources list it
  with the same name and year: the one in your library, or else the one from the
  source that answers first. TheTVDB's results
  put the title you typed before its loose matches.
- When TheTVDB refuses or limits a request, the message says whether Solarr's shared
  access or your own key was turned away, and what to do.
- A script that adds a metadata source keyed `tvdb` to a new Solarr now gets a
  conflict, because it is already there. Update or remove it instead.

### Fixed

- Adding a title while its metadata source fails now says why, instead of answering
  with an internal server error. So do series and movie lookups and adds from apps
  that use the Sonarr or Radarr API.
