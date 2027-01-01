/**
 * The signed-in account's interface preferences (ADR-0062): choices that follow
 * a person to every browser they sign in from. The document arrives with the
 * session, so reading it needs no request of its own. Saving sends a JSON merge
 * patch of only the keys a control changes, so it never overwrites a choice made
 * elsewhere, and the host's whole merged document becomes the session's copy.
 *
 * Appearance and the sidebar fold are not here: they stay per browser.
 */

import { noDateDisplay, type DateDisplay } from '../i18n/dates'
import {
  useMutation,
  useQuery,
  useQueryClient,
  type UseMutationResult,
} from '@tanstack/react-query'

import { hostBaseUrl } from './deployment'
import { updateOwnPreferences } from './generated/sdk.gen'
import type { LibraryViewsOptions } from './generated/types.gen'
import { installHostErrors } from './host-error'
import {
  sessionKey,
  sessionQuery,
  toPreferences,
  noLibraryViews,
  noPageViews,
  toPageViewsPatch,
  type InterfacePreferences,
  type LibraryLayout,
  type LibraryViewOptions,
  type MutableNotice,
  type PageViews,
  type RememberedPage,
  type Session,
  type StartPage,
  type Weekday,
} from './queries'

/** The layout the Library uses when neither the link nor the account names one. */
export const BUILT_IN_LIBRARY_LAYOUT: LibraryLayout = 'poster'

/**
 * The reader's saved preferences, or `null` when this session has none to keep
 * (an API-key or setup session, or a session not read yet).
 */
export function useInterfacePreferences(): InterfacePreferences | null {
  const session = useQuery(sessionQuery())
  return session.data?.preferences ?? null
}

/**
 * The keys one control changes, as a merge patch: an omitted key keeps its
 * saved value and `null` resets it to the built-in default. Each Library
 * layout's Options patch only that layout's keys.
 */
export type PreferencesChange = {
  libraryLayout?: LibraryLayout | null
  libraryViews?: LibraryViewsOptions
  libraryViewsByKind?: Readonly<Record<string, LibraryViewsOptions>>
  mutedNotices?: readonly MutableNotice[]
  /** Remembered values of the pages named, only the keys a change touched (ADR-0068). */
  pages?: PagesChange
  startPage?: StartPage | null
  firstDayOfWeek?: Weekday | null
  /** Only the date and clock styles named. */
  dates?: Partial<DateDisplay>
}

export type PagesChange = { [Page in RememberedPage]?: Partial<PageViews[Page]> }

/** The change applied to a saved copy, as the host's merge will apply it. */
export function applyChange(
  preferences: InterfacePreferences,
  change: PreferencesChange,
): InterfacePreferences {
  return {
    ...preferences,
    ...(change.libraryLayout === undefined ? {} : { libraryLayout: change.libraryLayout }),
    ...(change.libraryViews === undefined
      ? {}
      : { libraryViews: mergeViews(preferences.libraryViews, change.libraryViews) }),
    ...(change.libraryViewsByKind === undefined
      ? {}
      : {
          libraryViewsByKind: mergeViewsByKind(
            preferences.libraryViewsByKind,
            change.libraryViewsByKind,
          ),
        }),
    ...(change.mutedNotices === undefined ? {} : { mutedNotices: change.mutedNotices }),
    ...(change.pages === undefined ? {} : { pages: mergePages(preferences.pages, change.pages) }),
    ...(change.startPage === undefined ? {} : { startPage: change.startPage }),
    ...(change.firstDayOfWeek === undefined ? {} : { firstDayOfWeek: change.firstDayOfWeek }),
    ...(change.dates === undefined
      ? {}
      : { dates: { ...(preferences.dates ?? noDateDisplay), ...change.dates } }),
  }
}

function mergePages(saved: PageViews | undefined, change: PagesChange): PageViews {
  const pages = saved ?? noPageViews
  const merged = (page: RememberedPage) => ({ ...pages[page], ...change[page] })
  return {
    // One entry per media kind, each patched on its own.
    add: { kinds: { ...pages.add.kinds, ...change.add?.kinds } },
    blocklist: merged('blocklist') as PageViews['blocklist'],
    calendar: merged('calendar') as PageViews['calendar'],
    cleanup: merged('cleanup') as PageViews['cleanup'],
    history: merged('history') as PageViews['history'],
    library: merged('library') as PageViews['library'],
    queue: merged('queue') as PageViews['queue'],
    requests: merged('requests') as PageViews['requests'],
    wanted: merged('wanted') as PageViews['wanted'],
  }
}

/** The host's merge patch for the display choices a change names. */
function displayPatch({ dates = {}, firstDayOfWeek }: PreferencesChange) {
  return {
    ...(firstDayOfWeek === undefined ? {} : { first_day_of_week: firstDayOfWeek }),
    ...(dates.dateStyle === undefined ? {} : { date_style: dates.dateStyle }),
    ...(dates.longDateStyle === undefined ? {} : { long_date_style: dates.longDateStyle }),
    ...(dates.hourCycle === undefined ? {} : { hour_cycle: dates.hourCycle }),
    ...(dates.relativeDates === undefined ? {} : { relative_dates: dates.relativeDates }),
  }
}

