import { createLazyFileRoute, useNavigate } from '@tanstack/react-router'

import { SystemEventsPage } from '../features/system-page'
import type { SystemSearch } from '../routing/system'

export const Route = createLazyFileRoute('/system/events')({
  component: SystemEventsRoute,
})

function SystemEventsRoute() {
  const search = Route.useSearch()
  // LazyRoute does not expose fullPath, so the literal path is used instead.
  const navigate = useNavigate({ from: '/system/events' })
  return (
    <SystemEventsPage
      onSearch={(next) => {
        void navigate({
          search: (previous: SystemSearch) => ({ ...previous, ...next, page: next.page ?? 1 }),
        })
      }}
      search={search}
    />
  )
}
