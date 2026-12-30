import { createFileRoute } from '@tanstack/react-router'

/** A Requester's own requests (their start page), or everyone's requests for an admin. */
export const Route = createFileRoute('/requests/')({
  staticData: { permission: 'requests.view', requester: true, titleKey: 'page.requests.title' },
})
