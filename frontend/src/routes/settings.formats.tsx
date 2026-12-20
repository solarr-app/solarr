import { createFileRoute } from '@tanstack/react-router'

import { customFormatsQuery } from '../api/queries'

export const Route = createFileRoute('/settings/formats')({
  loader: ({ context }) => {
    void context.queryClient.prefetchQuery(customFormatsQuery())
  },
  staticData: { titleKey: 'page.settings.formats.title' },
})
