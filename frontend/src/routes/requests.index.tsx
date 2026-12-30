import { createFileRoute } from '@tanstack/react-router'

/** A Requester's own requests, and their start page. */
export const Route = createFileRoute('/requests/')({
  staticData: { requester: true, requesterOnly: true, titleKey: 'page.requests.title' },
})
