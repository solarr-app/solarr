import { useQuery } from '@tanstack/react-query'
import { createLazyFileRoute, useNavigate } from '@tanstack/react-router'

import { useInterfacePreferences } from '../api/preferences'
import { mediaKindsQuery } from '../api/queries'
import { LibraryPage } from '../features/library-page'
import { SetupChecklist } from '../features/setup-readiness'
import {
  rememberLibrary,
  resolveLibrary,
  useRememberPage,
  type LibraryLink,
} from '../routing/remembered'

export const Route = createLazyFileRoute('/library/')({
  component: LibraryRoute,
})

function LibraryRoute() {
  const preferences = useInterfacePreferences()
  const kinds = useQuery(mediaKindsQuery()).data
  const enabledKinds =
    kinds === undefined ? undefined : [...new Set(kinds.map((kind) => kind.presentationKind))]
  // What the URL leaves out is what the reader last chose here (ADR-0068).
  const views = preferences?.pages?.library
  const layout = preferences?.libraryLayout ?? null
  const search = resolveLibrary(Route.useSearch(), views, layout, enabledKinds)
  const remember = useRememberPage('library')
  // LazyRoute does not expose fullPath (createLazyFileRoute's Route type
  // omits it), so the literal path is used instead.
  const navigate = useNavigate({ from: '/library/' })
  // The library is the home, so a host that cannot add or download yet says
  // what is missing here, above the library itself.
  return (
    <>
      <SetupChecklist />
      <LibraryPage
        onSearch={(next) => {
          void navigate({
            // From the current URL, so two changes before a redraw both stand.
            // The router keeps parameters the route no longer reads, so a page
            // from a link written before the list scrolled is dropped here.
            search: (previous: LibraryLink) => ({
              ...resolveLibrary(previous, views, layout, enabledKinds),
              ...next,
              page: undefined,
            }),
          })
          const remembered = rememberLibrary({ ...search, ...next })
          remember(
            remembered.view,
            Object.keys(next),
            'view' in next ? remembered.layout : undefined,
          )
        }}
        search={search}
      />
    </>
  )
}
