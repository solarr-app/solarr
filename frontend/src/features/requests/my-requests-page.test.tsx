import { act, fireEvent, screen, waitFor, within } from '@testing-library/react'
import { useLocation } from '@tanstack/react-router'
import userEvent from '@testing-library/user-event'
import { afterEach, expect, test, vi } from 'vite-plus/test'

import { renderApp, sessionFor } from '../../test/render'
import { MyRequestsPage } from './my-requests-page'

type HostHandler = (url: URL, init?: RequestInit) => Response | Promise<Response>

function stubHost(handler: HostHandler) {
  const calls: string[] = []
  vi.stubGlobal(
    'fetch',
    vi.fn((request: Request) => {
      const url = new URL(request.url)
      calls.push(`${request.method} ${url.pathname}${url.search}`)
      return Promise.resolve(handler(url))
    }),
  )
  return { calls }
}

function ownRequestWire(overrides: Readonly<Record<string, unknown>> = {}) {
  return {
    expected: null,
    files: 1,
    id: 1,
    items: 1,
    kind: 'movie',
    namespace: 'tmdb',
    part: null,
    part_label: null,
    requested_at: '2026-12-20T10:00:00Z',
    so_far: false,
    status: 'available',
    title: 'Dune: Part Two',
    value: '693134',
    year: 2024,
    ...overrides,
  }
}

afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllGlobals()
  Object.defineProperty(document, 'visibilityState', {
    configurable: true,
    value: 'visible',
  })
  fireEvent(document, new Event('visibilitychange'))
})

test('shows allowed media types only, what is left (singular and plural), and the list with status', async () => {
  stubHost((url) => {
    if (url.pathname === '/api/v1/requests/remaining') {
      return Response.json([
        { kind: 'movie', left: 3, set_up: true, weekly_limit: 5 },
        { kind: 'series', left: 1, set_up: true, weekly_limit: 1 },
      ])
    }
    if (url.pathname === '/api/v1/requests/mine') {
      return Response.json([
        ownRequestWire({ id: 1, status: 'available', title: 'Dune: Part Two', year: 2024 }),
        ownRequestWire({
          files: 6,
          id: 2,
          items: 10,
          kind: 'series',
          namespace: 'tvdb',
          part: 'season:2',
          part_label: 'Season 2',
          status: 'downloading',
          title: 'Severance',
          value: '371980',
          year: 2022,
        }),
      ])
    }
    return Response.json({ detail: 'unexpected' }, { status: 404 })
  })

  renderApp(<MyRequestsPage />, { session: sessionFor('requester') })

  // Allowed types only: Movies and TV, not Audiobooks.
  expect(await screen.findByRole('radio', { name: 'Movies' })).toBeInTheDocument()
  expect(screen.getByRole('radio', { name: 'TV' })).toBeInTheDocument()
  expect(screen.queryByRole('radio', { name: 'Audiobooks' })).not.toBeInTheDocument()

  expect(screen.getByText('3 of 5 movies left this week')).toBeInTheDocument()
  expect(screen.getByRole('link', { name: 'Dune: Part Two (2024)' })).toHaveAttribute(
    'href',
    '/requests/movie/tmdb/693134',
  )
  expect(screen.getByText('Available')).toBeInTheDocument()
  expect(screen.getByText('Downloading')).toBeInTheDocument()
  expect(screen.getByText('6 of 10 episodes')).toBeInTheDocument()

  // Switch to TV: singular season limit.
  await userEvent.click(screen.getByRole('radio', { name: 'TV' }))
  expect(screen.getByText('1 of 1 season left this week')).toBeInTheDocument()
})

test('shows No weekly limit when an allowed media type has no limit', async () => {
  stubHost((url) => {
    if (url.pathname === '/api/v1/requests/remaining') {
      return Response.json([{ kind: 'audiobook', left: null, set_up: true, weekly_limit: null }])
    }
    if (url.pathname === '/api/v1/requests/mine') return Response.json([])
    return Response.json([], { status: 404 })
  })

  renderApp(<MyRequestsPage />, { session: sessionFor('requester') })
  expect(await screen.findByText('No weekly limit')).toBeInTheDocument()
})

