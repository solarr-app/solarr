import { createLazyFileRoute } from '@tanstack/react-router'

import { RequestTitlePage } from '../features/requests/request-title-page'

export const Route = createLazyFileRoute('/requests/$kind/$namespace/$value')({
  component: RequestTitleRoute,
})

function RequestTitleRoute() {
  const { kind, namespace, value } = Route.useParams()
  return <RequestTitlePage kind={kind} namespace={namespace} value={value} />
}
