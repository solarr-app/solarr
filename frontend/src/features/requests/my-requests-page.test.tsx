import { useQueryClient } from '@tanstack/react-query'
import { act, cleanup, fireEvent, screen, waitFor, within } from '@testing-library/react'
import { useLocation, useParams } from '@tanstack/react-router'
import userEvent from '@testing-library/user-event'
import { useState } from 'react'
import { afterEach, expect, test, vi } from 'vite-plus/test'

import { libraryResolveKey, noPageViews } from '../../api/queries'
import { reducedMotionQuery } from '../../design/appearance'
import { narrowDataQuery, wideLayoutQuery } from '../../design/use-media-query'
import { RequestsShell } from '../../shell/requests-shell'
import { expectNoAccessibilityViolations } from '../../test/axe'
import { setMedia } from '../../test/media'
import { renderApp, sessionFor } from '../../test/render'
import { AllRequests } from './all-requests-page'
import { MyRequestsPage } from './my-requests-page'
import { MyRequests } from './my-requests-panel'
import { RequestTitlePage } from './request-title-page'

type Wire = Readonly<Record<string, unknown>>
type Answer = (url: URL) => unknown

const movies = { kind: 'movie', left: 3, set_up: true, weekly_limit: 5 }
const series = { kind: 'series', left: 1, set_up: true, weekly_limit: 3 }
const audiobooks = { kind: 'audiobook', left: null, set_up: true, weekly_limit: null }

