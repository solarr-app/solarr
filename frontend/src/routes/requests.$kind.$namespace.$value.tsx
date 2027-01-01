import { createFileRoute, redirect } from '@tanstack/react-router'

/** Legacy redirect to the canonical Discover title page. */
export const Route = createFileRoute('/requests/$kind/$namespace/$value')({
  beforeLoad: ({ params }) => {
    throw redirect({
      params,
      replace: true,
      to: '/discover/$kind/$namespace/$value',
    })
  },
  staticData: { permission: 'discover.browse', requester: true, titleKey: 'page.request.title' },
})
