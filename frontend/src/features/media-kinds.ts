import { useQuery, type UseQueryOptions } from '@tanstack/react-query'

import {
  allMediaKindsQuery,
  mediaKindsQuery,
  qualityDefinitionsQuery,
  qualityProfilesQuery,
} from '../api/queries'
import type { MediaKindRow, QualityDefinitionRow, QualityProfileRow } from '../api/reads'
import type { JsonSchema } from '../ui/schema-form'

/**
 * Whether the host searches for an owner's titles at all.
 *
 * True until the host says otherwise: it refuses such a search itself, so the
 * worst an unread list costs is a button that says why. A kind that is not in
 * the answer is off.
 */
export function useAcquisition(): (owner: string) => boolean {
  const kinds = useQuery(mediaKindsQuery()).data
  return (owner) =>
    kinds === undefined || (kinds.find((kind) => kind.id === owner)?.acquisitionEnabled ?? false)
}

/** The profiles that grade a quality domain; all of them while the domain is not known. */
export function profilesFor(
  profiles: readonly QualityProfileRow[],
  domain: string | undefined,
): readonly QualityProfileRow[] {
  return domain === undefined ? profiles : profiles.filter((profile) => profile.domain === domain)
}

/** The quality domain an owner's titles are graded in, also while its kind is off. */
export function useDomainOfOwner(): (owner: string) => string | undefined {
  const kinds = useQuery(allMediaKindsQuery()).data
  return (owner) => kinds?.find((kind) => kind.id === owner)?.qualityDomain
}

/** What the host has switched off. Nothing, where it could not say. */
type OffKinds = {
  /** Not answered yet, so nothing is known to be on either. */
  isPending: boolean
  owners: ReadonlySet<string>
  presentationKinds: ReadonlySet<string>
  /** Quality domains none of whose kinds is on. */
  domains: ReadonlySet<string>
}

export function useOffKinds(enabled = true): OffKinds {
  const query = useQuery({ ...allMediaKindsQuery(), enabled })
  const kinds: readonly MediaKindRow[] = query.data ?? []
  const off = kinds.filter((kind) => !kind.enabled)
  const graded = new Set(kinds.filter((kind) => kind.enabled).map((kind) => kind.qualityDomain))
  return {
    domains: new Set(off.map((kind) => kind.qualityDomain).filter((domain) => !graded.has(domain))),
    isPending: query.isPending,
    owners: new Set(off.map((kind) => kind.id)),
    presentationKinds: new Set(off.map((kind) => kind.presentationKind)),
  }
}

/**
 * A page's question without a kind filter the host has switched off: one from
 * a link or remembered then asks about every kind.
 */
export function useShownSearch<Search extends { kind: string | undefined }>(
  search: Search,
): Search {
  const off = useOffKinds()
  return search.kind !== undefined && off.presentationKinds.has(search.kind)
    ? { ...search, kind: undefined }
    : search
}

/**
 * Rows of quality domains that are on. The cache keeps the rest, so nothing
 * is lost to a save. Waits for the kinds, so no hidden row shows first.
 */
function useShownRows<Row extends { domain: string }, Key extends readonly unknown[]>(
  options: UseQueryOptions<readonly Row[], Error, readonly Row[], Key>,
  enabled: boolean,
) {
  const off = useOffKinds(enabled)
  const query = useQuery({ ...options, enabled })
  return {
    data: off.isPending ? undefined : query.data?.filter((row) => !off.domains.has(row.domain)),
    error: query.error,
    isPending: query.isPending || off.isPending,
    refetch: query.refetch,
  }
}

export function useShownProfiles(enabled = true) {
  return useShownRows<QualityProfileRow, readonly ['quality-profiles']>(
    qualityProfilesQuery(),
    enabled,
  )
}

export function useShownDefinitions() {
  return useShownRows<QualityDefinitionRow, readonly ['quality-definitions']>(
    qualityDefinitionsQuery(),
    true,
  )
}

/**
 * A configuration schema without the fields of kinds that are off, for drawing
 * only: their stored values stay in the form's value and are sent back.
 */
export function useShownSchema(schema: JsonSchema): JsonSchema {
  const off = useOffKinds()
  const properties = schema['properties']
  if (typeof properties !== 'object' || properties === null) return schema
  const shown = Object.entries(properties as Readonly<Record<string, JsonSchema>>).filter(
    ([, property]) => {
      const kind = property['media_kind']
      return typeof kind !== 'string' || !(off.isPending || off.owners.has(kind))
    },
  )
  return { ...schema, properties: Object.fromEntries(shown) }
}
