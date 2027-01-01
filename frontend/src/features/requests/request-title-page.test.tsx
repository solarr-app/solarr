import { act, fireEvent, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, expect, test, vi } from 'vite-plus/test'

import { requestableBackdropUrl } from '../../api/artwork'
import { narrowDataQuery } from '../../design/use-media-query'
import { setMedia } from '../../test/media'
import { renderApp, sessionFor } from '../../test/render'
import { RequestList } from './request-list'
import { RequestTitlePage } from './request-title-page'

type HostHandler = (url: URL, init?: RequestInit) => Response | Promise<Response>

const isEpisodes = (url: URL) => /\/parts\/[^/]+\/items$/.test(decodeURIComponent(url.pathname))
const isExplore = (url: URL) => url.pathname.endsWith('/explore')

/** The episodes of any season, unless the test answers for them itself. */
const noEpisodes: HostHandler = () => Response.json([])
const emptyExplore: HostHandler = () =>
  Response.json({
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

function stubHost(handler: HostHandler, episodes: HostHandler = noEpisodes) {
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
      if (isEpisodes(url)) return episodes(url, { method: request.method })
      if (isExplore(url)) return emptyExplore(url, { method: request.method })
      return handler(url, { method: request.method })
    }),
  )
  return { calls }
}

/** What a source may say of any title, here saying nothing. */
const detail = {
  abridged: null,
  certification: null,
  collection_position: null,
  collection_title: null,
  digital_release: null,
  has_backdrop: false,
  network: null,
  physical_release: null,
  publisher: null,
  rating_votes: null,
  requestable: true,
  status: null,
  studio: null,
  theatrical_release: null,
  trailer_id: null,
}

function movieTitle(overrides: Readonly<Record<string, unknown>> = {}) {
  return {
    authors: [],
    genres: ['Science Fiction', 'Drama'],
    ...detail,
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
    ...detail,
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
  const backLink = screen.getByRole('link', { name: 'Back to discovery' })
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

  // All seasons are listed directly in one checklist, folded.
  expect(screen.getByRole('button', { name: 'Show episodes for Season 2' })).toHaveAttribute(
    'aria-expanded',
    'false',
  )
  const include = (number: number) =>
    screen.queryByRole('checkbox', { name: `Include Season ${number} in request` })
  // What is complete or asked for already says so and cannot be chosen.
  expect(screen.getAllByText('Available').length).toBeGreaterThanOrEqual(1)
  expect(include(1)).toBeNull()
  expect(screen.getAllByText('Downloading').length).toBeGreaterThanOrEqual(1)
  expect(include(4)).toBeNull()
  expect(include(5)).toBeNull()
  // "Can't find it? Ask your admin." appears once per page even with two Available seasons.
  expect(screen.getAllByText("Can't find it? Ask your admin.")).toHaveLength(1)

  // With nothing chosen the button leads to the seasons checklist.
  await userEvent.click(screen.getByRole('button', { name: 'Choose seasons' }))
  expect(include(2)).toHaveFocus()
  expect(screen.getByText('Available so far')).toBeInTheDocument()

  await userEvent.keyboard(' ')
  expect(screen.getByRole('button', { name: 'Request Season 2' })).toBeEnabled()

  // Checking Season 3 right below it without switching tabs selects both.
  expect(include(3)).not.toBeChecked()
  await userEvent.click(include(3) as HTMLElement)
  const submit = screen.getByRole('button', { name: 'Request 2 seasons' })
  submit.focus()
  await userEvent.keyboard('{Enter}')

  await waitFor(() =>
    expect(host.calls.find((call) => call.method === 'POST')?.body).toEqual({
      kind: 'series',
      namespace: 'tvdb',
      parts: ['season:2', 'season:3'],
      value: '371980',
    }),
  )
  await waitFor(() => expect(include(3)).toBeNull())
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
  await userEvent.click(screen.getByRole('button', { name: 'Select all missing' }))

  expect(screen.getByRole('button', { name: 'Request 2 seasons' })).toBeDisabled()
  expect(screen.getByText('You only have 1 season left this week.')).toBeInTheDocument()

  await userEvent.click(screen.getByRole('button', { name: 'Clear selection' }))
  expect(screen.getByRole('checkbox', { name: /Season 2/ })).not.toBeChecked()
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
        ...detail,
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
  expect(screen.getByText('By Ursula K. Le Guin')).toBeInTheDocument()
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
  const isTitle = (c: { path: string }) => c.path === '/api/v1/requests/titles/movie/tmdb/329865'
  const initial = host.calls.filter(isTitle).length
  expect(initial).toBe(1)

  await act(async () => {
    await vi.advanceTimersByTimeAsync(15_000)
  })
  const afterVisible = host.calls.filter(isTitle).length
  expect(afterVisible).toBe(2)

  Object.defineProperty(document, 'visibilityState', {
    configurable: true,
    value: 'hidden',
  })
  fireEvent(document, new Event('visibilitychange'))

  await act(async () => {
    await vi.advanceTimersByTimeAsync(45_000)
  })
  const afterHidden = host.calls.filter(isTitle).length
  expect(afterHidden).toBe(afterVisible)
})

const seasonsTitle = (parts: readonly object[]) => ({
  authors: [],
  genres: [],
  ...detail,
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
  const box = await screen.findByRole('checkbox', { name: /Season 1/ })
  await user.click(box)
  await user.click(screen.getByRole('button', { name: 'Request Season 1' }))

  down = true
  await act(() => vi.advanceTimersByTimeAsync(15_100))
  expect(screen.getByRole('alert')).toHaveTextContent('The metadata source is unavailable')
  expect(screen.getByRole('checkbox', { name: /Season 1/ })).toBe(box)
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
  expect(screen.getByRole('checkbox', { name: /Season 1/ })).toBe(box)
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
  await userEvent.click(await screen.findByRole('button', { name: 'Select all missing' }))
  await userEvent.click(screen.getByRole('button', { name: 'Request 2 seasons' }))

  expect(
    await screen.findByText('This is already available. Nothing was requested.'),
  ).toBeInTheDocument()
  // The open season stays chosen, ready to be asked for on its own.
  await waitFor(() => expect(screen.queryByRole('checkbox', { name: /Season 1/ })).toBeNull())
  expect(screen.getByRole('checkbox', { name: /Season 2/ })).toBeChecked()
  expect(screen.getByRole('button', { name: 'Request Season 2' })).toBeEnabled()
})

/** The page over one title, with something left to ask for of every kind. */
function showTitle(
  title: Readonly<Record<string, unknown>>,
  { episodes, narrow = false }: { episodes?: HostHandler; narrow?: boolean } = {},
) {
  if (narrow) {
    vi.stubGlobal('matchMedia', (query: string) => ({
      addEventListener: () => {},
      matches: query === narrowDataQuery,
      removeEventListener: () => {},
    }))
  }
  const host = stubHost(
    (url) =>
      Response.json(
        url.pathname === '/api/v1/requests/remaining'
          ? ['movie', 'series', 'audiobook'].map((kind) => ({
              kind,
              left: 3,
              set_up: true,
              weekly_limit: 5,
            }))
          : title,
      ),
    episodes,
  )
  const view = renderApp(
    <RequestTitlePage
      kind={String(title['kind'])}
      namespace={String(title['namespace'])}
      value={String(title['value'])}
    />,
    { session: sessionFor('requester') },
  )
  return { ...view, host }
}

