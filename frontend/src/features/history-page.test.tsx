import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeAll, expect, test, vi } from 'vite-plus/test'

import type { AcquisitionSearch } from '../routing/state'
import { loadCatalog } from '../i18n/catalog-loader'
import { expectNoAccessibilityViolations } from '../test/axe'
import { renderApp } from '../test/render'
import { HistoryPage } from './history-page'

beforeAll(() => loadCatalog('en-XA'))

/**
 * The dated log, and the ways a recorded time can be absent.
 *
 * History is append-only and outlives the queue, so this page has to state two
 * facts the queue never has to: that a transition's target is gone, and that a
 * transition's time was never measured. Both are rendered rather than hidden,
 * and neither is filled in with a substitute. The rest is the divergence from
 * the queue that §5.2 asked for — a chronological log with its own past-tense
 * vocabulary, not a second copy of the queue's table.
 */

type Handler = (request: Request, url: URL) => Response | Promise<Response>

function stubHost(handlers: Readonly<Record<string, Handler>>): { requests: Request[] } {
  const requests: Request[] = []
  vi.stubGlobal(
    'fetch',
    vi.fn((request: Request) => {
      requests.push(request.clone())
      const url = new URL(request.url)
      const handler = handlers[url.pathname]
      if (handler === undefined)
        return Promise.resolve(Response.json({ detail: 'no route' }, { status: 404 }))
      return Promise.resolve(handler(request, url))
    }),
  )
  return { requests }
}

function json(body: unknown, status = 200): Handler {
  return () => Response.json(body, { status })
}

const acquisitionSearch: AcquisitionSearch = { page: 1, state: undefined, target: undefined }

function historyRow(extra: Readonly<Record<string, unknown>> = {}) {
  return {
    acquisition: 'acq-1',
    items: ['item:v1:W1sidHZkYiIsIjcwNzI2Il0sWyJlcGlzb2RlIiwiMXgxIl1d'],
    key: 'series:v1:W1sidHZkYiIsIjcwNzI2Il1d',
    message: 'transfer started',
    owner: 'tv',
    position: 4,
    quality: 'webdl-1080p',
    recorded: '2026-08-22T13:13:10Z',
    release_title: 'Babylon.5.S01E01.1080p.WEB-DL-GRP',
    removed: false,
    state: 'grabbed',
    target: 'tv/series:v1:W1sidHZkYiIsIjcwNzI2Il1d',
    title: 'Babylon 5',
    ...extra,
  }
}

function historyPage(rows: readonly unknown[]) {
  return { items: rows, page: 1, page_size: 50, pages: 1, total: rows.length }
}

/**
 * The same formatting the page asks the platform for.
 *
 * Computed rather than written out, because the expected string is whatever
 * `Intl` produces for the machine running the suite — asserting a literal would
 * be asserting this machine's time zone, not that the page formats through the
 * platform at all.
 */
function day(recorded: string): string {
  return new Intl.DateTimeFormat('en', { dateStyle: 'full' }).format(new Date(recorded))
}

function time(recorded: string): string {
  return new Intl.DateTimeFormat('en', { timeStyle: 'short' }).format(new Date(recorded))
}

afterEach(() => {
  vi.unstubAllGlobals()
})

test('every event is dated by the platform and grouped under the day it happened', async () => {
  const early = '2026-08-22T13:13:10Z'
  const late = '2026-08-23T09:05:00Z'
  stubHost({
    '/api/v1/history': json(
      historyPage([
        historyRow({ position: 5, recorded: late, state: 'imported' }),
        historyRow({ position: 4, recorded: early }),
      ]),
    ),
  })

  const { container } = renderApp(<HistoryPage onSearch={vi.fn()} search={acquisitionSearch} />)

  // Two days, two headings, newest first, in the reader's own locale rather
  // than the host's wire format.
  const headings = await screen.findAllByRole('heading', { level: 3 })
  expect(headings.map((heading) => heading.textContent)).toEqual([day(late), day(early)])
  const log = screen.getByTestId('history-rows')
  expect(log).toHaveTextContent(time(late))
  expect(log).toHaveTextContent(time(early))

  // Past tense, because a recorded transition is a thing that happened. The
  // queue calls this same state "Downloading"; here it is what was grabbed.
  expect(log).toHaveTextContent('Grabbed')
  expect(log).toHaveTextContent('Imported')
  expect(screen.queryByText('Downloading')).not.toBeInTheDocument()

  await expectNoAccessibilityViolations(container)
})

