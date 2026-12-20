import { useQuery } from '@tanstack/react-query'

import { qualityDefinitionsQuery } from '../api/queries'

/**
 * A quality by the name its definition has, as every page says it: the host's
 * rows carry the id, and `bluray-1080p` beside `Bluray-1080p` reads as two.
 */
export function useQualityName(): (quality: string) => string {
  const definitions = useQuery(qualityDefinitionsQuery()).data
  return (quality) => definitions?.find((definition) => definition.id === quality)?.name ?? quality
}