const episodeReads = (host: ReturnType<typeof stubHost>) =>
  host.calls
    .map((call) => decodeURIComponent(call.path))
    .filter((path) => path.endsWith('/items'))
    .map((path) => path.split('/').at(-2))

test('the stage draws its own backdrop, and a plain band once that fails', async () => {
  const { container } = showTitle(movieTitle({ has_backdrop: true }))
  await screen.findByRole('heading', { level: 1, name: 'Arrival (2016)' })
  const art = () => container.querySelector('img[src$="/backdrop"]')
  expect(art()).toHaveAttribute('src', requestableBackdropUrl('movie', 'tmdb', '329865'))
  fireEvent.error(art() as Element)
  expect(art()).toBeNull()
  expect(screen.getByRole('button', { name: 'Request movie' })).toBeInTheDocument()
})

test('a title without a backdrop asks for none', async () => {
  const { container } = showTitle(movieTitle())
  await screen.findByRole('heading', { level: 1 })
  expect(container.querySelector('img[src$="/backdrop"]')).toBeNull()
})

test('the trailer mounts no frame until Play is pressed', async () => {
  showTitle(movieTitle({ trailer_id: 'dQw4w9WgXcQ' }))
  await userEvent.click(await screen.findByRole('button', { name: 'Watch trailer' }))
  const play = await screen.findByRole('button', { name: 'Play trailer' })
  expect(document.querySelector('iframe')).toBeNull()
  await userEvent.click(play)
  expect(document.querySelector('iframe')).toHaveAttribute(
    'src',
    'https://www.youtube-nocookie.com/embed/dQw4w9WgXcQ?autoplay=1',
  )
})

test('a title that cannot be requested yet is still shown, with no way to ask for it', async () => {
  showTitle(
    seriesTitle({
      has_backdrop: true,
      parts: [],
      requestable: false,
      requests: [],
      trailer_id: 'dQw4w9WgXcQ',
    }),
  )
  expect(await screen.findByText("Can't be requested yet")).toBeInTheDocument()
  expect(screen.getByText('Office memories are separated.')).toBeInTheDocument()
  expect(screen.getByRole('button', { name: 'Watch trailer' })).toBeInTheDocument()
  expect(screen.queryByRole('button', { name: /Request|Choose/ })).toBeNull()
  expect(screen.queryByRole('checkbox')).toBeNull()
  expect(screen.queryByText(/left this week/)).toBeNull()
})

test('a completely held series marked unrequestable does not claim it cannot be requested yet', async () => {
  showTitle(
    seriesTitle({
      holding: { files: 9, items: 9, so_far: false, status: 'available' },
      parts: [
        {
          holding: { files: 9, items: 9, so_far: false, status: 'available' },
          key: 'season:1',
          kind: 'season',
          label: 'Season 1',
          number: 1,
        },
      ],
      requestable: false,
      requests: [],
    }),
  )
  expect(await screen.findByRole('heading', { name: /^Severance\b/ })).toBeInTheDocument()
  expect(screen.queryByText("Can't be requested yet")).toBeNull()
  expect(screen.queryByRole('button', { name: /Request|Choose/ })).toBeNull()
})

test('a series with no regular seasons says so', async () => {
  showTitle(seriesTitle({ parts: [], requests: [] }))
  expect(await screen.findByText('No seasons to request yet.')).toBeInTheDocument()
  expect(screen.queryByRole('tablist')).toBeNull()
  expect(screen.queryByRole('button', { name: /Request|Choose/ })).toBeNull()
})

test('episodes are read season by season when one is opened, and never polled', async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true })
  const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime })
  const { host } = showTitle(seasonsTitle([season(1), season(2), season(3)]), {
    episodes: (url) =>
      decodeURIComponent(url.pathname).includes('season:1')
        ? Response.json([
            {
              air_date: '2022-02-18',
              code: 'S01E01',
              has_image: true,
              number: 1,
              overview: 'Mark is promoted.',
              runtime_minutes: 57,
              title: 'Good News About Hell',
            },
            {
              air_date: null,
              code: 'S01E02',
              has_image: false,
              number: 2,
              overview: '',
              runtime_minutes: null,
              title: '',
            },
          ])
        : Response.json([]),
  })
  const list = await screen.findByRole('list')
  const [first, second] = await within(list).findAllByRole('listitem', {}, { timeout: 2000 })
  // Every season starts folded, and a folded one is not read.
  expect(episodeReads(host)).toEqual([])
  await user.click(screen.getByRole('button', { name: 'Show episodes for Season 1' }))
  const episodes = await screen.findByText('Good News About Hell')
  const episodeList = episodes.closest('ol') as HTMLElement
  const [ep1, ep2] = within(episodeList).getAllByRole('listitem')
  expect(first).toBeInTheDocument()
  expect(second).toBeInTheDocument()
  expect(ep1).toHaveTextContent('S01E01')
  expect(ep1).toHaveTextContent('Good News About Hell')
  expect(ep1).toHaveTextContent('Feb 18, 2022')
  expect(ep1).toHaveTextContent('57 min')
  expect(ep1).toHaveTextContent('Mark is promoted.')
  // What the source does not say leaves nothing behind.
  expect(ep2?.textContent).toBe('S01E02 Episode 2')
  // The host serves the still, and one that does not load leaves its empty frame.
  const still = ep1?.querySelector('img') as HTMLImageElement
  expect(new URL(still.src).pathname).toBe(
    '/api/v1/requests/titles/series/tvdb/1/parts/season%3A1/items/S01E01/image',
  )
  expect(still).toHaveAttribute('loading', 'lazy')
  expect(ep2?.querySelector('img')).toBeNull()
  fireEvent.error(still)
  expect(ep1?.querySelector('img')).toBeNull()
  expect(episodeReads(host)).toEqual(['season:1'])

  await act(() => vi.advanceTimersByTimeAsync(31_000))
  expect(episodeReads(host)).toEqual(['season:1'])

  await user.click(screen.getByRole('button', { name: 'Show episodes for Season 3' }))
  expect(await screen.findByText('No episodes listed yet.')).toBeInTheDocument()
  expect(episodeReads(host)).toEqual(['season:1', 'season:3'])
})

test('episodes that did not load can be asked for again, and the rest stays', async () => {
  let down = true
  showTitle(seasonsTitle([season(1), season(2)]), {
    episodes: () =>
      down
        ? Response.json({ detail: { code: 'source_unavailable' } }, { status: 503 })
        : Response.json([
            {
              air_date: null,
              code: 'S01E01',
              has_image: false,
              number: 1,
              overview: '',
              runtime_minutes: null,
              title: 'Pilot',
            },
          ]),
  })
  await userEvent.click(await screen.findByRole('button', { name: 'Show episodes for Season 1' }))
  const alert = await screen.findByRole('alert')
  expect(alert).toHaveTextContent('The metadata source is unavailable')
  expect(screen.getByRole('checkbox', { name: /Season 1/ })).toBeEnabled()
  down = false
  await userEvent.click(within(alert).getByRole('button', { name: 'Try again' }))
  expect(await screen.findByText('Pilot')).toBeInTheDocument()
  // The button is gone; the keyboard stays with the season.
  await waitFor(() => expect(screen.getByRole('heading', { name: 'Season 1' })).toHaveFocus())
})

