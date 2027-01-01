/**
 * Remembered page views (ADR-0068): each page reopens with the arrangement and
 * filters last chosen on it, saved to the reader's account.
 *
 * A route validates its URL with the remembered keys left absent rather than
 * defaulted, so "the link said title" and "the link said nothing" stay
 * distinct. The route's component then resolves what the page draws:
 *
 * - an arrangement value (layout, sort, direction, calendar view) the URL does
 *   not state is the remembered one, else the built-in default;
 * - filters are the remembered ones only when the URL asks no question of its
 *   own, so a link to "the missing titles" is not narrowed further by an
 *   unrelated remembered filter.
 *
 * A change made on the page saves the values it touched, built-in values as
 * "not remembered". Arriving by a link, paging or searching saves nothing.
 */

import { useQueryClient } from '@tanstack/react-query'

import {
  applyChange,
  BUILT_IN_LIBRARY_LAYOUT,
  useInterfacePreferences,
  useSavePreferences,
  type PreferencesChange,
} from '../api/preferences'
import {
  noPageViews,
  sessionKey,
  type InterfacePreferences,
  type LibraryLayout,
  type PageViews,
  type RememberedPage,
  type Session,
} from '../api/queries'
import {
  BUILT_IN_AGENDA_DAYS,
  calendarAnchorOf,
  firstWeekday,
  type CalendarFrame,
  type CalendarView,
} from './search'
import {
  cleanupSearchDefaults,
  type AcquisitionSearch,
  type CalendarSearch,
  type CleanupSearch,
  type LibrarySearch,
  type WantedSearch,
} from './state'

/** A URL's state with the remembered keys optional: absent is "not stated". */
type Linked<Search, Keys extends keyof Search> = Omit<Search, Keys> & {
  [K in Keys]?: Search[K] | undefined
}

type LibraryRemembered =
  | 'sort'
  | 'descending'
  | 'kind'
  | 'monitored'
  | 'missingOnly'
  | 'cutoffUnmet'

export type LibraryLink = Linked<LibrarySearch, LibraryRemembered>

export type CalendarLink = Linked<CalendarSearch, 'view' | 'days'>

export type WantedLink = Linked<WantedSearch, 'cutoffUnmet' | 'missingOnly'>

export type CleanupLink = Linked<CleanupSearch, 'preset' | 'status' | 'sort' | 'direction'>

/** A remembered value, or the page's own when nothing is remembered. */
function or<T>(value: T | null | undefined, builtIn: T): T {
  return value ?? builtIn
}

function stated(...values: readonly unknown[]): boolean {
  return values.some((value) => value !== undefined)
}

/**
 * Resolve the single active Library presentation kind: explicit valid link kind
 * (ignoring `'all'` and disabled kinds) -> remembered kind -> first enabled kind.
 */
export function resolveLibraryKind(
  linkKind: string | undefined,
  rememberedKind: string | null | undefined,
  enabledKinds?: readonly string[],
): string | undefined {
  const usable = (value: string | null | undefined): value is string =>
    value !== undefined &&
    value !== null &&
    value !== 'all' &&
    value.length > 0 &&
    (enabledKinds === undefined || enabledKinds.includes(value))

  if (usable(linkKind)) return linkKind
  if (usable(rememberedKind)) return rememberedKind
  if (enabledKinds !== undefined) return enabledKinds[0]
  return 'movie'
}