function ownRequestWire(overrides: Wire = {}) {
  return {
    expected: null,
    files: 1,
    has_poster: false,
    id: 1,
    items: 1,
    kind: 'movie',
    namespace: 'tmdb',
    overview: '',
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

function candidate(title: string, overrides: Wire = {}) {
  return {
    abridged: null,
    authors: [],
    has_backdrop: false,
    has_poster: false,
    holding: null,
    kind: 'movie',
    namespace: 'tmdb',
    narrators: [],
    original_title: title,
    overview: '',
    rating: null,
    request_status: null,
    title,
    value: title,
    year: 2021,
    ...overrides,
  }
}

const held = (status: string, soFar = false) => ({ files: 1, items: 2, so_far: soFar, status })

function feedPage(items: readonly unknown[], overrides: Wire = {}) {
  return { has_more: false, items, unavailable_kinds: [], unsupported_kinds: [], ...overrides }
}

type ResolveBatchItemWire = Readonly<{ kind: string; namespace: string; value: string }>

/** A host whose reads answer as told; what is left out is empty. A `Response` is sent as it is. */
function stubHost(
  answers: Readonly<
    Partial<
      Record<'all' | 'discover' | 'mine' | 'preferences' | 'remaining' | 'search' | 'title', Answer>
    > & {
      resolveBatch?: (items: readonly ResolveBatchItemWire[], url: URL) => unknown
    }
  >,
) {
  const calls: string[] = []
  const patches: unknown[] = []
  const resolveBatches: (readonly ResolveBatchItemWire[])[] = []
  const reads: Readonly<Record<string, readonly [Answer | undefined, unknown]>> = {
    '/api/v1/requests': [answers.all, []],
    '/api/v1/requests/discover': [answers.discover, feedPage([])],
    '/api/v1/requests/mine': [answers.mine, []],
    '/api/v1/requests/remaining': [answers.remaining, [movies]],
    '/api/v1/requests/search': [answers.search, []],
  }
  vi.stubGlobal(
    'fetch',
    vi.fn(async (request: Request) => {
      const url = new URL(request.url)
      calls.push(`${request.method} ${url.pathname}${url.search}`)
      if (url.pathname === '/api/v1/library/resolve/batch' && request.method === 'POST') {
        const body = (await request.clone().json()) as { items?: ResolveBatchItemWire[] }
        const items = body.items ?? []
        resolveBatches.push(items)
        const answer =
          answers.resolveBatch === undefined
            ? { matches: [] }
            : await answers.resolveBatch(items, url)
        return answer instanceof Response ? answer.clone() : Response.json(answer)
      }
      if (url.pathname === '/api/v1/session/preferences' && request.method === 'PATCH') {
        const patch = (await request.clone().json()) as {
          pages?: { requests?: { kinds?: string[] | null } }
        }
        patches.push(patch)
        const body =
          answers.preferences === undefined
            ? {
                display: {
                  date_style: null,
                  first_day_of_week: null,
                  hour_cycle: null,
                  long_date_style: null,
                  relative_dates: null,
                },
                library: {
                  default_layout: null,
                  views: {
                    list: { facts: null },
                    poster: { facts: null, size: null },
                    table: { columns: null },
                  },
                },
                notices: { muted: [] },
                pages: {
                  add: { kinds: {} },
                  blocklist: { page_size: null },
                  calendar: { days: null, kind: null, monitored: null, view: null },
                  cleanup: {
                    direction: null,
                    page_size: null,
                    preset: null,
                    sort: null,
                    status: null,
                  },
                  history: { event: null, page_size: null },
                  library: {
                    cutoff_unmet: null,
                    descending: null,
                    kind: null,
                    missing_only: null,
                    monitored: null,
                    sort: null,
                  },
                  queue: { page_size: null, state: null },
                  requests: { kinds: patch.pages?.requests?.kinds ?? null },
                  wanted: { cutoff_unmet: null, kind: null, missing_only: null, page_size: null },
                },
                shell: { start_page: null },
                version: 1,
              }
            : await answers.preferences(url)
        return body instanceof Response ? body.clone() : Response.json(body)
      }
      const [answer, otherwise] = reads[url.pathname] ?? [
        answers.title,
        Response.json({ detail: 'no such title' }, { status: 404 }),
      ]
      const body = await (answer === undefined ? otherwise : answer(url))
      return body instanceof Response ? body.clone() : Response.json(body)
    }),
  )
  return {
    calls,
    discovers: () => calls.filter((call) => call.includes('/requests/discover')),
    patches,
    resolveBatches,
  }
}

/** The address the page stands on, which its search writes. */
function Address() {
  return <output data-testid="address">{useLocation().searchStr}</output>
}
const address = () => decodeURIComponent(screen.getByTestId('address').textContent ?? '')

function open(
  initialPath = '/requests',
  role: 'admin' | 'editor' | 'viewer' | 'requester' = 'requester',
  overrides: Partial<ReturnType<typeof sessionFor>> = {},
) {
  return renderApp(
    <>
      <MyRequestsPage />
      <Address />
    </>,
    { initialPath, session: { ...sessionFor(role), ...overrides } },
  )
}

function openList(initialPath = '/requests', role: 'admin' | 'requester' = 'requester') {
  return renderApp(
    <>
      {role === 'admin' ? <AllRequests /> : <MyRequests />}
      <Address />
    </>,
    { initialPath, session: sessionFor(role) },
  )
}

function openInShell(initialPath = '/discover', role: 'admin' | 'requester' = 'requester') {
  const session = sessionFor(role)
  return renderApp(
    <>
      <RequestsShell
        account={session.user}
        headingInPage
        isRequester={role === 'requester'}
        requestsEnabled
        title="Requests"
      >
        <ShellOutlet role={role} />
      </RequestsShell>
      <Address />
    </>,
    { initialPath, session },
  )
}

function ShellOutlet({ role }: Readonly<{ role: 'admin' | 'requester' }>) {
  const pathname = useLocation().pathname
  return pathname === '/requests' ? (
    role === 'admin' ? (
      <AllRequests />
    ) : (
      <MyRequests />
    )
  ) : (
    <MyRequestsPage />
  )
}

const grid = () => screen.findByTestId('discovery-grid')
const cardTitles = (within_: HTMLElement) =>
  within(within_)
    .queryAllByRole('button')
    .map((card) => card.querySelector('.line-clamp-2')?.textContent)

afterEach(() => {
  if (vi.isFakeTimers()) {
    cleanup()
    // Drain jsdom's RenderingScheduler 16ms timer before restoring real timers so rAF never stalls.
    vi.advanceTimersByTime(50)
  }
  vi.useRealTimers()
  vi.unstubAllGlobals()
  Object.defineProperty(document, 'visibilityState', { configurable: true, value: 'visible' })
  fireEvent(document, new Event('visibilitychange'))
})

test('offers allowed media types as single-select tabs with active quota and search placeholder', async () => {
  stubHost({ remaining: () => [movies, series, audiobooks] })
  const { container } = renderApp(
    <>
      <MyRequestsPage />
      <Address />
    </>,
    { initialPath: '/requests', session: sessionFor('requester') },
  )

  const tablist = await screen.findByRole('tablist', { name: 'Media type' })
  expect(within(tablist).queryByRole('tab', { name: 'All' })).not.toBeInTheDocument()
  expect(within(tablist).getByRole('tab', { name: 'Movies' })).toHaveAttribute(
    'aria-selected',
    'true',
  )
  expect(screen.getByTestId('requests-quota').textContent).toBe('3 of 5 movies left this week')
  expect(screen.getByRole('searchbox')).toHaveAttribute('placeholder', 'Search movies…')

  await userEvent.click(within(tablist).getByRole('tab', { name: 'TV' }))
  await waitFor(() => expect(address()).toBe('?kind=series'))
  expect(within(tablist).getByRole('tab', { name: 'TV' })).toHaveAttribute('aria-selected', 'true')
  expect(screen.getByTestId('requests-quota').textContent).toBe('1 of 3 seasons left this week')
  expect(screen.getByRole('searchbox')).toHaveAttribute('placeholder', 'Search TV shows…')

  await userEvent.click(within(tablist).getByRole('tab', { name: 'Audiobooks' }))
  await waitFor(() => expect(address()).toBe('?kind=audiobook'))
  expect(screen.queryByTestId('requests-quota')).not.toBeInTheDocument()
  expect(screen.queryByText('No weekly limit')).not.toBeInTheDocument()
  expect(screen.getByRole('searchbox')).toHaveAttribute('placeholder', 'Search audiobooks…')
  await expectNoAccessibilityViolations(container)
})

test('a single allowed media type needs no tabs, and an unlimited quota is omitted', async () => {
  const host = stubHost({ remaining: () => [audiobooks] })
  open()

  expect(await screen.findByRole('searchbox')).toHaveAttribute('placeholder', 'Search audiobooks…')
  expect(screen.queryByTestId('requests-quota')).not.toBeInTheDocument()
  expect(screen.queryByText('No weekly limit')).not.toBeInTheDocument()
  expect(screen.queryByRole('tablist', { name: 'Media type' })).not.toBeInTheDocument()
  await waitFor(() => expect(host.discovers()[0]).toContain('kind=audiobook'))
})

test('my requests open from their button, with every status, and close again', async () => {
  stubHost({
    mine: () => [
      ownRequestWire(),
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
    ],
  })
  setMedia({ [wideLayoutQuery]: true })
  openList('/requests')

  const table = await screen.findByTestId('my-requests-list')
  expect(within(table).getByRole('link', { name: 'Dune: Part Two (2024)' })).toHaveAttribute(
    'href',
    '/discover/movie/tmdb/693134',
  )
  // What is under way comes first.
  expect(within(table).getAllByRole('link')[0]).toHaveTextContent('Severance (2022)')
  expect(table).toHaveTextContent('Season 2')
  expect(within(table).getByText('Available')).toBeInTheDocument()
  expect(within(table).getByText('Downloading')).toBeInTheDocument()
  expect(within(table).getByText('6 of 10 episodes')).toBeInTheDocument()

  // Filter by status inside /requests, persisting ?status=active in the URL.
  await userEvent.click(screen.getByRole('radio', { name: 'In progress' }))
  await waitFor(() => expect(address()).toBe('?status=active'))
  expect(
    within(screen.getByTestId('my-requests-list')).getByText('Severance (2022)'),
  ).toBeInTheDocument()
  expect(
    within(screen.getByTestId('my-requests-list')).queryByText('Dune: Part Two (2024)'),
  ).not.toBeInTheDocument()
})

test('a failure reading remaining requests shows an error state with retry without loading /mine or /all', async () => {
  let failing = true
  const host = stubHost({
    mine: () => [ownRequestWire({ title: 'Still Usable' })],
    remaining: () =>
      failing
        ? Response.json({ detail: 'internal stack trace' }, { status: 500 })
        : [{ ...movies, left: 4 }],
  })
  open('/discover')

  const alert = await screen.findByRole('alert')
  expect(screen.queryByText(/internal stack trace/i)).not.toBeInTheDocument()
  expect(
    host.calls.filter((call) => call.includes('/requests/mine') || call === '/api/v1/requests'),
  ).toEqual([])

  failing = false
  await userEvent.click(within(alert).getByRole('button', { name: 'Try again' }))
  expect(await screen.findByText('4 of 5 movies left this week')).toBeInTheDocument()
  expect(screen.getByRole('searchbox')).toBeInTheDocument()
})

test('a media type not set up shows the fixed message in place of its search and feed, and default skips it', async () => {
  const host = stubHost({
    mine: () => [ownRequestWire()],
    remaining: () => [{ ...movies, set_up: false }, series],
  })
  const first = open('/discover?kind=movie')

  expect(
    await screen.findByText('Movie requests are not set up yet. Ask your admin.'),
  ).toBeInTheDocument()
  expect(screen.queryByRole('searchbox')).not.toBeInTheDocument()
  expect(screen.queryByRole('radio', { name: 'Trending' })).not.toBeInTheDocument()
  expect(host.calls.filter((call) => call.includes('/requests/mine'))).toEqual([])
  expect(host.discovers()).toEqual([])

  await userEvent.click(screen.getByRole('tab', { name: 'TV' }))
  expect(await screen.findByRole('searchbox')).toBeInTheDocument()
  await waitFor(() => expect(host.discovers()[0]).toContain('kind=series'))
  first.unmount()

  // Without a URL or saved preference, landing defaults to the first set-up kind.
  open('/discover')
  const tablist = await screen.findByRole('tablist', { name: 'Media type' })
  expect(within(tablist).getByRole('tab', { name: 'TV' })).toHaveAttribute('aria-selected', 'true')
})

test('with nothing set up, the first allowed kind says so and asks for no feed', async () => {
  const host = stubHost({
    remaining: () => [
      { ...movies, set_up: false },
      { ...series, set_up: false },
    ],
  })
  open('/discover')

  expect(
    await screen.findByText('Movie requests are not set up yet. Ask your admin.'),
  ).toBeVisible()
  expect(screen.queryByRole('searchbox')).not.toBeInTheDocument()
  expect(host.discovers()).toEqual([])
})

test('no allowed media types shows the notice without loading /mine or /all', async () => {
  const host = stubHost({ mine: () => [ownRequestWire()], remaining: () => [] })
  open('/discover')

  expect(
    await screen.findByText('Your admin has not switched on any requests for you.'),
  ).toBeInTheDocument()
  expect(screen.queryByRole('radio')).not.toBeInTheDocument()
  expect(screen.queryByRole('searchbox')).not.toBeInTheDocument()
  expect(
    host.calls.filter((call) => call.includes('/requests/mine') || call === '/api/v1/requests'),
  ).toEqual([])
  expect(host.discovers()).toEqual([])
})

test('the feed loads page after page, each title once', async () => {
  const host = stubHost({
    discover: (url) =>
      url.searchParams.get('page') === '1'
        ? feedPage([candidate('Arrival'), candidate('Dune')], { has_more: true })
        : feedPage([
            candidate('Dune'),
            candidate('Heat'),
            // Another title that happens to have the same number elsewhere.
            candidate('Dune', { kind: 'series', namespace: 'tvdb' }),
          ]),
  })
  open()

  const cards = await grid()
  expect(cardTitles(cards)).toEqual(['Arrival', 'Dune'])
  await userEvent.click(screen.getByRole('button', { name: 'Load more' }))

  await waitFor(() => expect(cardTitles(cards)).toEqual(['Arrival', 'Dune', 'Heat', 'Dune']))
  expect(screen.queryByRole('button', { name: 'Load more' })).not.toBeInTheDocument()
  // The button that was pressed is gone; the reader stays where it was.
  expect(document.activeElement).not.toBe(document.body)
  expect(
    host
      .discovers()
      .map((call) => call.split('?')[1])
      .filter((query) => query?.startsWith('feed=trending&')),
  ).toEqual(['feed=trending&kind=movie&page=1', 'feed=trending&kind=movie&page=2'])
})

test('a page that did not load keeps those before it and is asked for again', async () => {
  let down = true
  stubHost({
    discover: (url) => {
      if (url.searchParams.get('page') === '1') {
        return feedPage([candidate('Arrival')], { has_more: true })
      }
      return down
        ? Response.json({ detail: 'private' }, { status: 503 })
        : feedPage([candidate('Heat')])
    },
  })
  open()
  await userEvent.click(await screen.findByRole('button', { name: 'Load more' }))

  const alert = await screen.findByRole('alert')
  expect(cardTitles(await grid())).toEqual(['Arrival'])
  down = false
  await userEvent.click(within(alert).getByRole('button', { name: 'Try again' }))
  await waitFor(async () => expect(cardTitles(await grid())).toEqual(['Arrival', 'Heat']))
})

test('the spotlight highlights one unique title per feed with feed labels and turns without extra title reads', async () => {
  const byFeed: Readonly<Record<string, readonly unknown[]>> = {
    popular: [
      candidate('One', { has_backdrop: true, overview: 'Shared top.', rating: 8.1 }),
      candidate('Four', { has_backdrop: true, overview: 'About Four.', rating: 7.9 }),
    ],
    top_rated: [
      candidate('Already Owned', { has_backdrop: true, holding: held('available'), rating: 9.2 }),
      candidate('Three', { has_backdrop: true, overview: 'About Three.', rating: 8.9 }),
    ],
    trending: [
      candidate('Plain'),
      candidate('One', { has_backdrop: true, overview: 'About One.', rating: 8.1 }),
    ],
    upcoming: [candidate('Two', { has_backdrop: true, overview: 'About Two.', rating: 8.4 })],
  }
  const host = stubHost({
    discover: (url) => feedPage(byFeed[url.searchParams.get('feed') ?? 'trending'] ?? []),
  })
  open()

  const spotlight = await screen.findByRole('region', { name: 'Spotlight' })
  await waitFor(() =>
    expect(within(spotlight).getAllByRole('button', { name: /^Show / })).toHaveLength(4),
  )
  expect(within(spotlight).getByRole('heading', { name: 'One 2021' })).toBeVisible()
  expect(spotlight).toHaveTextContent('Trending')
  expect(spotlight).toHaveTextContent('About One.')

  await userEvent.click(within(spotlight).getByRole('button', { name: 'Next' }))
  expect(within(spotlight).getByRole('heading', { name: 'Two 2021' })).toBeVisible()
  expect(spotlight).toHaveTextContent('Coming soon')
  expect(within(spotlight).getByRole('button', { name: 'Show Two' })).toHaveAttribute(
    'aria-current',
    'true',
  )

  await userEvent.click(within(spotlight).getByRole('button', { name: 'Next' }))
  expect(within(spotlight).getByRole('heading', { name: 'Three 2021' })).toBeVisible()
  expect(spotlight).toHaveTextContent('Top rated')

  await userEvent.click(within(spotlight).getByRole('button', { name: 'Show Four' }))
  expect(within(spotlight).getByRole('heading', { name: 'Four 2021' })).toBeVisible()
  expect(spotlight).toHaveTextContent('Popular')

  await userEvent.click(within(spotlight).getByRole('button', { name: 'Next' }))
  expect(within(spotlight).getByRole('heading', { name: 'One 2021' })).toBeVisible()
  await userEvent.click(within(spotlight).getByRole('button', { name: 'Previous' }))
  expect(within(spotlight).getByRole('heading', { name: 'Four 2021' })).toBeVisible()

  // Switching to Popular below reuses the warmed page-1 cache with no second request.
  const popularBefore = host.discovers().filter((call) => call.includes('feed=popular')).length
  expect(popularBefore).toBe(1)
  await userEvent.click(screen.getByRole('radio', { name: 'Popular' }))
  await waitFor(async () => expect(cardTitles(await grid())).toEqual(['One', 'Four']))
  expect(host.discovers().filter((call) => call.includes('feed=popular')).length).toBe(1)

  // Turning slides does not trigger title-detail lookups (artwork URLs are excluded).
  expect(
    host.calls.filter(
      (call) =>
        call.includes('/api/v1/requests/titles/') &&
        !call.endsWith('/backdrop') &&
        !call.endsWith('/poster'),
    ),
  ).toEqual([])
  await expectNoAccessibilityViolations(document.body)
})

test('the spotlight links directly to the title page without opening QuickInspect and returns with filters', async () => {
  const byFeed: Readonly<Record<string, readonly unknown[]>> = {
    popular: [candidate('NextUp', { has_backdrop: true, value: '202' })],
    top_rated: [],
    trending: [candidate('Here', { has_backdrop: true, holding: held('available'), value: '101' })],
    upcoming: [],
  }
  stubHost({
    discover: (url) => feedPage(byFeed[url.searchParams.get('feed') ?? 'trending'] ?? []),
    remaining: () => [movies, series],
    title: () => ({
      abridged: null,
      authors: [],
      certification: null,
      collection_position: null,
      collection_title: null,
      digital_release: null,
      genres: ['Drama'],
      has_backdrop: true,
      has_poster: true,
      holding: null,
      kind: 'movie',
      namespace: 'tmdb',
      narrators: [],
      network: null,
      overview: 'Full title overview.',
      parts: null,
      physical_release: null,
      publisher: null,
      rating: 8.2,
      rating_votes: 120,
      requestable: true,
      requests: [],
      runtime_minutes: 118,
      status: null,
      studio: null,
      theatrical_release: null,
      title: 'NextUp',
      trailer_id: null,
      value: '202',
      year: 2021,
    }),
  })
  setMedia({ [wideLayoutQuery]: true })
  let latestPathname = ''
  let latestSearch: unknown
  function ReadLocation() {
    const location = useLocation()
    latestPathname = location.pathname
    latestSearch = location.search
    return null
  }
  function TitleRoute() {
    const { kind = '', namespace = '', value = '' } = useParams({ strict: false })
    return <RequestTitlePage kind={kind} namespace={namespace} value={value} />
  }
  renderApp(<ReadLocation />, {
    initialPath: '/discover?kind=movie&feed=popular&hideAvailable=true',
    pages: {
      '/discover': () => <MyRequestsPage />,
      '/discover/$kind/$namespace/$value': () => <TitleRoute />,
    },
    session: sessionFor('requester'),
  })

  const spotlight = await screen.findByRole('region', { name: 'Spotlight' })
  const link = within(spotlight).getByRole('link', { name: 'View details' })
  expect(link).toBeVisible()
  expect(link).toHaveAttribute('href', '/discover/movie/tmdb/202')

  await userEvent.click(link)
  await waitFor(() => expect(latestPathname).toBe('/discover/movie/tmdb/202'))
  expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
  expect(await screen.findByRole('heading', { name: 'NextUp (2021)' })).toBeVisible()

  await userEvent.click(await screen.findByRole('link', { name: 'Back to discovery' }))
  await waitFor(() => expect(latestPathname).toBe('/discover'))
  expect(latestSearch).toEqual({ feed: 'popular', hideAvailable: true, kind: 'movie' })
})

test('the spotlight warms background feeds one at a time, isolates errors, and skips search-only kinds', async () => {
  const pending = new Map<string, (value: unknown) => void>()
  let inFlight = 0
  let maxInFlight = 0
  const host = stubHost({
    discover: (url) => {
      const feed = url.searchParams.get('feed') ?? 'trending'
      inFlight += 1
      maxInFlight = Math.max(maxInFlight, inFlight)
      return new Promise((resolve) => {
        pending.set(feed, (body) => {
          inFlight -= 1
          resolve(body)
        })
      })
    },
  })
  open('/requests?feed=popular')

  await waitFor(() => expect(pending.has('popular')).toBe(true))
  expect(maxInFlight).toBe(1)
  expect([...pending.keys()]).toEqual(['popular'])

  // Resolving active feed paints slide 1 immediately, then kicks off only trending next.
  act(() => {
    pending.get('popular')?.(
      feedPage([
        candidate('Shared', { has_backdrop: true }),
        candidate('PopSecond', { has_backdrop: true }),
      ]),
    )
  })
  const spotlight = await screen.findByRole('region', { name: 'Spotlight' })
  expect(within(spotlight).getByRole('heading', { name: 'Shared 2021' })).toBeVisible()
  expect(spotlight).toHaveTextContent('Popular')

  await waitFor(() => expect(pending.has('trending')).toBe(true))
  expect(maxInFlight).toBe(1)
  expect(pending.has('upcoming')).toBe(false)

  // Trending claims Shared, Popular advances to PopSecond; active slide stays on Shared without jumping!
  act(() => {
    pending.get('trending')?.(feedPage([candidate('Shared', { has_backdrop: true })]))
  })
  await waitFor(() => expect(spotlight).toHaveTextContent('Trending'))
  expect(within(spotlight).getByRole('heading', { name: 'Shared 2021' })).toBeVisible()

  await waitFor(() => expect(pending.has('upcoming')).toBe(true))
  expect(maxInFlight).toBe(1)
  // Partial failure on upcoming must not hide surviving slides.
  act(() => {
    pending.get('upcoming')?.(Response.json({ detail: 'down' }, { status: 503 }))
  })

  await waitFor(() => expect(pending.has('top_rated')).toBe(true))
  expect(maxInFlight).toBe(1)
  act(() => {
    pending.get('top_rated')?.(feedPage([candidate('Classic', { has_backdrop: true })]))
  })
  await waitFor(() =>
    expect(within(spotlight).getAllByRole('button', { name: /^Show / })).toHaveLength(3),
  )
  expect(
    host.discovers().map((call) => new URL(call, 'http://x').searchParams.get('feed')),
  ).toEqual(['popular', 'trending', 'upcoming', 'top_rated'])
})

test('a search-only kind does not trigger background spotlight feed requests', async () => {
  const host = stubHost({
    discover: () => feedPage([], { unsupported_kinds: ['audiobook'] }),
    remaining: () => [audiobooks],
  })
  open('/requests?kind=audiobook')

  expect(await screen.findByText('Search to find a title')).toBeVisible()
  expect(screen.queryByRole('region', { name: 'Spotlight' })).not.toBeInTheDocument()
  expect(host.discovers()).toHaveLength(1)
})

test('a single unique title across all feeds omits spotlight turner controls', async () => {
  stubHost({
    discover: () => feedPage([candidate('Only One', { has_backdrop: true })]),
  })
  open()

  const spotlight = await screen.findByRole('region', { name: 'Spotlight' })
  expect(within(spotlight).getByRole('heading', { name: 'Only One 2021' })).toBeVisible()
  expect(within(spotlight).queryByRole('button', { name: 'Next' })).not.toBeInTheDocument()
  expect(
    within(spotlight).queryByRole('button', { name: 'Pause spotlight rotation' }),
  ).not.toBeInTheDocument()
})

test('spotlight auto-rotates every 8 seconds and pauses on Pause, hover, focus, hidden tab, and reduced motion', async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true })
  const byFeed: Readonly<Record<string, readonly unknown[]>> = {
    popular: [candidate('Four', { has_backdrop: true })],
    top_rated: [candidate('Three', { has_backdrop: true })],
    trending: [candidate('One', { has_backdrop: true })],
    upcoming: [candidate('Two', { has_backdrop: true })],
  }
  stubHost({
    discover: (url) => feedPage(byFeed[url.searchParams.get('feed') ?? 'trending'] ?? []),
  })
  const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime })
  const { unmount } = open()

  const spotlight = await screen.findByRole('region', { name: 'Spotlight' })
  await waitFor(() =>
    expect(within(spotlight).getAllByRole('button', { name: /^Show / })).toHaveLength(4),
  )

  // Pause button is first in keyboard order inside the turner controls.
  const turnerButtons = within(spotlight).getAllByRole('button')
  expect(turnerButtons[0]).toHaveAccessibleName('Pause spotlight rotation')

  // Live region stays silent on automatic turns.
  const live = spotlight.querySelector('[aria-live="polite"]')
  expect(live).not.toBeNull()
  expect(live).toHaveTextContent('')

  await act(() => vi.advanceTimersByTimeAsync(8_000))
  expect(within(spotlight).getByRole('heading', { name: 'Two 2021' })).toBeVisible()
  expect(live).toHaveTextContent('')

  // Hovering pauses rotation.
  fireEvent.pointerEnter(spotlight)
  await act(() => vi.advanceTimersByTimeAsync(16_000))
  expect(within(spotlight).getByRole('heading', { name: 'Two 2021' })).toBeVisible()
  fireEvent.pointerLeave(spotlight)

  // Focusing inside the spotlight pauses rotation; blurring resumes.
  const link = within(spotlight).getByRole('link', { name: 'View details' })
  fireEvent.focus(link)
  await act(() => vi.advanceTimersByTimeAsync(16_000))
  expect(within(spotlight).getByRole('heading', { name: 'Two 2021' })).toBeVisible()
  fireEvent.blur(link)

  // Hidden tab pauses rotation.
  Object.defineProperty(document, 'visibilityState', { configurable: true, value: 'hidden' })
  fireEvent(document, new Event('visibilitychange'))
  await act(() => vi.advanceTimersByTimeAsync(16_000))
  expect(within(spotlight).getByRole('heading', { name: 'Two 2021' })).toBeVisible()
  Object.defineProperty(document, 'visibilityState', { configurable: true, value: 'visible' })
  fireEvent(document, new Event('visibilitychange'))

  // Explicit Pause button stops rotation until resumed.
  await user.click(within(spotlight).getByRole('button', { name: 'Pause spotlight rotation' }))
  fireEvent.blur(within(spotlight).getByRole('button', { name: 'Resume spotlight rotation' }))
  fireEvent.pointerLeave(spotlight)
  await act(() => vi.advanceTimersByTimeAsync(16_000))
  expect(within(spotlight).getByRole('heading', { name: 'Two 2021' })).toBeVisible()

  // Manual turn updates the polite live region.
  await user.click(within(spotlight).getByRole('button', { name: 'Next' }))
  expect(within(spotlight).getByRole('heading', { name: 'Three 2021' })).toBeVisible()
  expect(live).toHaveTextContent('Top rated: Three')

  // Resuming advances after a full 8s cycle once pointer and focus leave the spotlight.
  await user.click(within(spotlight).getByRole('button', { name: 'Resume spotlight rotation' }))
  fireEvent.blur(within(spotlight).getByRole('button', { name: 'Pause spotlight rotation' }))
  fireEvent.pointerLeave(spotlight)
  await act(() => vi.advanceTimersByTimeAsync(8_000))
  expect(within(spotlight).getByRole('heading', { name: 'Four 2021' })).toBeVisible()
  unmount()
  vi.advanceTimersByTime(50)
  vi.useRealTimers()
})

