import type { ItemGroupRow } from '../api/reads'
import type { StatusTone } from '../ui/status'
import type { MessageKey } from './catalog'
import type { Translate } from './i18n-context'
import { formattingLocale, type LocaleTag } from './locales'

/**
 * Words the host owns, translated where we know them.
 *
 * A media kind and an acquisition state are the host's vocabulary: it says
 * `series` and `grabbed`, and a plugin could one day say something we have
 * never seen. So the client translates the words it knows and shows the host's
 * own word for the rest, rather than hiding an unknown value behind "other" —
 * which would tell a reader nothing and hide a real integration gap.
 */
const kindKeys: Readonly<Record<string, MessageKey>> = {
  audiobook: 'kind.audiobook',
  movie: 'kind.movie',
  series: 'kind.series',
}

/** The same kinds in the plural, inside a sentence. */
const kindPluralKeys: Readonly<Record<string, MessageKey>> = {
  audiobook: 'kind.audiobook.plural',
  movie: 'kind.movie.plural',
  series: 'kind.series.plural',
}

/** Media kinds as the host lists them (`GET /api/v1/media-kinds`): owners, not item kinds. */
const mediaKindKeys: Readonly<Record<string, MessageKey>> = {
  audiobook: 'mediaKind.audiobook',
  movie: 'mediaKind.movie',
  tv: 'mediaKind.tv',
}

/** The families of qualities profiles are built from. A quality domain is not a media kind. */
const qualityDomainKeys: Readonly<Record<string, MessageKey>> = {
  audiobook: 'qualityDomain.audiobook',
  video: 'qualityDomain.video',
}

const domainProfilesTitleKeys: Readonly<Record<string, MessageKey>> = {
  audiobook: 'profiles.domain.audiobook',
  video: 'profiles.domain.video',
}

const domainFormatsTitleKeys: Readonly<Record<string, MessageKey>> = {
  audiobook: 'formats.domain.audiobook',
  video: 'formats.domain.video',
}

/** What Add says is needed where a kind has no profile of its own to offer. */
const profileNeededKeys: Readonly<Record<string, MessageKey>> = {
  audiobook: 'add.unconfigured.description.profile.audiobook',
}

const stateKeys: Readonly<Record<string, MessageKey>> = {
  failed: 'state.failed',
  grabbed: 'state.grabbed',
  imported: 'state.imported',
}

const stateTones: Readonly<Record<string, StatusTone>> = {
  failed: 'critical',
  grabbed: 'active',
  imported: 'ok',
}

/**
 * How an item group's kind is worded, where the client knows the kind.
 *
 * A numbered division reads as its number in the reader's language; one with
 * no number reads as itself. Both fall back to the host's own heading, so a
 * media type can introduce a division nobody has translated yet without its
 * items losing the section they belong to.
 */
const groupKeys: Readonly<Record<string, MessageKey>> = {
  season: 'group.season',
  specials: 'group.specials',
}

/**
 * The configuration field names the bundled plugins declare. A field name is
 * the plugin's word, but `base_url` is an identifier, not a label; one the
 * client has not seen reads as its own words (`webhook_url` is "Webhook URL"),
 * so a third-party plugin's field stays recognizable in logs and errors.
 */
const fieldKeys: Readonly<Record<string, MessageKey>> = {
  api_key: 'providers.field.label.apiKey',
  api_path: 'providers.field.label.apiPath',
  api_token: 'providers.field.label.apiToken',
  base_url: 'providers.field.label.baseUrl',
  category: 'providers.field.label.category',
  header: 'providers.field.label.header',
  image_base_url: 'providers.field.label.imageBaseUrl',
  minimum_seeders: 'providers.field.label.minimumSeeders',
  password: 'providers.field.label.password',
  pin: 'providers.field.label.pin',
  secret: 'providers.field.label.secret',
  surface: 'providers.field.label.surface',
  timeout: 'providers.field.label.timeout',
  url: 'providers.field.label.url',
  username: 'providers.field.label.username',
}

