import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import {
  Outlet,
  RouterProvider,
  createMemoryHistory,
  createRootRoute,
  createRoute,
  createRouter,
} from '@tanstack/react-router'
import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, expect, test, vi } from 'vite-plus/test'

import { AppearanceProvider } from '../design/appearance-context'
import { noPageViews, sessionKey } from '../api/queries'
import { createI18n, I18nProvider } from '../i18n/i18n-context'
import { Route as CleanupRoute } from '../routes/cleanup'
import { Route as CleanupLazyRoute } from '../routes/cleanup.lazy'
import { cleanupSearchDefaults, type CleanupSearch } from '../routing/state'
import { expectNoAccessibilityViolations } from '../test/axe'
import { setMedia } from '../test/media'
import { mediaKinds, mediaKindsWithoutAudiobooks } from '../test/media-kinds'
import { renderApp, sessionFor } from '../test/render'
import { narrowDataQuery } from '../ui'
import { CleanupPage } from './cleanup-page'

const t = createI18n('en').t

type Call = { body: unknown; method: string; pathname: string; search: string }

function scan(state: 'completed' | 'failed' = 'completed') {
  return {
    age_days: 60,
    completed: '2026-09-26T12:01:00Z',
    created: '2026-09-26T12:00:00Z',
    expires_at: state === 'completed' ? new Date(Date.now() + 86_400_000).toISOString() : null,
    id: state === 'completed' ? 'scan-complete' : 'scan-failed',
    instance_key: 'jellyfin-home',
    job_id: state === 'completed' ? 12 : 13,
    message: state === 'completed' ? 'complete' : 'Jellyfin did not answer in time',
    row_count: state === 'completed' ? 2 : 0,
    state,
    user_count: state === 'completed' ? 3 : 0,
  }
}

const provider = {
  config_schema_version: 1,
  configuration: { api_key: '********', base_url: 'https://jellyfin.example' },
  enabled: true,
  id: 1,
  key: 'jellyfin-home',
  message: 'adapter available',
  name: 'Home Jellyfin',
  notification_events: null,
  plugin_id: 'jellyfin',
  provenance: null,
  status: 'available',
  tag_ids: [],
}

const candidate = {
  added_at: '2025-01-01T00:00:00Z',
  age_days: 633,
  excluded: false,
  external_id: 'jf-quiet-movie',
  file_count: 1,
  match_reason: 'Matched unique movie by tmdb ID 101',
  preset: 'movies',
  reason: 'No recorded viewing and older than 60 days',
  size_bytes: 5_368_709_120,
  status: 'candidate',
  target: { key: 'quiet-movie', owner: 'movie' },
  verdict: 'candidate',
  verdict_reason: 'No recorded viewing',
  title: 'Quiet Movie',
}

function stubHost(overrides: Readonly<Record<string, unknown>> = {}) {
  const calls: Call[] = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (request: Request) => {
      const url = new URL(request.url)
      const key = `${request.method} ${url.pathname}`
      const body = request.method === 'GET' ? null : await request.clone().json()
      calls.push({ body, method: request.method, pathname: url.pathname, search: url.search })
      const defaults: Readonly<Record<string, unknown>> = {
        'GET /api/v1/cleanup/candidates': {
          items: [candidate],
          limit: 50,
          offset: Number(url.searchParams.get('offset') ?? '0'),
          scan: scan(),
          total: 101,
        },
        'GET /api/v1/cleanup/scans': { scans: [scan()] },
        'GET /api/v1/cleanup/scans/scan-complete': scan(),
        'GET /api/v1/cleanup/scans/scan-new': {
          ...scan(),
          completed: null,
          expires_at: null,
          id: 'scan-new',
          message: 'Scanning every account',
          row_count: 0,
          state: 'running',
          user_count: 0,
        },
        'GET /api/v1/media-servers': [provider],
        'POST /api/v1/cleanup/scans': { ...scan(), id: 'scan-new', state: 'queued' },
        'PUT /api/v1/cleanup/exclusions': { ...candidate, excluded: true, status: 'excluded' },
      }
      const answer = overrides[key] ?? defaults[key]
      if (answer === undefined) return Response.json({ detail: 'missing fixture' }, { status: 404 })
      return Response.json(answer, { status: request.method === 'POST' ? 202 : 200 })
    }),
  )
  return calls
}

afterEach(() => vi.unstubAllGlobals())