test('spotlight disables auto-rotation under prefers-reduced-motion', async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true })
  setMedia({ [reducedMotionQuery]: true })
  const byFeed: Readonly<Record<string, readonly unknown[]>> = {
    popular: [candidate('Four', { has_backdrop: true })],
    top_rated: [candidate('Three', { has_backdrop: true })],
    trending: [candidate('One', { has_backdrop: true })],
    upcoming: [candidate('Two', { has_backdrop: true })],
  }
  stubHost({
    discover: (url) => feedPage(byFeed[url.searchParams.get('feed') ?? 'trending'] ?? []),
  })
  const { unmount } = open()

  const spotlight = await screen.findByRole('region', { name: 'Spotlight' })
  await waitFor(() =>
    expect(within(spotlight).getAllByRole('button', { name: /^Show / })).toHaveLength(4),
  )
  await act(() => vi.advanceTimersByTimeAsync(16_000))
  expect(within(spotlight).getByRole('heading', { name: 'One 2021' })).toBeVisible()
  unmount()
  vi.advanceTimersByTime(50)
  vi.useRealTimers()
})

test('toggling Hide available hides the spotlight cleanly when all slides were available', async () => {
  stubHost({
    discover: () =>
      feedPage([candidate('Owned', { has_backdrop: true, holding: held('available') })]),
  })
  open()

  const spotlight = await screen.findByRole('region', { name: 'Spotlight' })
  expect(within(spotlight).getByRole('heading', { name: 'Owned 2021' })).toBeVisible()

  await userEvent.click(screen.getByRole('checkbox', { name: 'Hide available' }))
  await waitFor(() =>
    expect(screen.queryByRole('region', { name: 'Spotlight' })).not.toBeInTheDocument(),
  )
})

