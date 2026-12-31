import { createLazyFileRoute } from '@tanstack/react-router'

import { RequestPersonPage } from '../features/requests/request-person-page'

export const Route = createLazyFileRoute('/requests/people/$namespace/$value')({
  component: RequestPersonRoute,
})

function RequestPersonRoute() {
  const { namespace, value } = Route.useParams()
  return <RequestPersonPage namespace={namespace} value={value} />
}
