import { infiniteQueryOptions, queryOptions } from '@tanstack/react-query'

import type { DateDisplay } from '../i18n/dates'
import { HostError, hostMessage, installHostErrors } from './host-error'
import { hostBaseUrl } from './deployment'

import { providerOperations, type ProviderKind } from './providers'
import {
  toBlocklistRow,
  toCalendarWindow,
  toCleanupCandidates,
  toCleanupScan,
  toCustomFormat,
  toHistoryRow,
  toLibraryResolve,
  toLibraryResolveBatch,
  toLibraryRow,
  toListedRequest,
  toMediaKind,
  toOwnRequest,
  toPage,
  toPluginInstance,
  toPluginManifest,
  toQualityDefinition,
  toQualityProfile,
  toQueueRow,
  toReleaseCandidates,
  toRemainingRequests,
  toDiscoverResult,
  toRequestCandidate,
  toRequestablePartItem,
  toRequestablePerson,
  toRequestDate,
  toRequestDefaults,
  toRequestableTitle,
  toRequestableTitleExplore,
  toRootFolder,
  toSearchAnswer,
  toSearchOperation,
  toTargetDetail,
  toQualitySize,
  toTag,
  toWantedRow,
  toWantedTitle,
  type BlocklistRow,
  type CalendarWindow,
  type CleanupCandidates,
  type CleanupScan,
  type CustomFormatRow,
  type HistoryRow,
  type LibraryResolve,
  type LibraryResolveBatchEntry,
  type LibraryRow,
  type ListedRequest,
  type MediaKindRow,
  type OperatorTarget,
  type OwnRequest,
  type PageEnvelope,
  type PluginInstanceRow,
  type PluginManifestRow,
  type QualityDefinitionRow,
  type QualityProfileRow,
  type QueueRow,
  type ReleaseCandidateRow,
  type RemainingRequests,
  type DiscoverResult,
  type DiscoveryFeed,
  type RequestCandidate,
  type RequestablePartItem,
  type RequestablePerson,
  type RequestDate,
  type RequestDefaultsRow,
  type RequestableTitle,
  type RequestableTitleExplore,
  type RootFolderRow,
  type SearchAnswer,
  type SearchOperation,
  type TargetDetail,
  type QualitySizeRow,
  type TagRow,
  type WantedRow,
  type WantedTitle,
} from './reads'
import {
  getFileOrganization,
  getCleanupScan,
  listFileOrganizations,
  listCleanupCandidates,
  listCleanupScans,
  createSession as createSessionRequest,
  discoverRequestable,
  exploreRequestableTitle,
  listCustomFormats,
  listMediaKinds,
  listMyRequestDates,
  listMyRequests,
  listRequestablePartItems,
  listRequests,
  listPlugins,
  listQualityDefinitions,
  getSession,
  listQualityProfiles,
  listRootFolders,
  browseDirectories,
  listBlocklist,
  scanManualImport,
  readCalendar,
  readDownload,
  readHistory,
  readLibrary,
  readLibraryFields,
  readRemainingRequests,
  readRequestDefaults,
  readRequestsEnabled,
  readRequestablePerson,
  readRequestableTitle,
  listReleaseCandidates,
  listSearchOperations,
  readQueue,
  listTargetItemDescriptions,
  readTarget,
  resolveLibraryBatch,
  resolveLibraryTitle,
  listQualitySizes,
  listTags,
  pollQuickConnect as pollQuickConnectRequest,
  readWanted,
  readWantedTitles,
  searchMetadata,
  searchRequestable,
  startQuickConnect as startQuickConnectRequest,
} from './generated/sdk.gen'
import type {
  ExternalSignInOptionResponse,
  FileOrganizationOperationResponse,
  FileOrganizationOperationsResponse,
  InterfacePreferencesResponse,
  LibraryPreferencesResponse,
  PosterViewResponse,
  TableViewResponse,
  NoticePreferencesResponse,
  PageViewsModel,
  SessionResponse,
  ShellPreferencesModel,
  DisplayPreferencesModel,
  SessionUserResponse,
} from './generated/types.gen'

export const sessionKey = ['session'] as const

/** The host's own default page. Route search state repeats it, never invents it. */
export const DEFAULT_PAGE_SIZE = 50

/** A Library field id the host can order the whole library by. */
export type LibrarySort = string

// Written `?: T | undefined` rather than `?: T`: the routes hand these straight
// through from validated URL state, where "absent" is an explicit `undefined`.
export type LibraryFilters = {
  tagIds?: readonly number[] | undefined
  kind?: string | undefined
  query?: string | undefined
  monitored?: boolean | undefined
  missingOnly?: boolean | undefined
  cutoffUnmet?: boolean | undefined
  /** Only titles whose metadata suggests another numbering (ADR-0098). */
  numberingSuggested?: boolean | undefined
  sort?: LibrarySort | undefined
  descending?: boolean | undefined
  page?: number | undefined
  pageSize?: number | undefined
}

export type AcquisitionFilters = {
  state?: string | undefined
  target?: string | undefined
  page?: number | undefined
  pageSize?: number | undefined
}

export type CalendarFilters = {
  start: string
  end: string
  kind?: string | undefined
  monitored?: boolean | undefined
}

function requestOptions() {
  installHostErrors()
  return {
    baseUrl: hostBaseUrl(),
    credentials: 'same-origin' as const,
  }
}

function reading() {
  return { ...requestOptions(), throwOnError: true as const }
}

export type Permission = SessionResponse['permissions'][number]

export type Role = SessionUserResponse['role']

export type ExternalSignInOption = {
  serverKey: string
  name: string
  pluginDisplayName: string
  supportsQuickConnect: boolean
}

export type SessionUser = {
  id: number
  username: string
  role: Role
  authSource: 'local' | 'external'
  authServerName: string | null
}

export type LibraryLayout = NonNullable<LibraryPreferencesResponse['default_layout']>

/** A Library field a saved view option may name: any catalog field but the title. */
export type ViewFieldId = NonNullable<TableViewResponse['columns']>[number]

export type PosterSizeChoice = NonNullable<PosterViewResponse['size']>

/**
 * Each Library layout's saved view options. `null` is "not
 * chosen": the layout draws its built-in set. An empty list is a choice.
 */
export type LibraryViewOptions = {
  tableColumns: readonly ViewFieldId[] | null
  listFacts: readonly ViewFieldId[] | null
  posterFacts: readonly ViewFieldId[] | null
  posterSize: PosterSizeChoice | null
}

export const noLibraryViews: LibraryViewOptions = {
  listFacts: null,
  posterFacts: null,
  posterSize: null,
  tableColumns: null,
}

/**
 * The signed-in account's own interface preferences (ADR-0062). `null` is
 * "not chosen": the page uses its built-in default.
 */