function renderCleanup(
  search: CleanupSearch = cleanupSearchDefaults,
  onSearch = vi.fn<(next: Partial<CleanupSearch>) => void>(),
) {
  return {
    ...renderApp(<CleanupPage onSearch={onSearch} search={search} />),
    onSearch,
  }
}

test('missing setup links directly to the media-server provider kind', async () => {
  stubHost({
    'GET /api/v1/cleanup/scans': { scans: [] },
    'GET /api/v1/media-servers': [],
  })

  renderCleanup()

  const link = await screen.findByRole('link', { name: t('cleanup.setup.action') })
  expect(link).toHaveAttribute('href', '/settings/media-servers')
  expect(screen.getByText(t('cleanup.setup.description'))).toBeInTheDocument()
})

test('a new scan replaces old candidates immediately and is never retried by the browser', async () => {
  const calls = stubHost()
  const user = userEvent.setup()

  renderCleanup()
  await user.clear(await screen.findByLabelText(t('cleanup.age')))
  await user.type(screen.getByLabelText(t('cleanup.age')), '90')
  await user.click(screen.getByRole('button', { name: t('cleanup.scan') }))

  await waitFor(() => {
    expect(calls.filter((call) => call.pathname === '/api/v1/cleanup/scans')).toHaveLength(2)
  })
  const write = calls.find((call) => call.method === 'POST')
  expect(write?.body).toEqual({ age_days: 90, instance_key: 'jellyfin-home' })
  expect(await screen.findByText(t('cleanup.scan.state.running'))).toBeInTheDocument()
  expect(screen.queryByRole('link', { name: 'Quiet Movie' })).toBeNull()
})

test('a lost scan-start response fences old candidates and recovers the durable receipt', async () => {
  let releaseReceipts = (): void => undefined
  const receiptsGate = new Promise<void>((resolve) => {
    releaseReceipts = resolve
  })
  let receiptReads = 0
  vi.stubGlobal(
    'fetch',
    vi.fn(async (request: Request) => {
      const url = new URL(request.url)
      const route = `${request.method} ${url.pathname}`
      if (route === 'GET /api/v1/media-servers') return Response.json([provider])
      if (route === 'GET /api/v1/cleanup/scans') {
        receiptReads += 1
        if (receiptReads === 1) return Response.json({ scans: [scan()] })
        await receiptsGate
        return Response.json({
          scans: [
            {
              ...scan(),
              completed: null,
              expires_at: null,
              id: 'scan-recovered',
              message: 'Scanning every account',
              row_count: 0,
              state: 'running',
              user_count: 0,
            },
            scan(),
          ],
        })
      }
      if (route === 'GET /api/v1/cleanup/scans/scan-complete') return Response.json(scan())
      if (route === 'GET /api/v1/cleanup/scans/scan-recovered') {
        return Response.json({
          ...scan(),
          completed: null,
          expires_at: null,
          id: 'scan-recovered',
          message: 'Scanning every account',
          row_count: 0,
          state: 'running',
          user_count: 0,
        })
      }
      if (route === 'GET /api/v1/cleanup/candidates') {
        return Response.json({ items: [candidate], limit: 50, offset: 0, scan: scan(), total: 1 })
      }
      if (route === 'POST /api/v1/cleanup/scans') throw new TypeError('response lost')
      return Response.json({ detail: 'missing fixture' }, { status: 404 })
    }),
  )
  const user = userEvent.setup()

  renderCleanup()
  expect(await screen.findByRole('link', { name: 'Quiet Movie' })).toBeInTheDocument()
  await user.click(screen.getByRole('button', { name: t('cleanup.scan') }))

  expect(await screen.findByText(t('cleanup.scan.unknown.title'))).toBeInTheDocument()
  expect(screen.queryByRole('link', { name: 'Quiet Movie' })).toBeNull()
  releaseReceipts()
  expect(await screen.findByText(t('cleanup.scan.state.running'))).toBeInTheDocument()
  expect(screen.queryByRole('link', { name: 'Quiet Movie' })).toBeNull()
})

