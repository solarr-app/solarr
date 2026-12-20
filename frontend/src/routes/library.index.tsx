import { createFileRoute } from '@tanstack/react-router'

import { validateLibrarySearch } from '../routing/library-return'

export const Route = createFileRoute('/library/')({
  // URL state is validated once, here, so the route and the scroll key read the
  // same trusted value and a hand-edited link degrades to the reader's view.
  validateSearch: validateLibrarySearch,
  staticData: { titleKey: 'page.library.title' },
})
