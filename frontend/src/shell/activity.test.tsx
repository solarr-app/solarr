import { QueryClient } from '@tanstack/react-query'
import { act, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, expect, test, vi } from 'vite-plus/test'

import { activityKey } from '../api/activity'
import type {
  ActivityEventResponse,
  ActivityResponse,
  QueueRowResponse,
  SearchOperationResponse,
} from '../api/generated/types.gen'
import type { MutableNotice } from '../api/queries'
import { TOAST_MS } from '../ui'
import { expectNoAccessibilityViolations } from '../test/axe'
import { renderApp } from '../test/render'
import { ACTIVITY_BATCH_MS, ActivityCenter } from './activity'

function event(
  id: string,
  kind: ActivityEventResponse['kind'],
  items: string[],
  overrides: Partial<ActivityEventResponse> = {},
): ActivityEventResponse {
  return {
    acquisition: kind === 'searching' ? null : id,
    at: '2026-10-11T12:00:00+00:00',
    id,
    item_summary: items.join(', '),
    items,
    key: 'show',
    kind,
    message: '',
    owner: 'tv',
    title: 'The Show',
    ...overrides,
  }
}

function download(id: string, labels: string[]): QueueRowResponse {
  return {
    download_client: 'qbittorrent',
    import_failures: [],
    files: [],
    format_score: 0,
    id,
    indexer: 'local',
    item_labels: labels,
    item_summary: labels.join(', '),
    items: labels.map((label) => label.toLowerCase()),
    key: 'show',
    matched_formats: [],
    message: '',
    owner: 'tv',
    profile: 'any',
    quality: null,
    query: 'The Show',
    rejections: [],
    release: { protocol: 'torrent', seeders: 1, size: 1, title: `The.Show.${id}` },
    state: 'grabbed',
    target: 'tv/show',
    title: 'The Show',
  }
}

function search(id: string, labels: string[]): SearchOperationResponse {
  return {
    acquisition: null,
    cancel_requested: false,
    category: '',
    created: '2026-10-11T12:00:00Z',
    deadline: '2026-10-11T12:05:00Z',
    ended: null,
    id,
    item_labels: labels,
    item_summary: labels.join(', '),
    items: labels.map((label) => label.toLowerCase()),
    key: 'show',
    late_acquisition: null,
    message: '',
    outcome: 'pending',
    owner: 'tv',
    phase: 'searching',
    reused: false,
    started: '2026-10-11T12:00:01Z',
    state: 'running',
    target: 'tv/show',
    title: 'The Show',
  }
}

/**
 * The host's reads: each activity call answers the next prepared answer, then
 * nothing new. The search operations list without a target answers
 * `searching`, and the queue answers `downloading` to a question for grabbed ones.
 */
function stubHost(
  first: ActivityResponse,
  {
    downloading = [],
    searching = [],
  }: { downloading?: QueueRowResponse[]; searching?: SearchOperationResponse[] } = {},
) {
  const answers: ActivityResponse[] = [first]
  vi.stubGlobal(
    'fetch',
    vi.fn((request: Request) => {
      const url = new URL(request.url)
      if (url.pathname === '/api/v1/search-operations' && !url.searchParams.has('target'))
        return Promise.resolve(Response.json(searching))
      if (url.pathname === '/api/v1/queue' && url.searchParams.getAll('state').join() === 'grabbed')
        return Promise.resolve(
          Response.json({
            items: downloading,
            page: 1,
            page_size: 10,
            pages: 1,
            total: downloading.length,
          }),
        )
      if (url.pathname !== '/api/v1/activity')
        return Promise.resolve(Response.json({ detail: 'no route' }, { status: 404 }))
      const next = answers.shift() ?? { cursor: 'end', events: [], more: false }
      return Promise.resolve(Response.json(next))
    }),
  )
  return { answerNext: (answer: ActivityResponse) => answers.push(answer) }
}

function mount(muted: readonly MutableNotice[] = [], initialPath = '/library') {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const view = renderApp(<ActivityCenter live="live" muted={muted} />, {
    initialPath,
    queryClient,
  })
  /** What the change feed does with an `activity` notice. */
  const nudge = () => act(() => queryClient.invalidateQueries({ queryKey: activityKey }))
  return { ...view, nudge }
}

async function advance(milliseconds: number) {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(milliseconds)
  })
}

afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

const history: ActivityResponse = {
  cursor: '1.0',
  events: [event('old-grab', 'grabbed', ['S01E01']), event('old-fail', 'failed', ['S01E01'])],
  more: false,
}