test('invalidating cached spotlight feeds refetches them one at a time instead of in parallel', async () => {
  let deferring = false
  let inFlight = 0
  let maxInFlight = 0
  const pending = new Map<string, () => void>()
  const byFeed: Readonly<Record<string, readonly unknown[]>> = {
    popular: [candidate('Four', { has_backdrop: true })],
    top_rated: [candidate('Three', { has_backdrop: true })],
    trending: [candidate('One', { has_backdrop: true })],
    upcoming: [candidate('Two', { has_backdrop: true })],
  }
  stubHost({
    discover: (url) => {
      const feed = url.searchParams.get('feed') ?? 'trending'
      const body = feedPage(byFeed[feed] ?? [])
      if (!deferring) return body
      inFlight += 1
      maxInFlight = Math.max(maxInFlight, inFlight)
      return new Promise((resolve) => {
        pending.set(feed, () => {
          inFlight -= 1
          resolve(body)
        })
      })
    },
  })
  let qc: ReturnType<typeof useQueryClient> | undefined
  function CaptureClient() {
    qc = useQueryClient()
    return null
  }
  renderApp(
    <>
      <MyRequestsPage />
      <CaptureClient />
    </>,
    { initialPath: '/requests', session: sessionFor('requester') },
  )

  const spotlight = await screen.findByRole('region', { name: 'Spotlight' })
  await waitFor(() =>
    expect(within(spotlight).getAllByRole('button', { name: /^Show / })).toHaveLength(4),
  )

  deferring = true
  act(() => {
    void qc?.invalidateQueries({ queryKey: ['requests', 'discover'] })
  })

  await waitFor(() => expect(pending.has('trending')).toBe(true))
  expect(maxInFlight).toBe(1)
  expect([...pending.keys()]).toEqual(['trending'])

  for (const feed of ['trending', 'upcoming', 'top_rated', 'popular']) {
    await waitFor(() => expect(pending.has(feed)).toBe(true))
    expect(maxInFlight).toBe(1)
    act(() => pending.get(feed)?.())
  }
})

test('unrelated parent rerenders do not restart the 8-second spotlight rotation timer', async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true })
  const byFeed: Readonly<Record<string, readonly unknown[]>> = {
    popular: [candidate('Four', { has_backdrop: true })],
    top_rated: [candidate('Three', { has_backdrop: true })],
    trending: [candidate('One', { has_backdrop: true })],
    upcoming: [candidate('Two', { has_backdrop: true })],
  }
  stubHost({
    discover: (url) => feedPage(byFeed[url.searchParams.get('feed') ?? 'trending'] ?? []),
  })
  let bump: (() => void) | undefined
  function Wrapper() {
    const [, setTick] = useState(0)
    bump = () => setTick((n) => n + 1)
    return <MyRequestsPage />
  }
  const { unmount } = renderApp(<Wrapper />, {
    initialPath: '/requests',
    session: sessionFor('requester'),
  })

  const spotlight = await screen.findByRole('region', { name: 'Spotlight' })
  await waitFor(() =>
    expect(within(spotlight).getAllByRole('button', { name: /^Show / })).toHaveLength(4),
  )

  await act(() => vi.advanceTimersByTimeAsync(5_000))
  act(() => bump?.())
  await act(() => vi.advanceTimersByTimeAsync(3_100))
  expect(within(spotlight).getByRole('heading', { name: 'Two 2021' })).toBeVisible()
  unmount()
  vi.advanceTimersByTime(50)
  vi.useRealTimers()
})

test('spotlight backdrop waits for the incoming image to load before fading in and removing the previous backdrop', async () => {
  const byFeed: Readonly<Record<string, readonly unknown[]>> = {
    popular: [candidate('Four', { has_backdrop: true, value: '4' })],
    top_rated: [candidate('Three', { has_backdrop: true, value: '3' })],
    trending: [candidate('One', { has_backdrop: true, value: '1' })],
    upcoming: [candidate('Two', { has_backdrop: true, value: '2' })],
  }
  stubHost({
    discover: (url) => feedPage(byFeed[url.searchParams.get('feed') ?? 'trending'] ?? []),
  })
  open()

  const spotlight = await screen.findByRole('region', { name: 'Spotlight' })
  await waitFor(() =>
    expect(within(spotlight).getAllByRole('button', { name: /^Show / })).toHaveLength(4),
  )
  const art = spotlight.querySelector('[data-spotlight-art]')
  expect(art).not.toBeNull()
  const initialImg = art?.querySelector('img')
  expect(initialImg).not.toBeNull()
  fireEvent.load(initialImg!)

  await userEvent.click(within(spotlight).getByRole('button', { name: 'Next' }))
  const imgs = art?.querySelectorAll('img') ?? []
  expect(imgs).toHaveLength(2)
  const [prevImg, nextImg] = imgs
  expect(prevImg?.getAttribute('src')).toContain('/1/')
  expect(nextImg?.getAttribute('src')).toContain('/2/')
  // Before load, incoming art stays hidden and does not start fading yet.
  expect(nextImg?.className).toContain('opacity-0')
  expect(nextImg?.className).not.toContain('animate-spotlight-fade')

  fireEvent.load(nextImg!)
  expect(nextImg?.className).not.toContain('opacity-0')
  expect(nextImg?.className).toContain('animate-spotlight-fade')

  // React DOM maps onAnimationEnd to webkitAnimationEnd in jsdom (no AnimationEvent global).
  fireEvent(
    nextImg!,
    new Event('AnimationEvent' in window ? 'animationend' : 'webkitAnimationEnd', {
      bubbles: true,
    }),
  )
  expect(art?.querySelectorAll('img')).toHaveLength(1)
})

test('hiding available titles goes by the title, never by one season', async () => {
  stubHost({
    discover: () =>
      feedPage([
        candidate('Whole', { holding: held('available') }),
        candidate('Part', { holding: held('partly_available'), request_status: 'available' }),
        candidate('Season', { request_status: 'available' }),
        candidate('New'),
      ]),
  })
  open('/requests?feed=popular')
  expect(cardTitles(await grid())).toEqual(['Whole', 'Part', 'Season', 'New'])

  await userEvent.click(screen.getByRole('checkbox', { name: 'Hide available' }))
  await waitFor(() => expect(address()).toBe('?feed=popular&hideAvailable=true'))
  expect(cardTitles(await grid())).toEqual(['Part', 'Season', 'New'])

  await userEvent.click(screen.getByRole('checkbox', { name: 'Hide available' }))
  await waitFor(() => expect(address()).toBe('?feed=popular'))
  expect(cardTitles(await grid())).toEqual(['Whole', 'Part', 'Season', 'New'])
})

test('a page hidden whole says why, and still leads on', async () => {
  stubHost({
    discover: (url) =>
      url.searchParams.get('page') === '1'
        ? feedPage([candidate('Whole', { holding: held('available') })], { has_more: true })
        : feedPage([candidate('New')]),
  })
  open('/requests?hideAvailable=true')

  expect(await screen.findByText('Everything loaded so far is already available.')).toBeVisible()
  await userEvent.click(screen.getByRole('button', { name: 'Load more' }))
  expect(cardTitles(await grid())).toEqual(['New'])
})

test('a media type that cannot be browsed is a calm hint, not an error', async () => {
  stubHost({
    discover: () => feedPage([], { unsupported_kinds: ['movie'] }),
  })
  open()

  expect(await screen.findByText('Search to find a title')).toBeVisible()
  expect(screen.queryByRole('alert')).not.toBeInTheDocument()
  expect(screen.queryByRole('region', { name: 'Spotlight' })).not.toBeInTheDocument()
  expect(screen.getByRole('searchbox')).toBeInTheDocument()
})

