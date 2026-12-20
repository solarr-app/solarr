import { createFileRoute } from '@tanstack/react-router'

import { diagnosticEntriesQuery } from '../api/diagnostics'
import { validateSystemSearch } from '../routing/system'

export const Route = createFileRoute('/system/events')({
  validateSearch: validateSystemSearch,
  loaderDeps: ({ search }) => search,
  loader: ({ context, deps }) => {
    void context.queryClient.prefetchQuery(diagnosticEntriesQuery(deps))
  },
  staticData: { titleKey: 'page.system.events.title' },
})
