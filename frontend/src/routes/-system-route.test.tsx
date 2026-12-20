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
import userEvent from '@testing-library/user-event'
import { expect, test } from 'vite-plus/test'

import { I18nProvider } from '../i18n/i18n-context'
import { expectNoAccessibilityViolations } from '../test/axe'
import { Route as SystemRoute } from './system'
import { Route as SystemEventsRoute } from './system.events'
import { Route as SystemIndexRoute } from './system.index'

/** What a route's `beforeLoad` threw, so a redirect can be read back. */
function thrownBy(run: () => unknown): unknown {
  try {
    run()
  } catch (error) {
    return error
  }
  return undefined
}

function landing(search: Record<string, unknown>): unknown {
  const beforeLoad = SystemIndexRoute.options.beforeLoad
  if (beforeLoad === undefined) throw new Error('the system index redirects nowhere')
  return thrownBy(() => beforeLoad({ location: { search } } as never))
}

test('/system opens Status, replacing itself so Back does not bounce', () => {
  const thrown = landing({})
  expect(isRedirect(thrown)).toBe(true)
  expect(thrown).toMatchObject({ options: { replace: true, to: '/system/status' } })
})

test.each([
  [
    { component: 'diagnostics', level: 'warning' },
    { component: 'diagnostics', level: 'warning' },
  ],
  [{ page: 3 }, { level: 'info', page: 3 }],
  // A hand-edited level is still a link to the log; it opens unfiltered.
  [{ level: 'debug' }, { level: 'info', page: 1 }],
])('an old log link %o lands on Events with %o', (search, expected) => {
  const thrown = landing(search)
  expect(isRedirect(thrown)).toBe(true)
  expect(thrown).toMatchObject({
    options: { replace: true, search: expected, to: '/system/events' },
  })
})

function Location() {
  const location = useLocation()
  return <p data-testid="system-route">{location.href}</p>
}

async function renderSystemJourney(initialPath: string) {
  const component = SystemRoute.options.component
  const validateSearch = SystemEventsRoute.options.validateSearch
  if (component === undefined || typeof validateSearch !== 'function')
    throw new Error('the system routes lost their layout or search')
  const root = createRootRoute({
    component: () => (
      <I18nProvider locale="en">
        <main>
          <Outlet />
        </main>
      </I18nProvider>
    ),
  })
  const section = createRoute({ component, getParentRoute: () => root, path: '/system' })
  const index = createRoute({
    beforeLoad: (options) => SystemIndexRoute.options.beforeLoad?.(options as never),
    getParentRoute: () => section,
    path: '/',
  })
  const status = createRoute({ component: Location, getParentRoute: () => section, path: 'status' })
  const events = createRoute({
    component: Location,
    getParentRoute: () => section,
    path: 'events',
    validateSearch,
  })
  const parse = createRoute({ component: Location, getParentRoute: () => section, path: 'parse' })
  const router = createRouter({
    history: createMemoryHistory({ initialEntries: [initialPath] }),
    routeTree: root.addChildren([section.addChildren([index, status, events, parse])]),
  })
  // Resolve the redirect and the matched routes before the first render. On a
  // loaded machine the first render after a cold start took longer than
  // findBy's one second, and the test failed on an empty body.
  await router.load()
  return render(<RouterProvider router={router} />)
}

test('System pages reach each other by keyboard, and an old log link keeps its filters', async () => {
  const user = userEvent.setup()
  const { container } = await renderSystemJourney('/system?level=warning&component=diagnostics')

  const location = await screen.findByTestId('system-route')
  expect(location.textContent).toMatch(/^\/system\/events\?/)
  const kept = new URLSearchParams(location.textContent?.split('?')[1])
  expect(kept.get('level')).toBe('warning')
  expect(kept.get('component')).toBe('diagnostics')

  const nav = screen.getByRole('navigation', { name: 'System sections' })
  const links = [...nav.querySelectorAll('a')]
  expect(links.map((link) => [link.textContent, link.getAttribute('href')])).toEqual([
    ['Status', '/system/status'],
    ['Events', '/system/events'],
    // A diagnostic that configures nothing, beside the other two.
    ['Parse a release', '/system/parse'],
  ])
  expect(screen.getByRole('link', { name: 'Events' })).toHaveAttribute('aria-current', 'page')

  await user.tab()
  expect(screen.getByRole('link', { name: 'Status' })).toHaveFocus()
  await user.keyboard('{Enter}')
  expect(await screen.findByText('/system/status')).toBeInTheDocument()
  expect(screen.getByRole('link', { name: 'Status' })).toHaveAttribute('aria-current', 'page')
  expect(screen.getByRole('link', { name: 'Events' })).not.toHaveAttribute('aria-current')
  await expectNoAccessibilityViolations(container)
})

test('a bare /system address renders Status under the System navigation', async () => {
  await renderSystemJourney('/system')
  expect(await screen.findByText('/system/status')).toBeInTheDocument()
  expect(screen.getByRole('navigation', { name: 'System sections' })).toBeInTheDocument()
})
