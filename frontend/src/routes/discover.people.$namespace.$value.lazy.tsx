import { createLazyFileRoute } from '@tanstack/react-router'

import { RequestPersonPage } from '../features/requests/request-person-page'

export const Route = createLazyFileRoute('/discover/people/$namespace/$value')({
  component: DiscoverPersonRoute,
})

function DiscoverPersonRoute() {
  const { namespace, value } = Route.useParams()
  return <RequestPersonPage namespace={namespace} value={value} />
}