test('the one season still open is asked for in one press', async () => {
  const whole = { files: 8, items: 8, so_far: false, status: 'available' }
  const { host } = showTitle(seasonsTitle([season(1, whole), season(2)]))
  await userEvent.click(await screen.findByRole('button', { name: 'Request Season 2' }))
  expect(host.calls.find((call) => call.method === 'POST')?.body).toMatchObject({
    parts: ['season:2'],
  })
  expect(screen.queryByRole('button', { name: 'Select all missing' })).toBeNull()
})

test('on a phone the seasons chosen are asked for from a bar', async () => {
  showTitle(seasonsTitle([season(1), season(2), season(3)]), { narrow: true })
  await screen.findByRole('checkbox', { name: /Season 1/ })
  expect(screen.queryByTestId('season-request-bar')).toBeNull()
  await userEvent.click(screen.getByRole('button', { name: 'Select all missing' }))
  const bar = within(screen.getByTestId('season-request-bar'))
  expect(bar.getByRole('button', { name: 'Request 3 seasons' })).toBeEnabled()
  expect(bar.getByText('3 of 5 seasons left this week')).toBeInTheDocument()
  // Toasts keep clear of it for as long as it is there.
  expect(document.documentElement.style.getPropertyValue('--page-dock-h')).not.toBe('')
  await userEvent.click(screen.getByRole('button', { name: 'Clear selection' }))
  expect(screen.queryByTestId('season-request-bar')).toBeNull()
  expect(document.documentElement.style.getPropertyValue('--page-dock-h')).toBe('')
})

test('a film lists the release dates that are known, on their own calendar day', async () => {
  showTitle(
    movieTitle({
      certification: 'PG-13',
      collection_title: 'Dune Collection',
      physical_release: '2999-05-14',
      rating_votes: 5840,
      runtime_minutes: 166,
      studio: 'Legendary Pictures',
      theatrical_release: '2024-03-01',
    }),
  )
  const releases = within(await screen.findByRole('region', { name: 'Release dates' }))
  const [theatrical, physical] = releases.getAllByRole('listitem')
  expect(theatrical?.textContent).toBe('TheatricalMar 1, 2024')
  expect(physical?.textContent).toBe('PhysicalMay 14, 2999Upcoming')
  expect(releases.queryByText('Digital')).toBeNull()
  expect(screen.getByText('PG-13')).toBeInTheDocument()
  expect(screen.getByText('2h 46m')).toBeInTheDocument()
  expect(screen.getByText('5,840 votes')).toBeInTheDocument()
  expect(screen.getByText('Legendary Pictures')).toBeInTheDocument()
  expect(screen.getByText('Part of Dune Collection')).toBeInTheDocument()
})

test('a film with no known dates has no release panel', async () => {
  showTitle(movieTitle())
  await screen.findByRole('heading', { level: 1 })
  expect(screen.queryByRole('region', { name: 'Release dates' })).toBeNull()
})

test('an audiobook names its people, publisher, recording, length and place in a series', async () => {
  showTitle(
    movieTitle({
      abridged: false,
      authors: ['Andy Weir'],
      collection_position: '2',
      collection_title: 'Lone Astronauts',
      kind: 'audiobook',
      narrators: ['Ray Porter'],
      namespace: 'audible',
      publisher: 'Audible Studios',
      runtime_minutes: 970,
      title: 'Project Hail Mary',
      value: 'us:B08G9PRS1K',
      year: 2021,
    }),
  )
  expect(await screen.findByText('By Andy Weir')).toBeInTheDocument()
  const edition = within(screen.getByRole('region', { name: 'About this edition' }))
  const said = edition
    .getAllByRole('term')
    .map((term) => [term.textContent, term.nextElementSibling?.textContent])
  expect(said).toEqual([
    ['Narrated by', 'Ray Porter'],
    ['Series', 'Lone Astronauts, book\u00a02'],
    ['Length', '16h 10m'],
    ['Recording', 'Unabridged'],
    ['Publisher', 'Audible Studios'],
  ])
  expect(screen.queryByRole('region', { name: 'Release dates' })).toBeNull()
})