export type InterfacePreferences = {
  libraryLayout: LibraryLayout | null
  /** Absent reads as every layout's built-in options. */
  libraryViews?: LibraryViewOptions
  /** Per-presentation-kind saved Library view options; absent reads as none saved. */
  libraryViewsByKind?: Readonly<Record<string, LibraryViewOptions>>
  /** Routine activity notices the reader silenced; absent is none. */
  mutedNotices?: readonly MutableNotice[]
  /** Absent reads as no page remembered (ADR-0068). */
  pages?: PageViews
  /** Where `/`, the brand link and signing in land; null is Automatic (Discover once set up, else Library). */
  startPage?: StartPage | null
  /** The day weeks open on, 1 (Monday) to 7 (Sunday); null is the locale's. */
  firstDayOfWeek?: Weekday | null
  /** Date and clock styles; absent reads as the language's own. */
  dates?: DateDisplay
}

export type Weekday = NonNullable<DisplayPreferencesModel['first_day_of_week']>

export type StartPage = NonNullable<ShellPreferencesModel['start_page']>

type Remembered<T> = { readonly [K in keyof T]-?: Exclude<T[K], undefined> }

/**
 * What each page reopens with (ADR-0068): its arrangement and filters as last
 * chosen there. `null` is "not remembered": the page's built-in default.
 * Keys are the pages' URL names; the host's are translated at the boundary.
 */
/** Rows a paged list shows per page, as the reader chose. */
export type PageSizeChoice = NonNullable<NonNullable<PageViewsModel['queue']>['page_size']>

type Paged = { pageSize: PageSizeChoice | null }

/** What the last title of one media kind was added with. */
export type AddChoices = {
  rootFolder: string | null
  profile: string | null
  /** One of the kind's own choices, or `none` for a title added unmonitored. */
  monitor: string | null
  minimumAvailability: string | null
  search: boolean | null
}

export type PageViews = {
  add: { kinds: Readonly<Record<string, AddChoices>> }
  library: Remembered<{
    sort: NonNullable<PageViewsModel['library']>['sort']
    descending: boolean | null
    kind: string | null
    monitored: boolean | null
    missingOnly: boolean | null
    cutoffUnmet: boolean | null
  }>
  calendar: Remembered<NonNullable<PageViewsModel['calendar']>>
  queue: Remembered<{ state: string | null } & Paged>
  history: Remembered<{ event: string | null } & Paged>
  blocklist: Remembered<Paged>
  wanted: Remembered<
    { cutoffUnmet: boolean | null; kind: string | null; missingOnly: boolean | null } & Paged
  >
  cleanup: Remembered<Omit<NonNullable<PageViewsModel['cleanup']>, 'page_size'> & Paged>
  requests: Remembered<{ kinds: readonly string[] | null }>
}

export type RememberedPage = keyof PageViews

/** The pages whose list is paged by the host, so a page size is theirs to remember. */
export type PagedPage = 'queue' | 'history' | 'blocklist' | 'wanted' | 'cleanup'

export const noPageViews: PageViews = {
  add: { kinds: {} },
  blocklist: { pageSize: null },
  calendar: { days: null, kind: null, monitored: null, view: null },
  cleanup: { direction: null, pageSize: null, preset: null, sort: null, status: null },
  history: { event: null, pageSize: null },
  library: {
    cutoffUnmet: null,
    descending: null,
    kind: null,
    missingOnly: null,
    monitored: null,
    sort: null,
  },
  queue: { pageSize: null, state: null },
  requests: { kinds: null },
  wanted: { cutoffUnmet: null, kind: null, missingOnly: null, pageSize: null },
}

/** The host's remembered pages, each absent section or key read as not remembered. */
export function toPageViews(body: PageViewsModel | null | undefined): PageViews {
  const library = body?.library
  const calendar = body?.calendar
  const cleanup = body?.cleanup
  return {
    add: {
      kinds: Object.fromEntries(
        Object.entries(body?.add?.kinds ?? {}).map(([kind, choices]): [string, AddChoices] => [
          kind,
          {
            minimumAvailability: choices.minimum_availability ?? null,
            monitor: choices.monitor ?? null,
            profile: choices.profile ?? null,
            rootFolder: choices.root_folder ?? null,
            search: choices.search ?? null,
          },
        ]),
      ),
    },
    blocklist: { pageSize: body?.blocklist?.page_size ?? null },
    calendar: {
      days: calendar?.days ?? null,
      kind: calendar?.kind ?? null,
      monitored: calendar?.monitored ?? null,
      view: calendar?.view ?? null,
    },
    cleanup: {
      direction: cleanup?.direction ?? null,
      pageSize: cleanup?.page_size ?? null,
      preset: cleanup?.preset ?? null,
      sort: cleanup?.sort ?? null,
      status: cleanup?.status ?? null,
    },
    history: { event: body?.history?.event ?? null, pageSize: body?.history?.page_size ?? null },
    library: {
      cutoffUnmet: library?.cutoff_unmet ?? null,
      descending: library?.descending ?? null,
      kind: library?.kind ?? null,
      missingOnly: library?.missing_only ?? null,
      monitored: library?.monitored ?? null,
      sort: library?.sort ?? null,
    },
    queue: { pageSize: body?.queue?.page_size ?? null, state: body?.queue?.state ?? null },
    requests: { kinds: body?.requests?.kinds ?? null },
    wanted: {
      cutoffUnmet: body?.wanted?.cutoff_unmet ?? null,
      kind: body?.wanted?.kind ?? null,
      missingOnly: body?.wanted?.missing_only ?? null,
      pageSize: body?.wanted?.page_size ?? null,
    },
  }
}

/** Some of one page's remembered values, as the host's merge patch names them. */
export function toPageViewsPatch<Page extends RememberedPage>(
  page: Page,
  view: Partial<PageViews[Page]>,
): PageViewsModel {
  if (page === 'requests') {
    const { kinds } = view as Partial<PageViews['requests']>
    return {
      requests: kinds === undefined ? {} : { kinds: kinds === null ? null : [...kinds] },
    }
  }
  // Each page's keys are the host's but for the two-word ones.
  const { cutoffUnmet, kinds, missingOnly, pageSize, ...rest } = view as Partial<
    PageViews['library'] & PageViews['wanted'] & PageViews['add']
  >
  return {
    [page]: {
      ...rest,
      ...(missingOnly === undefined ? {} : { missing_only: missingOnly }),
      ...(cutoffUnmet === undefined ? {} : { cutoff_unmet: cutoffUnmet }),
      ...(pageSize === undefined ? {} : { page_size: pageSize }),
      ...(kinds === undefined
        ? {}
        : {
            kinds: Object.fromEntries(
              Object.entries(kinds).map(([kind, choices]) => [
                kind,
                {
                  minimum_availability: choices.minimumAvailability,
                  monitor: choices.monitor,
                  profile: choices.profile,
                  root_folder: choices.rootFolder,
                  search: choices.search,
                },
              ]),
            ),
          }),
    },
  }
}