test('a media type that did not load is retried without hiding the others', async () => {
  let down = true
  const host = stubHost({
    discover: () =>
      feedPage(
        [candidate('Arrival'), ...(down ? [] : [candidate('Severance', { kind: 'series' })])],
        { unavailable_kinds: down ? ['series'] : [], unsupported_kinds: ['audiobook'] },
      ),
    remaining: () => [movies, series, audiobooks],
  })
  open()

  expect(await screen.findByText('TV did not load.')).toBeVisible()
  expect(screen.getByText('Audiobooks can only be searched.')).toBeVisible()
  expect(cardTitles(await grid())).toEqual(['Arrival'])

  down = false
  await userEvent.click(screen.getByRole('button', { name: 'Try again' }))
  await waitFor(async () => expect(cardTitles(await grid())).toEqual(['Arrival', 'Severance']))
  expect(screen.queryByText('TV did not load.')).not.toBeInTheDocument()
  expect(host.discovers().filter((call) => call.includes('feed=trending'))).toHaveLength(2)
})

test('a feed that did not load says so and can be asked again', async () => {
  let down = true
  stubHost({
    discover: () =>
      down
        ? Response.json({ detail: 'secret tmdb key' }, { status: 503 })
        : feedPage([candidate('Arrival')]),
  })
  open()

  const alert = await screen.findByRole('alert')
  expect(alert).toHaveTextContent('The metadata source is unavailable right now. Try again later.')
  expect(screen.queryByText(/secret/)).not.toBeInTheDocument()
  down = false
  await userEvent.click(within(alert).getByRole('button', { name: 'Try again' }))
  expect(cardTitles(await grid())).toEqual(['Arrival'])
})

test('a card opens the inspector drawer as an overlay, and Escape closes it back onto the card', async () => {
  setMedia({ [wideLayoutQuery]: true })
  stubHost({ discover: () => feedPage([candidate('Arrival'), candidate('Dune')]) })
  open('/discover?feed=popular&hideAvailable=true')
  const card = within(await grid()).getByRole('button', { name: /Arrival/ })
  await userEvent.click(card)

  const drawer = await screen.findByRole('dialog', { name: 'Arrival' })
  expect(card).toHaveAttribute('aria-pressed', 'true')
  expect(within(drawer).getByRole('link', { name: 'Full page & release dates' })).toHaveAttribute(
    'href',
    '/discover/movie/tmdb/Arrival',
  )
  await userEvent.keyboard('{Escape}')
  await waitFor(() => expect(drawer).not.toBeInTheDocument())
  await waitFor(() => expect(card).toHaveFocus())
  expect(card).toHaveAttribute('aria-pressed', 'false')
})

test('below the wide layout a card opens a sheet', async () => {
  stubHost({ discover: () => feedPage([candidate('Arrival')]) })
  open()
  await userEvent.click(within(await grid()).getByRole('button', { name: /Arrival/ }))
  expect(await screen.findByRole('dialog', { name: 'Arrival (2021)' })).toBeInTheDocument()
})

test('search results replace the feed, show availability marks, and clear back to it', async () => {
  const host = stubHost({
    discover: () => feedPage([candidate('In The Feed', { has_backdrop: true })]),
    remaining: () => [movies, series],
    search: () => [
      candidate('Arrival', { holding: held('available'), year: 2016 }),
      candidate('Ongoing', { holding: held('available', true) }),
      candidate('Partial', { holding: held('partly_available'), year: null }),
    ],
  })
  open('/requests?feed=popular')
  await grid()

  await userEvent.type(screen.getByRole('searchbox'), 'Arrival')
  await userEvent.click(screen.getByRole('button', { name: 'Search' }))

  const results = await screen.findByTestId('request-search-results')
  // Searches within the active media type.
  expect(host.calls.filter((call) => call.includes('/search'))).toEqual([
    'GET /api/v1/requests/search?kind=movie&term=Arrival',
  ])
  expect(within(results).getByRole('button', { name: /^Available\s*Arrival/ })).toBeVisible()
  expect(within(results).getByText('Available so far')).toBeInTheDocument()
  expect(within(results).getByText('Partly available')).toBeInTheDocument()
  expect(screen.getByText('3 results')).toBeInTheDocument()
  expect(screen.queryByRole('region', { name: 'Spotlight' })).not.toBeInTheDocument()
  expect(screen.queryByRole('radio', { name: 'Popular' })).not.toBeInTheDocument()

  await userEvent.click(screen.getByRole('checkbox', { name: 'Hide available' }))
  await waitFor(() => expect(cardTitles(results)).toEqual(['Partial']))
  await userEvent.click(screen.getByRole('checkbox', { name: 'Hide available' }))

  await userEvent.clear(screen.getByRole('searchbox'))
  expect(cardTitles(await grid())).toEqual(['In The Feed'])
  expect(address()).toBe('?feed=popular')
})

test('a search that finds nothing says what was searched for', async () => {
  stubHost({})
  open('/requests?query=qwerty')
  expect(await screen.findByText('No titles matched “qwerty”.')).toBeVisible()
})

test('an unavailable metadata source shows a fixed message and leaves the feed usable', async () => {
  stubHost({
    discover: () => feedPage([candidate('In The Feed')]),
    search: () =>
      Response.json(
        { detail: { code: 'source_unavailable', message: 'secret tmdb api key failed' } },
        { status: 503 },
      ),
  })
  open('/requests?query=Dune')

  expect(
    await screen.findByText('The metadata source is unavailable right now. Try again later.'),
  ).toBeInTheDocument()
  expect(screen.queryByText(/secret tmdb/i)).not.toBeInTheDocument()

  await userEvent.click(screen.getByRole('button', { name: 'Clear search' }))
  expect(cardTitles(await grid())).toEqual(['In The Feed'])
})

test('polls every 15 seconds while visible and does not poll in a hidden tab', async () => {
  vi.useFakeTimers()
  const host = stubHost({ mine: () => [ownRequestWire()] })
  const reads = () => host.calls.filter((call) => call.includes('/api/v1/requests/mine')).length
  openInShell()
  await act(() => vi.advanceTimersByTimeAsync(100))
  expect(reads()).toBe(1)

  await act(() => vi.advanceTimersByTimeAsync(15_000))
  expect(reads()).toBe(2)

  Object.defineProperty(document, 'visibilityState', { configurable: true, value: 'hidden' })
  fireEvent(document, new Event('visibilitychange'))
  await act(() => vi.advanceTimersByTimeAsync(45_000))
  expect(reads()).toBe(2)
  // The feed is read once: it does not move under the reader.
  expect(host.discovers().filter((call) => call.includes('feed=trending'))).toHaveLength(1)
})

test('a failed refresh keeps the typed search and its focus, and recovers', async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true })
  let down = false
  const refused = () => Response.json({ detail: 'private host words' }, { status: 500 })
  stubHost({
    mine: () => (down ? refused() : [ownRequestWire()]),
    remaining: () => (down ? refused() : [movies]),
  })
  const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime })
  open()
  const field = await screen.findByRole('searchbox')
  await user.type(field, 'arri')

  down = true
  await act(() => vi.advanceTimersByTimeAsync(15_100))
  expect(screen.getAllByRole('alert').length).toBeGreaterThan(0)
  expect(screen.getByRole('searchbox')).toBe(field)
  expect(field).toHaveValue('arri')
  expect(field).toHaveFocus()
  expect(screen.queryByText(/private host words|could not be requested/)).not.toBeInTheDocument()

  down = false
  await act(() => vi.advanceTimersByTimeAsync(15_100))
  await waitFor(() => expect(screen.queryByRole('alert')).not.toBeInTheDocument())
  expect(field).toHaveValue('arri')
  expect(field).toHaveFocus()
})

test('a page that never loaded says that it did not load, not that a request failed', async () => {
  const refused = () => Response.json({ detail: 'private host words' }, { status: 500 })
  stubHost({ mine: refused, remaining: refused })
  open()

  await waitFor(() => expect(screen.getAllByRole('alert').length).toBeGreaterThan(0))
  expect(screen.getAllByText('That did not load').length).toBeGreaterThan(0)
  expect(screen.queryByText(/private host words|could not be requested/)).not.toBeInTheDocument()
})

test('the address holds the whole view, and each change keeps the rest of it', async () => {
  const host = stubHost({
    discover: () => feedPage([candidate('In The Feed')]),
    remaining: () => [movies, series],
    search: (url) => [candidate(`Found ${url.searchParams.get('term')}`)],
  })
  const user = userEvent.setup()
  open('/requests?kind=series&feed=popular&hideAvailable=true&query=tide')

  const results = await screen.findByTestId('request-search-results')
  expect(cardTitles(results)).toEqual(['Found tide'])
  expect(screen.getByRole('tab', { name: 'TV' })).toHaveAttribute('aria-selected', 'true')
  expect(screen.getByRole('checkbox', { name: 'Hide available' })).toBeChecked()
  const field = screen.getByRole('searchbox')
  expect(field).toHaveValue('tide')

  await user.clear(field)
  await waitFor(() => expect(address()).toBe('?kind=series&feed=popular&hideAvailable=true'))
  expect(await screen.findByRole('radio', { name: 'Popular' })).toBeChecked()

  await user.type(field, 'coast')
  expect(address()).not.toContain('coast')
  expect(host.calls.filter((call) => call.includes('term=coast'))).toEqual([])
  await user.keyboard('{Enter}')
  await waitFor(() =>
    expect(address()).toBe('?kind=series&feed=popular&hideAvailable=true&query=coast'),
  )

  // Switching media types preserves the active search query and re-runs it in the new kind.
  await user.click(screen.getByRole('tab', { name: 'Movies' }))
  await waitFor(() =>
    expect(address()).toBe('?kind=movie&feed=popular&hideAvailable=true&query=coast'),
  )
  await waitFor(() =>
    expect(host.calls.some((call) => call.includes('/search?kind=movie&term=coast'))).toBe(true),
  )
  expect(screen.getByRole('searchbox')).toHaveValue('coast')
  await user.click(screen.getByRole('button', { name: 'Clear search' }))
  await waitFor(() => expect(address()).toBe('?kind=movie&feed=popular&hideAvailable=true'))
  await user.click(await screen.findByRole('radio', { name: 'Coming soon' }))
  await waitFor(() => expect(address()).toBe('?kind=movie&feed=upcoming&hideAvailable=true'))
})