export function resolveLibrary(
  link: LibraryLink,
  views: PageViews['library'] = noPageViews.library,
  layout: LibraryLayout | null = null,
  enabledKinds?: readonly string[],
): LibrarySearch {
  // The URL's own question: any filter, the search text or a tag.
  const asked =
    stated(
      link.kind,
      link.monitored,
      link.missingOnly,
      link.cutoffUnmet,
      link.numberingSuggested,
      link.query,
    ) || (link.tagIds ?? []).length > 0
  const rawSort = link.sort ?? or(views.sort, 'title')
  const legacyKindSort = rawSort === 'kind'
  return {
    ...link,
    sort: legacyKindSort ? 'title' : rawSort,
    // Sort and direction are one choice: a link that names a sort without a
    // direction keeps reading as it always did (the most missing first, every
    // other field ascending), not with a direction remembered for another sort.
    descending: legacyKindSort
      ? false
      : (link.descending ??
        (link.sort === undefined ? or(views.descending, false) : link.sort === 'missing')),
    view: link.view ?? layout ?? BUILT_IN_LIBRARY_LAYOUT,
    kind: resolveLibraryKind(link.kind, views.kind, enabledKinds),
    monitored: asked ? link.monitored : (views.monitored ?? undefined),
    missingOnly: asked ? (link.missingOnly ?? false) : or(views.missingOnly, false),
    cutoffUnmet: asked ? (link.cutoffUnmet ?? false) : or(views.cutoffUnmet, false),
  }
}

export function rememberLibrary(search: LibrarySearch): {
  view: PageViews['library']
  layout: LibraryLayout | null
} {
  return {
    layout:
      search.view === undefined || search.view === BUILT_IN_LIBRARY_LAYOUT ? null : search.view,
    view: {
      cutoffUnmet: search.cutoffUnmet === true ? true : null,
      descending: search.descending ? true : null,
      kind: search.kind === undefined || search.kind === 'all' ? null : search.kind,
      missingOnly: search.missingOnly === true ? true : null,
      monitored: search.monitored ?? null,
      sort: search.sort === 'title' ? null : search.sort,
    },
  }
}

const BUILT_IN_CALENDAR_VIEW: CalendarView = 'agenda'

/**
 * The calendar as drawn. The anchor is normalised to the resolved view, since
 * a week opens on the reader's first weekday and a month on its first day.
 */
export function resolveCalendar(
  link: CalendarLink,
  views: PageViews['calendar'] = noPageViews.calendar,
  firstDay: number,
): CalendarSearch {
  const view = link.view ?? or(views.view, BUILT_IN_CALENDAR_VIEW)
  const asked = stated(link.kind, link.monitored)
  return {
    anchor: calendarAnchorOf(view, link.anchor, firstDay),
    days: link.days ?? or(views.days, BUILT_IN_AGENDA_DAYS),
    kind: asked ? link.kind : (views.kind ?? undefined),
    monitored: asked ? link.monitored : (views.monitored ?? undefined),
    view,
  }
}

export function rememberCalendar(search: CalendarSearch): PageViews['calendar'] {
  return {
    days: search.days === BUILT_IN_AGENDA_DAYS ? null : search.days,
    kind: search.kind ?? null,
    monitored: search.monitored ?? null,
    view: search.view === BUILT_IN_CALENDAR_VIEW ? null : search.view,
  }
}

/**
 * The week and agenda the calendar is cut into for this reader: the
 * first weekday chosen on Preferences, else the locale's.
 */
export function calendarFrameOf(
  preferences: InterfacePreferences | null | undefined,
  locale: string,
  agendaDays: number = BUILT_IN_AGENDA_DAYS,
): CalendarFrame {
  return { agendaDays, firstDay: preferences?.firstDayOfWeek ?? firstWeekday(locale) }
}

/** Downloads and History: one remembered filter, unless the link names a title. */
export function resolveAcquisition(
  link: AcquisitionSearch,
  remembered: string | null,
): AcquisitionSearch {
  return stated(link.state, link.target) ? link : { ...link, state: remembered ?? undefined }
}

export function resolveWanted(
  link: WantedLink,
  views: PageViews['wanted'] = noPageViews.wanted,
): WantedSearch {
  const asked = stated(link.kind, link.missingOnly, link.cutoffUnmet)
  return {
    ...link,
    cutoffUnmet: asked ? (link.cutoffUnmet ?? false) : or(views.cutoffUnmet, false),
    kind: asked ? link.kind : (views.kind ?? undefined),
    missingOnly: asked ? (link.missingOnly ?? false) : or(views.missingOnly, false),
  }
}

