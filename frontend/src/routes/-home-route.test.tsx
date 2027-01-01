import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import {
  Outlet,
  RouterProvider,
  createMemoryHistory,
  createRootRoute,
  createRoute,
  createRouter,
  isRedirect,
} from '@tanstack/react-router'
import { render, screen } from '@testing-library/react'
import { afterEach, expect, test, vi } from 'vite-plus/test'

import { AppearanceProvider } from '../design/appearance-context'
import { I18nProvider } from '../i18n/i18n-context'
import type { LibrarySearch } from '../routing/state'
import { Route as IndexRoute } from './index'
import { Route as LibraryRoute } from './library.index'
import { Route as LibraryLazyRoute } from './library.index.lazy'
import { Route as LoginRoute } from './login'
import { Route as RootRoute } from './__root'
import { sessionKey, type Permission } from '../api/queries'
import { getRouter } from '../router'
import { sessionFor } from '../test/render'

/** The host's own session answer for a signed-in administrator (ADR-0054). */
const adminSession = {
  authenticated: true,
  permissions: ['library.manage', 'library.read', 'settings.manage', 'users.manage'],
  principal: 'user',
  setup_required: false,
  user: { id: 1, role: 'admin', username: 'admin' },
  preferences: {
    library: {
      default_layout: null,
      views: {
        list: { facts: null },
        poster: { facts: null, size: null },
        table: { columns: null },
      },
    },
    notices: { muted: [] },
    version: 1,
  },
}

afterEach(() => {
  vi.unstubAllGlobals()
})

const validate = (search: Record<string, unknown>): LibrarySearch => {
  const validateSearch = LibraryRoute.options.validateSearch
  if (typeof validateSearch !== 'function') throw new Error('the library route validates no search')
  // The route options type the validator loosely; the route declares LibrarySearch.
  return validateSearch(search) as LibrarySearch
}

/** What a route's `beforeLoad` threw, so a redirect can be read back. */
async function thrownBy(run: () => unknown): Promise<unknown> {
  try {
    await run()
  } catch (error) {
    return error
  }
  return undefined
}

function sessionPayload(
  overrides: Partial<{
    authenticated: boolean
    permissions: readonly Permission[]
    role: 'admin' | 'editor' | 'viewer' | 'requester'
    setupComplete: boolean
    startPage: 'discover' | 'library' | 'wanted' | 'calendar' | 'queue' | null
    requestsEnabled: boolean
    id: number
  }> = {},
) {
  const role = overrides.role ?? 'viewer'
  const permissions = overrides.permissions ?? sessionFor(role).permissions
  return {
    authenticated: overrides.authenticated ?? true,
    permissions,
    preferences: {
      library: {
        default_layout: null,
        views: {
          list: { facts: null },
          poster: { facts: null, size: null },
          table: { columns: null },
        },
      },
      notices: { muted: [] },
      shell: { start_page: overrides.startPage ?? null },
      version: 2,
    },
    principal: 'user',
    requests_enabled: overrides.requestsEnabled ?? true,
    setup_complete: overrides.setupComplete ?? false,
    setup_required: false,
    shows_requests: false,
    user: { id: overrides.id ?? 3, role, username: role },
  }
}

test('Automatic / awaits a fresh session: setupComplete false lands on /library, true lands on /discover', async () => {
  const beforeLoad = IndexRoute.options.beforeLoad
  if (beforeLoad === undefined) throw new Error('the root route redirects nowhere')

  const freshClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  freshClient.setQueryData(sessionKey, {
    ...sessionFor('admin'),
    preferences: { libraryLayout: null, startPage: null },
    setupComplete: false,
  })
  vi.stubGlobal(
    'fetch',
    vi.fn(() =>
      Promise.resolve(Response.json(sessionPayload({ role: 'admin', setupComplete: true }))),
    ),
  )
  const toDiscover = await thrownBy(() =>
    beforeLoad({
      context: { queryClient: freshClient },
      matches: [],
      search: { locale: 'en-XA' },
    } as never),
  )
  expect(isRedirect(toDiscover)).toBe(true)
  expect(toDiscover).toMatchObject({ options: { href: '/discover?locale=en-XA', replace: true } })

  const staleTrueClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  staleTrueClient.setQueryData(sessionKey, {
    ...sessionFor('admin'),
    preferences: { libraryLayout: null, startPage: null },
    setupComplete: true,
  })
  vi.stubGlobal(
    'fetch',
    vi.fn(() =>
      Promise.resolve(Response.json(sessionPayload({ role: 'admin', setupComplete: false }))),
    ),
  )
  const toLibrary = await thrownBy(() =>
    beforeLoad({
      context: { queryClient: staleTrueClient },
      matches: [],
      search: {},
    } as never),
  )
  expect(isRedirect(toLibrary)).toBe(true)
  expect(toLibrary).toMatchObject({ options: { replace: true, to: '/library' } })
})