test('a recorded value that will not parse is unknown, and groups with the undated', async () => {
  const dated = '2026-08-22T13:13:10Z'
  const { recorded: _dropped, ...missingRecorded } = historyRow({
    acquisition: 'acq-missing',
    position: 2,
  })
  stubHost({
    '/api/v1/history': json(
      historyPage([
        historyRow({ position: 5, recorded: dated }),
        // Not an instant this client can read. Whatever produced it, the honest
        // answer is the same one a null gets: nobody here knows when this
        // happened, and inventing a moment would be worse than saying so.
        historyRow({ position: 4, recorded: 'not a date', state: 'imported' }),
        historyRow({ position: 3, recorded: null, state: 'failed' }),
        missingRecorded,
      ]),
    ),
  })

  const { container } = renderApp(<HistoryPage onSearch={vi.fn()} search={acquisitionSearch} />, {
    locale: 'en-XA',
  })

  // Two headings, not four: an unparseable value, a null and a missing legacy
  // field are one unknown, so they share one consecutive group.
  const headings = await screen.findAllByRole('heading', { level: 3 })
  expect(headings).toHaveLength(2)
  expect(headings[0]?.textContent).toBe(day(dated))
  expect(headings[1]).toHaveTextContent('⟦ Ŕēćōŕďēď ƀēƒōŕē ţĥĩś ĥōśţ ķēƥţ ţĩḿēś ⟧')
  expect(screen.getAllByText('⟦ Ţĩḿē ũńķńōŵń ⟧')).toHaveLength(3)
  expect(screen.getAllByText(/⟦.+⟧\s*Babylon 5/).length).toBeGreaterThan(0)
  // All four rows are still events. Nothing is dropped for being unreadable.
  expect(screen.getAllByRole('listitem')).toHaveLength(4)
  expect(screen.queryByText(/Invalid Date/)).not.toBeInTheDocument()

  await expectNoAccessibilityViolations(container)
})

test('each event opens its own detail without leaving the log', async () => {
  stubHost({
    '/api/v1/history': json(
      historyPage([
        historyRow(),
        historyRow({
          acquisition: 'acq-2',
          message: '',
          position: 3,
          quality: null,
          state: 'imported',
        }),
      ]),
    ),
  })

  const { container } = renderApp(<HistoryPage onSearch={vi.fn()} search={acquisitionSearch} />)

  // Closed to begin with: fifty transitions' worth of release titles is not
  // the page a person arrives on.
  const detail = await screen.findByTestId('history-detail-acq-1-4')
  expect(detail).not.toBeVisible()

  // The visible label is the plain "Details"; which event it opens is part
  // of the spoken name only, by title and event rather than by number.
  const summary = screen.getByText('Details for Babylon 5: Grabbed').closest('summary')
  expect(summary?.textContent).toBe('DetailsDetails for Babylon 5: Grabbed')
  await userEvent.click(screen.getByText('Details for Babylon 5: Grabbed'))

  expect(detail).toBeVisible()
  // The release and its quality are on the row, so the detail does not
  // repeat them; it holds only what the row leaves out.
  expect(detail).not.toHaveTextContent('Babylon.5.S01E01.1080p.WEB-DL-GRP')
  expect(detail).not.toHaveTextContent('webdl-1080p')
  expect(detail).toHaveTextContent('item:v1:W1sidHZkYiIsIjcwNzI2Il0sWyJlcGlzb2RlIiwiMXgxIl1d')
  expect(detail).toHaveTextContent('transfer started')
  await userEvent.click(screen.getByText('Details for Babylon 5: Imported'))
  const silentDetail = screen.getByTestId('history-detail-acq-2-3')
  expect(silentDetail).toHaveTextContent('The host added nothing')
  await expectNoAccessibilityViolations(container)
})

