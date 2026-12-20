import {
  Outlet,
  RouterProvider,
  createMemoryHistory,
  createRootRoute,
  createRoute,
  createRouter,
  isRedirect,
  useLocation,
} from '@tanstack/react-router'
import { render, screen } from '@testing-library/react'
import { expect, test } from 'vite-plus/test'

import { providerSectionRoutes } from '../features/settings-sections'
import type { ProvidersSearch } from './settings.providers'
import { Route as ProvidersRoute } from './settings.providers'

/**
 * The old catch-all providers page is now one Settings section per
 * plugin kind. Setup readiness, Add, Cleanup, System and anyone's bookmark
 * still link to `/settings/providers?kind=…`, so that address answers with the
 * section for the kind it names.
 */
function landingFor(search: Record<string, unknown>): unknown {
  const validateSearch = ProvidersRoute.options.validateSearch
  const beforeLoad = ProvidersRoute.options.beforeLoad
  if (typeof validateSearch !== 'function' || beforeLoad === undefined)
    throw new Error('the providers route no longer redirects')
  const validated = validateSearch(search) as ProvidersSearch
  try {
    void beforeLoad({ search: validated } as never)
  } catch (error) {
    return error
  }
  return undefined
}

test.each([
  ['indexer', '/settings/indexers'],
  ['download-client', '/settings/download-clients'],
  ['notifier', '/settings/connect'],
  ['media-server', '/settings/media-servers'],
  ['metadata-provider', '/settings/metadata-sources'],
  // No kind, or one this client does not know, opened indexers before; it
  // still does rather than failing.
  [undefined, '/settings/indexers'],
  ['nonsense', '/settings/indexers'],
])('an old providers link for %s opens %s', (kind, landing) => {
  const thrown = landingFor({ kind })
  expect(isRedirect(thrown)).toBe(true)
  // Replace, so Back does not bounce through the old address.
  expect(thrown).toMatchObject({ options: { href: landing, replace: true } })
})

test.each([
  ['en-XA', '/settings/connect?locale=en-XA'],
  // A locale this client has no catalog for is dropped rather than carried.
  ['xx-YY', '/settings/connect'],
])('an old link carrying locale %s lands on %s', (locale, landing) => {
  expect(landingFor({ kind: 'notifier', locale })).toMatchObject({
    options: { href: landing, replace: true },
  })
})

function Where() {
  const location = useLocation()
  return <p data-testid="where">{`${location.pathname}${location.searchStr}`}</p>
}

test('following an old link replaces it in history with the section', async () => {
  const redirectOld = ProvidersRoute.options.beforeLoad
  if (redirectOld === undefined) throw new Error('the providers route no longer redirects')
  const root = createRootRoute({ component: Outlet })
  const library = createRoute({ component: Where, getParentRoute: () => root, path: '/library' })
  const providers = createRoute({
    // The real redirect; this tree's root only lacks the app's router context.
    beforeLoad: (options) => redirectOld(options as never),
    getParentRoute: () => root,
    path: '/settings/providers',
    validateSearch: ProvidersRoute.options.validateSearch,
  })
  const sections = Object.values(providerSectionRoutes).map((path) =>
    createRoute({ component: Where, getParentRoute: () => root, path }),
  )
  const history = createMemoryHistory({ initialEntries: ['/library'] })
  const router = createRouter({
    history,
    routeTree: root.addChildren([library, providers, ...sections]),
  })

  render(<RouterProvider router={router} />)
  expect(await screen.findByText('/library')).toBeInTheDocument()
  // Followed from inside the app, as the System page's links still are.
  await router.navigate({ href: '/settings/providers?kind=download-client&locale=en-XA' })

  expect(await screen.findByTestId('where')).toHaveTextContent(
    '/settings/download-clients?locale=en-XA',
  )
  // Replaced, not pushed: one step back is where the reader came from.
  expect(history.length).toBe(2)
  history.back()
  expect(await screen.findByText('/library')).toBeInTheDocument()
})
