import { createFileRoute } from '@tanstack/react-router'

/** One title as a Requester sees it, reached by the metadata source's own id. */
export const Route = createFileRoute('/requests/$kind/$namespace/$value')({
  staticData: { requester: true, requesterOnly: true, titleKey: 'page.request.title' },
})
