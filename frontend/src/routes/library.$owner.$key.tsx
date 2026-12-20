import { createFileRoute } from '@tanstack/react-router'

import { targetQuery } from '../api/queries'

export const Route = createFileRoute('/library/$owner/$key')({
  loader: ({ context, params }) => {
    void context.queryClient.prefetchQuery(targetQuery(params.owner, params.key))
  },
  // The page draws the title's name as its `h1`; the top bar leads back.
  staticData: { back: 'library', titleKey: 'page.target.title' },
})
