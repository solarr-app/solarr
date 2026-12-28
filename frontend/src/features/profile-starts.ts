import type { QualityDefinitionRow, QualityProfileRow } from '../api/reads'
import type { MessageKey } from '../i18n/message-manifest'

/**
 * Ready-made terms a new profile can begin from.
 *
 * The names, web releases ranked equal and upgrades left off are the defaults
 * Sonarr and Radarr install. Remuxes are in *Any* only: at several times the
 * size, a profile should not prefer them until someone asks.
 */
export type ProfileStart = { id: string; label: MessageKey; groups: readonly (readonly string[])[] }

const sd = [
  ['sdtv'],
  ['dvd'],
  ['webdl-480p', 'webrip-480p'],
  ['bluray-480p'],
  ['bluray-576p'],
] as const
const hd720 = [['hdtv-720p'], ['webdl-720p', 'webrip-720p'], ['bluray-720p']] as const
const hd1080 = [['hdtv-1080p'], ['webdl-1080p', 'webrip-1080p'], ['bluray-1080p']] as const
const uhd = [['hdtv-2160p'], ['webdl-2160p', 'webrip-2160p'], ['bluray-2160p']] as const

/** Worst to best inside each, as the host stores a profile. */
export const profileStarts: readonly ProfileStart[] = [
  { groups: hd1080, id: 'hd-1080p', label: 'profiles.start.hd1080' },
  { groups: [...hd720, ...hd1080], id: 'hd-720p-1080p', label: 'profiles.start.hd' },
  { groups: uhd, id: 'ultra-hd', label: 'profiles.start.uhd' },
  {
    groups: [...sd, ...hd720, ...hd1080, ['bluray-1080p-remux'], ...uhd, ['bluray-2160p-remux']],
    id: 'any',
    label: 'profiles.start.any',
  },
]

/** A starting point as editor terms, with only qualities this host knows. */
export function startTerms(
  start: ProfileStart,
  name: string,
  definitions: readonly QualityDefinitionRow[],
): QualityProfileRow {
  const known = new Set(definitions.map((definition) => definition.id))
  const groups = start.groups
    .map((group) => group.filter((id) => known.has(id)))
    .filter((group) => group.length > 0)
  return {
    cutoff: groups.at(-1)?.[0] ?? null,
    cutoffFormatScore: 0,
    domain: 'video',
    formatScores: {},
    groups,
    key: '',
    language: null,
    minFormatScore: 0,
    minUpgradeFormatScore: 1,
    name,
    upgradeAllowed: false,
  }
}
