import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, expect, test, vi } from 'vite-plus/test'

import { wideLayoutQuery } from '../design/use-media-query'
import { expectNoAccessibilityViolations } from '../test/axe'
import { setMedia } from '../test/media'
import { renderApp, sessionFor } from '../test/render'
import { RequestsShell } from './requests-shell'

function stubRequests(counts: { all?: number; mine?: number } = {}) {
  const asked: string[] = []
  vi.stubGlobal(
    'fetch',
    vi.fn((input: string | URL | Request) => {
      const raw = typeof input === 'string' ? input : input instanceof URL ? input.href : input.url
      const { pathname } = new URL(raw, 'http://solarr.invalid')
      asked.push(pathname)
      if (pathname === '/api/v1/requests') {
        return Promise.resolve(
          Response.json(Array.from({ length: counts.all ?? 0 }, (_, i) => ({ id: i + 1 }))),
        )
      }
      if (pathname === '/api/v1/requests/mine') {
        return Promise.resolve(
          Response.json(Array.from({ length: counts.mine ?? 0 }, (_, i) => ({ id: i + 1 }))),
        )
      }
      return Promise.resolve(Response.json([]))
    }),
  )
  return asked
}

afterEach(() => {
  vi.unstubAllGlobals()
})

test('wide admin view shows Solarr brand without Requests pill, Discover, All Requests count, Manage link, and no admin chrome', async () => {
  setMedia({ [wideLayoutQuery]: true })
  const asked = stubRequests({ all: 4 })
  const admin = sessionFor('admin', 'nico')

  const { container } = renderApp(
    <RequestsShell
      account={admin.user}
      activity={<span data-testid="request-notice">Notice</span>}
      headingInPage
      isRequester={false}
      requestsEnabled
      title="Discover"
    >
      <h1>Discover</h1>
      <p>Feed body</p>
    </RequestsShell>,
    { initialPath: '/discover', session: admin },
  )

  const header = await screen.findByRole('banner')
  const brand = within(header).getByRole('link', { name: 'Solarr' })
  expect(brand).toHaveAttribute('href', '/discover')
  expect(within(brand).queryByText('Requests')).not.toBeInTheDocument()

  const nav = within(header).getByRole('navigation', { name: 'Sections' })
  const discover = within(nav).getByRole('link', { name: 'Discover' })
  expect(discover).toHaveAttribute('aria-current', 'page')
  expect(discover).toHaveAttribute('href', '/discover')

  const requestsLink = await within(nav).findByRole('link', { name: /^Requests.*4/i })
  expect(requestsLink).not.toHaveAttribute('aria-current')
  expect(requestsLink).toHaveAttribute('href', '/requests')
  expect(within(nav).queryByRole('link', { name: 'Calendar' })).not.toBeInTheDocument()

  expect(within(header).getByRole('link', { name: 'Manage' })).toHaveAttribute(
    'href',
    expect.stringMatching(/^\/library/),
  )
  expect(within(header).getByTestId('request-notice')).toBeInTheDocument()
  expect(within(header).getByRole('button', { name: /nico/i })).toBeInTheDocument()

  expect(screen.queryByTestId('shell-search')).not.toBeInTheDocument()
  expect(screen.queryByRole('button', { name: /sidebar/i })).not.toBeInTheDocument()
  expect(asked).toContain('/api/v1/requests')
  expect(asked).not.toContain('/api/v1/requests/mine')

  await expectNoAccessibilityViolations(container)
})