test('history asks which event, not which state, over the same URL parameter', async () => {
  stubHost({ '/api/v1/history': json(historyPage([historyRow()])) })
  const onSearch = vi.fn()

  renderApp(<HistoryPage onSearch={onSearch} search={acquisitionSearch} />)

  // Its own control with its own words: sharing the queue's was what made the
  // two pages read as one page rendered twice.
  const filter = await screen.findByRole('button', { name: /Event/ })
  expect(screen.queryByRole('button', { name: /^State/ })).not.toBeInTheDocument()
  await userEvent.click(filter)
  expect(await screen.findByRole('option', { name: 'Any event' })).toBeInTheDocument()

  await userEvent.click(screen.getByRole('option', { name: 'Grabbed' }))
  // The vocabulary changed; the URL contract did not.
  expect(onSearch).toHaveBeenCalledWith({ state: 'grabbed' })
})

test('a state this client has never seen keeps the host word rather than an invented one', async () => {
  stubHost({ '/api/v1/history': json(historyPage([historyRow({ state: 'quarantined' })])) })

  renderApp(<HistoryPage onSearch={vi.fn()} search={acquisitionSearch} />)

  const log = await screen.findByTestId('history-rows')
  expect(within(log).getByText('quarantined')).toBeInTheDocument()
})

test('a download removed before its history was kept is still an event, and dated', async () => {
  const dated = '2026-08-22T13:13:10Z'
  stubHost({
    '/api/v1/history': json(
      historyPage([
        historyRow({
          acquisition: 'acq-imported',
          position: 4,
          recorded: dated,
          state: 'imported',
        }),
        historyRow({
          acquisition: 'acq-1',
          items: [],
          key: null,
          message: 'no indexer is configured',
          owner: null,
          position: 3,
          quality: null,
          recorded: dated,
          release_title: null,
          removed: true,
          state: 'failed',
          target: null,
          title: '',
        }),
      ]),
    ),
  })

  const { container } = renderApp(<HistoryPage onSearch={vi.fn()} search={acquisitionSearch} />)

  expect(await screen.findByText('Removed from Downloads')).toBeInTheDocument()
  expect(screen.getByTestId('history-rows')).toHaveTextContent('Babylon 5')
  expect(screen.getByTestId('history-rows')).toHaveTextContent('Imported')
  expect(screen.getByText('2 events')).toBeInTheDocument()
  // Losing the target does not lose the time or the reason.
  expect(screen.getByTestId('history-rows')).toHaveTextContent(time(dated))
  // A failure's reason is on the row itself, not repeated in its detail.
  expect(screen.getByTestId('history-rows')).toHaveTextContent('no indexer is configured')
  await userEvent.click(screen.getByText('Details for Unknown title: Failed'))
  expect(screen.getByTestId('history-detail-acq-1-3')).not.toHaveTextContent(
    'no indexer is configured',
  )
  await expectNoAccessibilityViolations(container)
})

