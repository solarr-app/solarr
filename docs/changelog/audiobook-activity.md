### Added

- Audiobook imports and upgrades are announced to notifiers that support audiobooks, the bundled webhook among them.
- The webhook has a third payload format, **Solarr**, which is the same for every media kind. The Sonarr and Radarr formats send nothing for a book.
- With audiobooks on, connect Audiobookshelf under Settings, Media servers, with an administrator's API key, and Cleanup shows books nobody has listened to. Solarr only reads from it. See [Set up your library](docs/setup.md#audiobookshelf).
- Cleanup has an **Audiobooks** filter while audiobooks are on.
- Media-server plugins name the media kinds their history covers, and report books as `audiobook` targets. Cleanup reviews films and series with one that names none.
