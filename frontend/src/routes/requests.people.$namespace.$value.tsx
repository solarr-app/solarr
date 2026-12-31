import { createFileRoute } from '@tanstack/react-router'

/** One person's biography and credits on the requests side. */
export const Route = createFileRoute('/requests/people/$namespace/$value')({
  staticData: { permission: 'requests.view', requester: true, titleKey: 'page.request.person' },
})