test('routine events batch into one passing toast; a failure stays until dismissed', async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true })
  const host = stubHost(history)
  const { nudge } = mount()
  await advance(0)
  // What happened before the page opened is history, never a toast.
  await advance(ACTIVITY_BATCH_MS)
  expect(screen.queryByRole('status')).toBeNull()

  host.answerNext({
    cursor: '5.0',
    events: [
      event('g1', 'grabbed', ['S01E01']),
      event('g2', 'grabbed', ['S01E02']),
      event('g3', 'grabbed', ['S01E03']),
      event('s1', 'searching', ['S01E04']),
      event('f1', 'failed', ['S01E05'], { message: 'disk full' }),
    ],
    more: false,
  })
  await nudge()
  await advance(ACTIVITY_BATCH_MS)

  // One live region per batch: three grabs are one notice, a search none.
  const notices = screen.getAllByRole('status')
  expect(notices.map((notice) => notice.textContent)).toEqual([
    '3 releases grabbed for The Show',
    // The reason stays on the Downloads row: a toast says what and where.
    'Download failed: The Show S01E05',
  ])
  expect(screen.getAllByRole('link', { name: 'Open Downloads' })[0]).toHaveAttribute(
    'href',
    '/queue?page=1&target=tv%2Fshow',
  )
  // A failure opens the failed filter: Downloads' default view leaves out a
  // failure grabbed again since, and the link must not land empty.
  expect(screen.getByRole('link', { name: 'Open download' })).toHaveAttribute(
    'href',
    '/queue?page=1&state=failed&target=tv%2Fshow',
  )

  await advance(TOAST_MS * 3)
  expect(screen.getAllByRole('status').map((notice) => notice.textContent)).toEqual([
    'Download failed: The Show S01E05',
  ])
  act(() => screen.getByRole('button', { name: 'Dismiss' }).click())
  expect(screen.queryByRole('status')).toBeNull()
})

test('muted notices and notices Downloads already shows are not toasted; failures still are', async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true })
  const news: ActivityResponse = {
    cursor: '3.0',
    events: [
      event('g1', 'grabbed', ['S01E01']),
      event('i1', 'imported', ['S01E01']),
      event('f1', 'failed', ['S01E02']),
    ],
    more: false,
  }
  const host = stubHost(history)
  const muted = mount(['grabbed'])
  await advance(0)
  host.answerNext(news)
  await muted.nudge()
  await advance(ACTIVITY_BATCH_MS)

  expect(screen.getAllByRole('status').map((notice) => notice.textContent)).toEqual([
    'Imported The Show S01E01',
    'Download failed: The Show S01E02',
  ])
  expect(screen.getByRole('link', { name: 'Open The Show' })).toHaveAttribute(
    'href',
    expect.stringMatching(/^\/library\/tv\/show(\?|$)/),
  )
  muted.unmount()

  const onDownloads = stubHost(history)
  const quiet = mount([], '/queue')
  await advance(0)
  onDownloads.answerNext(news)
  await quiet.nudge()
  await advance(ACTIVITY_BATCH_MS)

  expect(screen.getAllByRole('status').map((notice) => notice.textContent)).toEqual([
    'Download failed: The Show S01E02',
  ])
})

test('the indicator says what is in progress and opens it by keyboard', async () => {
  stubHost(history, {
    // The host shortens a season pack to its heading.
    downloading: [
      download('7', ['S01E02']),
      { ...download('8', ['S02E01', 'S02E02']), item_summary: 'Season 2' },
    ],
    searching: [search('s1', ['S01E04'])],
  })
  const user = userEvent.setup()
  const { container } = mount()

  const trigger = await screen.findByRole('button', { name: 'Activity, 3 in progress' })
  await user.tab()
  expect(trigger).toHaveFocus()
  await user.keyboard('{Enter}')

  const panel = await screen.findByRole('dialog', { name: 'Activity' })
  expect(within(panel).getByRole('link', { name: 'The Show S01E04' })).toHaveAttribute(
    'href',
    expect.stringMatching(/^\/library\/tv\/show(\?|$)/),
  )
  // Only what is in progress: past grabs and failures are Downloads' and History's.
  expect(
    within(panel)
      .getAllByRole('listitem')
      .map((item) => item.textContent),
  ).toEqual([
    'Searching for The Show S01E04',
    'Downloading The Show S01E02',
    'Downloading The Show Season 2',
  ])
  expect(within(panel).queryByText('The Show S01E01')).toBeNull()
  await expectNoAccessibilityViolations(container.ownerDocument.body)

  await user.tab()
  expect(within(panel).getByRole('link', { name: 'The Show S01E04' })).toHaveFocus()
  await user.keyboard('{Escape}')
  expect(screen.queryByRole('dialog')).toBeNull()
  await waitFor(() => expect(trigger).toHaveFocus())
})

