import { createFileRoute } from '@tanstack/react-router'

import { tagsQuery } from '../api/queries'

export const Route = createFileRoute('/settings/tags')({
  loader: ({ context }) => {
    void context.queryClient.prefetchQuery(tagsQuery())
  },
  staticData: { titleKey: 'page.settings.tags.title' },
})
