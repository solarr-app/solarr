import { createFileRoute } from '@tanstack/react-router'

import { calendarQuery, isRequester, sessionKey, type Session } from '../api/queries'
import { detectLocale, formattingLocale } from '../i18n/locales'
import { calendarFrameOf, resolveCalendar, type CalendarLink } from '../routing/remembered'
import {
  agendaLengths,
  BUILT_IN_AGENDA_DAYS,
  calendarViews,
  calendarWindowOf,
  localIsoDate,
  memberOf,
  optionalFlag,
  optionalIsoDate,
  optionalText,
} from '../routing/search'

/**
 * The locale the window is cut against, read the way the shell reads it.
 *
 * A route validator runs outside React, so it cannot ask the provider. Both
 * derive the locale from the same URL and the same browser languages, so the
 * week the loader prefetches is the week the page renders.
 */
export function calendarLocale(): string {
  return formattingLocale(
    detectLocale(globalThis.location?.search ?? '', globalThis.navigator?.languages ?? []),
  )
}

export const Route = createFileRoute('/calendar')({
  // The anchor day is always in the URL, defaulted rather than optional: the
  // host refuses an unbounded calendar, and a shared link has to mean one
  // window. The view and the agenda's length may be absent, which is the
  // reader's remembered one (ADR-0068). The anchor is normalised to the view
  // once it is resolved, against the reader's first weekday, which only the
  // session knows. `start` is still read as the anchor so that links written
  // against the earlier two-week-window URL still land on the fortnight they
  // named.
  validateSearch: (search: Record<string, unknown>): CalendarLink => {
    const anchor = optionalIsoDate(search.anchor)
    const legacy = anchor === undefined ? optionalIsoDate(search.start) : undefined
    return {
      anchor: anchor ?? legacy ?? localIsoDate(new Date()),
      // A `start` link always meant that day's two-week agenda.
      days:
        legacy === undefined
          ? agendaLengths.find((days) => String(days) === String(search.days))
          : BUILT_IN_AGENDA_DAYS,
      kind: optionalText(search.kind),
      monitored: optionalFlag(search.monitored),
      view: legacy === undefined ? memberOf(calendarViews, search.view) : 'agenda',
    }
  },
  loaderDeps: ({ search }) => search,
  loader: ({ context, deps }) => {
    // The view the page will draw, from the session the root gate has read.
    const session = context.queryClient.getQueryData<Session>(sessionKey)
    // A Requester's calendar is of their requests, not of the library.
    if (session !== undefined && isRequester(session)) return
    const preferences = session?.preferences
    const frame = calendarFrameOf(preferences, calendarLocale())
    const search = resolveCalendar(deps, preferences?.pages?.calendar, frame.firstDay)
    void context.queryClient.prefetchQuery(
      calendarQuery({
        ...calendarWindowOf(search.view, search.anchor, { ...frame, agendaDays: search.days }),
        kind: search.kind,
        monitored: search.monitored,
      }),
    )
  },
  staticData: { requester: true, titleKey: 'page.calendar.title' },
})