test('review filters and paging stay server-side and exclusions persist by target identity', async () => {
  const calls = stubHost()
  const user = userEvent.setup()
  const { container, onSearch } = renderCleanup()

  const table = await screen.findByTestId('cleanup-candidates')
  expect(within(table).getByRole('link', { name: 'Quiet Movie' })).toBeInTheDocument()
  expect(within(table).getByText('No recorded viewing and older than 60 days')).toBeInTheDocument()

  const firstRead = calls.find((call) => call.pathname === '/api/v1/cleanup/candidates')
  const initial = new URLSearchParams(firstRead?.search)
  expect(Object.fromEntries(initial)).toEqual({
    direction: 'asc',
    limit: '50',
    offset: '0',
    preset: 'all',
    scan_id: 'scan-complete',
    sort: 'title',
    status: 'candidate',
  })

  await user.click(
    screen.getByRole('button', {
      name: `${t('cleanup.preset.all')} ${t('cleanup.filter.preset')}`,
    }),
  )
  await user.click(await screen.findByRole('option', { name: t('cleanup.preset.anime') }))
  expect(onSearch).toHaveBeenCalledWith({ page: 1, preset: 'anime' })
  onSearch.mockClear()

  // The library's name for the same per-title total, literally: a missing
  // catalog entry would otherwise read back as its message ID.
  await user.click(
    screen.getByRole('button', {
      name: `${t('cleanup.sort.title')} ${t('cleanup.filter.sort')}`,
    }),
  )
  await user.click(await screen.findByRole('option', { name: 'Size on disk' }))
  expect(onSearch).toHaveBeenCalledWith({ page: 1, sort: 'size' })
  onSearch.mockClear()

  await user.click(
    screen.getByRole('button', {
      name: t('cleanup.exclude.label', { title: 'Quiet Movie' }),
    }),
  )
  await waitFor(() => {
    expect(calls.some((call) => call.method === 'PUT')).toBe(true)
  })
  expect(calls.find((call) => call.method === 'PUT')?.body).toEqual({
    excluded: true,
    target: { key: 'quiet-movie', owner: 'movie' },
  })
  expect(onSearch).toHaveBeenCalledWith({ page: 1 })

  await user.click(screen.getByRole('button', { name: t('pager.next') }))
  expect(onSearch).toHaveBeenCalledWith({ page: 2 })
  await expectNoAccessibilityViolations(container)
})

test('a phone folds the review filters behind a control that opens them', async () => {
  setMedia({ [narrowDataQuery]: true })
  stubHost()
  const user = userEvent.setup()
  renderCleanup()

  const toggle = await screen.findByRole('button', { name: /^Filters/ })
  expect(screen.queryByRole('button', { name: /Review status/ })).not.toBeInTheDocument()

  await user.click(toggle)

  expect(screen.getByRole('button', { name: /Review status/ })).toBeVisible()
})

test('excluding a candidate keeps focus on the review, then on its filters', async () => {
  // An excluded title leaves the default view, and its Exclude with it.
  let items = [
    candidate,
    {
      ...candidate,
      external_id: 'jf-loud-movie',
      target: { key: 'loud-movie', owner: 'movie' },
      title: 'Loud Movie',
    },
  ]
  stubHost()
  const host = globalThis.fetch
  vi.stubGlobal(
    'fetch',
    vi.fn(async (request: Request) => {
      const url = new URL(request.url)
      if (request.method === 'PUT') {
        const { target } = (await request.clone().json()) as { target: { key: string } }
        items = items.filter((item) => item.target.key !== target.key)
        return Response.json({ ...candidate, excluded: true, status: 'excluded' })
      }
      if (url.pathname === '/api/v1/cleanup/candidates') {
        return Response.json({ items, limit: 50, offset: 0, scan: scan(), total: items.length })
      }
      return host(request)
    }),
  )
  const user = userEvent.setup()
  renderCleanup()

  await user.click(
    await screen.findByRole('button', {
      name: t('cleanup.exclude.label', { title: 'Quiet Movie' }),
    }),
  )
  await waitFor(() => expect(screen.queryByRole('link', { name: 'Quiet Movie' })).toBeNull())
  await waitFor(() =>
    expect(
      screen.getByRole('button', { name: t('cleanup.exclude.label', { title: 'Loud Movie' }) }),
    ).toHaveFocus(),
  )

  await user.click(
    screen.getByRole('button', { name: t('cleanup.exclude.label', { title: 'Loud Movie' }) }),
  )
  expect(await screen.findByText(t('cleanup.candidates.empty'))).toBeInTheDocument()
  // With no row left, the review's first control holds focus, not the page.
  await waitFor(() => expect(document.activeElement).not.toBe(document.body))
  expect(screen.getByText(t('cleanup.sizeCaveat')).parentElement).toContainElement(
    document.activeElement as HTMLElement,
  )
})