test('title page renders cast, collection with current mark, related switch, details, and retry on explore failure', async () => {
  const user = userEvent.setup()
  let failExplore = false
  vi.stubGlobal(
    'fetch',
    vi.fn(async (request: Request) => {
      const url = new URL(request.url)
      if (url.pathname === '/api/v1/library/resolve') {
        return Response.json({
          addable: true,
          native: {
            namespace: url.searchParams.get('namespace'),
            value: url.searchParams.get('value'),
          },
          refused_parts: [],
          target: null,
          unavailable_reason: null,
        })
      }
      if (url.pathname.endsWith('/remaining')) {
        return Response.json([{ kind: 'movie', left: 4, set_up: true, weekly_limit: 5 }])
      }
      if (url.pathname.endsWith('/explore')) {
        if (failExplore) {
          return Response.json({ detail: { code: 'source_unavailable' } }, { status: 503 })
        }
        return Response.json({
          budget: 190000000,
          cast: [
            {
              character: 'Paul Atreides',
              episode_count: null,
              has_image: true,
              name: 'Timothée Chalamet',
              namespace: 'tmdb',
              value: '1190668',
            },
          ],
          collection: {
            items: [
              {
                abridged: null,
                authors: [],
                has_backdrop: false,
                has_poster: false,
                holding: { files: 1, items: 1, so_far: false, status: 'available' },
                kind: 'movie',
                namespace: 'tmdb',
                narrators: [],
                original_title: 'Dune',
                overview: '',
                rating: 7.8,
                request_status: null,
                title: 'Dune',
                value: '438631',
                year: 2021,
              },
              {
                abridged: null,
                authors: [],
                has_backdrop: false,
                has_poster: false,
                holding: null,
                kind: 'movie',
                namespace: 'tmdb',
                narrators: [],
                original_title: 'Dune: Part Two',
                overview: '',
                rating: 8.2,
                request_status: null,
                title: 'Dune: Part Two',
                value: '693134',
                year: 2024,
              },
            ],
            overview: 'Paul Atreides saga.',
            title: 'Dune Collection',
          },
          crew: [
            {
              has_image: false,
              name: 'Denis Villeneuve',
              namespace: 'tmdb',
              role: 'Director',
              value: '137426',
            },
          ],
          external_links: [
            { kind: 'imdb', url: 'https://www.imdb.com/title/tt15239678/' },
            { kind: 'tmdb', url: 'https://www.themoviedb.org/movie/693134' },
          ],
          original_country: 'US',
          original_language: 'en',
          original_title: 'Dune: Part Two',
          recommendations: [
            {
              abridged: null,
              authors: [],
              has_backdrop: false,
              has_poster: false,
              holding: null,
              kind: 'movie',
              namespace: 'tmdb',
              narrators: [],
              original_title: 'Arrival',
              overview: '',
              rating: 7.9,
              request_status: null,
              title: 'Arrival',
              value: '329865',
              year: 2016,
            },
          ],
          revenue: 714600000,
          similar: [
            {
              abridged: null,
              authors: [],
              has_backdrop: false,
              has_poster: false,
              holding: null,
              kind: 'movie',
              namespace: 'tmdb',
              narrators: [],
              original_title: 'Blade Runner 2049',
              overview: '',
              rating: 7.6,
              request_status: null,
              title: 'Blade Runner 2049',
              value: '335984',
              year: 2017,
            },
          ],
          tagline: 'Long live the fighters.',
        })
      }
      return Response.json(
        movieTitle({
          collection_title: 'Dune Collection',
          title: 'Dune: Part Two',
          value: '693134',
          year: 2024,
        }),
      )
    }),
  )

  const first = renderApp(<RequestTitlePage kind="movie" namespace="tmdb" value="693134" />)

  expect(await screen.findByRole('region', { name: 'Cast & crew' })).toBeInTheDocument()
  expect(screen.getByRole('link', { name: 'Denis Villeneuve' })).toHaveAttribute(
    'href',
    '/discover/people/tmdb/137426',
  )
  expect(screen.getByRole('link', { name: /Timothée Chalamet/ })).toHaveAttribute(
    'href',
    '/discover/people/tmdb/1190668',
  )
  const collection = within(screen.getByRole('region', { name: 'Part of Dune Collection' }))
  expect(collection.getByRole('link', { name: /Dune: Part Two/ })).toHaveAttribute(
    'aria-current',
    'page',
  )
  expect(screen.getByRole('link', { name: /Arrival/ })).toBeInTheDocument()
  await user.click(screen.getByRole('radio', { name: 'Similar' }))
  expect(await screen.findByRole('link', { name: /Blade Runner 2049/ })).toBeInTheDocument()

  const details = within(screen.getByRole('region', { name: 'Details' }))
  expect(details.getByText('Long live the fighters.')).toBeInTheDocument()
  expect(details.getByRole('link', { name: 'IMDb' })).toHaveAttribute(
    'href',
    'https://www.imdb.com/title/tt15239678/',
  )

  // Degraded explore state keeps the hero intact and renders retry below.
  first.unmount()
  failExplore = true
  renderApp(<RequestTitlePage kind="movie" namespace="tmdb" value="693134" />)
  expect(await screen.findByText('Could not load extra details')).toBeInTheDocument()
})

test('an audiobook title stage renders a square cover without calling media-kinds', async () => {
  const { calls } = stubHost((url) => {
    if (url.pathname === '/api/v1/requests/remaining') {
      return Response.json([
        { cover_aspect: 'square', kind: 'audiobook', left: null, set_up: true, weekly_limit: null },
      ])
    }
    return Response.json(
      movieTitle({
        authors: ['Andy Weir'],
        cover_aspect: 'square',
        kind: 'audiobook',
        namespace: 'audible',
        narrators: ['Ray Porter'],
        title: 'Project Hail Mary',
        value: 'B08G9PRS1K',
        year: 2021,
      }),
    )
  })
  renderApp(<RequestTitlePage kind="audiobook" namespace="audible" value="B08G9PRS1K" />, {
    session: sessionFor('requester'),
  })

  const poster = (await screen.findByAltText('Project Hail Mary')).parentElement
  expect(poster?.className).toContain('aspect-square')
  expect(calls.some((call) => call.path.includes('/api/v1/media-kinds'))).toBe(false)
})

test('Viewer sees holdings and episodes but zero Request or Remove buttons on movie and TV seasons', async () => {
  stubHost(
    (url) => {
      if (url.pathname === '/api/v1/library/resolve') {
        const kind = url.searchParams.get('kind')
        return Response.json({
          addable: true,
          native: {
            namespace: url.searchParams.get('namespace'),
            value: url.searchParams.get('value'),
          },
          refused_parts: [],
          target: kind === 'movie' ? 'movie/arrival' : 'tv/severance',
          unavailable_reason: null,
        })
      }
      if (url.pathname === '/api/v1/library/resolve/batch') {
        return Response.json({ matches: [] })
      }
      if (url.pathname === '/api/v1/requests/remaining') {
        return Response.json([
          { can_request: false, kind: 'movie', left: null, set_up: true, weekly_limit: null },
          { can_request: false, kind: 'series', left: null, set_up: true, weekly_limit: null },
        ])
      }
      if (url.pathname === '/api/v1/requests/titles/movie/tmdb/329865') {
        return Response.json(
          movieTitle({
            requests: [
              {
                expected: null,
                files: 0,
                id: 10,
                items: 1,
                kind: 'movie',
                namespace: 'tmdb',
                part: null,
                part_label: null,
                requested_at: '2026-12-20T10:00:00Z',
                so_far: false,
                status: 'searching',
                title: 'Arrival',
                value: '329865',
                year: 2016,
              },
            ],
          }),
        )
      }
      return Response.json(seriesTitle())
    },
    (url) =>
      decodeURIComponent(url.pathname).includes('season:2')
        ? Response.json([
            {
              air_date: '2025-01-17',
              code: 'S02E01',
              has_image: false,
              number: 1,
              overview: 'Back to the severed floor.',
              runtime_minutes: 45,
              title: 'Hello, Ms. Cobel',
            },
          ])
        : Response.json([]),
  )

  const movieView = renderApp(<RequestTitlePage kind="movie" namespace="tmdb" value="329865" />, {
    session: sessionFor('viewer'),
  })
  expect(
    await screen.findByRole('heading', { level: 1, name: 'Arrival (2016)' }),
  ).toBeInTheDocument()
  expect(screen.getByText('Searching')).toBeInTheDocument()
  expect(screen.queryByRole('button', { name: /^Request\b/i })).not.toBeInTheDocument()
  expect(screen.queryByRole('button', { name: /Remove/i })).not.toBeInTheDocument()
  expect(screen.queryByText(/weekly limit|left this week/i)).not.toBeInTheDocument()
  movieView.unmount()

  renderApp(<RequestTitlePage kind="series" namespace="tvdb" value="371980" />, {
    session: sessionFor('viewer'),
  })
  expect(
    await screen.findByRole('heading', { level: 1, name: 'Severance (2022)' }),
  ).toBeInTheDocument()
  expect(screen.getByText('Available')).toBeInTheDocument()
  expect(screen.getByText('Available so far')).toBeInTheDocument()
  expect(screen.getAllByText('Downloading').length).toBeGreaterThanOrEqual(1)
  expect(
    screen.queryByRole('button', { name: /^(Request|Choose|Select all|Remove)\b/i }),
  ).toBeNull()
  expect(screen.queryByRole('checkbox')).toBeNull()
  expect(screen.queryByText(/weekly limit|left this week/i)).not.toBeInTheDocument()

  await userEvent.click(screen.getByRole('button', { name: 'Show episodes for Season 2' }))
  expect(await screen.findByText('Hello, Ms. Cobel')).toBeInTheDocument()
})