test.each([
  ['/requests?kind=podcast', 'Movies', 'kind=movie'],
  ['/requests?kind=audiobook', 'Movies', 'kind=movie'],
  ['/requests?kind=all', 'Movies', 'kind=movie'],
  ['/requests?kind=series,movie', 'TV', 'kind=series'],
])('%s resolves cleanly to %s', async (path, tabLabel, expectedParam) => {
  const host = stubHost({ remaining: () => [movies, series] })
  open(path)
  expect(await screen.findByRole('tab', { name: tabLabel })).toHaveAttribute(
    'aria-selected',
    'true',
  )
  await waitFor(() => expect(host.discovers()[0]).toContain(expectedParam))
})

test('clearing search puts the focus into the search field', async () => {
  stubHost({ search: () => [candidate('Dune')] })
  const user = userEvent.setup()
  open()
  const field = await screen.findByRole('searchbox')
  await user.type(field, 'dune{Enter}')
  const clear = await screen.findByRole('button', { name: 'Clear search' })
  clear.focus()
  await user.keyboard('{Enter}')

  await waitFor(() => expect(field).toHaveFocus())
  expect(field).toHaveValue('')
})

test('a phone has feed tabs and a search bar, and one of each control', async () => {
  setMedia({ [narrowDataQuery]: true })
  const host = stubHost({
    discover: (url) => feedPage([candidate(`From ${url.searchParams.get('feed')}`)]),
    mine: () => [ownRequestWire()],
    remaining: () => [movies, series],
  })
  openInShell('/discover?kind=movie')

  const open_ = await screen.findByRole('tabpanel', { name: 'Trending' })
  expect(await within(open_).findByRole('button', { name: /From trending/ })).toBeVisible()
  expect(screen.getAllByRole('searchbox')).toHaveLength(1)
  expect(screen.queryByRole('region', { name: 'Spotlight' })).not.toBeInTheDocument()
  // Only what is open and what a swipe reaches next is read.
  expect(host.discovers().some((call) => /upcoming|top_rated/.test(call))).toBe(false)

  await userEvent.click(screen.getByRole('tab', { name: 'Popular' }))
  await waitFor(() => expect(address()).toBe('?kind=movie&feed=popular'))
  expect(await screen.findByRole('tabpanel', { name: 'Popular' })).not.toHaveAttribute('inert')

  // Media type tabs sit visibly above the sticky bar, and Hide available toggles directly without a sheet.
  const mediaTabs = screen.getByRole('tablist', { name: 'Media type' })
  const moviesTab = within(mediaTabs).getByRole('tab', { name: 'Movies' })
  expect(moviesTab).toHaveAttribute('aria-selected', 'true')
  expect(moviesTab).not.toHaveClass('px-3')
  expect(moviesTab).not.toHaveClass('shrink-0')
  expect(moviesTab).toHaveClass('px-2', 'flex-1')
  expect(screen.queryByRole('button', { name: /^Filters/ })).not.toBeInTheDocument()
  const hideToggle = within(screen.getByTestId('discovery-bar')).getByRole('button', {
    name: 'Hide available',
  })
  await userEvent.click(hideToggle)
  await waitFor(() => expect(address()).toBe('?kind=movie&feed=popular&hideAvailable=true'))
  expect(hideToggle).toHaveAttribute('aria-pressed', 'true')
  expect(hideToggle.querySelectorAll('svg')).toHaveLength(1)
  await userEvent.click(within(mediaTabs).getByRole('tab', { name: 'TV' }))
  await waitFor(() => expect(address()).toBe('?kind=series&feed=popular&hideAvailable=true'))
  await expectNoAccessibilityViolations(document.body)

  // My requests opens from the mobile drawer, without the discovery bar.
  await userEvent.click(screen.getByRole('button', { name: 'Sections' }))
  const drawer = await screen.findByRole('dialog', { name: 'Sections' })
  await userEvent.click(within(drawer).getByRole('link', { name: /^My requests/ }))
  const table = await screen.findByTestId('my-requests-list')
  expect(within(table).getByRole('link', { name: 'Dune: Part Two (2024)' })).toBeInTheDocument()
  expect(screen.queryByTestId('discovery-bar')).not.toBeInTheDocument()
})

test('titles on screen are read ahead once at rest, two at a time, until one fails', async () => {
  let seen: (entries: { isIntersecting: boolean; target: Element }[]) => void = () => undefined
  vi.stubGlobal(
    'IntersectionObserver',
    class {
      constructor(callback: typeof seen, options: { threshold?: number }) {
        if (options.threshold === 0.25) seen = callback
      }
      observe() {}
      disconnect() {}
    },
  )
  const waiting: (() => void)[] = []
  const reads: string[] = []
  stubHost({ discover: () => feedPage(['A', 'B', 'C', 'D', 'E'].map((name) => candidate(name))) })
  const host = globalThis.fetch
  vi.stubGlobal('fetch', async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = new URL(input instanceof Request ? input.url : input, 'http://localhost')
    if (!url.pathname.includes('/requests/titles/')) return host(input, init)
    reads.push(url.pathname)
    await new Promise<void>((resolve) => waiting.push(resolve))
    return Response.json({ detail: { code: 'source_unavailable' } }, { status: 503 })
  })
  open()
  const grid = await screen.findByTestId('discovery-grid')
  const cards = [...grid.children]
  act(() => seen(cards.slice(0, 4).map((target) => ({ isIntersecting: true, target }))))
  // Still scrolling: nothing yet.
  expect(reads).toHaveLength(0)
  await waitFor(() => expect(reads).toHaveLength(2))
  await act(async () => {
    for (const answer of waiting.splice(0)) answer()
    await new Promise((resolve) => setTimeout(resolve, 50))
  })
  expect(reads).toHaveLength(2)
})

test('on a phone the request statuses are swiped between', async () => {
  setMedia({ [narrowDataQuery]: true })
  vi.spyOn(HTMLElement.prototype, 'clientWidth', 'get').mockReturnValue(360)
  stubHost({
    mine: () => [
      ownRequestWire(),
      ownRequestWire({ id: 2, status: 'downloading', title: 'Night Ferry' }),
    ],
  })
  openList('/requests')

  const everything = await screen.findByRole('tabpanel', { name: 'All' })
  expect(await within(everything).findByRole('link', { name: /Night Ferry/ })).toBeVisible()
  const pager = screen.getByTestId('swipe-pager')
  pager.scrollLeft = 360
  fireEvent.scroll(pager)
  act(() => {
    pager.dispatchEvent(new Event('scrollend'))
  })

  const active = await screen.findByRole('tabpanel', { name: 'In progress' })
  expect(within(active).getByRole('link', { name: /Night Ferry/ })).toBeVisible()
  expect(within(active).getAllByRole('link')).toHaveLength(1)
  await expectNoAccessibilityViolations(document.body)
})

test('on a phone a search takes the place of the feeds', async () => {
  setMedia({ [narrowDataQuery]: true })
  stubHost({ search: () => [candidate('Dune')] })
  open('/requests?feed=popular')

  const field = await screen.findByRole('searchbox', { name: 'Search' })
  await userEvent.type(field, 'dune{Enter}')
  expect(cardTitles(await screen.findByTestId('request-search-results'))).toEqual(['Dune'])
  expect(screen.queryByRole('tablist', { name: 'Feed' })).not.toBeInTheDocument()
  expect(field).toHaveValue('dune')

  await userEvent.click(screen.getByRole('button', { name: 'Clear search' }))
  const popular = await screen.findByRole('tab', { name: 'Popular' })
  expect(popular).toHaveAttribute('aria-selected', 'true')
  await waitFor(() => expect(popular).toHaveFocus())
  await expectNoAccessibilityViolations(document.body)
})

test('scrolling near the end of a discovery feed loads the next page automatically', async () => {
  const callbacks: IntersectionObserverCallback[] = []
  vi.stubGlobal(
    'IntersectionObserver',
    class {
      constructor(callback: IntersectionObserverCallback) {
        callbacks.push(callback)
      }
      disconnect() {}
      observe() {}
      unobserve() {}
    },
  )
  const host = stubHost({
    discover: (url) =>
      url.searchParams.get('page') === '1'
        ? feedPage([candidate('Arrival')], { has_more: true })
        : feedPage([candidate('Heat')]),
  })
  open()

  const cards = await grid()
  expect(cardTitles(cards)).toEqual(['Arrival'])
  await waitFor(() => expect(callbacks.length).toBeGreaterThan(0))

  act(() => {
    callbacks.at(-1)?.(
      [{ isIntersecting: true } as IntersectionObserverEntry],
      {} as IntersectionObserver,
    )
  })

  await waitFor(() => expect(cardTitles(cards)).toEqual(['Arrival', 'Heat']))
  expect(screen.queryByRole('button', { name: 'Load more' })).not.toBeInTheDocument()
  expect(
    host
      .discovers()
      .map((call) => call.split('?')[1])
      .filter((query) => query?.startsWith('feed=trending&')),
  ).toEqual(['feed=trending&kind=movie&page=1', 'feed=trending&kind=movie&page=2'])
})

test('an admin sees discovery and toggles everyone’s requests without polling /requests/mine', async () => {
  const host = stubHost({
    all: () => [
      {
        ...ownRequestWire({ title: 'Dune', year: 2021 }),
        key: 'dune',
        owner: 'movie',
        username: 'mia',
      },
    ],
    discover: () => feedPage([candidate('Arrival')]),
    remaining: () => [{ kind: 'movie', left: null, set_up: true, weekly_limit: null }],
  })
  setMedia({ [wideLayoutQuery]: true })
  const first = open('/discover', 'admin')
  expect(cardTitles(await grid())).toEqual(['Arrival'])
  expect(host.calls.filter((call) => call.includes('/requests/mine'))).toEqual([])
  first.unmount()

  openList('/requests', 'admin')
  const table = await screen.findByTestId('all-requests-list')
  expect(table).toHaveTextContent('mia')
  expect(table).toHaveTextContent('Dune (2021)')
  expect(host.calls.filter((call) => call.includes('/requests/mine'))).toEqual([])
})