test('an out-of-range empty page keeps a path back to populated results', async () => {
  stubHost({
    'GET /api/v1/cleanup/candidates': {
      items: [],
      limit: 50,
      offset: 100,
      scan: scan(),
      total: 51,
    },
  })
  const onSearch = vi.fn<(next: Partial<CleanupSearch>) => void>()
  const user = userEvent.setup()

  renderCleanup({ ...cleanupSearchDefaults, page: 3 }, onSearch)

  expect(await screen.findByText(t('cleanup.candidates.empty'))).toBeInTheDocument()
  await user.click(screen.getByRole('button', { name: t('pager.previous') }))
  expect(onSearch).toHaveBeenCalledWith({ page: 2 })
})

test('a failed scan remains visible after a fresh mount and exposes no old candidates', async () => {
  const failed = scan('failed')
  const calls = stubHost({
    'GET /api/v1/cleanup/scans': { scans: [failed] },
    'GET /api/v1/cleanup/scans/scan-failed': failed,
  })

  renderCleanup()

  expect(await screen.findByText(t('cleanup.scan.state.failed'))).toBeInTheDocument()
  expect(screen.getByText('Jellyfin did not answer in time')).toBeInTheDocument()
  expect(calls.some((call) => call.pathname === '/api/v1/cleanup/candidates')).toBe(false)
})

test('an expired newest scan offers no review and no older scan to pick', async () => {
  const expired = { ...scan(), expires_at: '2026-09-27T12:00:00Z' }
  const calls = stubHost({
    'GET /api/v1/cleanup/scans': { scans: [expired, { ...expired, id: 'scan-older' }] },
    'GET /api/v1/cleanup/scans/scan-complete': expired,
  })

  renderCleanup()

  expect(await screen.findByText(t('cleanup.expired'))).toBeInTheDocument()
  expect(screen.queryByText(t('cleanup.candidates.empty'))).toBeNull()
  expect(screen.getByRole('button', { name: t('cleanup.scan') })).toBeEnabled()
  // The connection is the page's only picker; no scan history is offered.
  expect(screen.getAllByRole('button', { expanded: false })).toHaveLength(1)
  expect(calls.some((call) => call.pathname === '/api/v1/cleanup/candidates')).toBe(false)
})

test('host-invalidated rows stay visibly stale instead of reading as eligible', async () => {
  stubHost({
    'GET /api/v1/cleanup/candidates': {
      items: [
        {
          ...candidate,
          reason: 'The local file inventory changed after this snapshot',
          status: 'stale',
        },
      ],
      limit: 50,
      offset: 0,
      scan: scan(),
      total: 1,
    },
  })

  renderCleanup({ ...cleanupSearchDefaults, status: 'all' })

  expect(
    await screen.findByText('The local file inventory changed after this snapshot'),
  ).toBeInTheDocument()
  expect(
    within(screen.getByTestId('cleanup-candidates')).getByText(t('cleanup.status.stale')),
  ).toBeInTheDocument()
  expect(
    within(screen.getByTestId('cleanup-candidates')).queryByText('Review candidates'),
  ).toBeNull()
})

test('an age out of range says why Scan cannot run', async () => {
  // The message was passed but never shown: a field error renders only on a
  // field marked invalid, so Scan went grey with no reason given.
  stubHost()
  const user = userEvent.setup()
  renderCleanup()

  const age = await screen.findByLabelText(t('cleanup.age'))
  await user.clear(age)
  await user.type(age, '0')
  expect(age).toHaveAttribute('aria-invalid', 'true')
  expect(age).toHaveAccessibleDescription(t('cleanup.age.invalid'))
  expect(screen.getByRole('button', { name: t('cleanup.scan') })).toBeDisabled()
})

test('a synchronous scan refusal shows the error full-width and keeps prior results', async () => {
  vi.stubGlobal(
    'fetch',
    vi.fn(async (request: Request) => {
      const url = new URL(request.url)
      const route = `${request.method} ${url.pathname}`
      if (route === 'GET /api/v1/media-servers') return Response.json([provider])
      if (route === 'GET /api/v1/cleanup/scans') return Response.json({ scans: [scan()] })
      if (route === 'GET /api/v1/cleanup/scans/scan-complete') return Response.json(scan())
      if (route === 'GET /api/v1/cleanup/candidates') {
        return Response.json({ items: [candidate], limit: 50, offset: 0, scan: scan(), total: 1 })
      }
      if (route === 'POST /api/v1/cleanup/scans') {
        return Response.json({ detail: 'a scan is already running' }, { status: 409 })
      }
      return Response.json({ detail: 'missing fixture' }, { status: 404 })
    }),
  )
  const user = userEvent.setup()

  renderCleanup()
  expect(await screen.findByRole('link', { name: 'Quiet Movie' })).toBeInTheDocument()
  await user.click(screen.getByRole('button', { name: t('cleanup.scan') }))

  const alert = await screen.findByRole('alert')
  expect(alert).toHaveTextContent(t('cleanup.scan.failed'))
  expect(alert).toHaveTextContent('a scan is already running')
  expect(alert.parentElement?.className).not.toContain('sm:grid-cols-[minmax(0,1fr)_10rem_auto]')
  expect(screen.queryByText(t('cleanup.scan.unknown.title'))).toBeNull()
  expect(screen.getByRole('link', { name: 'Quiet Movie' })).toBeInTheDocument()
})