test('Manage return link stays inside Library when start page is Discover or Automatic after setup', async () => {
  setMedia({ [wideLayoutQuery]: true })
  stubRequests({ all: 1 })
  const admin = {
    ...sessionFor('admin', 'nico'),
    preferences: { libraryLayout: null, startPage: null },
    requestsEnabled: false,
    setupComplete: true,
  }

  renderApp(
    <RequestsShell
      account={admin.user}
      headingInPage
      isRequester={false}
      requestsEnabled={false}
      title="Discover"
    >
      <h1>Discover</h1>
    </RequestsShell>,
    { initialPath: '/discover', session: admin },
  )

  const header = await screen.findByRole('banner')
  const nav = within(header).getByRole('navigation', { name: 'Sections' })
  expect(within(nav).getByRole('link', { name: 'Discover' })).toBeInTheDocument()
  expect(await within(nav).findByRole('link', { name: /^Requests.*1/i })).toBeInTheDocument()
  expect(within(header).getByRole('link', { name: 'Manage' })).toHaveAttribute(
    'href',
    expect.stringMatching(/^\/library/),
  )
})

test('marks the Requests nav item current on /requests', async () => {
  setMedia({ [wideLayoutQuery]: true })
  stubRequests({ all: 2 })
  const admin = sessionFor('admin', 'nico')

  renderApp(
    <RequestsShell
      account={admin.user}
      headingInPage
      isRequester={false}
      requestsEnabled
      title="Requests"
    >
      <h1>All requests</h1>
    </RequestsShell>,
    { initialPath: '/requests', session: admin },
  )

  const nav = await screen.findByRole('navigation', { name: 'Sections' })
  expect(within(nav).getByRole('link', { name: 'Discover' })).not.toHaveAttribute('aria-current')
  const requestsLink = await within(nav).findByRole('link', { name: /^Requests.*2/i })
  expect(requestsLink).toHaveAttribute('aria-current', 'page')
})

test('editor polls myRequestsQuery for own count and sees Manage button even when requests are off', async () => {
  setMedia({ [wideLayoutQuery]: true })
  const asked = stubRequests({ all: 9, mine: 2 })
  const editor = { ...sessionFor('editor', 'ed'), requestsEnabled: false }

  renderApp(
    <RequestsShell
      account={editor.user}
      headingInPage
      isRequester={false}
      requestsEnabled={false}
      title="Discover"
    >
      <h1>Discover</h1>
    </RequestsShell>,
    { initialPath: '/discover', session: editor },
  )

  const header = await screen.findByRole('banner')
  const nav = within(header).getByRole('navigation', { name: 'Sections' })
  expect(within(nav).getByRole('link', { name: 'Discover' })).toHaveAttribute(
    'aria-current',
    'page',
  )
  expect(await within(nav).findByRole('link', { name: /My requests.*2/i })).toBeInTheDocument()
  expect(within(nav).queryByRole('link', { name: 'Calendar' })).not.toBeInTheDocument()
  expect(within(header).getByRole('link', { name: 'Manage' })).toHaveAttribute(
    'href',
    expect.stringMatching(/^\/library/),
  )
  expect(asked).toContain('/api/v1/requests/mine')
  expect(asked).not.toContain('/api/v1/requests')
})

test('viewer hides Requests tab, makes zero list fetches, and still sees Discover and Manage when requests are off', async () => {
  setMedia({ [wideLayoutQuery]: true })
  const asked = stubRequests({ all: 5, mine: 3 })
  const viewer = { ...sessionFor('viewer', 'vera'), requestsEnabled: false }

  renderApp(
    <RequestsShell
      account={viewer.user}
      headingInPage
      isRequester={false}
      requestsEnabled={false}
      title="Discover"
    >
      <h1>Discover</h1>
    </RequestsShell>,
    { initialPath: '/discover', session: viewer },
  )

  const header = await screen.findByRole('banner')
  const nav = within(header).getByRole('navigation', { name: 'Sections' })
  expect(within(nav).getByRole('link', { name: 'Discover' })).toHaveAttribute(
    'aria-current',
    'page',
  )
  expect(within(nav).queryByRole('link', { name: /requests/i })).not.toBeInTheDocument()
  expect(within(nav).queryByRole('link', { name: 'Calendar' })).not.toBeInTheDocument()
  expect(within(header).getByRole('link', { name: 'Manage' })).toHaveAttribute(
    'href',
    expect.stringMatching(/^\/library/),
  )
  expect(asked).toEqual([])
})

