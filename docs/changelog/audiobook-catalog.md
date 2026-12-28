### Added

- Native API responses now expose `domain` on quality profiles and definitions (returning definitions across all registered domains), `presentation_kind`, `quality_domain`, and `acquisition_enabled` on `/api/v1/media-kinds`, and `authors`, `narrators`, and `abridged` on metadata search candidates.
- A metadata search that names no media kind answers with audiobooks as well as movies and series. A host set up before audiobooks has no source for them until Audible is added under Settings, Metadata sources. The answer names the kinds it `searched`, and `solarr metadata search` does not fail for a missing source when another kind was searched.
- Quality profile creation and updates accept `domain` (defaulting to `video` on create and preserving the stored domain on update, while refusing domain changes and the reserved `default-audiobook` key, or `default` for a domain other than `video`, with HTTP 422), and the CLI exposes `--domain` on `solarr quality-profile add` and `update` for both HTTP and offline `--database` commands.
- The `audiobook` media type is now registered on the host for library management and resolution while keeping automatic acquisition disabled.

### Fixed

- Custom format default scopes and restriction badges in Settings now evaluate against video-domain media kinds (`movie`, `tv`) instead of treating newly registered audiobook support as part of the default video scope.
- The custom format import's choice for all media kinds now reads "Movies and series", which is what it imports for.
