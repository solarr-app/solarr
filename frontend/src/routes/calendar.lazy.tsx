import { useQuery } from '@tanstack/react-query'
import { createLazyFileRoute, useNavigate } from '@tanstack/react-router'

import { CalendarPage } from '../features/calendar-page'
import { RequestCalendar } from '../features/requests/request-calendar'
import { useI18n } from '../i18n/i18n-context'
import { formattingLocale } from '../i18n/locales'
import { useInterfacePreferences } from '../api/preferences'
import { isRequester, sessionQuery } from '../api/queries'
import { calendarAnchorOf } from '../routing/search'
import {
  calendarFrameOf,
  rememberCalendar,
  resolveCalendar,
  usePageViews,
  useRememberPage,
  type CalendarLink,
} from '../routing/remembered'

export const Route = createLazyFileRoute('/calendar')({
  component: CalendarRoute,
})

/** Requesters see their own requested dates; the library calendar is never theirs. */
function CalendarRoute() {
  const session = useQuery(sessionQuery()).data
  const { locale } = useI18n()
  // The view the URL leaves out is the one the reader last chose (ADR-0068).
  const views = usePageViews().calendar
  const { firstDay } = calendarFrameOf(useInterfacePreferences(), formattingLocale(locale))
  const search = resolveCalendar(Route.useSearch(), views, firstDay)
  const remember = useRememberPage('calendar')
  // LazyRoute does not expose fullPath (createLazyFileRoute's Route type
  // omits it), so the literal path is used instead.
  const navigate = useNavigate({ from: '/calendar' })
  if (session === undefined) return null
  const Page = isRequester(session) ? RequestCalendar : CalendarPage
  return (
    <Page
      onSearch={(next) => {
        // From the current URL, so two changes before a redraw both stand.
        void navigate({
          search: (previous: CalendarLink): CalendarLink => {
            const merged = { ...resolveCalendar(previous, views, firstDay), ...next }
            return {
              ...merged,
              // Two links to the same week are the same link.
              anchor: calendarAnchorOf(merged.view, merged.anchor, firstDay),
              // Only the agenda has a length; a grid's link leaves it to the reader.
              days: merged.view === 'agenda' ? merged.days : undefined,
            }
          },
        })
        remember(rememberCalendar({ ...search, ...next }), Object.keys(next))
      }}
      firstDay={firstDay}
      search={search}
    />
  )
}
