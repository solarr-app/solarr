import { createFileRoute } from '@tanstack/react-router'

import { healthReportQuery, hostStatusQuery } from '../api/diagnostics'

export const Route = createFileRoute('/system/status')({
  loader: ({ context }) => {
    void context.queryClient.prefetchQuery(healthReportQuery())
    void context.queryClient.prefetchQuery(hostStatusQuery())
  },
  staticData: { titleKey: 'page.system.status.title' },
})
