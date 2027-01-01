import type { DiscoveryFeed } from '../api/reads'
import type { LibrarySortValue } from '../features/filters'
import type { LibraryLink, WantedLink } from './remembered'
import { BUILT_IN_AGENDA_DAYS, localIsoDate, type AgendaDays, type CalendarView } from './search'

/**
 * The shape of each read route's URL state, and the value that means "no
 * question asked yet".
 *
 * The types and their defaults live outside the route modules so that a link
 * from one page to another can state the destination's search parameters
 * without importing that page — a link is navigation, not a dependency on the
 * other screen's component tree.
 */
export type LibrarySearch = {
  tagIds?: readonly number[]
  kind: string | undefined
  query: string | undefined
  monitored: boolean | undefined
  missingOnly?: boolean
  cutoffUnmet?: boolean
  /** Titles whose metadata suggests another numbering; a review, so never remembered. */
  numberingSuggested?: boolean | undefined
  sort: LibrarySortValue
  descending: boolean
  /**
   * How the page is drawn. Optional so that a link stating only a question —
   * "the unmonitored series" — still opens on the layout the reader last
   * chose, else the built-in one (ADR-0068).
   */
  view?: LibraryView | undefined
  /**
   * Table columns a link puts away, overriding the account's saved columns for
   * this visit without changing them (as `view` does for the layout).
   * `'none'` is a value — every saved column shown — not an absence.
   */
  hidden?: string | undefined
}

/** How the library draws one page: as rows, as a table, or as cover art. */
export const libraryViews = ['list', 'table', 'poster'] as const

export type LibraryView = (typeof libraryViews)[number]

/** The put-away columns a `hidden` parameter names. */
export function hiddenLibraryColumns(value: string | undefined): readonly string[] {
  if (value === undefined || value === 'none') return []
  return value.split(',').filter((one) => one.length > 0)
}

/**
 * The half of the library's URL state the host actually answers.
 *
 * The layout and the put-away columns are the
 * reader's, not the host's: folding them into the read's cache key would make
 * switching to the poster view a refetch of a page the client already holds.
 */
export function libraryHostFilters(search: LibrarySearch): {
  tagIds: readonly number[]
  kind: string | undefined
  query: string | undefined
  monitored: boolean | undefined
  missingOnly: boolean
  cutoffUnmet: boolean
  numberingSuggested: boolean
  sort: LibrarySortValue
  descending: boolean
} {
  return {
    tagIds: search.tagIds ?? [],
    descending: search.descending,
    kind: search.kind,
    monitored: search.monitored,
    missingOnly: search.missingOnly ?? false,
    cutoffUnmet: search.cutoffUnmet ?? false,
    numberingSuggested: search.numberingSuggested ?? false,
    query: search.query,
    sort: search.sort,
  }
}

/**
 * A link to the library that asks nothing: it opens on what the reader
 * remembers (ADR-0068), so it states no sort, filter or layout.
 */
export const librarySearchDefaults: LibraryLink = {
  tagIds: [],
  query: undefined,
}

/** The wanted view's question: which kinds, and no file at all or one below its cutoff. */
export type WantedSearch = {
  cutoffUnmet: boolean
  kind: string | undefined
  missingOnly: boolean
  page: number
}

export const wantedSearchDefaults: WantedLink = {
  kind: undefined,
  page: 1,
}

export const cleanupPresets = ['all', 'movies', 'series', 'anime', 'audiobooks'] as const
export type CleanupPreset = (typeof cleanupPresets)[number]

export const cleanupStatuses = [
  'candidate',
  'all',
  'excluded',
  'protected',
  'watched',
  'young',
  'unknown',
  'unmatched',
  'ambiguous',
  'stale',
  'unavailable',
] as const
export type CleanupStatus = (typeof cleanupStatuses)[number]

export const cleanupSorts = ['title', 'age', 'size'] as const
export type CleanupSort = (typeof cleanupSorts)[number]
export type CleanupDirection = 'asc' | 'desc'

/** The server-owned cleanup review, with every narrowing and ordering choice shareable. */
export type CleanupSearch = {
  preset: CleanupPreset
  status: CleanupStatus
  sort: CleanupSort
  direction: CleanupDirection
  page: number
}

/** The built-in arrangement; a link states only the parts it means (ADR-0068). */
export const cleanupSearchDefaults: CleanupSearch = {
  direction: 'asc',
  page: 1,
  preset: 'all',
  sort: 'title',
  status: 'candidate',
}

/** The add screen's question: a term, and an optional media-kind narrowing. */
export type AddSearch = {
  query: string | undefined
  kind: string | undefined
}

export const addSearchDefaults: AddSearch = { kind: undefined, query: undefined }

export const discoveryFeeds = [
  'trending',
  'popular',
  'upcoming',
  'top_rated',
] as const satisfies readonly DiscoveryFeed[]

/** A Requester's view of `/requests`; everyone's requests take none of it. */
export const requestsTabs = ['discover', 'requests'] as const
export type RequestsTab = (typeof requestsTabs)[number]

/** Canonical URL state for `/discover`. */
export type DiscoverSearch = {
  /** Active media type (legacy `all` or comma-separated values resolve to one allowed kind). */
  kind?: string | undefined
  query?: string | undefined
  feed?: DiscoveryFeed | undefined
  hideAvailable?: boolean | undefined
}

