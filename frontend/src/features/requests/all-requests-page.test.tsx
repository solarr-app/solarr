import { useLocation } from '@tanstack/react-router'
import { act, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, expect, test, vi } from 'vite-plus/test'

import { expectNoAccessibilityViolations } from '../../test/axe'
import { renderApp, sessionFor } from '../../test/render'
import { AllRequestsPage } from './all-requests-page'

/**
 * Admin's Requests page: everyone's requests, newest first, each linking to
 * its library title, or once removed to its request page.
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
    has_poster: true,
    id: 102,
    items: 10,
    key: 'severance',
    kind: 'series',
    namespace: 'tvdb',
    overview: 'Office memories are separated.',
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
    has_poster: false,
    overview: '',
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
    has_poster: false,
    overview: '',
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

test('lists everyone’s requests newest first each opening its title, with art and words where the host has them', async () => {
  stubHost({
    'GET /api/v1/requests': () => Response.json(sampleRequests),
  })
  const { container } = renderApp(<AllRequestsPage />, {
    initialPath: '/requests',
    session: sessionFor('admin', 'ada'),
  })

  const table = await screen.findByTestId('all-requests-list')
  const rows = within(table).getAllByRole('listitem')
  expect(rows).toHaveLength(3)

  // Newest first: Severance Season 2 (mia), then Dune: Part Two (sam), then Old Film (mia).
  expect(rows[0]).toHaveTextContent('mia')
  expect(rows[0]).toHaveTextContent('Severance (2022)')
  expect(rows[0]).toHaveTextContent('Season 2')
  expect(rows[0]).toHaveTextContent('Downloading')
  expect(rows[0]).toHaveTextContent('4 of 10 episodes')
  expect(
    within(rows[0] as HTMLElement).getByRole('link', { name: 'Severance (2022)' }),
  ).toHaveAttribute('href', '/discover/series/tvdb/371980')
  const severanceLibraryLink = within(rows[0] as HTMLElement).getByRole('link', {
    name: 'Library: Severance (2022)',
  })
  expect(severanceLibraryLink).toHaveAttribute('href', '/library/tv/severance')
  expect(severanceLibraryLink).toHaveClass('inline-flex', 'min-h-6', 'items-center')

  expect(rows[1]).toHaveTextContent('sam')
  expect(rows[1]).toHaveTextContent('Dune: Part Two (2024)')
  expect(rows[1]).toHaveTextContent('Available')
  expect(
    within(rows[1] as HTMLElement).getByRole('link', { name: 'Dune: Part Two (2024)' }),
  ).toHaveAttribute('href', '/discover/movie/tmdb/693134')
  expect(
    within(rows[1] as HTMLElement).getByRole('link', { name: 'Library: Dune: Part Two (2024)' }),
  ).toHaveAttribute('href', '/library/movie/dune-part-two')

  // A removed title opens the page it can be asked for on, with no Library link.
  expect(rows[2]).toHaveTextContent('mia')
  expect(rows[2]).toHaveTextContent('Old Film (1999)')
  expect(rows[2]).toHaveTextContent('Removed')
  expect(
    within(rows[2] as HTMLElement).getByRole('link', { name: 'Old Film (1999)' }),
  ).toHaveAttribute('href', '/discover/movie/tmdb/999')
  expect(within(rows[2] as HTMLElement).queryByRole('link', { name: /^Library:/ })).toBeNull()

  expect(rows[0]).toHaveTextContent('Office memories are separated.')
  expect(rows[0]).toHaveTextContent('Asked for by mia')
  const art = rows[0]?.querySelector('img') as HTMLImageElement
  expect(new URL(art.src).pathname).toBe('/api/v1/library/tv/severance/poster')
  expect(rows[2]?.querySelector('img')).toBeNull()

  // Each row has a Remove button sitting above the stretched link.
  expect(within(table).getAllByRole('button', { name: /^Remove / })).toHaveLength(3)

  await expectNoAccessibilityViolations(container)
})

test('admin can remove a user request after critical confirmation', async () => {
  const user = userEvent.setup()
  let rows = [...sampleRequests]
  const deleted: string[] = []
  stubHost({
    'DELETE /api/v1/requests/102': () => {
      deleted.push('102')
      rows = rows.filter((row) => row.id !== 102)
      return Response.json({ id: 102, removed: true })
    },
    'GET /api/v1/requests': () => Response.json(rows),
  })
  renderApp(<AllRequestsPage />, {
    initialPath: '/requests',
    session: sessionFor('admin', 'ada'),
  })

  const table = await screen.findByTestId('all-requests-list')
  await user.click(
    within(table).getByRole('button', { name: "Remove mia's request for Severance (Season 2)" }),
  )
  const dialog = await screen.findByRole('dialog')
  expect(dialog).toHaveTextContent("Remove mia's request for Severance (Season 2)?")
  expect(dialog).toHaveTextContent(
    'Library monitoring and downloads continue, and their weekly limit is not refunded.',
  )
  await user.click(within(dialog).getByRole('button', { name: 'Remove request' }))

  expect(deleted).toEqual(['102'])
  await waitFor(() =>
    expect(within(screen.getByTestId('all-requests-list')).getAllByRole('listitem')).toHaveLength(
      2,
    ),
  )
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

test('media type filter writes ?media= instead of ?kind= so it never collides with legacy Discover redirects', async () => {
  const user = userEvent.setup()
  stubHost({
    'GET /api/v1/requests': () => Response.json(sampleRequests),
  })
  function ReadSearch() {
    return <output data-testid="search">{useLocation().searchStr}</output>
  }
  renderApp(
    <>
      <AllRequestsPage />
      <ReadSearch />
    </>,
    {
      initialPath: '/requests',
      session: sessionFor('admin', 'ada'),
    },
  )

  await screen.findByTestId('all-requests-list')
  await user.click(screen.getByRole('button', { name: /Media type/ }))
  await user.click(await screen.findByRole('option', { name: 'Movies' }))

  await waitFor(() => {
    const qs = screen.getByTestId('search').textContent ?? ''
    expect(qs).toBe('?media=movie')
    expect(qs).not.toContain('kind=')
  })
  const list = screen.getByTestId('all-requests-list')
  expect(within(list).getByText('Dune: Part Two (2024)')).toBeInTheDocument()
  expect(within(list).queryByText('Severance (2022)')).toBeNull()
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