test('pressing the indicator again closes the open list', async () => {
  stubHost(history)
  const user = userEvent.setup()
  mount()

  const trigger = await screen.findByRole('button', { name: 'Activity' })
  await user.click(trigger)
  await screen.findByRole('dialog', { name: 'Activity' })
  // Focus moves from the panel to the trigger first; that must not close it
  // early, or the press would open it again.
  await user.click(trigger)

  await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
})

test('past three failures, one summary leads to the failed downloads; Dismiss all clears', async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true })
  const host = stubHost(history)
  const { nudge } = mount()
  await advance(0)
  host.answerNext({
    cursor: '9.0',
    events: [
      event('g1', 'grabbed', ['S01E01']),
      ...['a', 'b', 'c', 'd'].map((key) =>
        event(`f-${key}`, 'failed', ['S01E01'], { key, title: `Show ${key.toUpperCase()}` }),
      ),
    ],
    more: false,
  })
  await nudge()
  await advance(ACTIVITY_BATCH_MS)

  // Four persistent failures would cover the page: they are one toast.
  expect(screen.getAllByRole('status').map((notice) => notice.textContent)).toEqual([
    'Grabbed The Show S01E01',
    '4 downloads failed',
  ])
  expect(screen.getByRole('link', { name: 'Open failed downloads' })).toHaveAttribute(
    'href',
    '/queue?page=1&state=failed',
  )

  act(() => screen.getByRole('button', { name: 'Dismiss all' }).click())
  expect(screen.queryByRole('status')).toBeNull()
  expect(screen.queryByRole('button', { name: 'Dismiss all' })).toBeNull()
})

test('a download removed since is still news, named as such and linked nowhere', async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true })
  const host = stubHost(history)
  const { nudge } = mount()
  await advance(0)
  host.answerNext({
    cursor: '2.0',
    events: [
      event('gone', 'failed', [], {
        acquisition: null,
        key: null,
        message: 'unpack error',
        owner: null,
        title: '',
      }),
    ],
    more: false,
  })
  await nudge()
  await advance(ACTIVITY_BATCH_MS)

  const [notice] = screen.getAllByRole('status')
  expect(notice).toHaveTextContent('Download failed: a download removed since')
  expect(notice).not.toHaveTextContent('unpack error')
  expect(screen.queryByRole('link')).toBeNull()
})

test('a search names its items as one list inside one translated sentence', async () => {
  stubHost(history, { searching: [search('s1', ['S01E04', 'S01E05'])] })
  const user = userEvent.setup()
  mount()
  await user.click(await screen.findByRole('button', { name: 'Activity, 1 in progress' }))

  const panel = await screen.findByRole('dialog', { name: 'Activity' })
  const link = within(panel).getByRole('link', { name: 'The Show S01E04, S01E05' })
  expect(link.parentElement).toHaveTextContent('Searching for The Show S01E04, S01E05')
})

test('a tab hidden while news arrives catches up from its cursor when shown', async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true })
  const asked: (string | null)[] = []
  const answers: ActivityResponse[] = [history]
  vi.stubGlobal(
    'fetch',
    vi.fn((request: Request) => {
      const url = new URL(request.url)
      if (url.pathname !== '/api/v1/activity')
        return Promise.resolve(Response.json({ detail: 'no route' }, { status: 404 }))
      asked.push(url.searchParams.get('since'))
      return Promise.resolve(
        Response.json(answers.shift() ?? { cursor: '2.0', events: [], more: false }),
      )
    }),
  )
  const visibility = vi.spyOn(document, 'visibilityState', 'get')
  try {
    mount()
    await advance(0)
    visibility.mockReturnValue('hidden')
    act(() => void document.dispatchEvent(new Event('visibilitychange', { bubbles: true })))
    // Meanwhile a live stream's nudge was missed (or came while hidden).
    answers.push({
      cursor: '2.0',
      events: [event('i1', 'imported', ['S01E01'])],
      more: false,
    })
    await advance(ACTIVITY_BATCH_MS)
    expect(asked).toEqual([null])

    visibility.mockReturnValue('visible')
    act(() => void document.dispatchEvent(new Event('visibilitychange', { bubbles: true })))
    await advance(ACTIVITY_BATCH_MS)

    expect(asked).toEqual([null, '1.0'])
    expect(screen.getByRole('status')).toHaveTextContent('Imported The Show S01E01')
  } finally {
    visibility.mockRestore()
  }
})
