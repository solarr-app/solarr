import { RouterProvider } from '@tanstack/react-router'
import { hydrate } from '@tanstack/react-router/ssr/client'
import { act, cleanup, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, expect, test, vi } from 'vite-plus/test'

import { sessionKey, type Permission, type Role } from '../api/queries'
import { trackedRequestsKey } from '../api/request-jobs'
import { wideLayoutQuery } from '../design/use-media-query'
import { getRouter } from '../router'
import { librarySearchDefaults } from '../routing/state'
import { setMedia } from '../test/media'

/**
 * A Requester is offered, loads and renders nothing but their own pages. These
 * run the application's own router and root over a stubbed host.
 */

type Account = {
  id: number
  role: Role
  permissions: readonly Permission[]
  showsRequests?: boolean
  requestsEnabled?: boolean
}

const requester: Account = { id: 3, permissions: ['requests.own'], role: 'requester' }
const viewer: Account = { id: 2, permissions: ['library.read', 'discover.browse'], role: 'viewer' }
const editor: Account = {
  id: 4,
  permissions: ['library.manage', 'library.read', 'discover.browse'],
  role: 'editor',
}
const admin: Account = {
  id: 1,
  permissions: [
    'library.manage',
    'library.read',
    'discover.browse',
    'requests.view',
    'settings.manage',
    'users.manage',
  ],
  role: 'admin',
}

const marked = [
  '/',
  '/calendar',
  '/discover/',
  '/discover/$kind/$namespace/$value',
  '/discover/people/$namespace/$value',
  '/preferences',
  '/requests/',
  '/requests/$kind/$namespace/$value',
  '/requests/people/$namespace/$value',
]

function sessionBody({
  id,
  permissions,
  requestsEnabled = true,
  role,
  showsRequests = false,
}: Account) {
  return {
    authenticated: true,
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
      shell: { start_page: 'queue' },
      version: 1,
    },
    principal: 'user',
    requests_enabled: requestsEnabled,
    setup_required: false,
    shows_requests: showsRequests,
    user: { id, role, username: `account-${id}` },
  }
}

/** A host that answers the session, and records every address it is asked. */
function host(account: Account) {
  const asked: string[] = []
  const state = {
    account,
    asked,
    answer: (_path: string): Response | Promise<Response> => Response.json([]),
  }
  vi.stubGlobal(
    'fetch',
    vi.fn((request: Request) => {
      const { pathname } = new URL(request.url)
      asked.push(pathname)
      if (pathname === '/api/v1/session') {
        return Promise.resolve(Response.json(sessionBody(state.account)))
      }
      return Promise.resolve(state.answer(pathname))
    }),
  )
  return state
}

const beyondSession = (asked: readonly string[]) =>
  asked.filter((path) => path !== '/api/v1/session')

const outsideRequesterArea = (asked: readonly string[]) =>
  asked.filter((path) => path !== '/api/v1/session' && !path.startsWith('/api/v1/requests/'))

function open(path: string) {
  window.history.replaceState({}, '', path)
  const router = getRouter()
  render(<RouterProvider router={router} />)
  return router
}

const queryClientOf = (router: ReturnType<typeof getRouter>) => router.options.context.queryClient

const notFound = () => screen.findByRole('heading', { level: 1, name: 'Not found' })

afterEach(() => {
  vi.unstubAllGlobals()
  window.history.replaceState({}, '', '/')
  delete (window as { $_TSR?: unknown }).$_TSR
})

test('every route is closed unless marked', async () => {
  const state = host(requester)
  const router = open('/requests')
  await screen.findByRole('heading', { level: 1, name: 'Requests' })
  const routes = Object.values(router.routesById)
  expect(
    routes
      .filter((route) => route.options.staticData?.requester === true)
      .map((route) => route.fullPath)
      .sort((a, b) => a.localeCompare(b)),
  ).toEqual(marked)

  const closed = routes.filter(
    (route) =>
      !route.isRoot &&
      route.fullPath !== '/login' &&
      !marked.includes(route.fullPath) &&
      // A pathless layout has no address of its own.
      !route.id.endsWith('/_activity'),
  )
  expect(closed.length).toBeGreaterThan(20)
  for (const route of closed) {
    const before = state.asked.length
    await act(() => router.navigate({ href: route.fullPath.replace(/\$\w+/g, 'x') }))
    await notFound()
    // Its chunk was not fetched either.
    expect({ lazy: (route as { _lazy?: unknown })._lazy, path: route.fullPath }).toEqual({
      lazy: undefined,
      path: route.fullPath,
    })
    expect(beyondSession(state.asked.slice(before))).toEqual([])
  }
  expect(outsideRequesterArea(state.asked)).toEqual([])
})