/**
 * A language as a release name states it, `portuguese-brazil` as *Portuguese
 * (Brazil)*. The host's words are English names, which is what releases use.
 */
export function languageLabel(language: string): string {
  const [name = '', ...variant] = language
    .split('-')
    .map((word) => word.slice(0, 1).toUpperCase() + word.slice(1))
  return variant.length === 0 ? name : `${name} (${variant.join(' ')})`
}

/** The ISO 639-2 codes a container may state that `Intl` knows only by the other one. */
const bibliographicCodes: Readonly<Record<string, string>> = {
  alb: 'sq',
  arm: 'hy',
  baq: 'eu',
  bur: 'my',
  chi: 'zh',
  cze: 'cs',
  dut: 'nl',
  fre: 'fr',
  geo: 'ka',
  ger: 'de',
  gre: 'el',
  ice: 'is',
  mac: 'mk',
  mao: 'mi',
  may: 'ms',
  per: 'fa',
  rum: 'ro',
  slo: 'sk',
  tib: 'bo',
  wel: 'cy',
}

/** The language of a file's track: its code, `jpn`, as the reader's *Japanese*. */
export function trackLanguage(locale: LocaleTag, code: string): string {
  const known = bibliographicCodes[code.toLowerCase()] ?? code
  try {
    const names = new Intl.DisplayNames([formattingLocale(locale)], { type: 'language' })
    return names.of(known) ?? code
  } catch {
    // Not a language tag at all: the file's own word.
    return code
  }
}

const acronyms: ReadonlySet<string> = new Set(['api', 'id', 'ip', 'url'])

/**
 * The compatibility surface that synced an instance, from its provenance
 * (`sonarr:1`: surface and the client's remote id). Prowlarr syncs one copy of
 * an indexer per application, so two rows can share a name; this tells them
 * apart. A surface the client has not seen reads as the host's own word.
 */
const provenanceKeys: Readonly<Record<string, MessageKey>> = {
  radarr: 'providers.provenance.radarr',
  readarr: 'providers.provenance.readarr',
  sonarr: 'providers.provenance.sonarr',
}

export function provenanceLabel(t: Translate, provenance: string | null): string | null {
  if (provenance === null || provenance.trim().length === 0) return null
  const surface = provenance.split(':', 1)[0] ?? provenance
  const key = provenanceKeys[surface]
  return key === undefined ? provenance : t(key)
}

export function fieldLabel(t: Translate, name: string): string {
  const key = fieldKeys[name]
  if (key !== undefined) return t(key)
  const words = name
    .replace(/([a-z0-9])([A-Z])/g, '$1 $2')
    .split(/[\s_-]+/)
    .filter((word) => word.length > 0)
    .map((word) => word.toLowerCase())
    .map((word) => (acronyms.has(word) ? word.toUpperCase() : word))
  if (words.length === 0) return name
  const [first = '', ...rest] = words
  return [first.charAt(0).toUpperCase() + first.slice(1), ...rest].join(' ')
}

/**
 * A movie's release stages, as the host names them (ADR-0060). A stage this
 * client has not seen reads as the host's own word.
 */
const stageKeys: Readonly<Record<string, MessageKey>> = {
  announced: 'availability.stage.announced',
  in_cinemas: 'availability.stage.inCinemas',
  released: 'availability.stage.released',
}

export function stageLabel(t: Translate, stage: string): string {
  const key = stageKeys[stage]
  return key === undefined ? stage : t(key)
}

/** The stages a new movie can wait for, in the host's order; Radarr defaults to released. */
export const movieStages = ['announced', 'in_cinemas', 'released'] as const

/** How a series is numbered, in the host's words and order (ADR-0098). */
const numberingKeys = {
  standard: 'numbering.standard',
  daily: 'numbering.daily',
  anime: 'numbering.anime',
} as const satisfies Readonly<Record<string, MessageKey>>

export const seriesNumberings: readonly string[] = Object.keys(numberingKeys)

