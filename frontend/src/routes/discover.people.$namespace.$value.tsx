import { createFileRoute } from '@tanstack/react-router'

/** One person's biography and credits on the Discover side. */
export const Route = createFileRoute('/discover/people/$namespace/$value')({
  staticData: { permission: 'discover.browse', requester: true, titleKey: 'page.request.person' },
})