test('a row links to its title and to its download, and names its release', async () => {
  // History answers "what happened to this title, with which release",
  // so a row leads to the title and to Downloads narrowed to it. A removed
  // download has no place in Downloads, and keeps its title; one
  // removed before the host kept that has neither to lead to.
  stubHost({
    '/api/v1/history': json(
      historyPage([
        historyRow(),
        historyRow({
          acquisition: 'acq-gone',
          items: [],
          key: null,
          owner: null,
          position: 3,
          release_title: null,
          removed: true,
          target: null,
          title: '',
        }),
        historyRow({ acquisition: 'acq-removed', position: 2, removed: true }),
      ]),
    ),
  })

  const { container } = renderApp(<HistoryPage onSearch={vi.fn()} search={acquisitionSearch} />)

  const log = await screen.findByTestId('history-rows')
  const [kept, gone, removed] = within(log).getAllByRole('listitem')
  if (kept === undefined || gone === undefined || removed === undefined) {
    throw new Error('three rows')
  }
  const title = within(kept).getByRole('link', { name: 'Babylon 5' })
  expect(
    decodeURIComponent(new URL(title.getAttribute('href') ?? '', 'http://solarr.invalid').pathname),
  ).toBe('/library/tv/series:v1:W1sidHZkYiIsIjcwNzI2Il1d')
  expect(within(kept).getAllByText('Babylon.5.S01E01.1080p.WEB-DL-GRP')[0]).toBeVisible()
  const download = within(kept).getByRole('link', { name: 'Open in Downloads: Babylon 5' })
  const href = new URL(download.getAttribute('href') ?? '', 'http://solarr.invalid')
  expect(href.pathname).toBe('/queue')
  // Every state: the download may have finished, and Downloads otherwise
  // shows only unfinished work.
  expect(Object.fromEntries(href.searchParams)).toEqual({
    page: '1',
    state: 'any',
    target: 'tv/series:v1:W1sidHZkYiIsIjcwNzI2Il1d',
  })
  expect(within(gone).queryAllByRole('link')).toEqual([])
  expect(within(removed).getAllByRole('link')).toEqual([
    within(removed).getByRole('link', { name: 'Babylon 5' }),
  ])
  expect(removed).toHaveTextContent('Babylon.5.S01E01.1080p.WEB-DL-GRP')
  expect(removed).toHaveTextContent('Removed from Downloads')
  expect(within(kept).getByRole('button', { name: 'More actions for Babylon 5' })).toBeVisible()
  expect(within(removed).queryByRole('button')).toBeNull()
  await expectNoAccessibilityViolations(container)
})

const narrowed: AcquisitionSearch = { ...acquisitionSearch, target: 'tv/babylon-5' }

function titleDetail() {
  return {
    aired: null,
    assigned_profile: null,
    release: null,
    details: { added: null, monitored: true, path: null },
    effective_profile: 'any',
    future_items: null,
    file_count: 0,
    item_count: 0,
    items: [],
    key: 'babylon-5',
    kind: 'series',
    metadata: null,
    missing_count: 0,
    monitored: true,
    owner: 'tv',
    poster: false,
    target: 'tv/babylon-5',
    title: 'Babylon 5',
    year: 1994,
  }
}

function reads(requests: readonly Request[], path: string): URL[] {
  return requests.map((request) => new URL(request.url)).filter((url) => url.pathname === path)
}

test('History narrowed to one title names it from its rows and widens back to every title', async () => {
  const { requests } = stubHost({ '/api/v1/history': json(historyPage([historyRow()])) })
  const onSearch = vi.fn()

  renderApp(<HistoryPage onSearch={onSearch} search={narrowed} />)

  // Named by title, from the rows it already holds: no second read for it.
  expect(await screen.findByText('Title: Babylon 5')).toBeInTheDocument()
  expect(reads(requests, '/api/v1/history')[0]?.searchParams.get('target')).toBe('tv/babylon-5')
  expect(reads(requests, '/api/v1/library/tv/babylon-5')).toEqual([])
  await userEvent.click(screen.getByRole('button', { name: 'Show every title' }))
  expect(onSearch).toHaveBeenCalledWith({ target: undefined })
})

test('an empty narrowed History waits neutrally, then names its title from one read', async () => {
  let answer: () => void = () => {}
  const { requests } = stubHost({
    '/api/v1/history': json(historyPage([])),
    '/api/v1/library/tv/babylon-5': () =>
      new Promise<Response>((resolve) => {
        answer = () => resolve(Response.json(titleDetail()))
      }),
  })

  renderApp(<HistoryPage onSearch={vi.fn()} search={narrowed} />)

  expect(await screen.findByText('One title')).toBeInTheDocument()
  await waitFor(() => expect(reads(requests, '/api/v1/library/tv/babylon-5')).toHaveLength(1))
  answer()
  expect(await screen.findByText('Title: Babylon 5')).toBeInTheDocument()
})

test('a narrowed History for a title that is gone says so, never its key', async () => {
  stubHost({
    '/api/v1/history': json(historyPage([])),
    '/api/v1/library/tv/babylon-5': json({ detail: 'not found' }, 404),
  })

  renderApp(<HistoryPage onSearch={vi.fn()} search={narrowed} />)

  expect(await screen.findByText('A title no longer in the library')).toBeInTheDocument()
  expect(screen.queryByText(/babylon-5/)).toBeNull()
})