export function numberingLabel(t: Translate, numbering: string): string {
  const key = (numberingKeys as Readonly<Record<string, MessageKey>>)[numbering]
  return key === undefined ? numbering : t(key)
}

/** Which episodes a new series is watched for, in the host's words. */
const episodeChoiceKeys = {
  all: 'add.monitor.all',
  future: 'add.monitor.future',
  recent: 'add.monitor.recent',
  first_season: 'add.monitor.firstSeason',
  latest_season: 'add.monitor.latestSeason',
  pilot: 'add.monitor.pilot',
} as const satisfies Readonly<Record<string, MessageKey>>

export type EpisodeChoice = keyof typeof episodeChoiceKeys

export const episodeChoices = Object.keys(episodeChoiceKeys) as readonly EpisodeChoice[]

export function episodeChoiceLabel(t: Translate, choice: EpisodeChoice): string {
  return t(episodeChoiceKeys[choice])
}

/** The catalogues a rating comes from, as they write their own names. */
const sourceNames: Readonly<Record<string, string>> = {
  audible: 'Audible',
  imdb: 'IMDb',
  metacritic: 'Metacritic',
  rottentomatoes: 'Rotten Tomatoes',
  tmdb: 'TMDB',
  trakt: 'Trakt',
  tvdb: 'TheTVDB',
  tvmaze: 'TVmaze',
}

/** A name, never translated; one this build has not met is shown as the host sent it. */
export function sourceName(source: string): string {
  return sourceNames[source.toLowerCase()] ?? source
}

export function kindPlural(t: Translate, kind: string): string {
  const key = kindPluralKeys[kind]
  return key === undefined ? kind : t(key)
}

export function kindLabel(t: Translate, kind: string): string {
  const key = kindKeys[kind]
  return key === undefined ? kind : t(key)
}

/** A media kind's name; a kind a later module adds reads as its id until it has one. */
export function mediaKindLabel(t: Translate, kind: string): string {
  const key = mediaKindKeys[kind]
  return key === undefined ? kind : t(key)
}

/** Words for switching an optional kind; a kind without its own is named by `mediaKindLabel`. */
const optionalKindKeys: Readonly<Record<string, { label: MessageKey; hint: MessageKey }>> = {
  audiobook: { hint: 'mediaKind.audiobook.hint', label: 'mediaKind.audiobook.optional' },
}

export function optionalKindLabel(t: Translate, kind: string): string {
  const keys = optionalKindKeys[kind]
  return keys === undefined ? mediaKindLabel(t, kind) : t(keys.label)
}

export function optionalKindHint(t: Translate, kind: string): string {
  return t(optionalKindKeys[kind]?.hint ?? 'mediaKind.optional.hint')
}

export function qualityDomainLabel(t: Translate, domain: string): string {
  const key = qualityDomainKeys[domain]
  return key === undefined ? domain : t(key)
}

export function domainProfilesTitle(t: Translate, domain: string): string {
  const key = domainProfilesTitleKeys[domain]
  return key === undefined
    ? t('profiles.domain.title', { domain: qualityDomainLabel(t, domain) })
    : t(key)
}

export function domainFormatsTitle(t: Translate, domain: string): string {
  const key = domainFormatsTitleKeys[domain]
  return key === undefined
    ? t('formats.domain.title', { domain: qualityDomainLabel(t, domain) })
    : t(key)
}

export function profileNeededLabel(t: Translate, kind: string): string {
  return t(profileNeededKeys[kind] ?? 'add.unconfigured.description.profile')
}

export function groupLabel(t: Translate, group: ItemGroupRow): string {
  const key = groupKeys[group.kind]
  if (key === undefined) return group.label
  return group.number === null ? t(key) : t(key, { number: group.number })
}

export function stateLabel(t: Translate, state: string): string {
  const key = stateKeys[state]
  return key === undefined ? state : t(key)
}

export function stateTone(state: string): StatusTone {
  return stateTones[state] ?? 'idle'
}

/** The acquisition states the queue and history can be filtered by. */
export const knownStates = ['grabbed', 'imported', 'failed'] as const
