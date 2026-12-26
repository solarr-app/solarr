import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, expect, test, vi } from 'vite-plus/test'

import { expectNoAccessibilityViolations } from '../test/axe'
import type { RssSyncResponse, SearchSweepResponse } from '../api/generated/types.gen'
import { renderApp, sessionFor } from '../test/render'
import { SearchSweepPage } from './search-sweep-page'

type Recorded = { body: unknown; method: string; path: string }

const sweep: SearchSweepResponse = {
  budget: 50,
  enabled: true,
  interval_hours: 12,
  last_finished: '2026-10-10T08:30:00+00:00',
  last_started: '2026-10-10T08:29:00+00:00',
  last_summary:
    'searched 3 of 10 due items: 1 grabbed, 1 with no releases returned, 1 with releases found but none accepted; 7 still due, 0 downloading, 2 not aired',
  next_due: '2026-10-10T20:29:00+00:00',
  running: true,
}

const rss: RssSyncResponse = {
  enabled: true,
  interval_minutes: 15,
  last_finished: '2026-10-10T08:45:00+00:00',
  last_started: '2026-10-10T08:44:00+00:00',
  last_summary: 'read 120 releases from 2 of 2 indexers; 1 of 1 match judged, 1 grabbed',
  next_due: '2026-10-10T08:59:00+00:00',
  running: true,
}

function stubHost(
  current: SearchSweepResponse,
  put?: (body: unknown) => Response,
  feeds: { current: RssSyncResponse; put?: (body: unknown) => Response } = { current: rss },
) {
  const requests: Recorded[] = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (request: Request) => {
      const path = new URL(request.url).pathname
      const body = request.method === 'PUT' ? await request.clone().json() : null
      requests.push({ body, method: request.method, path })
      if (path === '/api/v1/settings/rss-sync')
        return request.method === 'PUT' && feeds.put !== undefined
          ? feeds.put(body)
          : Response.json(feeds.current)
      if (path !== '/api/v1/settings/search-sweep')
        return Response.json({ detail: 'no route' }, { status: 404 })
      return request.method === 'PUT' && put !== undefined ? put(body) : Response.json(current)
    }),
  )
  return requests
}

afterEach(() => vi.unstubAllGlobals())

test('the schedule and the last pass are shown, and saving sends the three numbers', async () => {
  const requests = stubHost(sweep, () =>
    Response.json({ ...sweep, budget: 80, enabled: false, interval_hours: 24, next_due: null }),
  )
  const user = userEvent.setup()
  const { container } = renderApp(<SearchSweepPage />)

  const enabled = await screen.findByRole('checkbox', { name: 'Search automatically' })
  expect(enabled).toBeChecked()
  const interval = screen.getByRole('textbox', { name: 'Every (hours)' })
  const budget = screen.getByRole('textbox', { name: 'Items per pass' })
  expect(interval).toHaveValue('12')
  expect(budget).toHaveValue('50')
  expect(screen.getByText(/searched 3 of 10 due items: 1 grabbed/)).toBeInTheDocument()
  expect(screen.queryByText(/does not run scheduled tasks/)).not.toBeInTheDocument()
  await expectNoAccessibilityViolations(container)

  await user.click(enabled)
  await user.clear(interval)
  await user.type(interval, '24')
  await user.clear(budget)
  await user.type(budget, '80')
  await user.click(screen.getByRole('button', { name: 'Save' }))

  expect(await screen.findByText('Automatic search settings saved.')).toBeInTheDocument()
  expect(requests.filter((request) => request.method === 'PUT')).toEqual([
    {
      body: { budget: 80, enabled: false, interval_hours: 24 },
      method: 'PUT',
      path: '/api/v1/settings/search-sweep',
    },
  ])
  // The host's answer replaces the status: off has no next pass.
  await waitFor(() => expect(screen.getByText('Off')).toBeInTheDocument())
})

test('values outside the host range are refused before anything is sent', async () => {
  const requests = stubHost(sweep)
  const user = userEvent.setup()
  renderApp(<SearchSweepPage />)

  const interval = await screen.findByRole('textbox', { name: 'Every (hours)' })
  await user.clear(interval)
  await user.type(interval, '169')
  expect(screen.getByText('Enter a whole number from 1 to 168.')).toBeInTheDocument()
  expect(screen.getByRole('button', { name: 'Save' })).toBeDisabled()

  await user.clear(interval)
  await user.type(interval, '6')
  const budget = screen.getByRole('textbox', { name: 'Items per pass' })
  await user.clear(budget)
  await user.type(budget, '501')
  expect(screen.getByText('Enter a whole number from 1 to 500.')).toBeInTheDocument()
  expect(screen.getByRole('button', { name: 'Save' })).toBeDisabled()
  expect(requests.filter((request) => request.method === 'PUT')).toEqual([])
})