test('wide requester view shows Discover, My requests, Calendar, and no Manage button', async () => {
  setMedia({ [wideLayoutQuery]: true })
  const asked = stubRequests({ mine: 3 })
  const requester = sessionFor('requester', 'alex')

  renderApp(
    <RequestsShell
      account={requester.user}
      headingInPage
      isRequester
      requestsEnabled
      title="Discover"
    >
      <h1>Discover</h1>
    </RequestsShell>,
    { initialPath: '/discover', session: requester },
  )

  const header = await screen.findByRole('banner')
  const brand = within(header).getByRole('link', { name: 'Solarr' })
  expect(brand).toHaveAttribute('href', '/discover')

  const nav = within(header).getByRole('navigation', { name: 'Sections' })
  expect(within(nav).getByRole('link', { name: 'Discover' })).toHaveAttribute(
    'aria-current',
    'page',
  )
  expect(await within(nav).findByRole('link', { name: /My requests.*3/i })).toBeInTheDocument()
  expect(within(nav).getByRole('link', { name: 'Calendar' })).toHaveAttribute(
    'href',
    expect.stringMatching(/^\/calendar/),
  )
  expect(within(header).queryByRole('link', { name: 'Manage' })).not.toBeInTheDocument()
  expect(asked).toContain('/api/v1/requests/mine')
  expect(asked).not.toContain('/api/v1/requests')
})

test('disabled requester hides nav, hides Manage, and skips request count reads', async () => {
  setMedia({ [wideLayoutQuery]: true })
  const asked = stubRequests({ mine: 5 })
  const requester = { ...sessionFor('requester', 'alex'), requestsEnabled: false }

  renderApp(
    <RequestsShell
      account={requester.user}
      isRequester
      requestsEnabled={false}
      showNav={false}
      title="Requests"
    >
      <p>Requests are off.</p>
    </RequestsShell>,
    { initialPath: '/discover', session: requester },
  )

  expect(await screen.findByRole('heading', { level: 1, name: 'Requests' })).toBeInTheDocument()
  expect(screen.queryByRole('navigation', { name: 'Sections' })).not.toBeInTheDocument()
  expect(screen.queryByRole('link', { name: 'Manage' })).not.toBeInTheDocument()
  expect(screen.getByRole('button', { name: /alex/i })).toBeInTheDocument()
  expect(asked).toEqual([])
})

test('narrow viewport collapses nav and Manage into the drawer', async () => {
  setMedia({ [wideLayoutQuery]: false })
  stubRequests({ all: 1 })
  const admin = sessionFor('admin', 'nico')
  const user = userEvent.setup()

  renderApp(
    <RequestsShell
      account={admin.user}
      headingInPage
      isRequester={false}
      requestsEnabled
      title="Discover"
    >
      <h1>Discover</h1>
    </RequestsShell>,
    { initialPath: '/discover', session: admin },
  )

  const header = await screen.findByRole('banner')
  expect(within(header).queryByRole('navigation', { name: 'Sections' })).not.toBeInTheDocument()
  expect(within(header).queryByRole('link', { name: 'Manage' })).not.toBeInTheDocument()

  await user.click(within(header).getByRole('button', { name: 'Sections' }))

  const drawer = await screen.findByRole('dialog', { name: 'Sections' })
  await waitFor(() => {
    expect(within(drawer).getByRole('link', { name: 'Discover' })).toHaveAttribute(
      'href',
      '/discover',
    )
    expect(within(drawer).getByRole('link', { name: /^Requests/i })).toHaveAttribute(
      'href',
      '/requests',
    )
    expect(within(drawer).getByRole('link', { name: 'Manage' })).toHaveAttribute(
      'href',
      expect.stringMatching(/^\/library/),
    )
    expect(within(drawer).queryByRole('link', { name: 'Calendar' })).not.toBeInTheDocument()
  })
})
