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

import type { MovedSearch } from '../routing/moved'
import { Route as InterfaceRoute } from './settings.interface'
import { Route as NamingRoute } from './settings.naming'
import { Route as ParseRoute } from './settings.parse'
import { Route as RootFoldersRoute } from './settings.root-folders'
import { Route as SearchSweepRoute } from './settings.search-sweep'

/**
 * Five Settings sections were merged or moved. Bookmarks,
 * the browser's history and other people's links still name the old
 * addresses, so each answers with where its page lives now.
 */
const moved = [
  ['/settings/root-folders', RootFoldersRoute, '/settings/media-management'],
  ['/settings/naming', NamingRoute, '/settings/media-management'],
  ['/settings/search-sweep', SearchSweepRoute, '/settings/indexers'],
  ['/settings/parse', ParseRoute, '/system/parse'],
  ['/settings/interface', InterfaceRoute, '/preferences'],
] as const

type MovedRoute = (typeof moved)[number][1]

function landingFor(route: MovedRoute, search: Record<string, unknown>): unknown {
  const { beforeLoad, validateSearch } = route.options
  if (typeof validateSearch !== 'function' || beforeLoad === undefined)
    throw new Error('the old address no longer redirects')
  const validated = validateSearch(search) as MovedSearch
  try {
    void beforeLoad({ search: validated } as never)
  } catch (error) {
    return error
  }
  return undefined
}

test.each(moved)('%s opens its new address, replacing the old one', (_, route, landing) => {
  const thrown = landingFor(route, {})
  expect(isRedirect(thrown)).toBe(true)
  // Replace, so Back does not bounce through the old address.
  expect(thrown).toMatchObject({ options: { href: landing, replace: true } })
})

test.each(moved)('%s keeps a shared pseudo-locale on the way', (_, route, landing) => {
  expect(landingFor(route, { locale: 'en-XA' })).toMatchObject({
    options: { href: `${landing}?locale=en-XA`, replace: true },
  })
  // A locale this client has no catalog for is dropped rather than carried.
  expect(landingFor(route, { locale: 'xx-YY' })).toMatchObject({
    options: { href: landing, replace: true },
  })
})

function Where() {
  const location = useLocation()
  return <p data-testid="where">{`${location.pathname}${location.searchStr}`}</p>
}

test('following an old link replaces it in history with the new page', async () => {
  const root = createRootRoute({ component: Outlet })
  const library = createRoute({ component: Where, getParentRoute: () => root, path: '/library' })
  const old = createRoute({
    // The real redirect; this tree's root only lacks the app's router context.
    beforeLoad: (options) => ParseRoute.options.beforeLoad?.(options as never),
    getParentRoute: () => root,
    path: '/settings/parse',
    validateSearch: ParseRoute.options.validateSearch,
  })
  const parse = createRoute({ component: Where, getParentRoute: () => root, path: '/system/parse' })
  const history = createMemoryHistory({ initialEntries: ['/library'] })
  const router = createRouter({ history, routeTree: root.addChildren([library, old, parse]) })

  render(<RouterProvider router={router} />)
  expect(await screen.findByText('/library')).toBeInTheDocument()
  await router.navigate({ href: '/settings/parse?locale=en-XA' })

  expect(await screen.findByTestId('where')).toHaveTextContent('/system/parse?locale=en-XA')
  // Replaced, not pushed: one step back is where the reader came from.
  expect(history.length).toBe(2)
  history.back()
  expect(await screen.findByText('/library')).toBeInTheDocument()
})
