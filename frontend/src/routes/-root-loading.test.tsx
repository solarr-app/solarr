import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import {
  RouterContextProvider,
  createMemoryHistory,
  createRootRoute,
  createRouter,
} from '@tanstack/react-router'
import { renderToString } from 'react-dom/server'
import { afterEach, expect, test, vi } from 'vite-plus/test'

import type { SessionState } from '../shell/session-gate'
import { Route } from './__root'

/**
 * The root's choice of frame while the session resolves: the splash
 * stands in for the application, except on /login, whose own frame is the
 * answer for a reader with no session yet. Rendered after hydration, with the
 * real frames and splash around a marker for the page.
 */

const state = vi.hoisted(() => ({
  pathname: '/library',
  session: { kind: 'pending' } as SessionState,
}))

vi.mock('@tanstack/react-router', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@tanstack/react-router')>()),
  HeadContent: () => null,
  Navigate: () => <p>redirected</p>,
  Outlet: () => <p>page content</p>,
  Scripts: () => null,
  useLocation: () => ({ href: state.pathname, pathname: state.pathname }),
  useMatches: () => [],
}))
vi.mock('../api/live', () => ({ useChangeFeed: () => undefined }))
vi.mock('../shell/hydration', () => ({ useHydrated: () => true }))
vi.mock('../shell/session-gate', () => ({
  UnreachableHost: () => null,
  useHostSilent: () => false,
  useSessionState: () => state.session,
}))
vi.mock('../shell/loading', async (importOriginal) => ({
  ...(await importOriginal<typeof import('../shell/loading')>()),
  // It reads router state, which this render has none of.
  RouteProgress: () => null,
}))

const Root = Route.options.component
if (Root === undefined) throw new Error('the root route has no document component')

const router = createRouter({
  history: createMemoryHistory(),
  routeTree: createRootRoute(),
})

/** The real shell's links and reads need the router and query client it runs under. */
function drawRoot(): string {
  if (Root === undefined) throw new Error('the root route has no document component')
  return renderToString(
    <RouterContextProvider router={router}>
      <QueryClientProvider client={new QueryClient()}>
        <Root />
      </QueryClientProvider>
    </RouterContextProvider>,
  )
}

afterEach(() => {
  state.pathname = '/library'
  state.session = { kind: 'pending' }
})

test('a pending session shows the splash over a page kept mounted, hidden and inert', () => {
  const markup = drawRoot()
  expect(markup).toContain('<header')
  expect(markup).toContain('role="status"')
  expect(markup).toContain('Opening Solarr…')
  // Exactly one h1 in every state: the splash's, not the shell's page heading.
  expect(markup.match(/<h1/g)).toHaveLength(1)
  expect(markup).toMatch(/<h1 class="sr-only">Solarr<\/h1>/)
  // Mounted so its reads run beside the session read, but out of reach.
  expect(markup).toMatch(
    /<div aria-hidden="true" class="invisible contents" inert="">\s*<p>page content<\/p>/,
  )
})

test('the sign-in page is never covered by the splash', () => {
  state.pathname = '/login'
  const markup = drawRoot()
  expect(markup).not.toContain('<header')
  expect(markup).toContain('page content')
  expect(markup).not.toContain('Opening Solarr…')
})

test('an accepted session shows the page, not the splash', () => {
  state.session = {
    kind: 'accepted',
    session: {
      authenticated: true,
      externalSignIn: [],
      permissions: ['library.read'],
      principal: 'user',
      setupComplete: false,
      setupRequired: false,
      showsRequests: false,
      requestsEnabled: false,
      user: {
        authServerName: null,
        authSource: 'local',
        id: 3,
        role: 'viewer',
        username: 'viewer',
      },
      preferences: { libraryLayout: null },
    },
  }
  const markup = drawRoot()
  expect(markup).toContain('page content')
  expect(markup.match(/<h1/g)).toHaveLength(1)
  expect(markup).not.toContain('Opening Solarr…')
})