/** An activity notice a reader may mute; failures are not one of them. */
export type MutableNotice = NoticePreferencesResponse['muted'][number]

function toLibraryViewOptions(
  views: InterfacePreferencesResponse['library']['views'],
): LibraryViewOptions {
  return {
    listFacts: views.list.facts,
    posterFacts: views.poster.facts,
    posterSize: views.poster.size,
    tableColumns: views.table.columns,
  }
}

export function toPreferences(body: InterfacePreferencesResponse): InterfacePreferences {
  // A host released before ADR-0068 can omit the views, the
  // notices or the pages; read each as none saved.
  const views: InterfacePreferencesResponse['library']['views'] | undefined = body.library.views
  const viewsByKind = body.library.views_by_kind
  const notices: InterfacePreferencesResponse['notices'] | undefined = body.notices
  return {
    pages: toPageViews(body.pages),
    startPage: body.shell?.start_page ?? null,
    firstDayOfWeek: body.display?.first_day_of_week ?? null,
    dates: {
      dateStyle: body.display?.date_style ?? null,
      hourCycle: body.display?.hour_cycle ?? null,
      longDateStyle: body.display?.long_date_style ?? null,
      relativeDates: body.display?.relative_dates ?? null,
    },
    libraryLayout: body.library.default_layout,
    libraryViews: views === undefined ? noLibraryViews : toLibraryViewOptions(views),
    libraryViewsByKind:
      viewsByKind === undefined
        ? {}
        : Object.fromEntries(
            Object.entries(viewsByKind).map(([kind, entry]) => [kind, toLibraryViewOptions(entry)]),
          ),
    mutedNotices: notices?.muted ?? [],
  }
}

/** Who this reader is to the host (ADR-0054), as every page reads it. */
export type Session = {
  authenticated: boolean
  /** No account exists yet: every page asks for the first administrator (ADR-0066). */
  setupRequired: boolean
  /** Whether the five local setup prerequisites are satisfied. */
  setupComplete: boolean
  principal: SessionResponse['principal']
  user: SessionUser | null
  permissions: readonly Permission[]
  /**
   * Answered with the session so the first page drawn already knows the
   * reader's saved defaults; `null` for anyone who is not an account.
   */
  preferences: InterfacePreferences | null
  /** There is a list of everyone's requests to offer this reader. */
  showsRequests: boolean
  /** Whether requests are switched on for this host; false when signed out. */
  requestsEnabled: boolean
  /** Enabled auth-capable media servers offered on sign-in (signed out, post-setup). */
  externalSignIn: readonly ExternalSignInOption[]
}

function toExternalOption(body: ExternalSignInOptionResponse): ExternalSignInOption {
  return {
    name: body.name,
    pluginDisplayName: body.plugin_display_name,
    serverKey: body.server_key,
    supportsQuickConnect: body.supports_quick_connect,
  }
}

export function toSession(body: SessionResponse): Session {
  // A host released before ADR-0062 omits the field; read it as nothing saved.
  const saved: SessionResponse['preferences'] | undefined = body.preferences
  return {
    authenticated: body.authenticated,
    externalSignIn: (body.external_sign_in ?? []).map(toExternalOption),
    permissions: body.permissions,
    principal: body.principal,
    setupComplete: body.setup_complete,
    setupRequired: body.setup_required,
    user:
      body.user === null
        ? null
        : {
            authServerName: body.user.auth_server_name ?? null,
            authSource: body.user.auth_source ?? 'local',
            id: body.user.id,
            role: body.user.role,
            username: body.user.username,
          },
    preferences: saved === null || saved === undefined ? null : toPreferences(saved),
    showsRequests: body.shows_requests,
    requestsEnabled: body.requests_enabled,
  }
}

/** The answer a host that refuses the read outright is taken to have given. */
export const signedOut: Session = {
  authenticated: false,
  externalSignIn: [],
  permissions: [],
  principal: null,
  setupComplete: false,
  setupRequired: false,
  user: null,
  preferences: null,
  showsRequests: false,
  requestsEnabled: false,
}

/**
 * Who this host takes the reader to be — and nothing about whether it answered.
 *
 * A refusal and an unreachable host are different facts and the difference is
 * the whole point: reading "no session" out of a failed fetch asks a person to
 * sign in again to fix their network. So a transport failure throws, where
 * every other read's failure goes, and only an answer the host actually gave
 * decides the session. The host answers every caller with 200 and says in the
 * body whether they are signed in; a 200 is not, by itself, a session.
 */
export const sessionQuery = () =>
  queryOptions({
    queryKey: sessionKey,
    queryFn: async (): Promise<Session> => {
      const result = await getSession(requestOptions())
      const response = result.response
      if (response === undefined) {
        throw new HostError(hostMessage(result.error), 0)
      }
      if (response.ok && result.data !== undefined) return toSession(result.data)
      if (response.status === 401 || response.status === 403) return signedOut
      // A 500 is the host failing to answer the question, not answering "no".
      throw new HostError(hostMessage(result.error), response.status)
    },
    retry: false,
    staleTime: 30_000,
  })

/** Signed in as a person or by key. */
export function isSignedIn(session: Session): boolean {
  return session.authenticated
}

/**
 * A Requester: the household account that only searches, asks for titles and
 * follows its own requests. The host refuses it everything else.
 */
export function isRequester(session: Session): boolean {
  return session.permissions.includes('requests.own')
}

/** The start page this session lands on, falling back to Library if Discover is unavailable. */
export function resolvedStartPage(session: Session): StartPage {
  const chosen = session.preferences?.startPage ?? null
  const discoverAllowed = isRequester(session)
    ? session.requestsEnabled
    : session.permissions.includes('discover.browse')
  if (chosen === null) {
    return session.setupComplete && discoverAllowed ? 'discover' : 'library'
  }
  if (chosen === 'discover' && !discoverAllowed) return 'library'
  return chosen
}

/**
 * Whose reads these are: the account and what it may do. Preferences are not
 * part of it. A key session and a host without accounts have one too.
 */
export function sessionIdentity(session: Session): string {
  return JSON.stringify([
    session.principal,
    session.user?.id ?? null,
    [...session.permissions].sort(),
  ])
}

/** Which of what is wanted: upstream's Missing and Cutoff Unmet pages, or both. */
export type WantedScope = {
  missingOnly?: boolean | undefined
  cutoffUnmet?: boolean | undefined
}

export type WantedFilters = WantedScope & {
  kind?: string | undefined
  page?: number | undefined
  pageSize?: number | undefined
}

/**
 * What a person should act on, one row per title with its items counted.
 *
 * Paged by the host rather than read whole, for the same reason the library is:
 * a long-running library wants more work than a browser should render.
 */