export const requestStatusFilters = ['all', 'active', 'waiting', 'available'] as const
export type RequestStatusFilter = (typeof requestStatusFilters)[number]

/** Canonical URL state for `/requests` (uses `media` so it never collides with legacy `?kind=`). */
export type RequestsListSearch = {
  status?: RequestStatusFilter | undefined
  media?: string | undefined
  q?: string | undefined
}

/** Incoming URL shape for `/requests`, including legacy Discover params redirected in `beforeLoad`. */
export type RequestsRouteSearch = RequestsListSearch &
  DiscoverSearch & {
    tab?: RequestsTab | undefined
  }

export type RequestsSearch = DiscoverSearch

export type SurfaceOrigin =
  | { to: '/discover'; search?: DiscoverSearch | undefined }
  | { to: '/requests'; search?: RequestsListSearch | undefined }

export type DetailParent =
  | { kind: 'title'; target: TitleOrigin }
  | { kind: 'person'; target: PersonOrigin }

type DetailHistoryState = {
  origin?: SurfaceOrigin | undefined
  requests?: DiscoverSearch | undefined
  fromTitle?: TitleOrigin | undefined
  fromPerson?: PersonOrigin | undefined
  parentChain?: readonly DetailParent[] | undefined
}

const maxParentChainLength = 20

function resolvedOrigin(state: DetailHistoryState): SurfaceOrigin | undefined {
  return (
    state.origin ??
    (state.requests === undefined
      ? undefined
      : { search: state.requests, to: '/discover' as const })
  )
}

/** Push the current page's parent onto `parentChain` while preserving root `origin`. */
export function pushDetailState(
  current: DetailHistoryState,
  parent: DetailParent,
): DetailHistoryState {
  const origin = resolvedOrigin(current)
  const existingParent: DetailParent | undefined =
    current.fromPerson !== undefined
      ? { kind: 'person', target: current.fromPerson }
      : current.fromTitle !== undefined
        ? { kind: 'title', target: current.fromTitle }
        : undefined
  const nextChain =
    existingParent === undefined
      ? (current.parentChain ?? [])
      : [...(current.parentChain ?? []), existingParent].slice(-maxParentChainLength)
  return {
    ...(origin === undefined ? {} : { origin }),
    ...(parent.kind === 'title' ? { fromTitle: parent.target } : { fromPerson: parent.target }),
    ...(nextChain.length === 0 ? {} : { parentChain: nextChain }),
  }
}

/** Pop one step off `parentChain` while preserving root `origin` for Back navigation. */
export function popDetailState(current: DetailHistoryState): DetailHistoryState | undefined {
  const origin = resolvedOrigin(current)
  const chain = current.parentChain ?? []
  const previousParent = chain.at(-1)
  const remainingChain = chain.slice(0, -1)
  if (origin === undefined && previousParent === undefined && remainingChain.length === 0) {
    return undefined
  }
  return {
    ...(origin === undefined ? {} : { origin }),
    ...(previousParent?.kind === 'title' ? { fromTitle: previousParent.target } : {}),
    ...(previousParent?.kind === 'person' ? { fromPerson: previousParent.target } : {}),
    ...(remainingChain.length === 0 ? {} : { parentChain: remainingChain }),
  }
}

declare module '@tanstack/react-router' {
  interface HistoryState {
    /** Root surface a detail navigation chain started from, preserved across hops. */
    origin?: SurfaceOrigin | undefined
    /** The Discover search a title was opened from (kept for compatibility). */
    requests?: DiscoverSearch | undefined
    /** The title a person or related title was opened from, for its way back. */
    fromTitle?: TitleOrigin | undefined
    /** The person a title was opened from, for its way back. */
    fromPerson?: PersonOrigin | undefined
    /** Intermediate parents above the immediate `fromTitle` / `fromPerson` step. */
    parentChain?: readonly DetailParent[] | undefined
  }
}

export type TitleOrigin = {
  kind: string
  namespace: string
  value: string
  title: string
}

export type PersonOrigin = {
  namespace: string
  value: string
  name: string
}

export type AcquisitionSearch = {
  state: string | undefined
  target: string | undefined
  page: number
}

export const acquisitionSearchDefaults: AcquisitionSearch = {
  page: 1,
  state: undefined,
  target: undefined,
}

/** The blocklist's question: which page, optionally for one title. */
export type BlocklistSearch = {
  target: string | undefined
  page: number
}

/**
 * The calendar's question: which arrangement, anchored to which day.
 *
 * The window itself is derived rather than carried, because a view and a
 * window can disagree and a URL that contradicts itself has no right answer.
 * `calendarWindowOf` turns these two back into the dates the host is asked for.
 */
export type CalendarSearch = {
  view: CalendarView
  /** How many days the agenda lists; a week or month ignores it. */
  days: AgendaDays
  anchor: string
  kind: string | undefined
  monitored: boolean | undefined
}

/** Today, because a calendar link with no day means "now". */
export function calendarSearchDefaults(): CalendarSearch {
  return {
    anchor: localIsoDate(new Date()),
    days: BUILT_IN_AGENDA_DAYS,
    kind: undefined,
    monitored: undefined,
    view: 'agenda',
  }
}

/** A link to one particular day, in the arrangement the linker means. */
export function calendarViewFor(anchor: string, view: CalendarView = 'agenda'): CalendarSearch {
  return { anchor, days: BUILT_IN_AGENDA_DAYS, kind: undefined, monitored: undefined, view }
}
