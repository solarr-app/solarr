/** `GET /api/v1/media-kinds` as a host with all three bundled media types answers it. */
export const mediaKinds = [
  { acquisition_enabled: true, id: 'movie', presentation_kind: 'movie', quality_domain: 'video' },
  { acquisition_enabled: true, id: 'tv', presentation_kind: 'series', quality_domain: 'video' },
  {
    acquisition_enabled: false,
    id: 'audiobook',
    presentation_kind: 'audiobook',
    quality_domain: 'audiobook',
  },
]