export const wantedTitlesQuery = (filters: WantedFilters = {}) =>
  queryOptions({
    queryKey: ['wanted', 'titles', filters] as const,
    queryFn: async (): Promise<PageEnvelope<WantedTitle>> => {
      const result = await readWantedTitles({
        ...reading(),
        query: {
          ...wantedScope(filters),
          page: filters.page ?? 1,
          page_size: filters.pageSize ?? DEFAULT_PAGE_SIZE,
          ...(filters.kind === undefined ? {} : { kind: filters.kind }),
        },
      })
      return toPage(result.data, toWantedTitle)
    },
    staleTime: 30_000,
  })

/** The host's largest page: one title's items are read whole. */
const WANTED_ITEMS_PAGE = 200

/** Every item one title still wants, in the title's own order. */
export const wantedItemsQuery = (target: string, scope: WantedScope = {}) =>
  queryOptions({
    queryKey: ['wanted', 'items', target, scope] as const,
    queryFn: async (): Promise<readonly WantedRow[]> => {
      const items: WantedRow[] = []
      for (let page = 1; ; page += 1) {
        const result = await readWanted({
          ...reading(),
          query: { ...wantedScope(scope), page, page_size: WANTED_ITEMS_PAGE, target },
        })
        items.push(...result.data.items.map(toWantedRow))
        // A list that shrank meanwhile answers its last page again.
        if (page >= result.data.pages)
          return [...new Map(items.map((item) => [item.item, item])).values()]
      }
    },
    staleTime: 30_000,
  })

function wantedScope(scope: WantedScope) {
  return {
    cutoff_unmet: scope.cutoffUnmet ?? false,
    missing_only: scope.missingOnly ?? false,
  }
}

/**
 * Host-owned automatic-search status for one or more visible targets.
 *
 * The endpoint accepts at most fifty targets, so a large Wanted selection is
 * read in bounded batches. Active work is polled; terminal-only status waits
 * for the ordinary window-focus refresh instead of keeping an idle tab busy.
 */
export const searchOperationsQuery = (targets: readonly string[], terminalLimit = 20) => {
  const scope = [...new Set(targets)].sort()
  return queryOptions({
    queryKey: ['search-operations', scope, terminalLimit] as const,
    queryFn: async (): Promise<readonly SearchOperation[]> => {
      if (scope.length === 0) return []
      const operations: SearchOperation[] = []
      for (let start = 0; start < scope.length; start += 50) {
        const result = await listSearchOperations({
          ...reading(),
          query: { limit: terminalLimit, target: scope.slice(start, start + 50) },
        })
        operations.push(...result.data.map(toSearchOperation))
      }
      return operations.sort((left, right) => right.created.localeCompare(left.created))
    },
    refetchInterval: (query) =>
      (query.state.data ?? []).some(
        (operation) => operation.state === 'queued' || operation.state === 'running',
      )
        ? 2_000
        : false,
    refetchIntervalInBackground: false,
    staleTime: 0,
  })
}

/**
 * Every search still in progress across the library, oldest first.
 *
 * Keyed under `activity`: a search starting or ending sends the change feed's
 * activity notice, which refreshes every read under that prefix.
 */
export const activeSearchesQuery = () =>
  queryOptions({
    queryKey: ['activity', 'searches'] as const,
    queryFn: async (): Promise<readonly SearchOperation[]> => {
      const result = await listSearchOperations({ ...reading() })
      return result.data.map(toSearchOperation)
    },
    staleTime: 0,
  })

async function readLibraryPage(filters: LibraryFilters): Promise<PageEnvelope<LibraryRow>> {
  const result = await readLibrary({
    ...reading(),
    query: {
      cutoff_unmet: filters.cutoffUnmet ?? false,
      numbering_suggested: filters.numberingSuggested ?? false,
      descending: filters.descending ?? false,
      missing_only: filters.missingOnly ?? false,
      page: filters.page ?? 1,
      page_size: filters.pageSize ?? DEFAULT_PAGE_SIZE,
      query: filters.query ?? '',
      sort: filters.sort ?? 'title',
      ...(filters.kind === undefined ? {} : { kind: filters.kind }),
      ...(filters.monitored === undefined ? {} : { monitored: filters.monitored }),
      ...(filters.tagIds === undefined || filters.tagIds.length === 0
        ? {}
        : { tag_id: [...filters.tagIds] }),
    },
  })
  return toPage(result.data, toLibraryRow)
}

/** Where the title of one media kind added last is filed, and its profile's name. */
export type LastAdded = { rootFolder: string | null; profileName: string }

/** What an add starts from while the reader has not added that kind themselves. */
export const lastAddedQuery = (kind: string) =>
  queryOptions({
    queryKey: ['library', 'last-added', kind] as const,
    queryFn: async (): Promise<LastAdded | null> => {
      const result = await readLibrary({
        ...reading(),
        query: { descending: true, kind, page: 1, page_size: 1, sort: 'added' },
      })
      const row = result.data.items.at(0)
      return row === undefined
        ? null
        : { profileName: row.quality_profile, rootFolder: row.details?.root_folder ?? null }
    },
    staleTime: 30_000,
  })

/**
 * The combined library, paged by the host. The filters are part of the query
 * key, so a filter change is a new cached answer rather than a re-filter of a
 * collection the client would first have to hold all of.
 */
export const libraryQuery = (filters: LibraryFilters = {}) =>
  queryOptions({
    queryKey: ['library', filters] as const,
    queryFn: () => readLibraryPage(filters),
    staleTime: 30_000,
  })

/**
 * The library as one scrolling list: the host still answers a page at a time,
 * and the next page is asked for only when the reader reaches the end of the
 * last. Shares the `library` key prefix, so every library write refreshes it.
 */
export const libraryInfiniteQuery = (filters: Omit<LibraryFilters, 'page'> = {}) =>
  infiniteQueryOptions({
    queryKey: ['library', 'scroll', filters] as const,
    queryFn: ({ pageParam }) => readLibraryPage({ ...filters, page: pageParam }),
    initialPageParam: 1,
    getNextPageParam: (last: PageEnvelope<LibraryRow>) =>
      last.page < last.pages ? last.page + 1 : undefined,
    // Held long enough that coming back from a title finds every page the
    // reader scrolled through, so the router can restore the place.
    gcTime: 30 * 60_000,
    staleTime: 30_000,
  })

/** One field of the host's Library catalog: what it can be sorted or filtered by. */
export type LibraryFieldSpec = {
  id: string
  format: string
  sortable: boolean
  filterable: boolean
  /** The direction a fresh sort on the field starts from. */
  descendingFirst: boolean
  /** Presentation kinds this field applies to, or null when it applies to all. */
  mediaKinds: readonly string[] | null
}

/**
 * The Library field catalog. Fixed for a running host, so it is read once: the
 * client draws its sort choices from it rather than from a list of its own.
 */
