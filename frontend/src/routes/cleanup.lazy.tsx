import { createLazyFileRoute, useNavigate } from '@tanstack/react-router'

import { CleanupPage } from '../features/cleanup-page'
import {
  rememberCleanup,
  resolveCleanup,
  usePageViews,
  useRememberPage,
  type CleanupLink,
} from '../routing/remembered'

export const Route = createLazyFileRoute('/cleanup')({ component: CleanupRoute })

function CleanupRoute() {
  // What the URL leaves out is what the reader last chose here (ADR-0068).
  const views = usePageViews().cleanup
  const search = resolveCleanup(Route.useSearch(), views)
  const remember = useRememberPage('cleanup')
  const navigate = useNavigate({ from: '/cleanup' })
  return (
    <CleanupPage
      onSearch={(next) => {
        // From the current URL, so two changes before a redraw both stand.
        void navigate({
          search: (previous: CleanupLink) => ({
            ...resolveCleanup(previous, views),
            ...next,
            page: next.page ?? 1,
          }),
        })
        remember(rememberCleanup({ ...search, ...next }), Object.keys(next))
      }}
      search={search}
    />
  )
}