test('Viewer sees zero Remove buttons in RequestList on desktop and phone layouts', async () => {
  const rows = [
    {
      coverAspect: 'poster' as const,
      expected: null,
      files: 0,
      hasPoster: false,
      id: 42,
      items: 1,
      kind: 'movie',
      namespace: 'tmdb',
      overview: '',
      part: null,
      partLabel: null,
      progress: null,
      requestedAt: '2026-12-20T10:00:00Z',
      soFar: false,
      status: 'searching' as const,
      title: 'Arrival',
      value: '329865',
      year: 2016,
    },
  ]

  const desktop = renderApp(
    <RequestList
      caption="Requests"
      posterUrl={() => ''}
      renderLink={(_row, className, title) => (
        <a className={className} href="/discover/movie/tmdb/329865">
          {title}
        </a>
      )}
      rows={rows}
    />,
    { session: sessionFor('viewer') },
  )
  expect(await screen.findByRole('link', { name: 'Arrival (2016)' })).toBeInTheDocument()
  expect(screen.queryByRole('button', { name: /Remove/i })).toBeNull()
  desktop.unmount()

  setMedia({ [narrowDataQuery]: true })
  renderApp(
    <RequestList
      caption="Requests"
      posterUrl={() => ''}
      renderLink={(_row, className, title) => (
        <a className={className} href="/discover/movie/tmdb/329865">
          {title}
        </a>
      )}
      rows={rows}
    />,
    { session: sessionFor('viewer') },
  )
  expect(await screen.findByRole('link', { name: 'Arrival (2016)' })).toBeInTheDocument()
  expect(screen.queryByRole('button', { name: /Actions|Remove/i })).toBeNull()
})

test('Requester whose kind allowance was revoked still sees Remove on historical requests', async () => {
  stubHost((url) => {
    if (url.pathname === '/api/v1/requests/remaining') {
      // Movie and TV allowances both omitted (revoked), leaving only audiobooks.
      return Response.json([
        { can_request: true, kind: 'audiobook', left: 3, set_up: true, weekly_limit: 5 },
      ])
    }
    if (url.pathname === '/api/v1/requests/titles/movie/tmdb/329865') {
      return Response.json(
        movieTitle({
          requests: [
            {
              expected: null,
              files: 0,
              id: 10,
              items: 1,
              kind: 'movie',
              namespace: 'tmdb',
              part: null,
              part_label: null,
              requested_at: '2026-12-20T10:00:00Z',
              so_far: false,
              status: 'searching',
              title: 'Arrival',
              value: '329865',
              year: 2016,
            },
          ],
        }),
      )
    }
    return Response.json(seriesTitle())
  })

  const movieView = renderApp(<RequestTitlePage kind="movie" namespace="tmdb" value="329865" />, {
    session: sessionFor('requester'),
  })
  expect(await screen.findByRole('button', { name: 'Remove request for Arrival' })).toBeVisible()
  expect(screen.queryByRole('button', { name: /^Request\b/i })).toBeNull()
  movieView.unmount()

  renderApp(<RequestTitlePage kind="series" namespace="tvdb" value="371980" />, {
    session: sessionFor('requester'),
  })
  expect(
    await screen.findByRole('button', { name: 'Remove request for Severance (Season 4)' }),
  ).toBeVisible()
  expect(screen.queryByRole('button', { name: /^(Request|Choose|Select all)\b/i })).toBeNull()
  expect(screen.queryByRole('checkbox')).toBeNull()
})

const operatorMediaKinds = [
  {
    acquisition_enabled: true,
    cover_aspect: 'poster',
    default_library_views: { list_facts: [], poster_facts: [], table_columns: [] },
    enabled: true,
    id: 'movie',
    optional: false,
    presentation_kind: 'movie',
    quality_domain: 'video',
  },
  {
    acquisition_enabled: true,
    cover_aspect: 'poster',
    default_library_views: { list_facts: [], poster_facts: [], table_columns: [] },
    enabled: true,
    id: 'tv',
    optional: false,
    presentation_kind: 'series',
    quality_domain: 'video',
  },
]

const operatorFolders = [
  { name: 'Movies', path: '/media/movies' },
  { name: 'Archive', path: '/media/archive' },
  { name: 'Shows', path: '/media/shows' },
]

const operatorProfiles = [
  {
    cutoff: 'bluray-1080p',
    cutoff_format_score: 0,
    domain: 'video',
    format_scores: {},
    groups: [['bluray-1080p']],
    key: 'hd-1080p',
    language: 'english',
    min_format_score: 0,
    min_upgrade_format_score: 1,
    name: 'HD-1080p',
    upgrade_allowed: false,
  },
  {
    cutoff: 'bluray-2160p',
    cutoff_format_score: 0,
    domain: 'video',
    format_scores: {},
    groups: [['bluray-2160p']],
    key: 'uhd-4k',
    language: 'english',
    min_format_score: 0,
    min_upgrade_format_score: 1,
    name: 'Ultra-HD',
    upgrade_allowed: false,
  },
]

const operatorDefaults = [
  {
    kind: 'movie',
    new_requester: { allowed: true, weekly_limit: 5 },
    profile_key: 'uhd-4k',
    root_folder_key: '/media/movies',
    set_up: true,
    variants: [],
  },
  {
    kind: 'series',
    new_requester: { allowed: true, weekly_limit: 5 },
    profile_key: 'hd-1080p',
    root_folder_key: '/media/shows',
    set_up: true,
    variants: [],
  },
]

function stubOperatorHost(
  title: Readonly<Record<string, unknown>>,
  {
    canRequest = true,
    setUp = true,
    resolve = () =>
      Response.json({
        addable: true,
        native: { namespace: title['namespace'], value: title['value'] },
        refused_parts: [],
        target: null,
        unavailable_reason: null,
      }),
    batchMatches = [],
  }: {
    canRequest?: boolean
    setUp?: boolean
    resolve?: () => Response | Promise<Response>
    batchMatches?: readonly unknown[]
  } = {},
) {
  return stubHost((url, init) => {
    if (url.pathname === '/api/v1/requests/remaining') {
      return Response.json([
        {
          can_request: canRequest,
          kind: title['kind'],
          left: null,
          set_up: setUp,
          weekly_limit: null,
        },
      ])
    }
    if (url.pathname === '/api/v1/library/resolve') return resolve()
    if (url.pathname === '/api/v1/library/resolve/batch') {
      return Response.json({ matches: batchMatches })
    }
    if (url.pathname === '/api/v1/requests/defaults') return Response.json(operatorDefaults)
    if (url.pathname === '/api/v1/root-folders') return Response.json(operatorFolders)
    if (url.pathname === '/api/v1/quality-profiles') return Response.json(operatorProfiles)
    if (url.pathname === '/api/v1/media-kinds') return Response.json(operatorMediaKinds)
    if (url.pathname === '/api/v1/requests' && init?.method === 'POST') {
      return Response.json([
        {
          expected: null,
          files: 0,
          id: 55,
          items: 1,
          kind: title['kind'],
          namespace: title['namespace'],
          part: null,
          part_label: null,
          requested_at: '2026-12-29T10:00:00Z',
          so_far: false,
          status: 'searching',
          title: title['title'],
          value: title['value'],
          year: title['year'],
        },
      ])
    }
    if (url.pathname.startsWith('/api/v1/requests/titles/')) return Response.json(title)
    return Response.json([], { status: 404 })
  })
}