test('explicit startPage library stays on /library even when setupComplete is true', async () => {
  const beforeLoad = IndexRoute.options.beforeLoad
  if (beforeLoad === undefined) throw new Error('the root route redirects nowhere')
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  queryClient.setQueryData(sessionKey, {
    ...sessionFor('admin'),
    preferences: { libraryLayout: null, startPage: 'library' as const },
    setupComplete: true,
  })
  const thrown = await thrownBy(() =>
    beforeLoad({ context: { queryClient }, matches: [], search: {} } as never),
  )
  expect(isRedirect(thrown)).toBe(true)
  expect(thrown).toMatchObject({ options: { replace: true, to: '/library' } })
})

test('the root opens the start page the reader chose, keeping a shared locale', async () => {
  const beforeLoad = IndexRoute.options.beforeLoad
  if (beforeLoad === undefined) throw new Error('the root route redirects nowhere')
  const session = {
    ...sessionFor('viewer'),
    preferences: { libraryLayout: null, startPage: 'calendar' as const },
  }
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  queryClient.setQueryData(sessionKey, session)
  const thrown = await thrownBy(() =>
    beforeLoad({ context: { queryClient }, matches: [], search: { locale: 'en-XA' } } as never),
  )
  expect(isRedirect(thrown)).toBe(true)
  expect(thrown).toMatchObject({ options: { href: '/calendar?locale=en-XA', replace: true } })
})

test('the root opens Discover when chosen by a discover.browse role even with requests off, else falls back to Library', async () => {
  const beforeLoad = IndexRoute.options.beforeLoad
  if (beforeLoad === undefined) throw new Error('the root route redirects nowhere')

  for (const session of [
    {
      ...sessionFor('admin'),
      preferences: { libraryLayout: null, startPage: 'discover' as const },
      requestsEnabled: false,
    },
    {
      ...sessionFor('viewer'),
      preferences: { libraryLayout: null, startPage: 'discover' as const },
      requestsEnabled: false,
    },
  ]) {
    const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    queryClient.setQueryData(sessionKey, session)
    const toDiscover = await thrownBy(() =>
      beforeLoad({ context: { queryClient }, matches: [], search: { locale: 'en-XA' } } as never),
    )
    expect(isRedirect(toDiscover)).toBe(true)
    expect(toDiscover).toMatchObject({ options: { href: '/discover?locale=en-XA', replace: true } })
  }

  const noDiscover = {
    ...sessionFor('viewer'),
    permissions: ['library.read'] as const,
    preferences: { libraryLayout: null, startPage: 'discover' as const },
    requestsEnabled: true,
  }
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  queryClient.setQueryData(sessionKey, noDiscover)
  const toLibrary = await thrownBy(() =>
    beforeLoad({ context: { queryClient }, matches: [], search: {} } as never),
  )
  expect(isRedirect(toLibrary)).toBe(true)
  expect(toLibrary).toMatchObject({ options: { replace: true, to: '/library' } })
})

test('unreachable host on / preserves the unreachable-host error UI without redirecting', async () => {
  vi.stubGlobal(
    'fetch',
    vi.fn(() => Promise.resolve(Response.json({ detail: 'down' }, { status: 503 }))),
  )
  window.history.replaceState({}, '', '/')
  const router = getRouter()
  render(<RouterProvider router={router} />)

  expect(await screen.findByText('Cannot reach this host')).toBeInTheDocument()
  expect(router.state.location.pathname).toBe('/')
})

test('account switch during fresh / session read lands on the new account start page', async () => {
  const beforeLoad = IndexRoute.options.beforeLoad
  if (beforeLoad === undefined) throw new Error('the root route redirects nowhere')

  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  queryClient.setQueryData(sessionKey, {
    ...sessionFor('admin'),
    preferences: { libraryLayout: null, startPage: null },
    setupComplete: false,
  })
  vi.stubGlobal(
    'fetch',
    vi.fn(() =>
      Promise.resolve(
        Response.json(
          sessionPayload({ id: 9, role: 'viewer', setupComplete: false, startPage: 'wanted' }),
        ),
      ),
    ),
  )
  const toWanted = await thrownBy(() =>
    beforeLoad({ context: { queryClient }, matches: [], search: {} } as never),
  )
  expect(isRedirect(toWanted)).toBe(true)
  expect(toWanted).toMatchObject({ options: { href: '/wanted', replace: true } })

  queryClient.setQueryData(sessionKey, {
    ...sessionFor('admin'),
    preferences: { libraryLayout: null, startPage: null },
    setupComplete: false,
  })
  vi.stubGlobal(
    'fetch',
    vi.fn(() =>
      Promise.resolve(
        Response.json(sessionPayload({ id: 10, role: 'requester', setupComplete: false })),
      ),
    ),
  )
  const toDiscover = await thrownBy(() =>
    beforeLoad({ context: { queryClient }, matches: [], search: {} } as never),
  )
  expect(isRedirect(toDiscover)).toBe(true)
  expect(toDiscover).toMatchObject({ options: { href: '/discover', replace: true } })
})