export const libraryFieldsQuery = () =>
  queryOptions({
    queryKey: ['library-fields'] as const,
    queryFn: async (): Promise<readonly LibraryFieldSpec[]> =>
      (await readLibraryFields(reading())).data.map((field) => ({
        descendingFirst: field.descending_first,
        filterable: field.filterable,
        format: field.format,
        id: field.id,
        mediaKinds: field.media_kinds ?? null,
        sortable: field.sortable,
      })),
    staleTime: Number.POSITIVE_INFINITY,
  })

export const tagsQuery = () =>
  queryOptions({
    queryKey: ['tags'] as const,
    queryFn: async (): Promise<readonly TagRow[]> => (await listTags(reading())).data.map(toTag),
    staleTime: 30_000,
  })

/** What a provider tells of one item of a target, beyond its name and date. */
export type ItemDescription = { hasImage: boolean; overview: string }

/** By item key, for the items anything is told of; read beside the detail, which stays small. */
export const itemDescriptionsQuery = (owner: string, key: string) =>
  queryOptions({
    queryKey: ['target', owner, key, 'descriptions'] as const,
    queryFn: async (): Promise<ReadonlyMap<string, ItemDescription>> =>
      new Map(
        (await listTargetItemDescriptions({ ...reading(), path: { key, owner } })).data.map(
          (row) => [row.item, { hasImage: row.has_image, overview: row.overview.trim() }],
        ),
      ),
    // Only a refresh changes it, and that invalidates the target's reads.
    staleTime: 300_000,
  })

/** One target, joined by the host: the detail page needs no follow-up read. */
export const targetQuery = (owner: string, key: string) =>
  queryOptions({
    queryKey: ['target', owner, key] as const,
    queryFn: async (): Promise<TargetDetail> =>
      toTargetDetail((await readTarget({ ...reading(), path: { key, owner } })).data),
    /**
     * Polled only while this target has something in flight.
     *
     * A detail page with no acquisition on it is as static as the library row
     * that linked to it, and polling it would be a request per reader per
     * interval for an answer that cannot have changed. One with a live
     * acquisition is the opposite: it is the page a person watches.
     */
    refetchInterval: (query) =>
      (query.state.data?.items ?? []).some((item) => item.acquisitionState !== null)
        ? 15_000
        : false,
    refetchIntervalInBackground: false,
    staleTime: 15_000,
  })

/** The durable file-organization receipt shown on one target after reload. */
export const fileOrganizationsQuery = (owner: string, key: string) =>
  queryOptions({
    queryKey: ['file-organizations', owner, key] as const,
    queryFn: async (): Promise<FileOrganizationOperationsResponse> =>
      (
        await listFileOrganizations({
          ...reading(),
          query: { key, limit: 10, owner },
        })
      ).data,
    staleTime: 0,
  })

/** One operation is polled only while its host-owned job remains active. */
export const fileOrganizationQuery = (operationId: string) =>
  queryOptions({
    queryKey: ['file-organization', operationId] as const,
    queryFn: async (): Promise<FileOrganizationOperationResponse> =>
      (
        await getFileOrganization({
          ...reading(),
          path: { organization_id: operationId },
        })
      ).data,
    refetchInterval: (query) => {
      const state = query.state.data?.state
      return state === 'queued' || state === 'running' ? 2_000 : false
    },
    refetchIntervalInBackground: false,
    staleTime: 0,
  })

/** The retained cleanup receipts used to recover a review after reload. */
export const cleanupScansQuery = () =>
  queryOptions({
    queryKey: ['cleanup-scans'] as const,
    queryFn: async (): Promise<readonly CleanupScan[]> =>
      (await listCleanupScans(reading())).data.scans.map(toCleanupScan),
    staleTime: 0,
  })

/** One cleanup receipt is polled only while its host-owned job remains active. */
export const cleanupScanQuery = (scanId: string) =>
  queryOptions({
    queryKey: ['cleanup-scan', scanId] as const,
    queryFn: async (): Promise<CleanupScan> =>
      toCleanupScan((await getCleanupScan({ ...reading(), path: { scan_id: scanId } })).data),
    refetchInterval: (query) => {
      const state = query.state.data?.state
      return state === 'queued' || state === 'running' ? 2_000 : false
    },
    refetchIntervalInBackground: false,
    staleTime: 0,
  })

export type CleanupCandidateFilters = {
  scanId: string
  preset: 'all' | 'movies' | 'series' | 'anime' | 'audiobooks'
  status: string
  sort: 'title' | 'age' | 'size'
  direction: 'asc' | 'desc'
  offset: number
  limit: number
}

/** Server-filtered and ordered cleanup results; slicing happens last on the host. */
export const cleanupCandidatesQuery = (filters: CleanupCandidateFilters) =>
  queryOptions({
    queryKey: ['cleanup-candidates', filters] as const,
    queryFn: async (): Promise<CleanupCandidates> =>
      toCleanupCandidates(
        (
          await listCleanupCandidates({
            ...reading(),
            query: {
              direction: filters.direction,
              limit: filters.limit,
              offset: filters.offset,
              preset: filters.preset,
              scan_id: filters.scanId,
              sort: filters.sort,
              status: filters.status,
            },
          })
        ).data,
      ),
    // Eligibility can change when files, targets or connector configuration do.
    // The host revalidates every read, so a mounted review cannot hold an
    // eligible row indefinitely while the underlying library changes.
    refetchInterval: 30_000,
    refetchIntervalInBackground: false,
    staleTime: 0,
  })

/** A window is required: a calendar without one is an unbounded request. */
export const calendarQuery = (filters: CalendarFilters) =>
  queryOptions({
    queryKey: ['calendar', filters] as const,
    queryFn: async (): Promise<CalendarWindow> => {
      const result = await readCalendar({
        ...reading(),
        query: {
          end: filters.end,
          start: filters.start,
          ...(filters.kind === undefined ? {} : { kind: filters.kind }),
          ...(filters.monitored === undefined ? {} : { monitored: filters.monitored }),
        },
      })
      return toCalendarWindow(result.data)
    },
    staleTime: 30_000,
  })

// A large page must not occupy the host's worker pool when a client is slow.
// Pending queries can be cancelled before they acquire a request slot.
const downloadRequests = new Set<Promise<void>>()

export const downloadQuery = (acquisitionId: string, details = false) =>
  queryOptions({
    queryKey: ['download', acquisitionId, details] as const,
    queryFn: async ({ signal }) => {
      while (downloadRequests.size >= 4) {
        await Promise.race(downloadRequests)
        signal.throwIfAborted()
      }
      signal.throwIfAborted()
      const request = readDownload({
        ...reading(),
        path: { acquisition_id: acquisitionId },
        query: { details },
        signal,
      })
      const settled = request.then(
        () => {},
        () => {},
      )
      downloadRequests.add(settled)
      try {
        return (await request).data
      } finally {
        downloadRequests.delete(settled)
      }
    },
    retry: false,
    // Expanding diagnostics should retain the last summary while details load.
    placeholderData: (previous) => previous,
    refetchInterval: 5_000,
    refetchIntervalInBackground: false,
    staleTime: 0,
  })