test('a failure reading remaining requests shows an error state with retry and keeps the list usable', async () => {
  let failRemaining = true
  stubHost((url) => {
    if (url.pathname === '/api/v1/requests/remaining') {
      if (failRemaining) {
        return Response.json({ detail: 'internal stack trace' }, { status: 500 })
      }
      return Response.json([{ kind: 'movie', left: 4, set_up: true, weekly_limit: 5 }])
    }
    if (url.pathname === '/api/v1/requests/mine') {
      return Response.json([ownRequestWire({ title: 'Still Usable', year: 2024 })])
    }
    return Response.json([], { status: 404 })
  })

  renderApp(<MyRequestsPage />, { session: sessionFor('requester') })

  const alert = await screen.findByRole('alert')
  expect(alert).toBeInTheDocument()
  expect(screen.queryByText(/internal stack trace/i)).not.toBeInTheDocument()
  // The list remains usable below the error.
  expect(screen.getByRole('link', { name: 'Still Usable (2024)' })).toBeInTheDocument()

  // Retrying recovers the search bar and remaining count.
  failRemaining = false
  await userEvent.click(within(alert).getByRole('button', { name: 'Try again' }))
  expect(await screen.findByText('4 of 5 movies left this week')).toBeInTheDocument()
})

test('a media type not set up shows the fixed message in place of its search', async () => {
  stubHost((url) => {
    if (url.pathname === '/api/v1/requests/remaining') {
      return Response.json([
        { kind: 'movie', left: 5, set_up: false, weekly_limit: 5 },
        { kind: 'series', left: 3, set_up: true, weekly_limit: 3 },
      ])
    }
    if (url.pathname === '/api/v1/requests/mine') {
      return Response.json([ownRequestWire()])
    }
    return Response.json([], { status: 404 })
  })

  renderApp(<MyRequestsPage />, { session: sessionFor('requester') })

  expect(
    await screen.findByText('Movie requests are not set up yet. Ask your admin.'),
  ).toBeInTheDocument()
  expect(screen.queryByRole('searchbox')).not.toBeInTheDocument()
  // The list is still shown.
  expect(screen.getByRole('link', { name: 'Dune: Part Two (2024)' })).toBeInTheDocument()

  // Switching to a set-up type shows search again.
  await userEvent.click(screen.getByRole('radio', { name: 'TV' }))
  expect(screen.getByRole('searchbox')).toBeInTheDocument()
})

test('no allowed media types shows the list only with the notice', async () => {
  stubHost((url) => {
    if (url.pathname === '/api/v1/requests/remaining') return Response.json([])
    if (url.pathname === '/api/v1/requests/mine') return Response.json([ownRequestWire()])
    return Response.json([], { status: 404 })
  })

  renderApp(<MyRequestsPage />, { session: sessionFor('requester') })

  expect(
    await screen.findByText('Your admin has not switched on any requests for you.'),
  ).toBeInTheDocument()
  expect(screen.queryByRole('radio')).not.toBeInTheDocument()
  expect(screen.queryByRole('searchbox')).not.toBeInTheDocument()
  expect(screen.getByRole('link', { name: 'Dune: Part Two (2024)' })).toBeInTheDocument()
})

test('search results replace the list, show availability marks, and clear back to the list', async () => {
  stubHost((url) => {
    if (url.pathname === '/api/v1/requests/remaining') {
      return Response.json([{ kind: 'movie', left: 4, set_up: true, weekly_limit: 5 }])
    }
    if (url.pathname === '/api/v1/requests/mine') {
      return Response.json([ownRequestWire({ title: 'Existing Request', year: 2020 })])
    }
    if (url.pathname === '/api/v1/requests/search') {
      return Response.json([
        {
          abridged: null,
          authors: [],
          has_poster: true,
          holding: { files: 1, items: 1, so_far: false, status: 'available' },
          kind: 'movie',
          namespace: 'tmdb',
          narrators: [],
          original_title: 'Arrival',
          overview: 'Linguist meets visitors.',
          title: 'Arrival',
          value: '329865',
          year: 2016,
        },
        {
          abridged: null,
          authors: [],
          has_poster: false,
          holding: { files: 3, items: 6, so_far: true, status: 'available' },
          kind: 'movie',
          namespace: 'tmdb',
          narrators: [],
          original_title: 'Ongoing',
          overview: '',
          title: 'Ongoing',
          value: '2',
          year: 2025,
        },
        {
          abridged: null,
          authors: [],
          has_poster: false,
          holding: { files: 2, items: 4, so_far: false, status: 'partly_available' },
          kind: 'movie',
          namespace: 'tmdb',
          narrators: [],
          original_title: 'Partial',
          overview: '',
          title: 'Partial',
          value: '3',
          year: null,
        },
      ])
    }
    return Response.json([], { status: 404 })
  })

  renderApp(<MyRequestsPage />, { session: sessionFor('requester') })
  expect(await screen.findByText('Existing Request (2020)')).toBeInTheDocument()

  await userEvent.type(screen.getByRole('searchbox'), 'Arrival')
  await userEvent.click(screen.getByRole('button', { name: 'Search' }))

  const results = await screen.findByTestId('request-search-results')
  expect(within(results).getByRole('link', { name: 'Arrival (2016)' })).toHaveAttribute(
    'href',
    '/requests/movie/tmdb/329865',
  )
  expect(within(results).getByText('Available')).toBeInTheDocument()
  expect(within(results).getByText('Available so far')).toBeInTheDocument()
  expect(within(results).getByText('Partly available')).toBeInTheDocument()
  // The list is replaced while a term is entered.
  expect(screen.queryByText('Existing Request (2020)')).not.toBeInTheDocument()

  // Clearing returns to the list.
  await userEvent.clear(screen.getByRole('searchbox'))
  expect(await screen.findByText('Existing Request (2020)')).toBeInTheDocument()
})

