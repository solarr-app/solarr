import { createLazyFileRoute } from '@tanstack/react-router'

import { AllRequestsPage } from '../features/requests/all-requests-page'
import { MyRequestsPage } from '../features/requests/my-requests-page'
import { usePermission } from '../shell/permissions'

function RequestsIndexRoute() {
  const isRequester = usePermission('requests.own')
  return isRequester ? <MyRequestsPage /> : <AllRequestsPage />
}

export const Route = createLazyFileRoute('/requests/')({
  component: RequestsIndexRoute,
})
