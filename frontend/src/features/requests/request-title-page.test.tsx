import { act, fireEvent, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, expect, test, vi } from 'vite-plus/test'

import { renderApp, sessionFor } from '../../test/render'
import { RequestTitlePage } from './request-title-page'

type HostHandler = (url: URL, init?: RequestInit) => Response | Promise<Response>

function stubHost(handler: HostHandler) {
  const calls: { body?: unknown; method: string; path: string }[] = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (request: Request) => {
      const url = new URL(request.url)
      let body: unknown = undefined
      if (request.method !== 'GET' && request.method !== 'HEAD') {
        try {
          body = await request.clone().json()
        } catch {
          body = undefined
        }
      }
      calls.push({ body, method: request.method, path: url.pathname + url.search })
      return handler(url, { method: request.method })
    }),
  )
  return { calls }
}

function movieTitle(overrides: Readonly<Record<string, unknown>> = {}) {
  return {
    authors: [],
    genres: ['Science Fiction', 'Drama'],
    has_poster: true,
    holding: null,
    kind: 'movie',
    namespace: 'tmdb',
    narrators: [],
    overview: 'A linguist works with the military.',
    parts: null,
    rating: 8.1,
    requests: [],
    runtime_minutes: 116,
    title: 'Arrival',
    value: '329865',
    year: 2016,
    ...overrides,
  }
}