test('a library link shows the ordinary not-found page, for a held title and an unknown one', async () => {
  const state = host(requester)
  const router = open('/library/movie/held')
  await notFound()
  const main = () => screen.getByRole('main').innerHTML
  const held = main()

  await act(() => router.navigate({ href: '/library/movie/unknown' }))
  await notFound()
  expect(main()).toBe(held)
  await act(() => router.navigate({ href: '/no/such/page' }))
  await notFound()
  expect(main()).toBe(held)

  expect(screen.queryByRole('link', { name: 'Library' })).not.toBeInTheDocument()
  expect(screen.getByRole('link', { name: 'Go to the home page' })).toHaveAttribute(
    'href',
    '/requests',
  )
  expect(beyondSession(state.asked)).toEqual([])
})

test('a pasted link, hydrated over the prerendered shell, loads nothing either', async () => {
  const state = host(requester)
  window.history.replaceState({}, '', '/library/movie/held')
  const router = getRouter()
  // As the SPA shell leaves it: the root alone is already loaded, so its own
  // gate does not run for this first load.
  const [root] = router.matchRoutes('/')
  if (root === undefined) throw new Error('no root match')
  Object.assign(window, {
    $_TSR: {
      buffer: [],
      h: () => undefined,
      router: {
        manifest: { routes: {} },
        matches: [{ i: root.id.replaceAll('/', '#'), s: 'success', ssr: true, u: Date.now() }],
      },
    },
  })
  await act(() => hydrate(router))
  render(<RouterProvider router={router} />)

  await notFound()
  expect(beyondSession(state.asked)).toEqual([])
})

test('preloading a link reads nothing', async () => {
  const state = host(requester)
  const router = open('/requests')
  await screen.findByText('You have not requested anything yet.')
  const before = state.asked.length

  await act(async () => {
    await router.preloadRoute({
      params: { key: 'held', owner: 'movie' },
      search: librarySearchDefaults,
      to: '/library/$owner/$key',
    })
    await router.preloadRoute({ to: '/settings/users' })
  })
  expect(beyondSession(state.asked.slice(before))).toEqual([])
})

test('the menu holds Discover, My requests and Calendar only, and the start page opens Discover', async () => {
  const state = host(requester)
  setMedia({ [wideLayoutQuery]: true })
  const router = open('/')
  await screen.findByRole('heading', { level: 1, name: 'Discover' })
  expect(router.state.location.pathname).toBe('/discover')

  const menu = screen.getByRole('navigation', { name: 'Sections' })
  expect(
    within(menu)
      .getAllByRole('link')
      .map((link) => link.textContent),
  ).toEqual(['Discover', 'My requests', 'Calendar'])
  for (const brand of screen.getAllByRole('link', { name: /^Solarr/ })) {
    expect(brand).toHaveAttribute('href', '/discover')
  }
  expect(screen.queryByTestId('shell-search')).not.toBeInTheDocument()
  await userEvent.keyboard('{Control>}k{/Control}/')
  expect(screen.queryByRole('dialog')).not.toBeInTheDocument()

  // Requester calendar reads only its own dates, never the library calendar.
  await act(() => router.navigate({ href: '/calendar' }))
  await screen.findByRole('heading', { level: 1, name: 'Calendar' })
  await act(async () => new Promise((resolve) => setTimeout(resolve, 50)))
  // Neither change feed, library calendar nor activity notices.
  expect(outsideRequesterArea(state.asked)).toEqual([])
})