/** The queue's question: any of several states, rather than history's one. */
export type QueueFilters = Omit<AcquisitionFilters, 'state'> & {
  states?: readonly string[] | undefined
  /** Leave out failed searches and failures tried again since. */
  current?: boolean | undefined
}

export const queueQuery = (filters: QueueFilters = {}) =>
  queryOptions({
    queryKey: ['queue', filters] as const,
    queryFn: async (): Promise<PageEnvelope<QueueRow>> => {
      const result = await readQueue({
        ...reading(),
        query: {
          page: filters.page ?? 1,
          page_size: filters.pageSize ?? DEFAULT_PAGE_SIZE,
          ...(filters.states === undefined ? {} : { state: [...filters.states] }),
          ...(filters.current ? { current: true } : {}),
          ...(filters.target === undefined ? {} : { target: filters.target }),
        },
      })
      return toPage(result.data, toQueueRow)
    },
    // The queue moves while a person watches it, so it is the one read that is
    // never considered fresh — and the one that is polled on the shortest
    // interval, as the floor under the change feed rather than instead of it.
    refetchInterval: 5_000,
    refetchIntervalInBackground: false,
    staleTime: 0,
  })

export const historyQuery = (filters: AcquisitionFilters = {}) =>
  queryOptions({
    queryKey: ['history', filters] as const,
    queryFn: async (): Promise<PageEnvelope<HistoryRow>> => {
      const result = await readHistory({
        ...reading(),
        query: {
          page: filters.page ?? 1,
          page_size: filters.pageSize ?? DEFAULT_PAGE_SIZE,
          ...(filters.state === undefined ? {} : { state: filters.state }),
          ...(filters.target === undefined ? {} : { target: filters.target }),
        },
      })
      return toPage(result.data, toHistoryRow)
    },
    staleTime: 10_000,
  })

export type BlocklistFilters = {
  target?: string | undefined
  page?: number | undefined
  pageSize?: number | undefined
}

/** Blocked releases, newest first. Changed only by this client's own writes. */
export const blocklistQuery = (filters: BlocklistFilters = {}) =>
  queryOptions({
    queryKey: ['blocklist', filters] as const,
    queryFn: async (): Promise<PageEnvelope<BlocklistRow>> => {
      const result = await listBlocklist({
        ...reading(),
        query: {
          page: filters.page ?? 1,
          page_size: filters.pageSize ?? DEFAULT_PAGE_SIZE,
          ...(filters.target === undefined ? {} : { target: filters.target }),
        },
      })
      return toPage(result.data, toBlocklistRow)
    },
    staleTime: 10_000,
  })

/** The host's own search bound. The client repeats it, never invents one. */
export const SEARCH_RESULT_LIMIT = 20

export type MetadataSearchFilters = {
  query: string
  kind?: string | undefined
}

/**
 * Unified metadata search.
 *
 * `enabled` is the caller's, not ours: an empty term is not a question, and
 * asking the host to search for nothing would be a 422 the reader never asked
 * for. The answer is not cached long — a provider's catalogue moves, and a
 * stale hit that no longer resolves fails at add time instead of at search time.
 */
export const metadataSearchQuery = (filters: MetadataSearchFilters) =>
  queryOptions({
    queryKey: ['metadata-search', filters] as const,
    queryFn: async (): Promise<SearchAnswer> => {
      const result = await searchMetadata({
        ...reading(),
        query: {
          limit: SEARCH_RESULT_LIMIT,
          query: filters.query,
          ...(filters.kind === undefined ? {} : { kind: filters.kind }),
        },
      })
      return toSearchAnswer(result.data)
    },
    // A search the person started shows its own pending state, not the route bar.
    meta: { routeProgress: false },
    staleTime: 60_000,
  })

export type ReleaseSearch = {
  target: string
  items: readonly string[]
}

/**
 * The manual release search for one target and one set of its items.
 *
 * Never considered fresh and never retried on its own: this leaves the host for
 * every configured indexer, so a person asks for it deliberately and reads the
 * answer that question got. The caller owns `enabled`, because a manual search
 * that ran because a panel opened is a search nobody asked for.
 */
export const releaseCandidatesQuery = (search: ReleaseSearch) =>
  queryOptions({
    queryKey: ['release-candidates', search.target, [...search.items].sort()] as const,
    queryFn: async (): Promise<readonly ReleaseCandidateRow[]> => {
      const result = await listReleaseCandidates({
        ...reading(),
        query: { items: [...search.items], target: search.target },
      })
      return toReleaseCandidates(result.data)
    },
    gcTime: 0,
    // A search the person started shows its own pending state, not the route bar.
    meta: { routeProgress: false },
    retry: false,
    staleTime: 0,
  })

/** Where a new target can be filed. An add cannot be offered without one. */
export const rootFoldersQuery = () =>
  queryOptions({
    queryKey: ['root-folders'] as const,
    queryFn: async (): Promise<readonly RootFolderRow[]> =>
      (await listRootFolders(reading())).data.map(toRootFolder),
    staleTime: 60_000,
  })

export const qualityProfilesQuery = () =>
  queryOptions({
    queryKey: ['quality-profiles'] as const,
    queryFn: async (): Promise<readonly QualityProfileRow[]> =>
      (await listQualityProfiles(reading())).data.map(toQualityProfile),
    staleTime: 60_000,
  })

export type SignInCredentials = {
  username: string
  password: string
  serverKey?: string | undefined
}

/** Sign in with a username and password (local or linked media server). */
export async function createSession(credentials: SignInCredentials): Promise<Session> {
  const body = {
    password: credentials.password,
    username: credentials.username,
    ...(credentials.serverKey === undefined ? {} : { server_key: credentials.serverKey }),
  }
  const result = await createSessionRequest({ ...requestOptions(), body, throwOnError: true })
  return toSession(result.data)
}

export type QuickConnectChallenge = {
  challengeId: string
  code: string
  expiresIn: number
}

export async function startQuickConnect(serverKey: string): Promise<QuickConnectChallenge> {
  const result = await startQuickConnectRequest({
    ...requestOptions(),
    body: { server_key: serverKey },
    throwOnError: true,
  })
  return {
    challengeId: result.data.challenge_id,
    code: result.data.code,
    expiresIn: result.data.expires_in,
  }
}

export type QuickConnectPollResult =
  | { status: 'pending' }
  | { status: 'authenticated'; session: Session }

export async function pollQuickConnect(challengeId: string): Promise<QuickConnectPollResult> {
  const result = await pollQuickConnectRequest({
    ...requestOptions(),
    body: { challenge_id: challengeId },
    throwOnError: true,
  })
  if (
    result.data.status === 'authenticated' &&
    result.data.session !== null &&
    result.data.session !== undefined
  ) {
    return { session: toSession(result.data.session), status: 'authenticated' }
  }
  return { status: 'pending' }
}