test('a shared pseudo-locale link to the root keeps its locale in the library', async () => {
  const { beforeLoad, validateSearch } = IndexRoute.options
  if (beforeLoad === undefined || typeof validateSearch !== 'function') {
    throw new Error('the root route neither validates nor redirects')
  }
  const search = validateSearch({ locale: 'en-XA' })
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  queryClient.setQueryData(sessionKey, {
    ...sessionFor('viewer'),
    preferences: { libraryLayout: null, startPage: 'library' as const },
  })
  const thrown = await thrownBy(() =>
    beforeLoad({ context: { queryClient }, matches: [], search } as never),
  )
  expect(thrown).toMatchObject({ options: { search: { locale: 'en-XA' }, to: '/library' } })
  // An unknown locale is not carried along.
  expect(validateSearch({ locale: 'xx-YY' })).toEqual({})
})

test('a library address that names no usable layout leaves the layout to the reader default', () => {
  // The page fills in the account's saved default, then posters (ADR-0062).
  expect(validate({}).view).toBeUndefined()
  // A hand-edited layout degrades to the default rather than to an error.
  expect(validate({ view: 'mosaic' }).view).toBeUndefined()
  expect(validate({ view: 'list' }).view).toBe('list')
  expect(validate({ view: 'table' }).view).toBe('table')
})

test.each([
  // The root opens the reader's start page.
  [undefined, '/'],
  ['https://evil.example/', '/'],
  ['//evil.example/', '/'],
  ['/queue?state=failed', '/queue?state=failed'],
])('a signed-in reader sent to login with %s lands on %s', async (target, landing) => {
  const beforeLoad = LoginRoute.options.beforeLoad
  if (beforeLoad === undefined) throw new Error('the login route redirects nowhere')
  const context = {
    // A viewer is led where the address says; `landingFor` owns the other case.
    landing: (_session: unknown, address: string) => address,
    queryClient: {
      ensureQueryData: () => Promise.resolve(sessionFor('viewer')),
      getQueryData: () => undefined,
    },
  }
  const thrown = await thrownBy(() =>
    beforeLoad({ context, matches: [], search: { redirect: target } } as never),
  )
  expect(isRedirect(thrown)).toBe(true)
  expect(thrown).toMatchObject({ options: { href: landing } })
})

test('a host with no account sends every page to sign-in, which keeps it for the first admin', async () => {
  // Creating the first admin takes the setup code from the log (ADR-0066);
  // until then the application behind the gate must not render.
  const setup = {
    authenticated: false,
    permissions: [],
    principal: null,
    setupComplete: false,
    setupRequired: true,
    showsRequests: false,
    requestsEnabled: false,
    user: null,
  }
  const context = {
    queryClient: {
      ensureQueryData: () => Promise.resolve(setup),
      getQueryData: () => undefined,
    },
  }
  const gate = RootRoute.options.beforeLoad
  const login = LoginRoute.options.beforeLoad
  if (gate === undefined || login === undefined) throw new Error('a gate is missing')

  const thrown = await thrownBy(() =>
    gate({ context, location: { href: '/queue', pathname: '/queue' } } as never),
  )
  expect(isRedirect(thrown)).toBe(true)
  expect(thrown).toMatchObject({ options: { search: { redirect: '/queue' }, to: '/login' } })
  expect(await thrownBy(() => login({ context, matches: [], search: {} } as never))).toBeUndefined()
})

test('the library route states unfinished setup above the library', async () => {
  vi.stubGlobal(
    'fetch',
    vi.fn((request: Request) => {
      const { pathname } = new URL(request.url)
      if (pathname === '/api/v1/session') return Promise.resolve(Response.json(adminSession))
      if (pathname === '/api/v1/root-folders') return Promise.resolve(Response.json([]))
      if (pathname === '/api/v1/library') {
        return Promise.resolve(
          Response.json({ items: [], page: 1, page_size: 50, pages: 1, total: 0 }),
        )
      }
      // No provider of any kind is configured yet; tags are empty too.
      return Promise.resolve(Response.json([]))
    }),
  )
  const Page = LibraryLazyRoute.options.component
  if (Page === undefined) throw new Error('the library route draws nothing')
  const root = createRootRoute({
    component: () => (
      <I18nProvider locale="en">
        <AppearanceProvider>
          <Outlet />
        </AppearanceProvider>
      </I18nProvider>
    ),
  })
  // The real route's id and search validation, with its real lazy component.
  const section = createRoute({ getParentRoute: () => root, path: 'library' })
  const index = createRoute({
    component: Page,
    getParentRoute: () => section,
    path: '/',
    validateSearch: LibraryRoute.options.validateSearch,
  })
  const others = [
    '/discover',
    '/settings/media-management',
    '/settings/indexers',
    '/settings/download-clients',
    '/settings/metadata-sources',
  ].map((path) => createRoute({ component: () => null, getParentRoute: () => root, path }))
  const router = createRouter({
    history: createMemoryHistory({ initialEntries: ['/library/'] }),
    routeTree: root.addChildren([section.addChildren([index]), ...others]),
  })
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })

  render(
    <QueryClientProvider client={queryClient}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  )

  const checklist = await screen.findByTestId('setup-checklist')
  const library = await screen.findByText('Nothing in the library yet')
  expect(checklist.compareDocumentPosition(library) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
})
