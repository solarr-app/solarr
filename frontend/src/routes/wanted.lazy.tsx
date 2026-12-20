import { createLazyFileRoute, useNavigate } from '@tanstack/react-router'

import { WantedPage } from '../features/wanted-page'
import {
  rememberWanted,
  resolveWanted,
  usePageViews,
  useRememberPage,
  type WantedLink,
} from '../routing/remembered'

export const Route = createLazyFileRoute('/wanted')({
  component: WantedRoute,
})

function WantedRoute() {
  // With no filter in the URL, the filters last chosen here (ADR-0068).
  const views = usePageViews().wanted
  const search = resolveWanted(Route.useSearch(), views)
  const remember = useRememberPage('wanted')
  const navigate = useNavigate({ from: '/wanted' })
  return (
    <WantedPage
      onSearch={(next) => {
        // From the current URL, so two changes before a redraw both stand.
        void navigate({
          search: (previous: WantedLink) => ({
            ...resolveWanted(previous, views),
            ...next,
            page: next.page ?? 1,
          }),
        })
        remember(rememberWanted({ ...search, ...next }), Object.keys(next))
      }}
      search={search}
    />
  )
}