test('Admin and Editor open AddRequestModal on unheld movie with defaults set and submit overrides', async () => {
  for (const role of ['admin', 'editor'] as const) {
    const user = userEvent.setup()
    const host = stubOperatorHost(movieTitle())
    const view = renderApp(<RequestTitlePage kind="movie" namespace="tmdb" value="329865" />, {
      session: sessionFor(role),
    })

    await user.click(await screen.findByRole('button', { name: 'Add movie' }))
    const dialog = await screen.findByRole('dialog', { name: 'Add Arrival (2016)' })
    expect(
      await within(dialog).findByRole('button', { name: /Quality profile/i }),
    ).toHaveTextContent('Ultra-HD')
    await user.click(within(dialog).getByRole('button', { name: /Root folder/i }))
    await user.click(screen.getByRole('option', { name: 'Archive — /media/archive' }))
    await user.click(within(dialog).getByRole('button', { name: /Minimum availability/i }))
    await user.click(screen.getByRole('option', { name: 'Announced' }))
    await user.click(within(dialog).getByRole('button', { name: 'Add movie' }))

    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
    expect(
      host.calls.find((call) => call.method === 'POST' && call.path === '/api/v1/requests')?.body,
    ).toEqual({
      kind: 'movie',
      minimum_availability: 'announced',
      namespace: 'tmdb',
      parts: [],
      root_folder: '/media/archive',
      value: '329865',
    })
    view.unmount()
  }
})

test('Admin and Editor open AddRequestModal on unheld series with selected seasons', async () => {
  const user = userEvent.setup()
  const host = stubOperatorHost(
    seriesTitle({
      parts: [
        { holding: null, key: 'season:1', kind: 'season', label: 'Season 1', number: 1 },
        { holding: null, key: 'season:2', kind: 'season', label: 'Season 2', number: 2 },
      ],
    }),
  )
  renderApp(<RequestTitlePage kind="series" namespace="tvdb" value="371980" />, {
    session: sessionFor('editor'),
  })

  await user.click(await screen.findByRole('checkbox', { name: 'Include Season 1 in request' }))
  await user.click(screen.getByRole('checkbox', { name: 'Include Season 2 in request' }))
  await user.click(screen.getByRole('button', { name: 'Add 2 seasons' }))

  const dialog = await screen.findByRole('dialog', { name: 'Add Severance (2022)' })
  expect(await within(dialog).findByText('Season 1')).toBeInTheDocument()
  expect(within(dialog).getByText('Season 2')).toBeInTheDocument()
  await user.click(within(dialog).getByRole('button', { name: /Numbering/i }))
  await user.click(screen.getByRole('option', { name: 'Daily' }))
  await user.click(within(dialog).getByRole('button', { name: 'Add 2 seasons' }))

  await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
  expect(
    host.calls.find((call) => call.method === 'POST' && call.path === '/api/v1/requests')?.body,
  ).toEqual({
    kind: 'series',
    namespace: 'tvdb',
    numbering: 'daily',
    parts: ['season:1', 'season:2'],
    value: '371980',
  })
})

test('Admin and Editor see default add destinations prompt when defaults are unset on unheld title', async () => {
  stubOperatorHost(
    seriesTitle({
      parts: [
        { holding: null, key: 'season:1', kind: 'season', label: 'Season 1', number: 1 },
        { holding: null, key: 'season:2', kind: 'season', label: 'Season 2', number: 2 },
      ],
    }),
    { setUp: false },
  )
  const adminView = renderApp(<RequestTitlePage kind="series" namespace="tvdb" value="371980" />, {
    session: sessionFor('admin'),
  })
  expect(await screen.findByText('Default add destinations are not set.')).toBeInTheDocument()
  expect(screen.getByRole('link', { name: 'Set default add destinations' })).toHaveAttribute(
    'href',
    '/settings/requests#destinations',
  )
  expect(screen.queryByRole('button', { name: /^Add\b/i })).toBeNull()
  expect(screen.queryByRole('checkbox')).toBeNull()
  expect(screen.queryByTestId('season-request-bar')).toBeNull()
  adminView.unmount()

  renderApp(<RequestTitlePage kind="series" namespace="tvdb" value="371980" />, {
    session: sessionFor('editor'),
  })
  expect(await screen.findByText('Default add destinations are not set.')).toBeInTheDocument()
  expect(screen.queryByRole('link', { name: 'Set default add destinations' })).toBeNull()
  expect(screen.getByText('Ask an admin to set them in Settings.')).toBeInTheDocument()
  expect(screen.queryByRole('button', { name: /^Add\b/i })).toBeNull()
  expect(screen.queryByRole('checkbox')).toBeNull()
})

