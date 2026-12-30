import { act, screen, within } from '@testing-library/react'
import { afterEach, expect, test, vi } from 'vite-plus/test'

import { expectNoAccessibilityViolations } from '../../test/axe'
import { renderApp, sessionFor } from '../../test/render'
import { AllRequestsPage } from './all-requests-page'

/**
 * Admin's Requests page: everyone's requests, newest first, each linking to
 * its library title (except removed titles), read-only with nothing to press.
 */

afterEach(() => {
  vi.unstubAllGlobals()
})

type Answer = (request: Request) => Response | Promise<Response>

function stubHost(answers: Readonly<Record<string, Answer>>): Request[] {
  const requests: Request[] = []
  vi.stubGlobal(
    'fetch',
    vi.fn((request: Request) => {
      requests.push(request.clone())
      const answer = answers[`${request.method} ${new URL(request.url).pathname}`]
      if (answer === undefined) return Promise.resolve(Response.json({}, { status: 404 }))
      return Promise.resolve(answer(request))
    }),
  )
  return requests
}

const sampleRequests = [
  {
    expected: null,
    files: 4,
    id: 102,
    items: 10,
    key: 'severance',
    kind: 'series',
    namespace: 'tvdb',
    owner: 'tv',
    part: 'season:2',
    part_label: 'Season 2',
    requested_at: '2026-12-28T15:30:00Z',
    so_far: false,
    status: 'downloading',
    title: 'Severance',
    username: 'mia',
    value: '371980',
    year: 2022,
  },
  {
    expected: null,
    files: 1,
    id: 101,
    items: 1,
    key: 'dune-part-two',
    kind: 'movie',
    namespace: 'tmdb',
    owner: 'movie',
    part: null,
    part_label: null,
    requested_at: '2026-12-27T10:00:00Z',
    so_far: false,
    status: 'available',
    title: 'Dune: Part Two',
    username: 'sam',
    value: '693134',
    year: 2024,
  },
  {
    expected: null,
    files: 0,
    id: 100,
    items: 0,
    key: null,
    kind: 'movie',
    namespace: 'tmdb',
    owner: null,
    part: null,
    part_label: null,
    requested_at: '2026-12-20T08:00:00Z',
    so_far: false,
    status: 'removed',
    title: 'Old Film',
    username: 'mia',
    value: '999',
    year: 1999,
  },
]

test('lists everyone’s requests newest first with links to live titles, no link for removed, and nothing to press', async () => {
  stubHost({
    'GET /api/v1/requests': () => Response.json(sampleRequests),
  })
  const { container } = renderApp(<AllRequestsPage />, {
    initialPath: '/requests',
    session: sessionFor('admin', 'ada'),
  })

  const table = await screen.findByTestId('all-requests-list')
  const rows = within(table).getAllByRole('row').slice(1)
  expect(rows).toHaveLength(3)

  // Newest first: Severance Season 2 (mia), then Dune: Part Two (sam), then Old Film (mia).
  expect(rows[0]).toHaveTextContent('mia')
  expect(rows[0]).toHaveTextContent('Severance (2022)')
  expect(rows[0]).toHaveTextContent('Season 2')
  expect(rows[0]).toHaveTextContent('Downloading')
  expect(rows[0]).toHaveTextContent('4 of 10 episodes')
  expect(
    within(rows[0] as HTMLElement).getByRole('link', { name: 'Severance (2022)' }),
  ).toHaveAttribute('href', '/library/tv/severance')

  expect(rows[1]).toHaveTextContent('sam')
  expect(rows[1]).toHaveTextContent('Dune: Part Two (2024)')
  expect(rows[1]).toHaveTextContent('Available')
  expect(
    within(rows[1] as HTMLElement).getByRole('link', { name: 'Dune: Part Two (2024)' }),
  ).toHaveAttribute('href', '/library/movie/dune-part-two')

  // Removed title has no link.
  expect(rows[2]).toHaveTextContent('mia')
  expect(rows[2]).toHaveTextContent('Old Film (1999)')
  expect(rows[2]).toHaveTextContent('Removed')
  expect(within(rows[2] as HTMLElement).queryByRole('link')).toBeNull()

  // Read-only: nothing to press inside the list.
  expect(within(table).queryAllByRole('button')).toHaveLength(0)

  await expectNoAccessibilityViolations(container)
})

test('a role without requests.view is refused and never fetches requests', async () => {
  const requests = stubHost({
    'GET /api/v1/requests': () => Response.json(sampleRequests),
  })
  renderApp(<AllRequestsPage />, {
    initialPath: '/requests',
    session: sessionFor('editor'),
  })

  expect(await screen.findByText("Your role can't do this")).toBeInTheDocument()
  expect(requests).toHaveLength(0)
})

test('the open list asks again every 30 seconds', async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true })
  const requests = stubHost({ 'GET /api/v1/requests': () => Response.json(sampleRequests) })
  renderApp(<AllRequestsPage />, { session: sessionFor('admin') })
  await screen.findByTestId('all-requests-list')
  expect(requests).toHaveLength(1)

  await act(() => vi.advanceTimersByTimeAsync(30_000))
  expect(requests).toHaveLength(2)
  vi.useRealTimers()
})