test('quick search and its shortcuts are absent while the session is still pending', async () => {
  const asked: string[] = []
  let answerSession = (_response: Response) => {}
  vi.stubGlobal(
    'fetch',
    vi.fn((request: Request) => {
      const { pathname } = new URL(request.url)
      asked.push(pathname)
      if (pathname === '/api/v1/session') {
        return new Promise<Response>((resolve) => {
          answerSession = resolve
        })
      }
      return Promise.resolve(Response.json([]))
    }),
  )
  setMedia({ [wideLayoutQuery]: true })
  window.history.replaceState({}, '', '/requests')
  const router = getRouter()
  const [root] = router.matchRoutes('/')
  if (root === undefined) throw new Error('no root match')
  Object.assign(window, {
    $_TSR: {
      buffer: [],
      h: () => undefined,
      router: {
        manifest: { routes: {} },
        matches: [{ i: root.id.replaceAll('/', '#'), s: 'success', ssr: true, u: Date.now() }],
      },
    },
  })
  await act(() => hydrate(router))
  render(<RouterProvider router={router} />)

  await screen.findByRole('banner')
  await waitFor(() => expect(asked).toContain('/api/v1/session'))
  expect(screen.queryByTestId('shell-search')).not.toBeInTheDocument()
  await userEvent.keyboard('{Control>}k{/Control}{Meta>}k{/Meta}/')
  expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
  expect(beyondSession(asked)).toEqual([])

  answerSession(Response.json(sessionBody(requester)))
  await screen.findByRole('heading', { level: 1, name: 'Requests' })
  expect(screen.queryByTestId('shell-search')).not.toBeInTheDocument()
  expect(outsideRequesterArea(asked)).toEqual([])
})

test('Preferences shows password, date and appearance, without start page and notices', async () => {
  host(requester)
  open('/preferences')
  await screen.findByRole('group', { name: 'Dates and times' })

  const appearance = screen.getByRole('region', { name: 'Appearance' })
  expect(within(appearance).getByRole('button', { name: /Theme/ })).toBeInTheDocument()
  expect(within(appearance).getByRole('radio', { name: 'Compact' })).toBeInTheDocument()
  expect(screen.getByRole('button', { name: /First day of the week/ })).toBeInTheDocument()
  expect(screen.getByRole('button', { name: /^Account:/ })).toBeInTheDocument()
  expect(screen.queryByRole('button', { name: /Start page/ })).not.toBeInTheDocument()
  expect(screen.queryByRole('group', { name: 'Notices' })).not.toBeInTheDocument()
  // Nor does it speak of library pages a Requester lacks.
  expect(screen.queryByText(/filters you last chose/)).not.toBeInTheDocument()
})

test('the requests list page is not found for a viewer', async () => {
  host(viewer)
  const router = open('/requests')
  await notFound()
  await act(() => router.navigate({ href: '/requests?tab=requests' }))
  await notFound()
})

test('another identity drops every read and closes the page it may not open', async () => {
  const state = host(admin)
  const router = open('/preferences')
  await screen.findByRole('button', { name: /Start page/ })
  const queryClient = queryClientOf(router)
  queryClient.setQueryData(['users'], ['held'])

  // A change of preferences alone keeps what was read.
  act(() => {
    queryClient.setQueryData(sessionKey, (session: object) => ({
      ...session,
      preferences: null,
    }))
  })
  expect(queryClient.getQueryData(['users'])).toEqual(['held'])

  // An answer still in flight under the old account.
  let answer = (_response: Response) => {}
  state.answer = () =>
    new Promise<Response>((resolve) => {
      answer = resolve
    })
  const late = queryClient.prefetchQuery({
    queryFn: () =>
      fetch(new Request(`${window.location.origin}/api/v1/tags`)).then((r) => r.json()),
    queryKey: ['tags'],
  })

  state.account = requester
  await act(() => queryClient.refetchQueries({ queryKey: sessionKey }))
  expect(queryClient.getQueryData(['users'])).toBeUndefined()
  answer(Response.json(['old account']))
  await act(() => late)
  expect(queryClient.getQueryData(['tags'])).toBeUndefined()

  await act(() => router.navigate({ href: '/settings/users' }))
  await notFound()
  state.answer = () => Response.json([])
  state.account = admin
  await act(() => queryClient.refetchQueries({ queryKey: sessionKey }))
  await screen.findByRole('heading', { name: 'Users' })
})

test('a page open under another account turns into not found', async () => {
  const state = host(admin)
  const router = open('/settings/users')
  await screen.findByRole('heading', { name: 'Users' })
  const before = state.asked.length

  state.account = requester
  await act(() => queryClientOf(router).refetchQueries({ queryKey: sessionKey }))
  await notFound()
  expect(beyondSession(state.asked.slice(before))).toEqual([])
})

