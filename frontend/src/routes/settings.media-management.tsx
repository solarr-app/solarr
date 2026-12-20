import { createFileRoute } from '@tanstack/react-router'

import { namingQuery } from '../api/naming'
import { rootFoldersQuery } from '../api/queries'

export const Route = createFileRoute('/settings/media-management')({
  loader: ({ context }) => {
    void context.queryClient.prefetchQuery(rootFoldersQuery())
    void context.queryClient.prefetchQuery(namingQuery())
  },
  staticData: { titleKey: 'page.settings.mediaManagement.title' },
})
