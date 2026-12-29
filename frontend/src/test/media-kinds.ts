/** `GET /api/v1/media-kinds` as a host with all three bundled media types answers it. */
export const mediaKinds = [
  { acquisition_enabled: true, id: 'movie', presentation_kind: 'movie', quality_domain: 'video' },
  { acquisition_enabled: true, id: 'tv', presentation_kind: 'series', quality_domain: 'video' },
  {
    acquisition_enabled: true,
    id: 'audiobook',
    presentation_kind: 'audiobook',
    quality_domain: 'audiobook',
  },
]

/** The same answer from a host that does not search for audiobooks. */
export const mediaKindsWithoutAudiobookSearch = mediaKinds.map((kind) =>
  kind.id === 'audiobook' ? { ...kind, acquisition_enabled: false } : kind,
)