test('a sign-in in another tab makes this one ask who it is', async () => {
  const state = host(admin)
  const router = open('/preferences')
  await screen.findByRole('button', { name: /Start page/ })
  queryClientOf(router).setQueryData(['users'], ['held'])

  state.account = requester
  const other = new BroadcastChannel('solarr-session')
  other.postMessage('changed')

  await waitFor(() => expect(queryClientOf(router).getQueryData(['users'])).toBeUndefined())
  await waitFor(() =>
    expect(screen.queryByRole('button', { name: /Start page/ })).not.toBeInTheDocument(),
  )
  other.close()
})

test('the operator sidebar offers the Discover footer switch instead of Requests, without reading request lists', async () => {
  const state = host({ ...admin, showsRequests: true })
  setMedia({ [wideLayoutQuery]: true })
  open('/preferences')
  await screen.findByRole('button', { name: /Start page/ })
  const sidebar = screen.getByRole('complementary', { name: 'Sections' })
  const menu = within(sidebar).getByRole('navigation', { name: 'Sections' })
  expect(within(menu).queryByRole('link', { name: 'Requests' })).not.toBeInTheDocument()
  expect(within(sidebar).getByRole('link', { name: 'Discover' })).toHaveAttribute(
    'href',
    '/discover',
  )
  expect(
    state.asked.filter((path) => path === '/api/v1/requests' || path === '/api/v1/users'),
  ).toEqual([])
})

test('/requests shows an admin everyone’s requests', async () => {
  const state = host({ ...admin, showsRequests: true })
  state.answer = (path) =>
    Response.json(
      path === '/api/v1/requests'
        ? [
            {
              expected: null,
              files: 1,
              id: 10,
              items: 1,
              key: 'dune',
              kind: 'movie',
              namespace: 'tmdb',
              owner: 'movie',
              part: null,
              part_label: null,
              requested_at: '2026-12-27T10:00:00Z',
              so_far: false,
              status: 'available',
              title: 'Dune',
              username: 'mia',
              value: '438631',
              year: 2021,
            },
          ]
        : [],
    )
  open('/requests')
  expect(await screen.findByTestId('all-requests-list')).toHaveTextContent('Dune (2021)')
})

test('a viewer has no /requests page', async () => {
  const state = host(viewer)
  open('/requests')
  await notFound()
  expect(state.asked).not.toContain('/api/v1/requests')
})

test('an admin and a viewer can open a discover title page even while requests are off', async () => {
  const state = host({ ...admin, requestsEnabled: false, showsRequests: false })
  state.answer = (path) =>
    path === '/api/v1/requests/titles/movie/tmdb/438631/explore'
      ? Response.json({
          budget: null,
          cast: [],
          collection: null,
          crew: [],
          external_links: [],
          original_country: '',
          original_language: '',
          original_title: '',
          recommendations: [],
          revenue: null,
          similar: [],
          tagline: '',
        })
      : path === '/api/v1/requests/titles/movie/tmdb/438631'
        ? Response.json({
            abridged: null,
            authors: [],
            certification: null,
            collection_position: null,
            collection_title: null,
            digital_release: null,
            genres: [],
            has_backdrop: false,
            has_poster: false,
            holding: null,
            kind: 'movie',
            namespace: 'tmdb',
            narrators: [],
            network: null,
            original_title: 'Dune',
            overview: 'Desert.',
            parts: null,
            physical_release: null,
            publisher: null,
            rating: null,
            rating_votes: null,
            requestable: true,
            requests: [],
            runtime_minutes: 155,
            status: null,
            studio: null,
            theatrical_release: null,
            title: 'Dune',
            trailer_id: null,
            value: '438631',
            year: 2021,
          })
        : Response.json([])
  const router = open('/requests/movie/tmdb/438631')
  expect(await screen.findByRole('heading', { level: 1, name: 'Dune (2021)' })).toBeInTheDocument()
  expect(router.state.location.pathname).toBe('/discover/movie/tmdb/438631')

  state.account = { ...viewer, requestsEnabled: false }
  const viewerRouter = open('/requests/movie/tmdb/438631')
  expect(await screen.findByRole('heading', { level: 1, name: 'Dune (2021)' })).toBeInTheDocument()
  expect(viewerRouter.state.location.pathname).toBe('/discover/movie/tmdb/438631')
})

const signedOut = {
  authenticated: false,
  permissions: [],
  preferences: null,
  principal: null,
  requests_enabled: false,
  setup_required: false,
  shows_requests: false,
  user: null,
}