test('switching media type tab queries that kind and saves the preference to the account', async () => {
  const host = stubHost({
    discover: () => feedPage([candidate('Arrival')]),
    remaining: () => [movies, series, audiobooks],
  })
  renderApp(
    <>
      <MyRequestsPage />
      <Address />
    </>,
    {
      initialPath: '/requests',
      session: {
        ...sessionFor('requester'),
        preferences: { libraryLayout: null, pages: noPageViews },
      },
    },
  )

  const tablist = await screen.findByRole('tablist', { name: 'Media type' })
  await userEvent.click(within(tablist).getByRole('tab', { name: 'TV' }))
  await waitFor(() => expect(address()).toBe('?kind=series'))
  await waitFor(() =>
    expect(host.discovers().some((call) => call.includes('kind=series'))).toBe(true),
  )
  await waitFor(() =>
    expect(host.patches).toContainEqual({ pages: { requests: { kinds: ['series'] } } }),
  )
})

test('remembered media kinds reopen on /requests unless the URL asks for another selection', async () => {
  const host = stubHost({
    discover: () => feedPage([candidate('Arrival')]),
    remaining: () => [movies, series, audiobooks],
  })
  const rememberedSession = {
    ...sessionFor('requester'),
    preferences: {
      libraryLayout: null,
      pages: { ...noPageViews, requests: { kinds: ['series', 'audiobook'] } },
    },
  }
  const first = renderApp(
    <>
      <MyRequestsPage />
      <Address />
    </>,
    { initialPath: '/requests', session: rememberedSession },
  )

  expect(await screen.findByRole('tab', { name: 'TV' })).toHaveAttribute('aria-selected', 'true')
  await waitFor(() =>
    expect(host.discovers().some((call) => call.includes('kind=series'))).toBe(true),
  )
  expect(host.patches).toEqual([])
  first.unmount()

  // A legacy ?kind=all link falls through to the remembered preference without overwriting it.
  renderApp(
    <>
      <MyRequestsPage />
      <Address />
    </>,
    { initialPath: '/requests?kind=all', session: rememberedSession },
  )
  expect(await screen.findByRole('tab', { name: 'TV' })).toHaveAttribute('aria-selected', 'true')
  expect(host.patches).toEqual([])
})

test('my requests tab filters by a single media kind or All', async () => {
  stubHost({
    mine: () => [
      ownRequestWire({ id: 1, kind: 'movie', title: 'Dune: Part Two' }),
      ownRequestWire({ id: 2, kind: 'series', title: 'Severance', value: '371980' }),
      ownRequestWire({ id: 3, kind: 'audiobook', title: 'Project Hail Mary', value: 'B08G9PRS1K' }),
    ],
    remaining: () => [movies, series, audiobooks],
  })
  openList('/requests')

  const list = await screen.findByTestId('my-requests-list')
  expect(within(list).getAllByRole('listitem')).toHaveLength(3)

  const select = screen.getByRole('button', { name: /Media type/ })
  await userEvent.click(select)
  await userEvent.click(await screen.findByRole('option', { name: 'TV' }))
  await waitFor(() => expect(address()).toBe('?media=series'))
  const filtered = screen.getByTestId('my-requests-list')
  expect(filtered).toHaveTextContent('Severance')
  expect(filtered).not.toHaveTextContent('Dune: Part Two')
  expect(filtered).not.toHaveTextContent('Project Hail Mary')

  await userEvent.click(screen.getByRole('button', { name: /Media type/ }))
  await userEvent.click(await screen.findByRole('option', { name: 'All' }))
  await waitFor(() => expect(address()).toBe(''))
  expect(within(screen.getByTestId('my-requests-list')).getAllByRole('listitem')).toHaveLength(3)
  await expectNoAccessibilityViolations(document.body)
})

test('revoking the active kind while Discover is open falls back cleanly without serving stale titles', async () => {
  let allowed = [movies, series, audiobooks]
  let invalidate: (() => Promise<void>) | undefined
  function Probe() {
    const client = useQueryClient()
    invalidate = () => client.invalidateQueries({ queryKey: ['requests', 'remaining'] })
    return null
  }
  stubHost({
    discover: (url) =>
      url.searchParams.get('kind') === 'audiobook'
        ? feedPage([candidate('Project Hail Mary', { kind: 'audiobook' })])
        : feedPage([candidate('Arrival')]),
    remaining: () => allowed,
  })
  renderApp(
    <>
      <MyRequestsPage />
      <Probe />
    </>,
    { initialPath: '/requests?kind=audiobook', session: sessionFor('requester') },
  )

  expect(cardTitles(await grid())).toEqual(['Project Hail Mary'])

  allowed = [movies, series]
  await act(async () => {
    await invalidate?.()
  })

  await waitFor(() => expect(cardTitles(screen.getByTestId('discovery-grid'))).toEqual(['Arrival']))
})

test('on a phone, selecting an unconfigured kind tab shows its notice and keeps tabs visible', async () => {
  setMedia({ [narrowDataQuery]: true })
  stubHost({
    discover: () => feedPage([candidate('Severance', { kind: 'series' })]),
    remaining: () => [{ ...movies, set_up: false }, series],
  })
  open('/requests')

  const tablist = await screen.findByRole('tablist', { name: 'Media type' })
  expect(within(tablist).getByRole('tab', { name: 'TV' })).toHaveAttribute('aria-selected', 'true')
  await userEvent.click(within(tablist).getByRole('tab', { name: 'Movies' }))
  await waitFor(() => expect(address()).toBe('?kind=movie'))
  expect(screen.getByText('Movie requests are not set up yet. Ask your admin.')).toBeInTheDocument()
  expect(screen.getByRole('tablist', { name: 'Media type' })).toBeInTheDocument()
})

test('on a phone, a single allowed kind omits tabs and still toggles Hide available', async () => {
  setMedia({ [narrowDataQuery]: true })
  stubHost({
    discover: () => feedPage([candidate('Arrival')]),
    remaining: () => [movies],
  })
  open('/requests')

  expect(await screen.findByTestId('requests-quota')).toHaveTextContent(
    '3 of 5 movies left this week',
  )
  expect(screen.queryByRole('tablist', { name: 'Media type' })).not.toBeInTheDocument()
  const toggle = within(screen.getByTestId('discovery-bar')).getByRole('button', {
    name: 'Hide available',
  })
  await userEvent.click(toggle)
  await waitFor(() => expect(address()).toBe('?hideAvailable=true'))
})

test('the way back from a result shows the search it came from', async () => {
  stubHost({
    remaining: () => [movies],
    search: () => [candidate('Dune', { value: '1' })],
    title: () => new Response(null, { status: 404 }),
  })
  setMedia({ [wideLayoutQuery]: true })
  let latestSearch: unknown
  function ReadSearch() {
    latestSearch = useLocation().search
    return null
  }
  function TitleRoute() {
    const { kind = '', namespace = '', value = '' } = useParams({ strict: false })
    return <RequestTitlePage kind={kind} namespace={namespace} value={value} />
  }
  renderApp(<ReadSearch />, {
    initialPath: '/discover?kind=movie&query=dune&feed=popular&hideAvailable=true',
    pages: {
      '/discover': () => <MyRequestsPage />,
      '/discover/$kind/$namespace/$value': () => <TitleRoute />,
    },
    session: sessionFor('requester'),
  })
  await userEvent.click(await screen.findByRole('button', { name: /^Dune/ }))
  await userEvent.click(await screen.findByRole('link', { name: 'Full page & release dates' }))
  await userEvent.click(await screen.findByRole('link', { name: 'Back to results' }))

  expect(await screen.findByRole('button', { name: /^Dune/ })).toBeInTheDocument()
  expect(latestSearch).toEqual({
    feed: 'popular',
    hideAvailable: true,
    kind: 'movie',
    query: 'dune',
  })
})

test('an audiobook request row renders a square cover without requesting media-kinds', async () => {
  const host = stubHost({
    mine: () => [
      ownRequestWire({
        cover_aspect: 'square',
        has_poster: true,
        id: 3,
        kind: 'audiobook',
        namespace: 'audible',
        title: 'Project Hail Mary',
        value: 'B08G9PRS1K',
        year: 2021,
      }),
    ],
    remaining: () => [audiobooks],
  })
  openList('/requests')

  const list = await screen.findByTestId('my-requests-list')
  const poster = within(list).getByRole('listitem').querySelector('[data-poster]')
  expect(poster?.className).toContain('aspect-square')
  expect(host.calls.some((call) => call.includes('/api/v1/media-kinds'))).toBe(false)
})

test.each(['admin', 'editor', 'viewer'] as const)(
  '%s browses Discover feeds and search when defaults are unset and requests are off',
  async (role) => {
    const host = stubHost({
      discover: () => feedPage([candidate('Arrival')]),
      remaining: () => [
        {
          ...movies,
          can_request: role !== 'viewer',
          left: null,
          set_up: false,
          weekly_limit: null,
        },
        {
          ...series,
          can_request: role !== 'viewer',
          left: null,
          set_up: false,
          weekly_limit: null,
        },
      ],
      search: () => [candidate('Dune')],
    })
    open('/discover?kind=movie', role, { requestsEnabled: false })

    expect(cardTitles(await grid())).toEqual(['Arrival'])
    expect(
      screen.queryByText('Movie requests are not set up yet. Ask your admin.'),
    ).not.toBeInTheDocument()
    expect(screen.queryByTestId('requests-quota')).not.toBeInTheDocument()

    const searchbox = screen.getByRole('searchbox')
    await userEvent.type(searchbox, 'Dune{Enter}')
    expect(cardTitles(await screen.findByTestId('request-search-results'))).toEqual(['Dune'])
    expect(
      host.calls.some((call) => call.includes('/api/v1/requests/search?kind=movie&term=Dune')),
    ).toBe(true)
    expect(
      host.calls.filter(
        (call) => call.includes('/requests/mine') || call === 'GET /api/v1/requests',
      ),
    ).toEqual([])
  },
)