/**
 * The quality vocabulary profiles are built from.
 *
 * A fixed registry the host states rather than a table it stores, so it is
 * read once and kept: nothing a person does in the browser changes it.
 */
export const qualityDefinitionsQuery = () =>
  queryOptions({
    queryKey: ['quality-definitions'] as const,
    queryFn: async (): Promise<readonly QualityDefinitionRow[]> =>
      (await listQualityDefinitions(reading())).data.map(toQualityDefinition),
    staleTime: Infinity,
  })

/** The size limits every media kind enforces, per quality (ADR-0048). */
export const qualitySizesQuery = () =>
  queryOptions({
    queryKey: ['quality-sizes'] as const,
    queryFn: async (): Promise<readonly QualitySizeRow[]> =>
      (await listQualitySizes(reading())).data.map(toQualitySize),
    staleTime: 60_000,
  })

/**
 * Every media kind the host knows, switched off ones included: what General
 * offers to switch, and what tells hidden apart from unheard of. Pages that
 * show kinds read `mediaKindsQuery`.
 */
export const allMediaKindsQuery = () =>
  queryOptions({
    queryKey: ['media-kinds'] as const,
    queryFn: async (): Promise<readonly MediaKindRow[]> =>
      (await listMediaKinds(reading())).data.map(toMediaKind),
    staleTime: Infinity,
  })

const enabledKinds = (kinds: readonly MediaKindRow[]) => kinds.filter((kind) => kind.enabled)

/**
 * The media kinds the host runs, the owners its titles are filed under.
 *
 * Listed rather than known: a format is scoped to some of them, and
 * a later media module is one more entry here, not a client release. One
 * that is switched off is not among them.
 */
export const mediaKindsQuery = () => queryOptions({ ...allMediaKindsQuery(), select: enabledKinds })

export const customFormatsQuery = () =>
  queryOptions({
    queryKey: ['custom-formats'] as const,
    queryFn: async (): Promise<readonly CustomFormatRow[]> =>
      (await listCustomFormats(reading())).data.map(toCustomFormat),
    staleTime: 60_000,
  })

/**
 * Every installed plugin of one kind, with the fields it declares.
 *
 * A configuration form is built from this answer, so a plugin the host has and
 * the browser does not know about is configurable anyway (ADR-0018).
 */
export const pluginsQuery = (kind: ProviderKind) =>
  queryOptions({
    queryKey: ['plugins', kind] as const,
    queryFn: async (): Promise<readonly PluginManifestRow[]> =>
      (await listPlugins({ ...reading(), query: { kind } })).data.map(toPluginManifest),
    staleTime: Infinity,
  })

/** The configured instances of one kind, and how the host is holding each. */
export const providerInstancesQuery = (kind: ProviderKind) =>
  queryOptions({
    queryKey: ['providers', kind] as const,
    queryFn: async (): Promise<readonly PluginInstanceRow[]> =>
      (await providerOperations(kind).list(reading())).data.map(toPluginInstance),
    staleTime: 30_000,
  })

/** Only fetched while the server-folder chooser is mounted. */
/**
 * Every video file below one folder and what the host reads it as (ADR-0047).
 *
 * A scan writes nothing, but it reads the disk, so it is asked for explicitly
 * and never kept warm: a folder a person just copied files into must not be
 * answered from what it held a minute ago.
 */
export const manualImportScanQuery = (folder: string) =>
  queryOptions({
    queryKey: ['manual-import', folder] as const,
    queryFn: async ({ signal }) =>
      (await scanManualImport({ ...reading(), signal, query: { folder } })).data,
    // A refetch would replace the review a person is correcting; only the
    // Scan button asks again.
    refetchOnReconnect: false,
    refetchOnWindowFocus: false,
    retry: false,
    staleTime: 0,
    gcTime: 0,
  })

export const directoriesQuery = (path: string | undefined) =>
  queryOptions({
    queryKey: ['filesystem-directories', path] as const,
    queryFn: async ({ signal }) =>
      (await browseDirectories({ ...reading(), signal, query: path === undefined ? {} : { path } }))
        .data,
    retry: false,
    staleTime: 0,
    gcTime: 0,
  })

/** Requesters poll their own pages every 15 seconds while the tab is visible. */
export const REQUESTER_POLL_MS = 15_000

/** Poll faster while a request is actively searching or downloading. */
export const REQUESTER_ACTIVE_POLL_MS = 5_000

function hasActiveRequest(rows: readonly Pick<OwnRequest, 'status'>[] | undefined): boolean {
  return rows?.some((row) => row.status === 'searching' || row.status === 'downloading') ?? false
}

/** Read again on each visit, and every so often while it is shown. */
const polled = { refetchInterval: REQUESTER_POLL_MS, staleTime: 0 } as const

/** The signed-in Requester's own requests, polled while visible. */
export const myRequestsQuery = () =>
  queryOptions({
    queryKey: ['requests', 'mine'] as const,
    queryFn: async (): Promise<readonly OwnRequest[]> =>
      (await listMyRequests(reading())).data.map(toOwnRequest),
    refetchInterval: (query) =>
      hasActiveRequest(query.state.data) ? REQUESTER_ACTIVE_POLL_MS : REQUESTER_POLL_MS,
    staleTime: 0,
  })

/** Which media types the signed-in Requester may request, and how many are left. */
export const remainingRequestsQuery = () =>
  queryOptions({
    queryKey: ['requests', 'remaining'] as const,
    queryFn: async (): Promise<readonly RemainingRequests[]> =>
      (await readRemainingRequests(reading())).data.map(toRemainingRequests),
    ...polled,
  })

function normalizeKinds(kind: string | readonly string[]): string[] {
  return typeof kind === 'string' ? [kind] : [...kind]
}

/** Metadata search for one or more allowed media types under the Requester's own area. */
export const searchRequestableQuery = (
  kind: string | readonly string[],
  term: string,
  scope?: string,
) => {
  const kinds = normalizeKinds(kind)
  return queryOptions({
    queryKey: ['requests', 'search', scope ?? kinds.join(','), term] as const,
    queryFn: async (): Promise<readonly RequestCandidate[]> =>
      (await searchRequestable({ ...reading(), query: { kind: kinds, term } })).data.map(
        toRequestCandidate,
      ),
    meta: { routeProgress: false },
    retry: false,
    staleTime: 60_000,
  })
}

export const DISCOVER_STALE_MS = 60_000