/** Signs in at `/login?redirect=…` to the given account and says where that lands. */
async function signInTo(account: Account, redirect: string) {
  let signedIn = false
  vi.stubGlobal(
    'fetch',
    vi.fn((request: Request) => {
      const { pathname } = new URL(request.url)
      if (pathname !== '/api/v1/session') return Promise.resolve(Response.json([]))
      if (request.method === 'POST') signedIn = true
      return Promise.resolve(Response.json(signedIn ? sessionBody(account) : signedOut))
    }),
  )
  const router = open(`/login?redirect=${encodeURIComponent(redirect)}`)
  await userEvent.type(await screen.findByLabelText(/Username/), 'kid')
  await userEvent.type(screen.getByLabelText(/Password/), 'password')
  await userEvent.click(screen.getByRole('button', { name: /Sign in/ }))
  await waitFor(() => expect(router.state.location.pathname).not.toBe('/login'))
  await act(async () => new Promise((resolve) => setTimeout(resolve, 50)))
  return router.state.location.pathname
}

test.each([
  // A viewer made a Requester is not sent back to a page now closed.
  [requester, '/library', '/discover'],
  [requester, '/library/movie/held?view=table', '/discover'],
  [requester, '/settings/users', '/discover'],
  [requester, '/requests/movie/tmdb/1', '/discover/movie/tmdb/1'],
  [requester, '/calendar', '/calendar'],
  [admin, '/settings/users', '/settings/users'],
])('signing in as %o to %s ends on %s', async (account, target, landing) => {
  expect(await signInTo(account, target)).toBe(landing)
})

test.each([
  [requester, '/library', '/discover'],
  [requester, '/calendar', '/calendar'],
  [viewer, '/settings/users', '/settings/users'],
])('%o already signed in, sent to login with %s, lands on %s', async (account, target, landing) => {
  host(account)
  const router = open(`/login?redirect=${encodeURIComponent(target)}`)
  await waitFor(() => expect(router.state.location.pathname).toBe(landing))
})

test.each([
  [requester, '/discover'],
  // Its start page, as before.
  [viewer, '/queue'],
])('with the host down, / waits, then sends %o to %s', async (account, landing) => {
  let down = true
  vi.stubGlobal(
    'fetch',
    vi.fn((request: Request) => {
      if (down) return Promise.reject(new TypeError('Failed to fetch'))
      const { pathname } = new URL(request.url)
      return Promise.resolve(
        Response.json(pathname === '/api/v1/session' ? sessionBody(account) : []),
      )
    }),
  )
  const router = open('/')
  const retry = await screen.findByRole('button', { name: 'Try again' })
  expect(router.state.location.pathname).toBe('/')

  down = false
  await userEvent.click(retry)
  await waitFor(() => expect(router.state.location.pathname).toBe(landing))
})

test('while requests are off, admins and editors can still open /requests while viewers get 404', async () => {
  const editor: Account = {
    id: 4,
    permissions: ['library.manage', 'library.read', 'discover.browse'],
    role: 'editor',
  }
  const state = host({ ...admin, requestsEnabled: false, showsRequests: false })
  setMedia({ [wideLayoutQuery]: true })
  const adminRouter = open('/requests')
  expect(await screen.findByRole('heading', { level: 1, name: 'Requests' })).toBeInTheDocument()
  expect(state.asked).toContain('/api/v1/requests')

  state.account = { ...editor, requestsEnabled: false, showsRequests: false }
  await act(() => queryClientOf(adminRouter).invalidateQueries({ queryKey: sessionKey }))
  expect(await screen.findByText('You have not requested anything yet.')).toBeInTheDocument()

  state.account = { ...viewer, requestsEnabled: false, showsRequests: false }
  await act(() => queryClientOf(adminRouter).invalidateQueries({ queryKey: sessionKey }))
  await notFound()
})

