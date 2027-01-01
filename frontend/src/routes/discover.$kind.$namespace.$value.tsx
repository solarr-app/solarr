import { createFileRoute } from '@tanstack/react-router'

/** One title on the Discover side, reached by the metadata source's own id. */
export const Route = createFileRoute('/discover/$kind/$namespace/$value')({
  staticData: { permission: 'discover.browse', requester: true, titleKey: 'page.request.title' },
})
