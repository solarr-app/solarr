import { createFileRoute } from '@tanstack/react-router'

import { qualityDefinitionsQuery, qualityProfilesQuery } from '../api/queries'

export const Route = createFileRoute('/settings/profiles')({
  // Both reads are prefetched: a profile row names definitions, so a page that
  // loaded one without the other would render host ids until the second landed.
  loader: ({ context }) => {
    void context.queryClient.prefetchQuery(qualityProfilesQuery())
    void context.queryClient.prefetchQuery(qualityDefinitionsQuery())
  },
  staticData: { titleKey: 'page.settings.profiles.title' },
})
