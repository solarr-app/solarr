import { useQuery, type UseQueryOptions } from '@tanstack/react-query'

import {
  allMediaKindsQuery,
  customFormatsQuery,
  mediaKindsQuery,
  qualityDefinitionsQuery,
  qualityProfilesQuery,
} from '../api/queries'
import type {
  CustomFormatRow,
  MediaKindRow,
  PluginManifestRow,
  QualityDefinitionRow,
  QualityProfileRow,
} from '../api/reads'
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
  /** Never answered, so nothing is known to be on either. */
  isPending: boolean
  owners: ReadonlySet<string>
  presentationKinds: ReadonlySet<string>
  /** Every kind the host knows, on or off. */
  knownPresentationKinds: ReadonlySet<string>
  /** Quality domains none of whose kinds is on. */
  domains: ReadonlySet<string>
  /** Quality domains the kinds that are on grade in. */
  shownDomains: ReadonlySet<string>
}

export function useOffKinds(enabled = true): OffKinds {
  const query = useQuery({ ...allMediaKindsQuery(), enabled })
  const kinds: readonly MediaKindRow[] = query.data ?? []
  const off = kinds.filter((kind) => !kind.enabled)
  const graded = new Set(kinds.filter((kind) => kind.enabled).map((kind) => kind.qualityDomain))
  return {
    domains: new Set(off.map((kind) => kind.qualityDomain).filter((domain) => !graded.has(domain))),
    // Not `isPending`: a failed read is pending again whenever another reader
    // mounts, and what waits here would unmount that reader, without end.
    isPending: !query.isFetched,
    owners: new Set(off.map((kind) => kind.id)),
    shownDomains: graded,
    presentationKinds: new Set(off.map((kind) => kind.presentationKind)),
    knownPresentationKinds: new Set(kinds.map((kind) => kind.presentationKind)),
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
 * The rows that nothing switched off hides. The cache keeps the rest, so
 * nothing is lost to a save, and `all` has them. Waits for the kinds, so no
 * hidden row shows first.
 */
function useShownRows<Row, Key extends readonly unknown[]>(
  options: UseQueryOptions<readonly Row[], Error, readonly Row[], Key>,
  isHidden: (row: Row, off: OffKinds) => boolean,
  enabled = true,
) {
  const off = useOffKinds(enabled)
  const query = useQuery({ ...options, enabled })
  return {
    all: query.data,
    data: off.isPending ? undefined : query.data?.filter((row) => !isHidden(row, off)),
    error: query.error,
    isPending: query.isPending || off.isPending,
    off,
    refetch: query.refetch,
  }
}

const ofHiddenDomain = (row: { domain: string }, off: OffKinds) => off.domains.has(row.domain)

export function useShownProfiles(enabled = true) {
  return useShownRows<QualityProfileRow, readonly ['quality-profiles']>(
    qualityProfilesQuery(),
    ofHiddenDomain,
    enabled,
  )
}

export function useShownDefinitions() {
  return useShownRows<QualityDefinitionRow, readonly ['quality-definitions']>(
    qualityDefinitionsQuery(),
    ofHiddenDomain,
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

/** Whether a format judges only kinds that are off, and so is not shown. */
export function isHiddenFormat(format: CustomFormatRow, off: ReadonlySet<string>): boolean {
  return format.mediaKinds.length > 0 && format.mediaKinds.every((kind) => off.has(kind))
}

/**
 * The custom formats to show. `all` is every stored one, for what must still
 * see a hidden format: a name already taken, and what an import would meet.
 */
export function useShownFormats() {
  const rows = useShownRows<CustomFormatRow, readonly ['custom-formats']>(
    customFormatsQuery(),
    (format, off) => isHiddenFormat(format, off.owners),
  )
  const hidden = rows.all?.filter((format) => isHiddenFormat(format, rows.off.owners)) ?? []
  return { ...rows, hiddenKeys: new Set(hidden.map((format) => format.key)) }
}

/**
 * The plugins a new instance can be of: all but those whose capabilities name
 * media kinds and only ones that are off. A capability that names no kind says
 * nothing, so a plugin without any is offered.
 */
export function useOfferedPlugins(
  plugins: readonly PluginManifestRow[] | undefined,
): readonly PluginManifestRow[] | undefined {
  const off = useOffKinds()
  if (off.isPending) return undefined
  return plugins?.filter((plugin) => {
    const kinds = plugin.capabilities.filter((name) => off.knownPresentationKinds.has(name))
    return kinds.length === 0 || kinds.some((name) => !off.presentationKinds.has(name))
  })
}