test('an unavailable metadata source shows a fixed message and leaves the list usable', async () => {
  stubHost((url) => {
    if (url.pathname === '/api/v1/requests/remaining') {
      return Response.json([{ kind: 'movie', left: 5, set_up: true, weekly_limit: 5 }])
    }
    if (url.pathname === '/api/v1/requests/mine') {
      return Response.json([ownRequestWire({ title: 'My Film', year: 2024 })])
    }
    if (url.pathname === '/api/v1/requests/search') {
      return Response.json(
        { detail: { code: 'source_unavailable', message: 'secret tmdb api key failed' } },
        { status: 503 },
      )
    }
    return Response.json([], { status: 404 })
  })

  renderApp(<MyRequestsPage />, { session: sessionFor('requester') })
  expect(await screen.findByText('My Film (2024)')).toBeInTheDocument()

  await userEvent.type(screen.getByRole('searchbox'), 'Dune')
  await userEvent.click(screen.getByRole('button', { name: 'Search' }))

  expect(
    await screen.findByText('The metadata source is unavailable right now. Try again later.'),
  ).toBeInTheDocument()
  expect(screen.queryByText(/secret tmdb/i)).not.toBeInTheDocument()

  // Returning to the list works immediately.
  await userEvent.click(screen.getByRole('button', { name: 'Back to my requests' }))
  expect(await screen.findByText('My Film (2024)')).toBeInTheDocument()
})

test('polls every 15 seconds while visible and does not poll in a hidden tab', async () => {
  vi.useFakeTimers()
  const host = stubHost((url) => {
    if (url.pathname === '/api/v1/requests/remaining') {
      return Response.json([{ kind: 'movie', left: 5, set_up: true, weekly_limit: 5 }])
    }
    if (url.pathname === '/api/v1/requests/mine') {
      return Response.json([ownRequestWire()])
    }
    return Response.json([], { status: 404 })
  })

  renderApp(<MyRequestsPage />, { session: sessionFor('requester') })
  await act(async () => {
    await vi.advanceTimersByTimeAsync(100)
  })
  const initialMine = host.calls.filter((call) => call.includes('/api/v1/requests/mine')).length
  expect(initialMine).toBe(1)

  // Visible: polls after 15 seconds.
  await act(async () => {
    await vi.advanceTimersByTimeAsync(15_000)
  })
  const afterOneTick = host.calls.filter((call) => call.includes('/api/v1/requests/mine')).length
  expect(afterOneTick).toBe(2)

  // Hidden tab: no polling.
  Object.defineProperty(document, 'visibilityState', {
    configurable: true,
    value: 'hidden',
  })
  fireEvent(document, new Event('visibilitychange'))

  await act(async () => {
    await vi.advanceTimersByTimeAsync(45_000)
  })
  const afterHidden = host.calls.filter((call) => call.includes('/api/v1/requests/mine')).length
  expect(afterHidden).toBe(afterOneTick)
})

/** The address the page stands on, which its search writes. */
function Address() {
  return <output data-testid="address">{useLocation().searchStr}</output>
}
const address = () => decodeURIComponent(screen.getByTestId('address').textContent ?? '')

