import { createLazyFileRoute } from '@tanstack/react-router'

import { MyRequestsPage } from '../features/requests/my-requests-page'

export const Route = createLazyFileRoute('/requests/')({
  component: MyRequestsPage,
})
