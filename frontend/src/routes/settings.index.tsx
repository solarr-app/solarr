import { createFileRoute } from '@tanstack/react-router'

import { providerInstancesQuery, rootFoldersQuery, sessionKey, type Session } from '../api/queries'

export const Route = createFileRoute('/settings/')({
  // The setup checklist's reads, started with the page rather than after it,
  // and only for a role the checklist is drawn for.
  loader: ({ context }) => {
    const session = context.queryClient.getQueryData<Session>(sessionKey)
    if (!(session?.permissions.includes('settings.manage') ?? false)) return
    void context.queryClient.prefetchQuery(rootFoldersQuery())
    for (const kind of ['metadata-provider', 'indexer', 'download-client'] as const)
      void context.queryClient.prefetchQuery(providerInstancesQuery(kind))
  },
  staticData: { titleKey: 'page.settings.title' },
})