test('an uncertain scan start can be dismissed to return to the prior scan', async () => {
  vi.stubGlobal(
    'fetch',
    vi.fn(async (request: Request) => {
      const url = new URL(request.url)
      const route = `${request.method} ${url.pathname}`
      if (route === 'GET /api/v1/media-servers') return Response.json([provider])
      if (route === 'GET /api/v1/cleanup/scans') return Response.json({ scans: [scan()] })
      if (route === 'GET /api/v1/cleanup/scans/scan-complete') return Response.json(scan())
      if (route === 'GET /api/v1/cleanup/candidates') {
        return Response.json({ items: [candidate], limit: 50, offset: 0, scan: scan(), total: 1 })
      }
      if (route === 'POST /api/v1/cleanup/scans') {
        return Response.json({ detail: 'gateway timeout' }, { status: 504 })
      }
      return Response.json({ detail: 'missing fixture' }, { status: 404 })
    }),
  )
  const user = userEvent.setup()

  renderCleanup()
  expect(await screen.findByRole('link', { name: 'Quiet Movie' })).toBeInTheDocument()
  await user.click(screen.getByRole('button', { name: t('cleanup.scan') }))

  const unknownTitle = await screen.findByText(t('cleanup.scan.unknown.title'))
  const alert = unknownTitle.closest('[role="alert"]') as HTMLElement
  expect(alert).not.toBeNull()
  expect(screen.queryByRole('link', { name: 'Quiet Movie' })).toBeNull()

  await user.click(within(alert).getByRole('button', { name: t('action.dismiss') }))
  expect(await screen.findByRole('link', { name: 'Quiet Movie' })).toBeInTheDocument()
})

const bookServer = {
  ...provider,
  id: 2,
  key: 'shelves',
  name: 'Home Shelves',
  plugin_id: 'org.solarr.audiobookshelf',
}

function plugin(id: string, capabilities: readonly string[]) {
  return {
    capabilities,
    config_schema_version: 1,
    configuration_schema: {},
    contract_version: 1,
    display_name: id,
    implementation_version: '1.0.0',
    kind: 'media-server',
    plugin_id: id,
  }
}

const serverPlugins = [
  plugin('jellyfin', ['activity', 'movie', 'series']),
  plugin('org.solarr.audiobookshelf', ['activity', 'audiobook']),
]

const heardBook = {
  ...candidate,
  preset: 'audiobooks',
  reason: 'Recorded listening exists for this title',
  status: 'watched',
  target: { key: 'dune', owner: 'audiobook' },
  title: 'Dune',
}

function stubShelves(overrides: Readonly<Record<string, unknown>> = {}) {
  return stubHost({
    'GET /api/v1/cleanup/candidates': {
      items: [heardBook],
      limit: 50,
      offset: 0,
      scan: { ...scan(), instance_key: 'shelves' },
      total: 1,
    },
    'GET /api/v1/cleanup/scans': { scans: [{ ...scan(), instance_key: 'shelves' }] },
    'GET /api/v1/cleanup/scans/scan-complete': { ...scan(), instance_key: 'shelves' },
    'GET /api/v1/media-kinds': mediaKinds,
    'GET /api/v1/media-servers': [bookServer],
    'GET /api/v1/plugins': serverPlugins,
    ...overrides,
  })
}

function candidatePresets(calls: readonly Call[]) {
  return calls
    .filter((call) => call.pathname === '/api/v1/cleanup/candidates')
    .map((call) => new URLSearchParams(call.search).get('preset'))
}