const movies = { kind: 'movie', left: 3, set_up: true, weekly_limit: 5 }
const series = { kind: 'series', left: 3, set_up: true, weekly_limit: 3 }

function candidate(title: string, kind = 'movie') {
  return {
    abridged: null,
    authors: [],
    has_poster: false,
    holding: null,
    kind,
    namespace: 'tmdb',
    narrators: [],
    original_title: title,
    overview: '',
    title,
    value: '1',
    year: 2021,
  }
}

test('a failed refresh keeps the typed search and its focus, and recovers', async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true })
  let down = false
  stubHost((url) => {
    if (down) return Response.json({ detail: 'private host words' }, { status: 500 })
    if (url.pathname === '/api/v1/requests/remaining') return Response.json([movies])
    return Response.json([ownRequestWire()])
  })
  const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime })
  renderApp(<MyRequestsPage />, { session: sessionFor('requester') })
  const field = await screen.findByRole('searchbox')
  await user.type(field, 'arri')

  down = true
  await act(() => vi.advanceTimersByTimeAsync(15_100))
  expect(screen.getAllByRole('alert').length).toBeGreaterThan(0)
  expect(screen.getByRole('searchbox')).toBe(field)
  expect(field).toHaveValue('arri')
  expect(field).toHaveFocus()
  expect(screen.getByRole('link', { name: 'Dune: Part Two (2024)' })).toBeInTheDocument()
  expect(screen.queryByText(/private host words|could not be requested/)).not.toBeInTheDocument()

  down = false
  await act(() => vi.advanceTimersByTimeAsync(15_100))
  await waitFor(() => expect(screen.queryByRole('alert')).not.toBeInTheDocument())
  expect(field).toHaveValue('arri')
  expect(field).toHaveFocus()
})

test('a page that never loaded says that it did not load, not that a request failed', async () => {
  stubHost(() => Response.json({ detail: 'private host words' }, { status: 500 }))
  renderApp(<MyRequestsPage />, { session: sessionFor('requester') })

  await waitFor(() => expect(screen.getAllByRole('alert').length).toBeGreaterThan(0))
  expect(screen.getAllByText('That did not load').length).toBeGreaterThan(0)
  expect(screen.queryByText(/private host words|could not be requested/)).not.toBeInTheDocument()
})

test('the search is read from the address and written to it on submit only', async () => {
  const { calls } = stubHost((url) => {
    if (url.pathname === '/api/v1/requests/remaining') return Response.json([movies, series])
    if (url.pathname === '/api/v1/requests/search') {
      return Response.json([candidate(`Found ${url.searchParams.get('term')}`, 'series')])
    }
    return Response.json([])
  })
  const user = userEvent.setup()
  renderApp(
    <>
      <MyRequestsPage />
      <Address />
    </>,
    { initialPath: '/requests?kind=series&query=tide', session: sessionFor('requester') },
  )

  expect(await screen.findByRole('link', { name: 'Found tide (2021)' })).toBeInTheDocument()
  expect(screen.getByRole('radio', { name: 'TV' })).toBeChecked()
  const field = screen.getByRole('searchbox')
  expect(field).toHaveValue('tide')

  await user.clear(field)
  await waitFor(() => expect(address()).toBe('?kind=series'))
  await user.type(field, 'coast')
  expect(address()).toBe('?kind=series')
  expect(calls.filter((call) => call.includes('term=coast'))).toEqual([])
  await user.keyboard('{Enter}')
  await screen.findByRole('link', { name: 'Found coast (2021)' })
  expect(address()).toBe('?kind=series&query=coast')

  // Another media type starts over.
  await user.click(screen.getByRole('radio', { name: 'Movies' }))
  await waitFor(() => expect(address()).toBe('?kind=movie'))
})

test('Back to my requests puts the focus into the search field', async () => {
  stubHost((url) => {
    if (url.pathname === '/api/v1/requests/remaining') return Response.json([movies])
    if (url.pathname === '/api/v1/requests/search') return Response.json([candidate('Dune')])
    return Response.json([])
  })
  const user = userEvent.setup()
  renderApp(<MyRequestsPage />, { session: sessionFor('requester') })
  const field = await screen.findByRole('searchbox')
  await user.type(field, 'dune{Enter}')
  const back = await screen.findByRole('button', { name: 'Back to my requests' })
  back.focus()
  await user.keyboard('{Enter}')

  await waitFor(() => expect(field).toHaveFocus())
  expect(field).toHaveValue('')
})
