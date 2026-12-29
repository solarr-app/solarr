### Added

- Audiobooks are a beta and are off until you switch them on under Settings, General (**Audiobooks (beta)**, or `solarr media-kind enable audiobook`). On, monitored books are searched for, downloaded, imported and upgraded automatically; unmonitor a book to stop that for it. Switching off hides them, finishes a download already sent and deletes nothing.
- A finished audiobook download is checked before it is placed: no gap in its chapters, any stated track count met, one book, and the recording's length, language and ASIN. It replaces present files only when ffprobe could read all of it and its length can be compared: with the recording's runtime, or else with the files you have. A download with a symbolic link among its audio files is held. A release that turned out to be of another quality than its name is not fetched again automatically while the book has a file.
- Indexers have an **Audiobook categories** setting (blank means `3030`, `none` means never). An indexer synced from Prowlarr searches no audiobooks until you set it, and a search says so when no indexer searches for them.
- `/api/v1/media-kinds` reports whether each kind is `enabled`, and switches an optional one.
- Indexer plugins can decline a media kind (`KindScopedIndexer`) and mark a setting as belonging to one (`ConfigField.media_kind`).

### Changed

- The default audiobook quality profile now allows an unknown quality, ranked lowest.
- A Sonarr or Radarr client can now remove only downloads its own queue lists. Remove a download whose title is gone from the library in Solarr itself.