export function rememberWanted(search: WantedSearch): Partial<PageViews['wanted']> {
  return {
    cutoffUnmet: search.cutoffUnmet ? true : null,
    kind: search.kind ?? null,
    missingOnly: search.missingOnly ? true : null,
  }
}

export function resolveCleanup(
  link: CleanupLink,
  views: PageViews['cleanup'] = noPageViews.cleanup,
): CleanupSearch {
  const asked = stated(link.preset, link.status)
  return {
    ...link,
    direction: link.direction ?? or(views.direction, cleanupSearchDefaults.direction),
    preset: asked
      ? (link.preset ?? cleanupSearchDefaults.preset)
      : or(views.preset, cleanupSearchDefaults.preset),
    sort: link.sort ?? or(views.sort, cleanupSearchDefaults.sort),
    status: asked
      ? (link.status ?? cleanupSearchDefaults.status)
      : or(views.status, cleanupSearchDefaults.status),
  }
}

export function rememberCleanup(search: CleanupSearch): Partial<PageViews['cleanup']> {
  const differs = <K extends keyof CleanupSearch>(key: K) =>
    search[key] === cleanupSearchDefaults[key] ? null : search[key]
  return {
    direction: differs('direction'),
    preset: differs('preset'),
    sort: differs('sort'),
    status: differs('status'),
  }
}

/** The reader's remembered views; built-in ones for a session with no account. */
export function usePageViews(): PageViews {
  return useInterfacePreferences()?.pages ?? noPageViews
}

function sameRememberedValue(left: unknown, right: unknown): boolean {
  if (Array.isArray(left) && Array.isArray(right)) {
    return left.length === right.length && left.every((item, index) => item === right[index])
  }
  return left === right
}

/**
 * Save what the reader just changed on a page.
 *
 * Only the keys the change touched are saved: a change computes the page's
 * whole drawn view, but values a link filled in, the page number and the
 * search text are not the reader's choice and never replace what is
 * remembered. The session's copy changes before the page navigates, so a
 * filter cleared to the built-in default (which leaves the URL silent) is not
 * read back from the old memory while the save is queued; a refusal rereads
 * the session. A session with no account has nothing to remember into.
 */
export function useRememberPage<Page extends RememberedPage>(
  page: Page,
): (
  view: Partial<PageViews[Page]>,
  touched: readonly string[],
  layout?: LibraryLayout | null,
) => void {
  const preferences = useInterfacePreferences()
  const save = useSavePreferences()
  const queryClient = useQueryClient()
  return (view, touched, layout) => {
    if (preferences === null) return
    const saved: Readonly<Record<string, unknown>> = (preferences.pages ?? noPageViews)[page]
    const values: Readonly<Record<string, unknown>> = view
    const changed = Object.fromEntries(
      Object.entries(values).filter(
        ([key, value]) => touched.includes(key) && !sameRememberedValue(saved[key], value),
      ),
    ) as Partial<PageViews[Page]>
    const layoutChanged = layout !== undefined && layout !== preferences.libraryLayout
    const viewChanged = Object.keys(changed).length > 0
    if (!viewChanged && !layoutChanged) return
    const change: PreferencesChange = {
      ...(viewChanged ? { pages: { [page]: changed } } : {}),
      ...(layoutChanged ? { libraryLayout: layout } : {}),
    }
    // A session read already in flight would answer the old memory.
    void queryClient.cancelQueries({ queryKey: sessionKey })
    queryClient.setQueryData<Session>(sessionKey, (session) =>
      session?.preferences == null
        ? session
        : { ...session, preferences: applyChange(session.preferences, change) },
    )
    save.mutate(change)
  }
}