test('empty or failed remaining read for Viewer triggers zero /mine or /requests fetches', async () => {
  const emptyHost = stubHost({ remaining: () => [] })
  const first = open('/discover', 'viewer', { requestsEnabled: false })
  expect(
    await screen.findByText('Your admin has not switched on any requests for you.'),
  ).toBeInTheDocument()
  expect(
    emptyHost.calls.filter(
      (call) => call.includes('/requests/mine') || call === 'GET /api/v1/requests',
    ),
  ).toEqual([])
  first.unmount()

  const failedHost = stubHost({
    remaining: () => Response.json({ detail: 'boom' }, { status: 500 }),
  })
  open('/discover', 'viewer', { requestsEnabled: false })
  expect(await screen.findByRole('alert')).toBeInTheDocument()
  expect(
    failedHost.calls.filter(
      (call) => call.includes('/requests/mine') || call === 'GET /api/v1/requests',
    ),
  ).toEqual([])
})

test('Viewer on configured /discover sees no weekly quota label', async () => {
  stubHost({
    discover: () => feedPage([candidate('Arrival')]),
    remaining: () => [
      { ...movies, can_request: false, left: null, set_up: true, weekly_limit: null },
    ],
  })
  open('/discover?kind=movie', 'viewer')

  expect(cardTitles(await grid())).toEqual(['Arrival'])
  expect(screen.queryByTestId('requests-quota')).not.toBeInTheDocument()
  expect(screen.queryByText(/no weekly limit/i)).not.toBeInTheDocument()
})

function resolveMatch(
  item: ResolveBatchItemWire,
  status:
    | 'available'
    | 'downloading'
    | 'monitored'
    | 'partly_available'
    | 'removing'
    | 'searching'
    | 'unmonitored',
  overrides: Wire = {},
) {
  return {
    files: status === 'available' || status === 'partly_available' ? 1 : 0,
    items: 1,
    kind: item.kind,
    namespace: item.namespace,
    so_far: false,
    status,
    target: `movie/${item.value}`,
    value: item.value,
    ...overrides,
  }
}

test.each(['admin', 'editor', 'viewer'] as const)(
  '%s on /discover overlays chunked live operator statuses across >50 cards and refreshes on invalidation',
  async (role) => {
    const page1 = Array.from({ length: 30 }, (_, index) =>
      candidate(`Film ${index + 1}`, { value: `${index + 1}` }),
    )
    const page2 = [
      // Duplicate of an earlier item should not consume a second batch slot.
      candidate('Film 1', { value: '1' }),
      ...Array.from({ length: 25 }, (_, index) =>
        candidate(`Film ${index + 31}`, { value: `${index + 31}` }),
      ),
    ]
    let film2Status: 'monitored' | 'downloading' = 'monitored'
    let invalidateResolve: (() => Promise<void>) | undefined
    function Probe() {
      const client = useQueryClient()
      invalidateResolve = () => client.invalidateQueries({ queryKey: libraryResolveKey })
      return null
    }
    const host = stubHost({
      discover: (url) => {
        const feed = url.searchParams.get('feed') ?? 'trending'
        if (feed !== 'trending') return feedPage([])
        return url.searchParams.get('page') === '1'
          ? feedPage(page1, { has_more: true })
          : feedPage(page2, { has_more: false })
      },
      remaining: () => [movies],
      resolveBatch: (items) => ({
        matches: items.flatMap((item) => {
          if (item.value === '2') return [resolveMatch(item, film2Status)]
          if (item.value === '3') return [resolveMatch(item, 'searching')]
          if (item.value === '4') return [resolveMatch(item, 'downloading')]
          if (item.value === '5') return [resolveMatch(item, 'removing')]
          if (item.value === '51') return [resolveMatch(item, 'available')]
          if (item.value === '52') return [resolveMatch(item, 'unmonitored')]
          if (item.value === '53') return [resolveMatch(item, 'removing')]
          return []
        }),
      }),
    })

    renderApp(
      <>
        <MyRequestsPage />
        <Probe />
      </>,
      { initialPath: '/discover?kind=movie', session: sessionFor(role) },
    )

    const cards = await grid()
    const cardByTitle = (title: string) =>
      within(cards)
        .getAllByRole('button')
        .find((button) => button.querySelector('.line-clamp-2')?.textContent === title)

    await waitFor(() => expect(cardByTitle('Film 2')).toHaveTextContent('Monitored'))
    expect(cardByTitle('Film 3')).toHaveTextContent('Searching')
    expect(cardByTitle('Film 4')).toHaveTextContent('Downloading')
    expect(cardByTitle('Film 5')).toHaveTextContent('Removing')

    await userEvent.click(screen.getByRole('button', { name: 'Load more' }))
    await waitFor(() => expect(cardTitles(cards)).toHaveLength(55))

    await waitFor(() => expect(cardByTitle('Film 51')).toHaveTextContent('Available'))
    expect(cardByTitle('Film 52')).toHaveTextContent('Not monitored')
    expect(cardByTitle('Film 53')).toHaveTextContent('Removing')

    expect(host.resolveBatches.length).toBeGreaterThanOrEqual(2)
    expect(host.resolveBatches.every((batch) => batch.length > 0 && batch.length <= 50)).toBe(true)
    expect(host.resolveBatches.some((batch) => batch.length === 50)).toBe(true)
    expect(host.resolveBatches.some((batch) => batch.some((item) => item.value === '51'))).toBe(
      true,
    )
    const sentValuesAfterLoad = host.resolveBatches
      .filter((batch) => batch.length === 50 || batch.length === 5)
      .flatMap((batch) => batch.map((item) => item.value))
    expect(new Set(sentValuesAfterLoad).size).toBe(55)
    expect(sentValuesAfterLoad).toHaveLength(55)

    // Invalidating libraryResolveKey refreshes overlays in place.
    film2Status = 'downloading'
    await act(async () => {
      await invalidateResolve?.()
    })
    await waitFor(() => expect(cardByTitle('Film 2')).toHaveTextContent('Downloading'))
  },
)

test('DiscoverySpotlight overlays live operator statuses on 0-file slides without title-detail fetches', async () => {
  const byFeed: Readonly<Record<string, readonly unknown[]>> = {
    popular: [candidate('PopFilm', { has_backdrop: true, value: '404' })],
    top_rated: [candidate('TopFilm', { has_backdrop: true, value: '303' })],
    trending: [candidate('TrendFilm', { has_backdrop: true, value: '101' })],
    upcoming: [candidate('SoonFilm', { has_backdrop: true, value: '202' })],
  }
  const host = stubHost({
    discover: (url) => feedPage(byFeed[url.searchParams.get('feed') ?? 'trending'] ?? []),
    remaining: () => [movies],
    resolveBatch: (items) => ({
      matches: items.flatMap((item) => {
        if (item.value === '101') return [resolveMatch(item, 'monitored')]
        if (item.value === '202') return [resolveMatch(item, 'searching')]
        if (item.value === '303') return [resolveMatch(item, 'removing')]
        if (item.value === '404') return [resolveMatch(item, 'available', { so_far: true })]
        return []
      }),
    }),
  })
  open('/discover?kind=movie', 'admin')

  const spotlight = await screen.findByRole('region', { name: 'Spotlight' })
  await waitFor(() =>
    expect(within(spotlight).getAllByRole('button', { name: /^Show / })).toHaveLength(4),
  )
  await waitFor(() => expect(spotlight).toHaveTextContent('Monitored'))

  await userEvent.click(within(spotlight).getByRole('button', { name: 'Show SoonFilm' }))
  await waitFor(() => expect(spotlight).toHaveTextContent('Searching'))

  await userEvent.click(within(spotlight).getByRole('button', { name: 'Show TopFilm' }))
  await waitFor(() => expect(spotlight).toHaveTextContent('Removing'))

  await userEvent.click(within(spotlight).getByRole('button', { name: 'Show PopFilm' }))
  await waitFor(() => expect(spotlight).toHaveTextContent('Available so far'))

  expect(
    host.calls.filter(
      (call) =>
        call.includes('/api/v1/requests/titles/') &&
        !call.endsWith('/backdrop') &&
        !call.endsWith('/poster'),
    ),
  ).toEqual([])
})

test('operator search results overlay live statuses while Requester issues zero resolve/batch calls', async () => {
  const adminHost = stubHost({
    discover: () => feedPage([candidate('Trend', { value: '10' })]),
    remaining: () => [movies],
    resolveBatch: (items) => ({
      matches: items.flatMap((item) =>
        item.value === '99' ? [resolveMatch(item, 'downloading')] : [],
      ),
    }),
    search: () => [candidate('Dune', { value: '99' })],
  })
  const first = open('/discover?kind=movie&query=Dune', 'admin')
  const adminResults = await screen.findByTestId('request-search-results')
  await waitFor(() => expect(adminResults).toHaveTextContent('Downloading'))
  expect(adminHost.resolveBatches.length).toBeGreaterThan(0)
  first.unmount()

  const requesterHost = stubHost({
    discover: () =>
      feedPage([
        candidate('Requested Film', { request_status: 'not_found_yet', value: '11' }),
        candidate('Held Film', { holding: held('available'), value: '12' }),
      ]),
    remaining: () => [movies],
    search: () => [candidate('Dune', { request_status: 'searching', value: '99' })],
  })
  const second = open('/discover?kind=movie', 'requester')
  const requesterGrid = await grid()
  expect(requesterGrid).toHaveTextContent('Requested')
  expect(requesterGrid).toHaveTextContent('Available')
  await waitFor(() => expect(requesterHost.discovers().length).toBeGreaterThanOrEqual(4))
  expect(requesterHost.resolveBatches).toEqual([])
  expect(
    requesterHost.calls.filter((call) => call.includes('/api/v1/library/resolve/batch')),
  ).toEqual([])
  second.unmount()

  const requesterSearchHost = stubHost({
    remaining: () => [movies],
    search: () => [candidate('Dune', { request_status: 'searching', value: '99' })],
  })
  open('/discover?kind=movie&query=Dune', 'requester')
  expect(await screen.findByTestId('request-search-results')).toHaveTextContent('Searching')
  expect(requesterSearchHost.resolveBatches).toEqual([])
})
