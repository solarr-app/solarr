import { createFileRoute } from '@tanstack/react-router'

/** One title on the requests side, reached by the metadata source's own id. */
export const Route = createFileRoute('/requests/$kind/$namespace/$value')({
  staticData: { permission: 'requests.view', requester: true, titleKey: 'page.request.title' },
})
