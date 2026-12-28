import { useQuery } from '@tanstack/react-query'

import { mediaKindsQuery } from '../api/queries'
import type { MediaKindRow, QualityProfileRow } from '../api/reads'

/**
 * Whether the host searches for an owner's titles at all.
 *
 * True until the host says otherwise: it refuses such a search itself, so the
 * worst an unread list costs is a button that says why.
 */
export function useAcquisition(): (owner: string) => boolean {
  const kinds = useQuery(mediaKindsQuery()).data
  return (owner) => kinds?.find((kind) => kind.id === owner)?.acquisitionEnabled ?? true
}

/** The profiles that grade a quality domain; all of them while the domain is not known. */
export function profilesFor(
  profiles: readonly QualityProfileRow[],
  domain: string | undefined,
): readonly QualityProfileRow[] {
  return domain === undefined ? profiles : profiles.filter((profile) => profile.domain === domain)
}

export function domainOfOwner(
  kinds: readonly MediaKindRow[] | undefined,
  owner: string,
): string | undefined {
  return kinds?.find((kind) => kind.id === owner)?.qualityDomain
}