/** The host's merge patch for the pages a change names. */
function pagesPatch(pages: PagesChange) {
  return Object.assign(
    {},
    ...(Object.keys(pages) as RememberedPage[]).map((page) =>
      toPageViewsPatch(page, pages[page] ?? {}),
    ),
  ) as ReturnType<typeof toPageViewsPatch>
}

/** A views merge patch applied to saved options, as the host will apply it. */
function mergeViews(
  saved: LibraryViewOptions | undefined,
  patch: LibraryViewsOptions,
): LibraryViewOptions {
  const views = saved ?? noLibraryViews
  return {
    listFacts: merged(views.listFacts, patch.list, (list) => list.facts),
    posterFacts: merged(views.posterFacts, patch.poster, (poster) => poster.facts),
    posterSize: merged(views.posterSize, patch.poster, (poster) => poster.size),
    tableColumns: merged(views.tableColumns, patch.table, (table) => table.columns),
  }
}

function mergeViewsByKind(
  saved: Readonly<Record<string, LibraryViewOptions>> | undefined,
  patch: Readonly<Record<string, LibraryViewsOptions>>,
): Readonly<Record<string, LibraryViewOptions>> {
  const next: Record<string, LibraryViewOptions> = { ...saved }
  for (const [kind, views] of Object.entries(patch)) {
    next[kind] = mergeViews(next[kind], views)
  }
  return next
}

/** RFC 7386 for one key: an absent section or key keeps, a null one clears. */
function merged<TSection, TValue>(
  saved: TValue | null,
  section: TSection | null | undefined,
  key: (section: TSection) => TValue | null | undefined,
): TValue | null {
  if (section === undefined) return saved
  if (section === null) return null
  const value = key(section)
  return value === undefined ? saved : value
}

const preferencesKey = ['preferences'] as const

/**
 * Patch the account's preferences; on success the session carries the saved copy.
 *
 * Saves run one at a time, in the order made (one mutation scope), so each
 * patch merges onto the last one's result. While a later save is still
 * waiting, an earlier one's answer neither replaces the session's copy nor
 * rolls it back: either would undo the later choice already drawn. The last
 * save to settle writes the host's copy; after a refusal it rereads the
 * session, which also corrects an earlier refused choice still drawn.
 */
export function useSavePreferences(): UseMutationResult<
  InterfacePreferences,
  Error,
  PreferencesChange
> {
  const queryClient = useQueryClient()
  const othersPending = () => queryClient.isMutating({ mutationKey: preferencesKey }) > 1
  return useMutation({
    mutationKey: preferencesKey,
    scope: { id: 'preferences' },
    mutationFn: async (change: PreferencesChange): Promise<InterfacePreferences> => {
      installHostErrors()
      const result = await updateOwnPreferences({
        baseUrl: hostBaseUrl(),
        // Only the keys this change names, so a control never resets
        // another's choice (ADR-0062).
        body: {
          ...(change.libraryLayout === undefined &&
          change.libraryViews === undefined &&
          change.libraryViewsByKind === undefined
            ? {}
            : {
                library: {
                  ...(change.libraryLayout === undefined
                    ? {}
                    : { default_layout: change.libraryLayout }),
                  ...(change.libraryViews === undefined ? {} : { views: change.libraryViews }),
                  ...(change.libraryViewsByKind === undefined
                    ? {}
                    : { views_by_kind: { ...change.libraryViewsByKind } }),
                },
              }),
          ...(change.mutedNotices === undefined
            ? {}
            : { notices: { muted: [...change.mutedNotices] } }),
          ...(change.pages === undefined ? {} : { pages: pagesPatch(change.pages) }),
          ...(change.startPage === undefined ? {} : { shell: { start_page: change.startPage } }),
          ...(change.firstDayOfWeek === undefined && change.dates === undefined
            ? {}
            : { display: displayPatch(change) }),
        },
        credentials: 'same-origin',
        throwOnError: true,
      })
      return toPreferences(result.data)
    },
    // Every choice redraws something at once — view options the page behind
    // the Options control, a remembered view the page it was made on — so the
    // session's copy changes now and rolls back if the host refuses.
    onMutate: async (change) => {
      await queryClient.cancelQueries({ queryKey: sessionKey })
      const previous = queryClient.getQueryData<Session>(sessionKey)
      queryClient.setQueryData<Session>(sessionKey, (session) =>
        session?.preferences == null
          ? session
          : { ...session, preferences: applyChange(session.preferences, change) },
      )
      return { previous }
    },
    // A refusal also rereads the session, which corrects any choice still
    // drawn that the host never saved. A success needs no reread: the answer
    // is the host's whole document.
    onError: async (_error, _change, context) => {
      if (othersPending()) return
      if (context?.previous !== undefined) queryClient.setQueryData(sessionKey, context.previous)
      await queryClient.invalidateQueries({ queryKey: sessionKey })
    },
    onSuccess: (preferences) => {
      if (othersPending()) return
      queryClient.setQueryData<Session>(sessionKey, (session) =>
        session === undefined ? session : { ...session, preferences },
      )
    },
    retry: false,
  })
}