function seriesTitle(overrides: Readonly<Record<string, unknown>> = {}) {
  return {
    authors: [],
    genres: ['Thriller'],
    has_poster: true,
    holding: null,
    kind: 'series',
    namespace: 'tvdb',
    narrators: [],
    overview: 'Office memories are separated.',
    parts: [
      {
        holding: { files: 9, items: 9, so_far: false, status: 'available' },
        key: 'season:1',
        kind: 'season',
        label: 'Season 1',
        number: 1,
      },
      {
        holding: { files: 4, items: 10, so_far: true, status: 'available' },
        key: 'season:2',
        kind: 'season',
        label: 'Season 2',
        number: 2,
      },
      {
        holding: null,
        key: 'season:3',
        kind: 'season',
        label: 'Season 3',
        number: 3,
      },
      {
        holding: null,
        key: 'season:4',
        kind: 'season',
        label: 'Season 4',
        number: 4,
      },
    ],
    rating: 8.7,
    requests: [
      {
        expected: null,
        files: 2,
        id: 7,
        items: 10,
        kind: 'series',
        namespace: 'tvdb',
        part: 'season:4',
        part_label: 'Season 4',
        requested_at: '2026-12-20T10:00:00Z',
        so_far: false,
        status: 'downloading',
        title: 'Severance',
        value: '371980',
        year: 2022,
      },
    ],
    runtime_minutes: 50,
    title: 'Severance',
    value: '371980',
    year: 2022,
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

test('request flow for a film moves focus to status and shows the new request status', async () => {
  let requested = false
  const host = stubHost((url, init) => {
    if (url.pathname === '/api/v1/requests/remaining') {
      return Response.json([
        { kind: 'movie', left: requested ? 2 : 3, set_up: true, weekly_limit: 5 },
      ])
    }
    if (url.pathname === '/api/v1/requests/titles/movie/tmdb/329865') {
      return Response.json(
        movieTitle({
          requests: requested
            ? [
                {
                  expected: null,
                  files: 0,
                  id: 10,
                  items: 1,
                  kind: 'movie',
                  namespace: 'tmdb',
                  part: null,
                  part_label: null,
                  requested_at: '2026-12-29T10:00:00Z',
                  so_far: false,
                  status: 'searching',
                  title: 'Arrival',
                  value: '329865',
                  year: 2016,
                },
              ]
            : [],
        }),
      )
    }
    if (url.pathname === '/api/v1/requests' && init?.method === 'POST') {
      requested = true
      return Response.json([
        {
          expected: null,
          files: 0,
          id: 10,
          items: 1,
          kind: 'movie',
          namespace: 'tmdb',
          part: null,
          part_label: null,
          requested_at: '2026-12-29T10:00:00Z',
          so_far: false,
          status: 'searching',
          title: 'Arrival',
          value: '329865',
          year: 2016,
        },
      ])
    }
    return Response.json([], { status: 404 })
  })

  renderApp(<RequestTitlePage kind="movie" namespace="tmdb" value="329865" />, {
    session: sessionFor('requester'),
  })

  expect(
    await screen.findByRole('heading', { level: 1, name: 'Arrival (2016)' }),
  ).toBeInTheDocument()
  expect(screen.getByText('A linguist works with the military.')).toBeInTheDocument()
  expect(screen.getByText(/Science Fiction/)).toBeInTheDocument()
  expect(screen.getByText('3 of 5 movies left this week')).toBeInTheDocument()

  // Keyboard order: tabbing from the back link reaches the request button.
  const backLink = screen.getByRole('link', { name: 'Back to requests' })
  const button = screen.getByRole('button', { name: 'Request movie' })
  backLink.focus()
  await userEvent.tab()
  expect(document.activeElement).toBe(button)
  await userEvent.keyboard('{Enter}')

  await waitFor(() => expect(screen.getByText('Searching')).toBeInTheDocument())
  expect(host.calls.find((call) => call.method === 'POST')?.body).toEqual({
    kind: 'movie',
    namespace: 'tmdb',
    parts: [],
    value: '329865',
  })
  // Focus moves to the status announcement region rather than falling to <body>.
  await waitFor(() => {
    const status = screen.getByRole('status')
    expect(status).toHaveTextContent('Requested Arrival.')
    expect(document.activeElement).toBe(status)
  })
})

test('request flow for two TV seasons respects complete/requested marks and limit edges', async () => {
  let requestedSeasons: string[] = []
  const host = stubHost((url, init) => {
    if (url.pathname === '/api/v1/requests/remaining') {
      return Response.json([
        { kind: 'series', left: 2 - requestedSeasons.length, set_up: true, weekly_limit: 3 },
      ])
    }
    if (url.pathname === '/api/v1/requests/titles/series/tvdb/371980') {
      const base = seriesTitle()
      return Response.json({
        ...base,
        parts: [
          ...base.parts,
          {
            holding: { files: 9, items: 9, so_far: false, status: 'available' },
            key: 'season:5',
            kind: 'season',
            label: 'Season 5',
            number: 5,
          },
        ],
        requests: [
          ...base.requests,
          ...requestedSeasons.map((part, index) => ({
            expected: null,
            files: 0,
            id: 20 + index,
            items: 10,
            kind: 'series',
            namespace: 'tvdb',
            part,
            part_label: part === 'season:2' ? 'Season 2' : 'Season 3',
            requested_at: '2026-12-29T10:00:00Z',
            so_far: false,
            status: 'searching',
            title: 'Severance',
            value: '371980',
            year: 2022,
          })),
        ],
      })
    }
    if (url.pathname === '/api/v1/requests' && init?.method === 'POST') {
      requestedSeasons = ['season:2', 'season:3']
      return Response.json([])
    }
    return Response.json([], { status: 404 })
  })

  renderApp(<RequestTitlePage kind="series" namespace="tvdb" value="371980" />, {
    session: sessionFor('requester'),
  })

  expect(
    await screen.findByRole('heading', { level: 1, name: 'Severance (2022)' }),
  ).toBeInTheDocument()

  // Complete seasons (Season 1 and Season 5) have no checkbox and show Available.
  expect(screen.queryByRole('checkbox', { name: /Season 1/ })).not.toBeInTheDocument()
  expect(screen.queryByRole('checkbox', { name: /Season 5/ })).not.toBeInTheDocument()
  // Already requested season (Season 4) has no checkbox and shows its status.
  expect(screen.queryByRole('checkbox', { name: /Season 4/ })).not.toBeInTheDocument()
  expect(screen.getByText('Downloading')).toBeInTheDocument()
  // "Can't find it? Ask your admin." appears once per page even with two Available seasons.
  expect(screen.getAllByText("Can't find it? Ask your admin.")).toHaveLength(1)

  // Season 2 ("Available so far") and Season 3 can be chosen.
  const season2 = screen.getByRole('checkbox', { name: /Season 2/ })
  const season3 = screen.getByRole('checkbox', { name: /Season 3/ })
  expect(screen.getByText('Available so far')).toBeInTheDocument()

  // Button disabled with 0 chosen.
  expect(screen.getByRole('button', { name: 'Request seasons' })).toBeDisabled()

  // Keyboard order: back link -> Season 2 checkbox -> Season 3 checkbox -> submit button.
  const backLink = screen.getByRole('link', { name: 'Back to requests' })
  backLink.focus()
  await userEvent.tab()
  expect(document.activeElement).toBe(season2)
  await userEvent.keyboard(' ')
  expect(screen.getByRole('button', { name: 'Request 1 season' })).toBeEnabled()

  await userEvent.tab()
  expect(document.activeElement).toBe(season3)
  await userEvent.keyboard(' ')
  const submit = screen.getByRole('button', { name: 'Request 2 seasons' })
  expect(submit).toBeEnabled()

  await userEvent.tab()
  expect(document.activeElement).toBe(submit)
  await userEvent.keyboard('{Enter}')

  await waitFor(() =>
    expect(host.calls.find((call) => call.method === 'POST')?.body).toEqual({
      kind: 'series',
      namespace: 'tvdb',
      parts: ['season:2', 'season:3'],
      value: '371980',
    }),
  )
  await waitFor(() =>
    expect(screen.queryByRole('checkbox', { name: /Season 2/ })).not.toBeInTheDocument(),
  )
  await waitFor(() => {
    const status = screen.getByRole('status')
    expect(status).toHaveTextContent('Requested 2 seasons of Severance.')
    expect(document.activeElement).toBe(status)
  })
})

test('a revoked media type while another kind remains allowed shows the per-kind message', async () => {
  stubHost((url) => {
    if (url.pathname === '/api/v1/requests/remaining') {
      return Response.json([{ kind: 'series', left: 3, set_up: true, weekly_limit: 3 }])
    }
    if (url.pathname === '/api/v1/requests/titles/movie/tmdb/329865') {
      return Response.json(movieTitle())
    }
    return Response.json([], { status: 404 })
  })

  renderApp(<RequestTitlePage kind="movie" namespace="tmdb" value="329865" />, {
    session: sessionFor('requester'),
  })

  await screen.findByRole('heading', { level: 1, name: 'Arrival (2016)' })
  expect(screen.queryByRole('button', { name: /Request/ })).not.toBeInTheDocument()
  expect(screen.getByText('Movie requests are not enabled for your account.')).toBeInTheDocument()
  expect(
    screen.queryByText('Your admin has not switched on any requests for you.'),
  ).not.toBeInTheDocument()
})

test('selecting more seasons than are left disables the button and explains the limit', async () => {
  stubHost((url) => {
    if (url.pathname === '/api/v1/requests/remaining') {
      return Response.json([{ kind: 'series', left: 1, set_up: true, weekly_limit: 3 }])
    }
    if (url.pathname === '/api/v1/requests/titles/series/tvdb/371980') {
      return Response.json(seriesTitle())
    }
    return Response.json([], { status: 404 })
  })

  renderApp(<RequestTitlePage kind="series" namespace="tvdb" value="371980" />, {
    session: sessionFor('requester'),
  })

  await screen.findByRole('heading', { level: 1, name: 'Severance (2022)' })
  await userEvent.click(screen.getByRole('checkbox', { name: /Season 2/ }))
  await userEvent.click(screen.getByRole('checkbox', { name: /Season 3/ }))

  expect(screen.getByRole('button', { name: 'Request 2 seasons' })).toBeDisabled()
  expect(screen.getByText(/1 season left this week/i)).toBeInTheDocument()
})

test('a complete film shows Available instead of a button and the admin note once', async () => {
  stubHost((url) => {
    if (url.pathname === '/api/v1/requests/remaining') {
      return Response.json([{ kind: 'movie', left: 5, set_up: true, weekly_limit: 5 }])
    }
    if (url.pathname === '/api/v1/requests/titles/movie/tmdb/329865') {
      return Response.json(
        movieTitle({ holding: { files: 1, items: 1, so_far: false, status: 'available' } }),
      )
    }
    return Response.json([], { status: 404 })
  })

  renderApp(<RequestTitlePage kind="movie" namespace="tmdb" value="329865" />, {
    session: sessionFor('requester'),
  })

  await screen.findByRole('heading', { level: 1, name: 'Arrival (2016)' })
  expect(screen.queryByRole('button', { name: /Request/ })).not.toBeInTheDocument()
  expect(screen.getByText('Available')).toBeInTheDocument()
  expect(screen.getAllByText("Can't find it? Ask your admin.")).toHaveLength(1)
})

test('each refusal code shows its exact text', async () => {
  const refusals: readonly {
    code: string
    detail: Record<string, unknown>
    expected: string | RegExp
  }[] = [
    {
      code: 'not_requestable',
      detail: { code: 'not_requestable', message: 'This could not be requested. Ask your admin.' },
      expected: 'This could not be requested. Ask your admin.',
    },
    {
      code: 'kind_not_allowed',
      detail: { code: 'kind_not_allowed', message: 'This could not be requested. Ask your admin.' },
      expected: 'This could not be requested. Ask your admin.',
    },
    {
      code: 'not_set_up',
      detail: { code: 'not_set_up', message: 'Movie requests are not set up yet. Ask your admin.' },
      expected: 'Movie requests are not set up yet. Ask your admin.',
    },
    {
      code: 'limit_reached',
      detail: { code: 'limit_reached', left: 1, message: 'This is over your weekly limit.' },
      expected: /weekly limit.*1 left/i,
    },
  ]

  for (const refusal of refusals) {
    stubHost((url, init) => {
      if (url.pathname === '/api/v1/requests/remaining') {
        return Response.json([{ kind: 'movie', left: 5, set_up: true, weekly_limit: 5 }])
      }
      if (url.pathname === '/api/v1/requests/titles/movie/tmdb/329865') {
        return Response.json(movieTitle())
      }
      if (url.pathname === '/api/v1/requests' && init?.method === 'POST') {
        return Response.json({ detail: refusal.detail }, { status: 409 })
      }
      return Response.json([], { status: 404 })
    })

    const view = renderApp(<RequestTitlePage kind="movie" namespace="tmdb" value="329865" />, {
      session: sessionFor('requester'),
    })
    await userEvent.click(await screen.findByRole('button', { name: 'Request movie' }))
    const alert = await screen.findByRole('alert')
    expect(alert.textContent).toMatch(refusal.expected)
    // A refusal is not a failed page load.
    expect(alert.textContent).toContain('Not requested')
    view.unmount()
  }
})

test('a title that arrived meanwhile is news, not a failure, and is read again', async () => {
  let arrived = false
  stubHost((url, init) => {
    if (url.pathname === '/api/v1/requests/remaining') {
      return Response.json([{ kind: 'movie', left: 5, set_up: true, weekly_limit: 5 }])
    }
    if (url.pathname === '/api/v1/requests/titles/movie/tmdb/329865') {
      return Response.json(
        movieTitle(
          arrived ? { holding: { files: 1, items: 1, so_far: false, status: 'available' } } : {},
        ),
      )
    }
    if (url.pathname === '/api/v1/requests' && init?.method === 'POST') {
      arrived = true
      return Response.json(
        { detail: { code: 'already_available', message: 'This is already available.' } },
        { status: 409 },
      )
    }
    return Response.json([], { status: 404 })
  })

  renderApp(<RequestTitlePage kind="movie" namespace="tmdb" value="329865" />, {
    session: sessionFor('requester'),
  })
  await userEvent.click(await screen.findByRole('button', { name: 'Request movie' }))

  const news = await screen.findByText('This is already available.')
  // Announced politely, and keyboard focus stays on it when the button goes.
  const region = news.closest('[role="status"]')
  expect(region).not.toBeNull()
  await waitFor(() => expect(region).toHaveFocus())
  expect(screen.queryByRole('alert')).not.toBeInTheDocument()
  expect(screen.queryByText('Not requested')).not.toBeInTheDocument()
  // The title was read again.
  expect(await screen.findByText('Available')).toBeInTheDocument()
  expect(screen.queryByRole('button', { name: 'Request movie' })).not.toBeInTheDocument()
})

test('a title with no year, poster or description renders cleanly with placeholder art', async () => {
  stubHost((url) => {
    if (url.pathname === '/api/v1/requests/remaining') {
      return Response.json([{ kind: 'audiobook', left: null, set_up: true, weekly_limit: null }])
    }
    if (decodeURIComponent(url.pathname) === '/api/v1/requests/titles/audiobook/audible/us:B001') {
      return Response.json({
        authors: ['Ursula K. Le Guin'],
        genres: [],
        has_poster: false,
        holding: null,
        kind: 'audiobook',
        namespace: 'audible',
        narrators: ['George Guidall'],
        overview: '',
        parts: null,
        rating: null,
        requests: [],
        runtime_minutes: null,
        title: 'The Left Hand of Darkness',
        value: 'us:B001',
        year: null,
      })
    }
    return Response.json([], { status: 404 })
  })

  const { container } = renderApp(
    <RequestTitlePage kind="audiobook" namespace="audible" value="us:B001" />,
    { session: sessionFor('requester') },
  )

  expect(
    await screen.findByRole('heading', { level: 1, name: 'The Left Hand of Darkness' }),
  ).toBeInTheDocument()
  expect(container.querySelector('[data-poster="placeholder"]')).toBeInTheDocument()
  expect(screen.getByText('Ursula K. Le Guin')).toBeInTheDocument()
  expect(screen.getByText(/George Guidall/)).toBeInTheDocument()
  expect(screen.getByRole('button', { name: 'Request audiobook' })).toBeEnabled()
})

test('a 503 source_unavailable on title read shows the fixed unavailable message', async () => {
  stubHost((url) => {
    if (url.pathname === '/api/v1/requests/remaining') return Response.json([])
    if (url.pathname === '/api/v1/requests/titles/movie/tmdb/329865') {
      return Response.json(
        { detail: { code: 'source_unavailable', message: 'provider internals' } },
        { status: 503 },
      )
    }
    return Response.json([], { status: 404 })
  })

  renderApp(<RequestTitlePage kind="movie" namespace="tmdb" value="329865" />, {
    session: sessionFor('requester'),
  })

  expect(
    await screen.findByText('The metadata source is unavailable right now. Try again later.'),
  ).toBeInTheDocument()
  expect(screen.queryByText(/provider internals/i)).not.toBeInTheDocument()
})

test('title page polls every 15 seconds while visible and stops in a hidden tab', async () => {
  vi.useFakeTimers()
  const host = stubHost((url) => {
    if (url.pathname === '/api/v1/requests/remaining') {
      return Response.json([{ kind: 'movie', left: 5, set_up: true, weekly_limit: 5 }])
    }
    if (url.pathname === '/api/v1/requests/titles/movie/tmdb/329865') {
      return Response.json(movieTitle())
    }
    return Response.json([], { status: 404 })
  })

  renderApp(<RequestTitlePage kind="movie" namespace="tmdb" value="329865" />, {
    session: sessionFor('requester'),
  })
  await act(async () => {
    await vi.advanceTimersByTimeAsync(100)
  })
  const initial = host.calls.filter((c) => c.path.includes('/titles/movie/tmdb/329865')).length
  expect(initial).toBe(1)

  await act(async () => {
    await vi.advanceTimersByTimeAsync(15_000)
  })
  const afterVisible = host.calls.filter((c) => c.path.includes('/titles/movie/tmdb/329865')).length
  expect(afterVisible).toBe(2)

  Object.defineProperty(document, 'visibilityState', {
    configurable: true,
    value: 'hidden',
  })
  fireEvent(document, new Event('visibilitychange'))

  await act(async () => {
    await vi.advanceTimersByTimeAsync(45_000)
  })
  const afterHidden = host.calls.filter((c) => c.path.includes('/titles/movie/tmdb/329865')).length
  expect(afterHidden).toBe(afterVisible)
})

const seasonsTitle = (parts: readonly object[]) => ({
  authors: [],
  genres: [],
  has_poster: false,
  holding: null,
  kind: 'series',
  namespace: 'tvdb',
  narrators: [],
  overview: '',
  parts,
  rating: null,
  requests: [],
  runtime_minutes: null,
  title: 'Severance',
  value: '1',
  year: 2022,
})
const season = (number: number, holding: object | null = null) => ({
  holding,
  key: `season:${number}`,
  label: `Season ${number}`,
})
const seriesLeft = [{ kind: 'series', left: 3, set_up: true, weekly_limit: 3 }]

test('a failed refresh keeps ticks, focus and a refusal on its way, and recovers', async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true })
  let down = false
  let answer = (_response: Response) => {}
  stubHost((url, init) => {
    if (init?.method === 'POST') {
      return new Promise<Response>((resolve) => {
        answer = resolve
      })
    }
    if (url.pathname === '/api/v1/requests/remaining') return Response.json(seriesLeft)
    if (down) {
      return Response.json({ detail: { code: 'source_unavailable' } }, { status: 503 })
    }
    return Response.json(seasonsTitle([season(1), season(2)]))
  })
  const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime })
  renderApp(<RequestTitlePage kind="series" namespace="tvdb" value="1" />, {
    session: sessionFor('requester'),
  })
  const box = await screen.findByRole('checkbox', { name: 'Season 1' })
  await user.click(box)
  await user.click(screen.getByRole('button', { name: 'Request 1 season' }))

  down = true
  await act(() => vi.advanceTimersByTimeAsync(15_100))
  expect(screen.getByRole('alert')).toHaveTextContent('The metadata source is unavailable')
  expect(screen.getByRole('checkbox', { name: 'Season 1' })).toBe(box)
  expect(box).toBeChecked()

  await act(async () => {
    answer(Response.json({ detail: { code: 'not_requestable' } }, { status: 409 }))
    await vi.advanceTimersByTimeAsync(100)
  })
  expect(screen.getByText('This could not be requested. Ask your admin.')).toBeInTheDocument()

  box.focus()
  down = false
  await act(() => vi.advanceTimersByTimeAsync(15_100))
  await waitFor(() =>
    expect(screen.queryByText(/metadata source is unavailable/)).not.toBeInTheDocument(),
  )
  expect(screen.getByRole('checkbox', { name: 'Season 1' })).toBe(box)
  expect(box).toBeChecked()
  expect(box).toHaveFocus()
  expect(screen.getByText('This could not be requested. Ask your admin.')).toBeInTheDocument()
})

