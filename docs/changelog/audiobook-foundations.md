### Added

- Indexer plugins can now populate `Release.categories` with Newznab/Torznab category IDs so RSS sync routes releases to matching media domains.

### Changed

- Custom formats now store explicit `media_kinds` rather than treating an empty list as every kind. Existing unrestricted formats are migrated to `movie` and `tv` so future media types do not inherit video-only rules.