test('a host without scheduled tasks says no pass will start, and an off sweep has no next pass', async () => {
  stubHost({
    ...sweep,
    enabled: false,
    last_finished: null,
    last_started: null,
    last_summary: '',
    next_due: null,
    running: false,
  })
  renderApp(<SearchSweepPage />)

  expect(
    await screen.findByText(/This host does not run scheduled tasks, so no pass/),
  ).toBeInTheDocument()
  expect(screen.getByText('No pass has run yet')).toBeInTheDocument()
  expect(screen.getByText('Off')).toBeInTheDocument()
})

test('a role without settings.manage reads the schedule and is offered no form', async () => {
  const requests = stubHost(sweep, undefined, {
    current: { ...rss, enabled: false, interval_minutes: 30, next_due: null },
  })
  const { container } = renderApp(<SearchSweepPage />, { session: sessionFor('viewer') })

  expect(await screen.findByText('Every 12 hours')).toBeInTheDocument()
  const feeds = screen.getByRole('region', { name: 'RSS sync' })
  expect(await within(feeds).findByText('Every 30 minutes')).toBeInTheDocument()
  // Off as a setting and as the next pass: an off sync has none.
  expect(within(feeds).getAllByText('Off')).toHaveLength(2)
  expect(screen.getByText('50')).toBeInTheDocument()
  expect(screen.getByText('On')).toBeInTheDocument()
  expect(screen.queryByRole('button', { name: 'Save' })).not.toBeInTheDocument()
  expect(screen.queryByRole('textbox')).not.toBeInTheDocument()
  expect(requests.filter((request) => request.method === 'PUT')).toEqual([])
  await expectNoAccessibilityViolations(container)
})

test('RSS sync shows its last pass and saves its own two values', async () => {
  const requests = stubHost(sweep, undefined, {
    current: rss,
    put: () => Response.json({ ...rss, enabled: false, interval_minutes: 30, next_due: null }),
  })
  const user = userEvent.setup()
  const { container } = renderApp(<SearchSweepPage />)

  const feeds = await screen.findByRole('region', { name: 'RSS sync' })
  const enabled = await within(feeds).findByRole('checkbox', { name: 'Read indexer feeds' })
  expect(enabled).toBeChecked()
  const interval = within(feeds).getByRole('textbox', { name: 'Every (minutes)' })
  expect(interval).toHaveValue('15')
  expect(within(feeds).getByText(/read 120 releases from 2 of 2 indexers/)).toBeInTheDocument()
  await expectNoAccessibilityViolations(container)

  await user.click(enabled)
  await user.clear(interval)
  await user.type(interval, '30')
  await user.click(within(feeds).getByRole('button', { name: 'Save RSS sync' }))

  expect(await within(feeds).findByText('RSS sync settings saved.')).toBeInTheDocument()
  expect(requests.filter((request) => request.method === 'PUT')).toEqual([
    {
      body: { enabled: false, interval_minutes: 30 },
      method: 'PUT',
      path: '/api/v1/settings/rss-sync',
    },
  ])
  await waitFor(() => expect(within(feeds).getByText('Off')).toBeInTheDocument())
})

test('an RSS interval outside the host range is refused before anything is sent', async () => {
  const requests = stubHost(sweep)
  const user = userEvent.setup()
  renderApp(<SearchSweepPage />)

  const feeds = await screen.findByRole('region', { name: 'RSS sync' })
  const interval = await within(feeds).findByRole('textbox', { name: 'Every (minutes)' })
  await user.clear(interval)
  await user.type(interval, '9')

  expect(within(feeds).getByText('Enter a whole number from 10 to 120.')).toBeInTheDocument()
  expect(within(feeds).getByRole('button', { name: 'Save RSS sync' })).toBeDisabled()
  expect(requests.filter((request) => request.method === 'PUT')).toEqual([])
})

test('RSS sync on a host without scheduled tasks says no feed is read on its own', async () => {
  stubHost(sweep, undefined, { current: { ...rss, running: false } })
  renderApp(<SearchSweepPage />)

  const feeds = await screen.findByRole('region', { name: 'RSS sync' })
  const notice = await within(feeds).findByText(
    /This host does not run scheduled tasks, so no feed is read on its own\./,
  )
  expect(notice).toHaveAttribute('role', 'status')
  // The sweep's host is running in this fixture, so only RSS says so.
  expect(screen.queryByText(/so no pass starts on its own/)).not.toBeInTheDocument()
})