test.each(['/', '/calendar', '/library/movie/dune'])(
  'while requests are off, a Requester at %s sees only the off page and polls no request route',
  async (path) => {
    const state = host({ ...requester, requestsEnabled: false })
    setMedia({ [wideLayoutQuery]: true })
    const router = open(path)

    expect(
      await screen.findByText('Requests are switched off. Ask your admin.'),
    ).toBeInTheDocument()
    expect(screen.queryByRole('heading', { level: 1, name: 'Not found' })).not.toBeInTheDocument()
    expect(screen.queryByRole('link', { name: 'Requests' })).not.toBeInTheDocument()
    expect(screen.queryByRole('link', { name: 'Calendar' })).not.toBeInTheDocument()
    expect(beyondSession(state.asked)).toEqual([])

    // Switching requests back on makes their pages appear without a reload.
    state.account = { ...requester, requestsEnabled: true }
    await act(() => queryClientOf(router).invalidateQueries({ queryKey: sessionKey }))
    await waitFor(() =>
      expect(
        screen.queryByText('Requests are switched off. Ask your admin.'),
      ).not.toBeInTheDocument(),
    )
    if (path === '/library/movie/dune') {
      await notFound()
    } else if (path === '/calendar') {
      expect(await screen.findByRole('heading', { level: 1, name: 'Calendar' })).toBeInTheDocument()
    } else {
      await waitFor(() => expect(router.state.location.pathname).toBe('/discover'))
      expect(await screen.findByRole('heading', { level: 1, name: 'Discover' })).toBeInTheDocument()
    }
  },
)

test('while requests are off, a Requester can still open Preferences', async () => {
  const state = host({ ...requester, requestsEnabled: false })
  open('/preferences')
  expect(await screen.findByRole('heading', { level: 1, name: 'Preferences' })).toBeInTheDocument()
  expect(screen.queryByText('Requests are switched off. Ask your admin.')).not.toBeInTheDocument()
  expect(beyondSession(state.asked)).toEqual([])
})

test('a Requester tab whose poll is refused with requests_off switches to the off page', async () => {
  const state = host({ ...requester, requestsEnabled: true })
  const router = open('/requests')
  await screen.findByRole('heading', { level: 1, name: 'Requests' })

  state.account = { ...requester, requestsEnabled: false }
  state.answer = () =>
    Response.json(
      { detail: { code: 'requests_off', message: 'Requests are switched off.' } },
      { status: 403 },
    )
  await act(() => queryClientOf(router).refetchQueries({ queryKey: ['requests', 'mine'] }))

  expect(await screen.findByText('Requests are switched off. Ask your admin.')).toBeInTheDocument()
})

test('a feed that keeps failing is only news while the host answers nothing else either', async () => {
  setMedia({ [wideLayoutQuery]: true })
  const state = host(viewer)
  const answering = globalThis.fetch
  let isDown = false
  vi.stubGlobal(
    'fetch',
    vi.fn((request: Request) =>
      isDown || new URL(request.url).pathname === '/api/v1/events'
        ? Promise.resolve(new Response(null, { status: 504 }))
        : answering(request),
    ),
  )
  const router = open('/preferences')
  await screen.findByRole('heading', { level: 1, name: 'Preferences' })
  await waitFor(() =>
    expect(state.asked.filter((path) => path === '/api/v1/session').length).toBeGreaterThan(1),
  )
  expect(screen.queryByText('Reconnecting')).not.toBeInTheDocument()

  isDown = true
  await act(() => queryClientOf(router).invalidateQueries({ queryKey: sessionKey }))
  expect(await screen.findByText('Reconnecting')).toBeInTheDocument()
  // The page stays: the host said last that the reader is signed in.
  expect(screen.getByRole('heading', { level: 1, name: 'Preferences' })).toBeInTheDocument()
})

test('an admin on /requests sees the standalone requests shell and can return to Manage', async () => {
  setMedia({ [wideLayoutQuery]: true })
  host({ ...admin, requestsEnabled: true, showsRequests: true })
  const user = userEvent.setup()
  const router = open('/requests')

  await screen.findByRole('link', { name: 'Discover' })
  const header = screen.getByRole('banner')
  const nav = within(header).getByRole('navigation', { name: 'Sections' })
  expect(within(nav).getByRole('link', { name: 'Discover' })).toBeInTheDocument()
  expect(within(nav).getByRole('link', { name: /^Requests/ })).toBeInTheDocument()
  expect(within(nav).queryByRole('link', { name: 'Calendar' })).not.toBeInTheDocument()
  expect(screen.queryByTestId('shell-search')).not.toBeInTheDocument()
  expect(screen.queryByRole('link', { name: 'Library' })).not.toBeInTheDocument()

  await user.click(within(header).getByRole('link', { name: 'Manage' }))

  await waitFor(() => expect(router.state.location.pathname).toBe('/queue'))
  expect(await screen.findByTestId('shell-search')).toBeInTheDocument()
  expect(screen.getByRole('link', { name: 'Library' })).toBeInTheDocument()
})