test('with audiobooks on the library filter offers them and sends the choice', async () => {
  const calls = stubShelves()
  const user = userEvent.setup()
  const { onSearch } = renderCleanup()

  await user.click(
    await screen.findByRole('button', {
      name: `${t('cleanup.preset.all.books')} ${t('cleanup.filter.preset')}`,
    }),
  )
  await user.click(await screen.findByRole('option', { name: 'Audiobooks' }))

  expect(onSearch).toHaveBeenCalledWith({ page: 1, preset: 'audiobooks' })
  expect(candidatePresets(calls)).toEqual(['all'])
})

test('a review of audiobooks speaks of listening and Audiobookshelf', async () => {
  stubShelves()
  renderCleanup()

  const table = await screen.findByTestId('cleanup-candidates')
  expect(within(table).getByText('Listening recorded')).toBeInTheDocument()
  expect(within(table).getByText(/^Added to Audiobookshelf /)).toBeInTheDocument()
  expect(screen.getByText(t('cleanup.description.books'))).toBeInTheDocument()
  expect(screen.getByText(t('cleanup.boundary.books'))).toBeInTheDocument()
  expect(screen.getByText(/Audiobookshelf accounts/)).toBeInTheDocument()
  expect(screen.queryByText(/Jellyfin/)).toBeNull()
})

test('with audiobooks off a linked filter reads as all and their server is not offered', async () => {
  const calls = stubShelves({
    'GET /api/v1/cleanup/scans': { scans: [scan()] },
    'GET /api/v1/cleanup/scans/scan-complete': scan(),
    'GET /api/v1/media-kinds': mediaKindsWithoutAudiobooks,
    'GET /api/v1/media-servers': [bookServer, provider],
  })
  const user = userEvent.setup()
  const { onSearch } = renderCleanup({ ...cleanupSearchDefaults, preset: 'audiobooks' })

  await user.click(
    await screen.findByRole('button', {
      name: `${t('cleanup.preset.all')} ${t('cleanup.filter.preset')}`,
    }),
  )
  expect(await screen.findByRole('option', { name: t('cleanup.preset.anime') })).toBeVisible()
  expect(screen.queryByRole('option', { name: 'Audiobooks' })).toBeNull()
  expect(screen.queryByText('Home Shelves')).toBeNull()
  expect(candidatePresets(calls)).toEqual(['all'])
  expect(onSearch).not.toHaveBeenCalled()
})

test('with audiobooks off an Audiobookshelf connection alone leaves the setup as before', async () => {
  stubShelves({ 'GET /api/v1/media-kinds': mediaKindsWithoutAudiobooks })

  renderCleanup()

  expect(await screen.findByText(t('cleanup.setup.description'))).toBeInTheDocument()
})

test('with audiobooks on the setup names no particular server', async () => {
  stubShelves({ 'GET /api/v1/media-servers': [] })

  renderCleanup()

  expect(await screen.findByRole('link', { name: 'Set up a media server' })).toBeInTheDocument()
})

/** The real route: its search validation, the account's remembered view and the page. */
function renderRoute(entry: string, preset: string | null) {
  const Page = CleanupLazyRoute.options.component
  if (Page === undefined) throw new Error('the cleanup route draws nothing')
  const root = createRootRoute({
    component: () => (
      <I18nProvider locale="en">
        <AppearanceProvider>
          <Outlet />
        </AppearanceProvider>
      </I18nProvider>
    ),
  })
  const route = createRoute({
    component: Page,
    getParentRoute: () => root,
    path: '/cleanup',
    validateSearch: CleanupRoute.options.validateSearch,
  })
  const router = createRouter({
    history: createMemoryHistory({ initialEntries: [entry] }),
    routeTree: root.addChildren([route]),
  })
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  queryClient.setQueryData(sessionKey, {
    ...sessionFor('viewer'),
    preferences: {
      libraryLayout: null,
      pages: {
        ...noPageViews,
        cleanup: { ...noPageViews.cleanup, preset },
      },
    },
  })
  render(
    <QueryClientProvider client={queryClient}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  )
}

test.each([
  ['a reload of its link', '/cleanup?preset=audiobooks', null],
  ['the remembered view', '/cleanup', 'audiobooks'],
])('the audiobooks filter survives %s', async (_how, entry, remembered) => {
  const calls = stubShelves()

  renderRoute(entry, remembered)

  expect(
    await screen.findByRole('button', {
      name: `Audiobooks ${t('cleanup.filter.preset')}`,
    }),
  ).toBeInTheDocument()
  await waitFor(() => expect(candidatePresets(calls)).toEqual(['audiobooks']))
})
