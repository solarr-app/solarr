import { createFileRoute, redirect } from '@tanstack/react-router'

/** Legacy redirect to the canonical Discover person page. */
export const Route = createFileRoute('/requests/people/$namespace/$value')({
  beforeLoad: ({ params }) => {
    throw redirect({
      params,
      replace: true,
      to: '/discover/people/$namespace/$value',
    })
  },
  staticData: { permission: 'discover.browse', requester: true, titleKey: 'page.request.person' },
})