test('an admin on a discover title page uses the standalone requests shell while /calendar stays in the manage shell', async () => {
  setMedia({ [wideLayoutQuery]: true })
  host({ ...admin, requestsEnabled: true, showsRequests: true })

  const router = open('/discover/movie/tmdb/438631')
  expect(await screen.findByRole('link', { name: 'Back to discovery' })).toBeInTheDocument()
  expect(screen.queryByTestId('shell-search')).not.toBeInTheDocument()
  expect(screen.getByRole('link', { name: 'Manage' })).toBeInTheDocument()

  await act(() => router.navigate({ href: '/calendar' }))
  expect(await screen.findByTestId('shell-search')).toBeInTheDocument()
  expect(screen.getByRole('link', { name: 'Library' })).toBeInTheDocument()
})

test('a Requester uses the standalone requests shell across /discover, /calendar, and /preferences', async () => {
  setMedia({ [wideLayoutQuery]: true })
  host({ ...requester, requestsEnabled: true })
  const router = open('/discover')

  await screen.findByRole('link', { name: 'Discover' })
  const header = screen.getByRole('banner')
  const nav = within(header).getByRole('navigation', { name: 'Sections' })
  expect(within(nav).getByRole('link', { name: 'Discover' })).toBeInTheDocument()
  expect(within(nav).getByRole('link', { name: /^My requests/ })).toBeInTheDocument()
  expect(within(nav).getByRole('link', { name: 'Calendar' })).toBeInTheDocument()
  expect(screen.queryByRole('link', { name: 'Manage' })).not.toBeInTheDocument()
  expect(screen.queryByRole('button', { name: /sidebar/i })).not.toBeInTheDocument()

  await act(() => router.navigate({ to: '/preferences' }))
  expect(await screen.findByRole('heading', { level: 1, name: 'Preferences' })).toBeInTheDocument()
  expect(
    within(screen.getByRole('banner')).getByRole('navigation', { name: 'Sections' }),
  ).toBeInTheDocument()
  expect(screen.queryByRole('button', { name: /sidebar/i })).not.toBeInTheDocument()
})

test('RequestNotices mounts for admins and editors even when requests are off, for enabled requesters, and never for viewers or disabled requesters', async () => {
  setMedia({ [wideLayoutQuery]: true })
  const seeded = [
    {
      error: null,
      id: 'notice-1',
      partLabel: null,
      partsCount: 0,
      phase: 'requested' as const,
      title: 'Dune',
    },
  ]

  const cases: readonly {
    account: Account
    path: string
    expectToast: boolean
  }[] = [
    { account: { ...admin, requestsEnabled: false }, path: '/discover', expectToast: true },
    { account: { ...editor, requestsEnabled: false }, path: '/discover', expectToast: true },
    { account: { ...requester, requestsEnabled: true }, path: '/discover', expectToast: true },
    { account: { ...requester, requestsEnabled: false }, path: '/preferences', expectToast: false },
    { account: { ...viewer, requestsEnabled: true }, path: '/discover', expectToast: false },
  ]

  for (const testCase of cases) {
    host(testCase.account)
    const router = open(testCase.path)
    await screen.findByRole('banner')
    act(() => {
      queryClientOf(router).setQueryData(trackedRequestsKey, seeded)
    })
    if (testCase.expectToast) {
      expect(await screen.findByText(/Dune/)).toBeInTheDocument()
    } else {
      await waitFor(() => expect(screen.queryByText(/Dune/)).not.toBeInTheDocument())
    }
    cleanup()
  }
})

test('unmatched /requests/* paths do not render RequestsShell for a viewer or poll request counts', async () => {
  setMedia({ [wideLayoutQuery]: true })
  const viewerState = host({ ...viewer, requestsEnabled: true })
  open('/requests/bogus')
  await notFound()
  expect(screen.getByRole('complementary', { name: 'Sections' })).toBeInTheDocument()
  expect(
    within(screen.getByRole('banner')).queryByRole('link', { name: 'Discover' }),
  ).not.toBeInTheDocument()
  expect(viewerState.asked.filter((path) => path.startsWith('/api/v1/requests'))).toEqual([])
})

test('unmatched /requests/* paths do not poll /api/v1/requests/mine for a Requester', async () => {
  setMedia({ [wideLayoutQuery]: true })
  const requesterState = host({ ...requester, requestsEnabled: true })
  open('/requests/bogus')
  await notFound()
  expect(beyondSession(requesterState.asked)).toEqual([])
})