test('a title that never loaded says that it did not load, not that a request failed', async () => {
  stubHost(() => Response.json({ detail: 'private host words' }, { status: 500 }))
  renderApp(<RequestTitlePage kind="series" namespace="tvdb" value="1" />, {
    session: sessionFor('requester'),
  })

  expect(await screen.findByRole('alert')).toHaveTextContent('That did not load')
  expect(screen.getByRole('button', { name: 'Try again' })).toBeInTheDocument()
  expect(screen.queryByText(/private host words|could not be requested/)).not.toBeInTheDocument()
})

test('one of several seasons having arrived, it says nothing was requested', async () => {
  let arrived = false
  const whole = { files: 8, items: 8, so_far: false, status: 'available' }
  stubHost((url, init) => {
    if (init?.method === 'POST') {
      arrived = true
      return Response.json({ detail: { code: 'already_available' } }, { status: 409 })
    }
    if (url.pathname === '/api/v1/requests/remaining') return Response.json(seriesLeft)
    return Response.json(seasonsTitle([season(1, arrived ? whole : null), season(2)]))
  })
  renderApp(<RequestTitlePage kind="series" namespace="tvdb" value="1" />, {
    session: sessionFor('requester'),
  })
  await userEvent.click(await screen.findByRole('checkbox', { name: 'Season 1' }))
  await userEvent.click(screen.getByRole('checkbox', { name: 'Season 2' }))
  await userEvent.click(screen.getByRole('button', { name: 'Request 2 seasons' }))

  expect(
    await screen.findByText('This is already available. Nothing was requested.'),
  ).toBeInTheDocument()
  // The open season stays ticked, ready to be asked for on its own.
  await waitFor(() =>
    expect(screen.queryByRole('checkbox', { name: 'Season 1' })).not.toBeInTheDocument(),
  )
  expect(screen.getByRole('checkbox', { name: 'Season 2' })).toBeChecked()
  expect(screen.getByRole('button', { name: 'Request 1 season' })).toBeEnabled()
})