/** One page of a discovery feed; `kind` is one or more media types, or `all`. */
export const discoverRequestableQuery = (
  kind: string | readonly string[],
  feed: DiscoveryFeed,
  page: number,
  scope?: string,
) => {
  const kinds = normalizeKinds(kind)
  return queryOptions({
    queryKey: ['requests', 'discover', scope ?? kinds.join(','), feed, page] as const,
    queryFn: async (): Promise<DiscoverResult> =>
      toDiscoverResult(
        (await discoverRequestable({ ...reading(), query: { feed, kind: kinds, page } })).data,
      ),
    meta: { routeProgress: false },
    retry: false,
    staleTime: DISCOVER_STALE_MS,
  })
}

/** The items of one part of a title, read when the part is opened and never polled. */
export const requestablePartItemsQuery = (
  kind: string,
  namespace: string,
  value: string,
  partKey: string,
) =>
  queryOptions({
    queryKey: ['requests', 'partItems', kind, namespace, value, partKey] as const,
    queryFn: async (): Promise<readonly RequestablePartItem[]> =>
      (
        await listRequestablePartItems({
          ...reading(),
          path: { kind, namespace, part_key: partKey, value },
        })
      ).data.map(toRequestablePartItem),
    meta: { routeProgress: false },
    refetchInterval: false,
    retry: false,
    staleTime: 60_000,
  })

/** One title as a Requester sees it, polled while visible. */
export const requestableTitleQuery = (kind: string, namespace: string, value: string) =>
  queryOptions({
    queryKey: ['requests', 'title', kind, namespace, value] as const,
    queryFn: async (): Promise<RequestableTitle> =>
      toRequestableTitle(
        (await readRequestableTitle({ ...reading(), path: { kind, namespace, value } })).data,
      ),
    refetchInterval: (query) =>
      hasActiveRequest(query.state.data?.requests) ? REQUESTER_ACTIVE_POLL_MS : REQUESTER_POLL_MS,
    retry: false,
    staleTime: 0,
  })

/** On-demand exploration data for a title (cast, crew, collection, recommendations, details). */
export const requestableTitleExploreQuery = (kind: string, namespace: string, value: string) =>
  queryOptions({
    queryKey: ['requests', 'explore', kind, namespace, value] as const,
    queryFn: async (): Promise<RequestableTitleExplore> =>
      toRequestableTitleExplore(
        (await exploreRequestableTitle({ ...reading(), path: { kind, namespace, value } })).data,
      ),
    meta: { routeProgress: false },
    refetchInterval: false,
    retry: false,
    staleTime: 10 * 60_000,
  })

/** One person's biography and allowed credits. */
export const requestablePersonQuery = (namespace: string, value: string) =>
  queryOptions({
    queryKey: ['requests', 'person', namespace, value] as const,
    queryFn: async (): Promise<RequestablePerson> =>
      toRequestablePerson(
        (await readRequestablePerson({ ...reading(), path: { namespace, value } })).data,
      ),
    refetchInterval: false,
    retry: false,
    staleTime: 10 * 60_000,
  })

/** The dates of the signed-in Requester's requests inside an inclusive window. */
export const myRequestDatesQuery = (start: string, end: string) =>
  queryOptions({
    queryKey: ['requests', 'calendar', start, end] as const,
    queryFn: async (): Promise<readonly RequestDate[]> =>
      (await listMyRequestDates({ ...reading(), query: { end, start } })).data.map(toRequestDate),
    ...polled,
  })

/** Everyone's requests, newest first, for an administrator (`requests.view`). */
export const allRequestsQuery = () =>
  queryOptions({
    queryKey: ['requests', 'all'] as const,
    queryFn: async (): Promise<readonly ListedRequest[]> =>
      (await listRequests(reading())).data.map(toListedRequest),
    // Statuses move on their own, and no change notice names them.
    refetchInterval: 30_000,
    staleTime: 0,
  })

/** Host-wide root folder and quality profile defaults per enabled media type (`settings.manage`). */
export const requestDefaultsQuery = () =>
  queryOptions({
    queryKey: ['requests', 'defaults'] as const,
    queryFn: async (): Promise<readonly RequestDefaultsRow[]> =>
      (await readRequestDefaults(reading())).data.map(toRequestDefaults),
    staleTime: 0,
  })

export const requestsEnabledKey = ['requests', 'enabled'] as const

/** Whether requests are switched on for this host (`settings.manage`). */
export const requestsEnabledQuery = () =>
  queryOptions({
    queryKey: requestsEnabledKey,
    queryFn: async (): Promise<boolean> => (await readRequestsEnabled(reading())).data.enabled,
    staleTime: Infinity,
  })

export const libraryResolveKey = ['library-resolve'] as const

export const libraryResolveBatchKey = ['library-resolve', 'batch'] as const

export async function readLibraryResolve(
  kind: string,
  namespace: string,
  value: string,
  signal?: AbortSignal,
): Promise<LibraryResolve> {
  const result = await resolveLibraryTitle({
    ...reading(),
    query: { kind, namespace, value },
    ...(signal === undefined ? {} : { signal }),
  })
  return toLibraryResolve(result.data)
}

export async function readLibraryResolveBatch(
  items: readonly LibraryResolveBatchEntry[],
  signal?: AbortSignal,
): Promise<readonly OperatorTarget[]> {
  if (items.length === 0) return []
  const result = await resolveLibraryBatch({
    ...reading(),
    body: {
      items: items.map((item) => ({
        kind: item.kind,
        namespace: item.namespace,
        value: item.value,
      })),
    },
    ...(signal === undefined ? {} : { signal }),
  })
  return toLibraryResolveBatch(result.data)
}

function canonicalResolveBatchItems(
  items: readonly LibraryResolveBatchEntry[],
): readonly LibraryResolveBatchEntry[] {
  const unique = new Map<string, LibraryResolveBatchEntry>()
  for (const item of items) {
    unique.set(JSON.stringify([item.kind, item.namespace, item.value]), {
      kind: item.kind,
      namespace: item.namespace,
      value: item.value,
    })
  }
  return [...unique.entries()]
    .sort(([left], [right]) => left.localeCompare(right))
    .map(([, entry]) => entry)
}

/** Resolve one external identifier to native identity, held target, and refusals (`library.read`). */
export const libraryResolveQuery = (kind: string, namespace: string, value: string) =>
  queryOptions({
    meta: { routeProgress: false },
    queryFn: ({ signal }) => readLibraryResolve(kind, namespace, value, signal),
    queryKey: [...libraryResolveKey, 'single', kind, namespace, value] as const,
    retry: false,
    staleTime: 30_000,
  })

/** Match up to 50 external identifiers locally with zero outbound provider calls (`library.read`). */
export const libraryResolveBatchQuery = (items: readonly LibraryResolveBatchEntry[]) => {
  const canonical = canonicalResolveBatchItems(items)
  return queryOptions({
    enabled: canonical.length > 0,
    meta: { routeProgress: false },
    queryFn: ({ signal }) => readLibraryResolveBatch(canonical, signal),
    queryKey: [...libraryResolveBatchKey, canonical] as const,
    retry: false,
    staleTime: 30_000,
  })
}
