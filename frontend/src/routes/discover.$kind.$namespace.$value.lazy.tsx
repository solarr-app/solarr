import { createLazyFileRoute } from '@tanstack/react-router'

import { RequestTitlePage } from '../features/requests/request-title-page'

export const Route = createLazyFileRoute('/discover/$kind/$namespace/$value')({
  component: DiscoverTitleRoute,
})

function DiscoverTitleRoute() {
  const { kind, namespace, value } = Route.useParams()
  return <RequestTitlePage kind={kind} namespace={namespace} value={value} />
}
