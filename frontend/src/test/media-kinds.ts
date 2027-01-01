const defaultVideoViews = {
  list_facts: ['files', 'missing'],
  poster_facts: [],
  table_columns: ['year', 'items', 'files', 'missing', 'monitored'],
}

/** `GET /api/v1/media-kinds` as a host with all three bundled media types answers it, audiobooks on. */
export const mediaKinds = [
  {
    acquisition_enabled: true,
    cover_aspect: 'poster',
    default_library_views: defaultVideoViews,
    enabled: true,
    id: 'movie',
    optional: false,
    presentation_kind: 'movie',
    quality_domain: 'video',
  },
  {
    acquisition_enabled: true,
    cover_aspect: 'poster',
    default_library_views: defaultVideoViews,
    enabled: true,
    id: 'tv',
    optional: false,
    presentation_kind: 'series',
    quality_domain: 'video',
  },
  {
    acquisition_enabled: true,
    cover_aspect: 'square',
    default_library_views: {
      list_facts: ['author', 'narrator', 'runtime', 'files', 'missing'],
      poster_facts: ['author', 'narrator', 'runtime'],
      table_columns: ['author', 'narrator', 'runtime', 'year', 'files', 'monitored'],
    },
    enabled: true,
    id: 'audiobook',
    optional: true,
    presentation_kind: 'audiobook',
    quality_domain: 'audiobook',
  },
]

/** The same answer from a host that does not search for audiobooks. */
export const mediaKindsWithoutAudiobookSearch = mediaKinds.map((kind) =>
  kind.id === 'audiobook' ? { ...kind, acquisition_enabled: false } : kind,
)

/** The answer of a host with audiobooks switched off, as a new one has them. */
export const mediaKindsWithoutAudiobooks = mediaKinds.map((kind) =>
  kind.id === 'audiobook' ? { ...kind, acquisition_enabled: false, enabled: false } : kind,
)
