import { createLazyFileRoute, useNavigate } from '@tanstack/react-router'

import { HistoryPage } from '../features/history-page'
import { resolveAcquisition, usePageViews, useRememberPage } from '../routing/remembered'
import type { AcquisitionSearch } from '../routing/state'

export const Route = createLazyFileRoute('/_activity/history')({
  component: HistoryRoute,
})

function HistoryRoute() {
  // With no filter or title in the URL, the filter last chosen here (ADR-0068).
  const remembered = usePageViews().history.event
  const search = resolveAcquisition(Route.useSearch(), remembered)
  const remember = useRememberPage('history')
  // LazyRoute does not expose fullPath (createLazyFileRoute's Route type
  // omits it), so the literal path is used instead.
  const navigate = useNavigate({ from: '/history' })
  return (
    <HistoryPage
      onSearch={(next) => {
        // From the current URL, so two changes before a redraw both stand.
        void navigate({
          search: (previous: AcquisitionSearch) => ({
            ...resolveAcquisition(previous, remembered),
            ...next,
            page: next.page ?? 1,
          }),
        })
        if ('state' in next) remember({ event: next.state ?? null }, ['event'])
      }}
      search={search}
    />
  )
}