test('State 1 blocks Add on 503 with retry and on every non-addable reason', async () => {
  const user = userEvent.setup()
  let fail = true
  stubOperatorHost(movieTitle(), {
    resolve: () =>
      fail
        ? Response.json({ detail: { code: 'source_unavailable' } }, { status: 503 })
        : Response.json({
            addable: true,
            native: { namespace: 'tmdb', value: '329865' },
            refused_parts: [],
            target: null,
            unavailable_reason: null,
          }),
  })
  const retryView = renderApp(<RequestTitlePage kind="movie" namespace="tmdb" value="329865" />, {
    session: sessionFor('admin'),
  })
  expect(
    await screen.findByText('The metadata source is unavailable right now. Try again later.'),
  ).toBeInTheDocument()
  expect(screen.queryByRole('button', { name: 'Add movie' })).toBeNull()
  fail = false
  await user.click(screen.getByRole('button', { name: 'Try again' }))
  expect(await screen.findByRole('button', { name: 'Add movie' })).toBeInTheDocument()
  retryView.unmount()

  const reasons = [
    ['removing', 'Being removed from your library.'],
    ['ambiguous', 'Matches more than one library entry.'],
    ['unbridged', 'Cannot be added from this source.'],
    ['kind_off', 'This media type is switched off.'],
    ['refused', 'Cannot be added right now.'],
  ] as const
  for (const [reason, message] of reasons) {
    stubOperatorHost(movieTitle(), {
      resolve: () =>
        Response.json({
          addable: false,
          native: { namespace: 'tmdb', value: '329865' },
          refused_parts: [],
          target: reason === 'removing' || reason === 'refused' ? 'movie/arrival' : null,
          unavailable_reason: reason,
        }),
    })
    const view = renderApp(<RequestTitlePage kind="movie" namespace="tmdb" value="329865" />, {
      session: sessionFor('admin'),
    })
    expect(await screen.findByText(message)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Add movie' })).toBeNull()
    view.unmount()
  }
})

test('State 1 overrides SeasonRequestBar when resolve refetch fails after selecting a season', async () => {
  setMedia({ [narrowDataQuery]: true })
  const user = userEvent.setup()
  let failResolve = false
  stubOperatorHost(
    seriesTitle({
      parts: [
        { holding: null, key: 'season:1', kind: 'season', label: 'Season 1', number: 1 },
        { holding: null, key: 'season:2', kind: 'season', label: 'Season 2', number: 2 },
      ],
    }),
    {
      resolve: () =>
        failResolve
          ? Response.json({ detail: { code: 'source_unavailable' } }, { status: 503 })
          : Response.json({
              addable: true,
              native: { namespace: 'tvdb', value: '371980' },
              refused_parts: [],
              target: null,
              unavailable_reason: null,
            }),
    },
  )
  const { createQueryClient } = await import('../../api/query-client')
  const queryClient = createQueryClient()
  renderApp(<RequestTitlePage kind="series" namespace="tvdb" value="371980" />, {
    queryClient,
    session: sessionFor('admin'),
  })

  await user.click(await screen.findByRole('checkbox', { name: 'Include Season 1 in request' }))
  expect(await screen.findByTestId('season-request-bar')).toBeInTheDocument()

  failResolve = true
  await act(async () => {
    await queryClient.invalidateQueries({ queryKey: ['library-resolve'] })
  })

  expect(
    await screen.findByText('The metadata source is unavailable right now. Try again later.'),
  ).toBeInTheDocument()
  expect(screen.queryByTestId('season-request-bar')).toBeNull()
  expect(screen.queryByRole('button', { name: /Add Season 1/i })).toBeNull()
})

test('held 0-file movie submits one-click Add without modal even when defaults are unset and reconciles TitleStage badge', async () => {
  const user = userEvent.setup()
  const host = stubOperatorHost(movieTitle({ holding: null }), {
    batchMatches: [
      {
        files: 0,
        items: 1,
        kind: 'movie',
        namespace: 'tmdb',
        so_far: false,
        status: 'monitored',
        target: 'movie/arrival',
        value: '329865',
      },
    ],
    resolve: () =>
      Response.json({
        addable: true,
        native: { namespace: 'tmdb', value: '329865' },
        refused_parts: [],
        target: 'movie/arrival',
        unavailable_reason: null,
      }),
    setUp: false,
  })
  renderApp(<RequestTitlePage kind="movie" namespace="tmdb" value="329865" />, {
    session: sessionFor('admin'),
  })

  expect(await screen.findByRole('link', { name: 'Open in Library' })).toHaveAttribute(
    'href',
    '/library/movie/arrival?tagIds=%5B%5D',
  )
  expect(await screen.findByText('Monitored')).toBeInTheDocument()
  await user.click(screen.getByRole('button', { name: 'Add movie' }))
  expect(screen.queryByRole('dialog')).toBeNull()
  await waitFor(() =>
    expect(
      host.calls.find((call) => call.method === 'POST' && call.path === '/api/v1/requests')?.body,
    ).toEqual({
      kind: 'movie',
      namespace: 'tmdb',
      parts: [],
      value: '329865',
    }),
  )
  expect(host.calls.some((call) => call.path === '/api/v1/requests/defaults')).toBe(false)
})

test('held series disables refused seasons, suppresses duplicate Add on requested parts, and adds open season directly', async () => {
  const user = userEvent.setup()
  const host = stubOperatorHost(
    seriesTitle({
      parts: [
        { holding: null, key: 'season:1', kind: 'season', label: 'Season 1', number: 1 },
        { holding: null, key: 'season:2', kind: 'season', label: 'Season 2', number: 2 },
        { holding: null, key: 'season:3', kind: 'season', label: 'Season 3', number: 3 },
      ],
      requests: [
        {
          expected: null,
          files: 0,
          id: 91,
          items: 9,
          kind: 'series',
          namespace: 'tvdb',
          part: 'season:1',
          part_label: 'Season 1',
          requested_at: '2026-12-20T10:00:00Z',
          so_far: false,
          status: 'searching',
          title: 'Severance',
          value: '371980',
          year: 2022,
        },
      ],
    }),
    {
      batchMatches: [
        {
          files: 0,
          items: 27,
          kind: 'series',
          namespace: 'tvdb',
          so_far: false,
          status: 'searching',
          target: 'tv/severance',
          value: '371980',
        },
      ],
      resolve: () =>
        Response.json({
          addable: true,
          native: { namespace: 'tvdb', value: '371980' },
          refused_parts: ['season:2'],
          target: 'tv/severance',
          unavailable_reason: null,
        }),
      setUp: false,
    },
  )
  renderApp(<RequestTitlePage kind="series" namespace="tvdb" value="371980" />, {
    session: sessionFor('editor'),
  })

  expect(await screen.findByRole('link', { name: 'Open in Library' })).toHaveAttribute(
    'href',
    '/library/tv/severance?tagIds=%5B%5D',
  )
  expect(screen.queryByRole('checkbox', { name: 'Include Season 1 in request' })).toBeNull()
  expect(screen.queryByRole('checkbox', { name: 'Include Season 2 in request' })).toBeNull()
  expect(screen.getByText('Cannot be added')).toBeInTheDocument()
  await user.click(screen.getByRole('button', { name: 'Add Season 3' }))
  expect(screen.queryByRole('dialog')).toBeNull()
  await waitFor(() =>
    expect(
      host.calls.find((call) => call.method === 'POST' && call.path === '/api/v1/requests')?.body,
    ).toEqual({
      kind: 'series',
      namespace: 'tvdb',
      parts: ['season:3'],
      value: '371980',
    }),
  )
})

test('complete held movie shows Open in Library beside Available instead of refused message', async () => {
  stubOperatorHost(
    movieTitle({ holding: { files: 1, items: 1, so_far: false, status: 'available' } }),
    {
      batchMatches: [
        {
          files: 1,
          items: 1,
          kind: 'movie',
          namespace: 'tmdb',
          so_far: false,
          status: 'available',
          target: 'movie/arrival',
          value: '329865',
        },
      ],
      resolve: () =>
        Response.json({
          addable: false,
          native: { namespace: 'tmdb', value: '329865' },
          refused_parts: [],
          target: 'movie/arrival',
          unavailable_reason: 'refused',
        }),
    },
  )
  renderApp(<RequestTitlePage kind="movie" namespace="tmdb" value="329865" />, {
    session: sessionFor('admin'),
  })

  expect(await screen.findByRole('link', { name: 'Open in Library' })).toHaveAttribute(
    'href',
    '/library/movie/arrival?tagIds=%5B%5D',
  )
  expect(screen.getAllByText('Available')).toHaveLength(1)
  expect(screen.queryByText('Cannot be added right now.')).toBeNull()
  expect(screen.queryByRole('button', { name: 'Add movie' })).toBeNull()
})

test('Viewer sees Open in Library and live status badge with zero Add, Remove, or defaults calls', async () => {
  const host = stubOperatorHost(movieTitle({ holding: null }), {
    batchMatches: [
      {
        files: 0,
        items: 1,
        kind: 'movie',
        namespace: 'tmdb',
        so_far: false,
        status: 'monitored',
        target: 'movie/arrival',
        value: '329865',
      },
    ],
    canRequest: false,
    resolve: () =>
      Response.json({
        addable: true,
        native: { namespace: 'tmdb', value: '329865' },
        refused_parts: [],
        target: 'movie/arrival',
        unavailable_reason: null,
      }),
  })
  renderApp(<RequestTitlePage kind="movie" namespace="tmdb" value="329865" />, {
    session: sessionFor('viewer'),
  })

  expect(await screen.findByRole('link', { name: 'Open in Library' })).toHaveAttribute(
    'href',
    '/library/movie/arrival?tagIds=%5B%5D',
  )
  expect(await screen.findByText('Monitored')).toBeInTheDocument()
  expect(screen.queryByRole('button', { name: /^(Add|Request|Remove)\b/i })).toBeNull()
  expect(host.calls.some((call) => call.path === '/api/v1/requests/defaults')).toBe(false)
})

test('Requester never calls library resolve or requests defaults on RequestTitlePage', async () => {
  const host = stubOperatorHost(movieTitle())
  renderApp(<RequestTitlePage kind="movie" namespace="tmdb" value="329865" />, {
    session: sessionFor('requester'),
  })
  expect(await screen.findByRole('button', { name: 'Request movie' })).toBeInTheDocument()
  expect(host.calls.some((call) => call.path.startsWith('/api/v1/library/resolve'))).toBe(false)
  expect(host.calls.some((call) => call.path === '/api/v1/requests/defaults')).toBe(false)
})

test('resolving a bridged native identifier invalidates libraryResolveBatchKey once', async () => {
  const { createQueryClient } = await import('../../api/query-client')
  const queryClient = createQueryClient()
  const invalidateSpy = vi.spyOn(queryClient, 'invalidateQueries')
  stubOperatorHost(movieTitle({ kind: 'series', namespace: 'tmdb', value: '95396' }), {
    resolve: () =>
      Response.json({
        addable: true,
        native: { namespace: 'tvdb', value: '371980' },
        refused_parts: [],
        target: null,
        unavailable_reason: null,
      }),
  })
  renderApp(<RequestTitlePage kind="series" namespace="tmdb" value="95396" />, {
    queryClient,
    session: sessionFor('admin'),
  })

  expect(await screen.findByRole('button', { name: 'Add' })).toBeInTheDocument()
  await waitFor(() =>
    expect(invalidateSpy).toHaveBeenCalledWith({ queryKey: ['library-resolve', 'batch'] }),
  )
  const batchInvalidations = invalidateSpy.mock.calls.filter(
    ([arg]) => JSON.stringify(arg?.queryKey) === JSON.stringify(['library-resolve', 'batch']),
  )
  expect(batchInvalidations).toHaveLength(1)
})

test('background resolve refetch keeps checkboxes, SeasonRequestBar, and Add button enabled and usable', async () => {
  setMedia({ [narrowDataQuery]: true })
  const user = userEvent.setup()
  let finishRefetch: (() => void) | null = null
  let resolveCount = 0
  stubOperatorHost(
    seriesTitle({
      parts: [
        { holding: null, key: 'season:1', kind: 'season', label: 'Season 1', number: 1 },
        { holding: null, key: 'season:2', kind: 'season', label: 'Season 2', number: 2 },
      ],
    }),
    {
      resolve: () => {
        resolveCount += 1
        const payload = () =>
          Response.json({
            addable: true,
            native: { namespace: 'tvdb', value: '371980' },
            refused_parts: [],
            target: null,
            unavailable_reason: null,
          })
        if (resolveCount === 1) return payload()
        return new Promise<Response>((resolve) => {
          finishRefetch = () => resolve(payload())
        })
      },
    },
  )
  const { createQueryClient } = await import('../../api/query-client')
  const queryClient = createQueryClient()
  renderApp(<RequestTitlePage kind="series" namespace="tvdb" value="371980" />, {
    queryClient,
    session: sessionFor('admin'),
  })

  const season1 = await screen.findByRole('checkbox', { name: 'Include Season 1 in request' })
  await user.click(season1)
  const bar = await screen.findByTestId('season-request-bar')
  expect(within(bar).getByRole('button', { name: 'Add Season 1' })).toBeEnabled()
  expect(document.activeElement).toBe(season1)

  act(() => {
    void queryClient.invalidateQueries({ queryKey: ['library-resolve'] })
  })

  await waitFor(() => expect(finishRefetch).not.toBeNull())
  // Controls stay mounted, enabled, and interactive during background refetch.
  expect(screen.getByRole('checkbox', { name: 'Include Season 1 in request' })).toBe(season1)
  expect(season1).toBeEnabled()
  expect(screen.getByTestId('season-request-bar')).toBe(bar)
  expect(within(bar).getByRole('button', { name: 'Add Season 1' })).toBeEnabled()
  expect(screen.queryByText(/Loading library status/i)).toBeNull()

  const season2 = screen.getByRole('checkbox', { name: 'Include Season 2 in request' })
  await user.click(season2)
  expect(within(bar).getByRole('button', { name: 'Add 2 seasons' })).toBeEnabled()

  await act(async () => {
    finishRefetch?.()
  })
  expect(within(bar).getByRole('button', { name: 'Add 2 seasons' })).toBeEnabled()
})

test('unlimited weekly quota hides the limit label on title pages and season bar', async () => {
  setMedia({ [narrowDataQuery]: true })
  const user = userEvent.setup()
  stubHost((url) => {
    if (url.pathname === '/api/v1/requests/remaining') {
      return Response.json([
        {
          can_request: true,
          cover_aspect: 'poster',
          kind: 'series',
          left: null,
          set_up: true,
          weekly_limit: null,
        },
      ])
    }
    if (url.pathname === '/api/v1/requests/titles/series/tvdb/371980') {
      return Response.json(
        seriesTitle({
          parts: [
            { holding: null, key: 'season:1', kind: 'season', label: 'Season 1', number: 1 },
            { holding: null, key: 'season:2', kind: 'season', label: 'Season 2', number: 2 },
          ],
        }),
      )
    }
    return Response.json([])
  })

  renderApp(<RequestTitlePage kind="series" namespace="tvdb" value="371980" />, {
    session: sessionFor('requester'),
  })

  expect(await screen.findByRole('heading', { level: 1, name: 'Severance (2022)' })).toBeVisible()
  expect(screen.queryByText(/No weekly limit|left this week/i)).toBeNull()

  await user.click(await screen.findByRole('checkbox', { name: 'Include Season 1 in request' }))
  const bar = await screen.findByTestId('season-request-bar')
  expect(within(bar).getByRole('button', { name: 'Request Season 1' })).toBeEnabled()
  expect(within(bar).queryByText(/No weekly limit|left this week/i)).toBeNull()
})
