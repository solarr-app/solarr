import { createFileRoute, redirect } from '@tanstack/react-router'

import { systemLanding, validateSystemSearch } from '../routing/system'

/**
 * `/system` opens Status. A bookmark or link from when `/system` held the log
 * still carries the log's filters, and those land on Events with them intact.
 * Replace, so Back does not bounce through the redirect.
 */
export const Route = createFileRoute('/system/')({
  beforeLoad: ({ location }) => {
    const search = location.search as Record<string, unknown>
    if (systemLanding(search) === '/system/events')
      throw redirect({ replace: true, search: validateSystemSearch(search), to: '/system/events' })
    throw redirect({ replace: true, to: '/system/status' })
  },
})
