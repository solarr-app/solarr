import { act, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, expect, test, vi } from 'vite-plus/test'

import type { AcquisitionSearch, BlocklistSearch } from '../routing/state'
import { expectNoAccessibilityViolations } from '../test/axe'
import { renderApp, sessionFor } from '../test/render'
import { TOAST_MS } from '../ui'
import { BlocklistPage } from './blocklist-page'
import { HistoryPage } from './history-page'
import { QueuePage } from './queue-page'

/**
 * Blocking a release and recovering from it (ADR-0046).
 *
 * Each journey asserts the exact request the client sends, because the whole
 * point of the dialog is which of block, removal, deletion and search a person
 * chose: removal and deletion start unchecked every time, deletion is only
 * reachable with removal, and the two confirming actions differ only by
 * `search`. Outcomes are the host's per-acquisition answers, including the
 * ones that went wrong.
 */

type Handler = (request: Request, url: URL) => Response | Promise<Response>

function stubHost(handlers: Readonly<Record<string, Handler>>): { requests: Request[] } {
  const requests: Request[] = []
  vi.stubGlobal(
    'fetch',
    vi.fn((request: Request) => {
      requests.push(request.clone())
      const url = new URL(request.url)
      const handler = handlers[`${request.method} ${url.pathname}`] ?? handlers[url.pathname]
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

function sent(requests: readonly Request[], method: string, path: string): Request[] {
  return requests.filter(
    (request) => request.method === method && new URL(request.url).pathname === path,
  )
}

const acquisitionSearch: AcquisitionSearch = { page: 1, state: undefined, target: undefined }
const blocklistSearch: BlocklistSearch = { page: 1, target: undefined }
const RELEASE = 'Babylon.5.S01E01.1080p.WEB-DL-GRP'
const OTHER_RELEASE = 'Babylon.5.S01E02.720p.HDTV-GRP'

function page(rows: readonly unknown[]) {
  return { items: rows, page: 1, page_size: 50, pages: 1, total: rows.length }
}

function queueRow(extra: Readonly<Record<string, unknown>> = {}) {
  return {
    download_client: 'client',
    import_failures: [],
    files: [],
    id: 'acq-1',
    indexer: 'controlled',
    items: ['item:v1:W1sidHZkYiIsIjcwNzI2Il0sWyJlcGlzb2RlIiwiMXgxIl1d'],
    key: 'series:v1:W1sidHZkYiIsIjcwNzI2Il1d',
    message: 'transfer started',
    owner: 'tv',
    quality: 'webdl-1080p',
    rejections: [],
    release: { protocol: 'torrent', seeders: 12, size: 8_000_000_000, title: RELEASE },
    state: 'grabbed',
    target: 'tv/series:v1:W1sidHZkYiIsIjcwNzI2Il1d',
    title: 'Babylon 5',
    ...extra,
  }
}

function entry(extra: Readonly<Record<string, unknown>> = {}) {
  return {
    acquisition: 'acq-1',
    created: '2026-09-25T10:00:00Z',
    id: '7',
    indexer: 'sonarr:indexer:23',
    indexer_name: 'Controlled indexer',
    info_hash: null,
    item_labels: ['S01E01'],
    item_summary: 'S01E01',
    items: ['item:v1:W1sidHZkYiIsIjcwNzI2Il0sWyJlcGlzb2RlIiwiMXgxIl1d'],
    key: 'series:v1:W1sidHZkYiIsIjcwNzI2Il1d',
    owner: 'tv',
    protocol: 'torrent',
    quality: 'webdl-1080p',
    reason: 'fake release',
    release_title: RELEASE,
    size: 8_000_000_000,
    target: 'tv/series:v1:W1sidHZkYiIsIjcwNzI2Il1d',
    title: 'Babylon 5',
    ...extra,
  }
}

function outcome(extra: Readonly<Record<string, unknown>> = {}) {
  return {
    acquisition: 'acq-1',
    blocked: true,
    created: true,
    deleted_data: false,
    detached: '',
    left_behind: '',
    entry: entry(),
    error: null,
    removal_error: null,
    removed: false,
    search_error: null,
    search_operation: null,
    ...extra,
  }
}

afterEach(() => {
  vi.unstubAllGlobals()
})

test('by keyboard, the Block dialog opens on Cancel and blocks in the critical tone once removing', async () => {
  // Removal makes this a destructive confirmation.
  const { requests } = stubHost({
    '/api/v1/queue': json(page([queueRow()])),
  })
  const user = userEvent.setup()
  renderApp(<QueuePage onSearch={vi.fn()} search={acquisitionSearch} />, {
    initialPath: '/queue',
  })

  const trigger = await screen.findByRole('button', { name: 'More actions for Babylon 5' })
  await user.click(trigger)
  await user.click(await screen.findByRole('menuitem', { name: 'Block release' }))
  let dialog = await screen.findByRole('dialog', { name: 'Block 1 release?' })
  // Enter right away blocks nothing.
  await waitFor(() => expect(within(dialog).getByRole('button', { name: 'Cancel' })).toHaveFocus())
  await user.keyboard('{Enter}')
  await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
  expect(sent(requests, 'POST', '/api/v1/blocklist')).toHaveLength(0)

  await user.click(trigger)
  await user.click(await screen.findByRole('menuitem', { name: 'Block release' }))
  dialog = await screen.findByRole('dialog', { name: 'Block 1 release?' })
  const block = within(dialog).getByRole('button', { name: 'Block' })
  expect(block).toHaveClass('bg-accent')
  await user.click(
    within(dialog).getByRole('checkbox', {
      name: 'Also remove from Downloads and cancel the transfer',
    }),
  )
  expect(block).toHaveClass('bg-status-critical')
  expect(block).not.toHaveClass('bg-accent')
  expect(within(dialog).getByRole('button', { name: 'Block and search' })).not.toHaveClass(
    'bg-accent',
  )
})

test('block-only is the default, keeps every destructive choice off and says what it did', async () => {
  const { requests } = stubHost({
    'POST /api/v1/blocklist': json({ blocked: 1, failed: 0, outcomes: [outcome()] }),
    '/api/v1/queue': json(page([queueRow()])),
  })
  const { container } = renderApp(<QueuePage onSearch={vi.fn()} search={acquisitionSearch} />, {
    initialPath: '/queue',
  })

  const trigger = await screen.findByRole('button', { name: 'More actions for Babylon 5' })
  await userEvent.click(trigger)
  await userEvent.click(await screen.findByRole('menuitem', { name: 'Block release' }))
  const dialog = await screen.findByRole('dialog', { name: 'Block 1 release?' })
  expect(dialog).toHaveTextContent(RELEASE)
  const remove = within(dialog).getByRole('checkbox', {
    name: 'Also remove from Downloads and cancel the transfer',
  })
  const deleteData = within(dialog).getByRole('checkbox', {
    name: 'Also delete the downloaded data',
  })
  expect(remove).not.toBeChecked()
  expect(deleteData).toBeDisabled()
  await expectNoAccessibilityViolations(container)
  await userEvent.type(within(dialog).getByRole('textbox', { name: 'Reason (optional)' }), 'fake')
  await userEvent.click(within(dialog).getByRole('button', { name: 'Block' }))

  await waitFor(() => expect(sent(requests, 'POST', '/api/v1/blocklist')).toHaveLength(1))
  expect(await sent(requests, 'POST', '/api/v1/blocklist')[0]?.json()).toEqual({
    acquisitions: ['acq-1'],
    delete_data: false,
    reason: 'fake',
    remove: false,
    search: false,
  })
  expect(await screen.findByText('Blocked 1 of 1.')).toBeInTheDocument()
  await waitFor(() => expect(trigger).toHaveFocus())
})

test('block and search with removal and deletion reports each step, including failures', async () => {
  const { requests } = stubHost({
    'POST /api/v1/blocklist': json({
      blocked: 1,
      failed: 1,
      outcomes: [
        outcome({
          deleted_data: true,
          removed: true,
          search_operation: {
            acquisition: null,
            cancel_requested: false,
            category: '',
            created: '2026-09-25T10:00:00Z',
            deadline: '2026-09-25T10:05:00Z',
            ended: null,
            id: 'search-1',
            items: ['item:v1:W1sidHZkYiIsIjcwNzI2Il0sWyJlcGlzb2RlIiwiMXgxIl1d'],
            key: 'series:v1:W1sidHZkYiIsIjcwNzI2Il1d',
            late_acquisition: null,
            message: '',
            outcome: 'pending',
            owner: 'tv',
            phase: 'queued',
            reused: false,
            started: null,
            state: 'queued',
            target: 'tv/series:v1:W1sidHZkYiIsIjcwNzI2Il1d',
          },
        }),
        outcome({
          acquisition: 'acq-2',
          blocked: false,
          created: false,
          entry: null,
          error: 'this download has no release to block',
        }),
      ],
    }),
    '/api/v1/queue': json(
      page([
        queueRow(),
        queueRow({
          id: 'acq-2',
          release: { protocol: 'torrent', seeders: 3, size: 1_000, title: OTHER_RELEASE },
        }),
      ]),
    ),
  })
  renderApp(<QueuePage onSearch={vi.fn()} search={acquisitionSearch} />, {
    initialPath: '/queue',
  })

  await userEvent.click(
    await screen.findByRole('checkbox', { name: 'Select every entry on this page' }),
  )
  await userEvent.click(screen.getByRole('button', { name: 'Block selected' }))
  const dialog = await screen.findByRole('dialog', { name: 'Block 2 releases?' })
  await userEvent.click(
    within(dialog).getByRole('checkbox', {
      name: 'Also remove from Downloads and cancel the transfer',
    }),
  )
  await userEvent.click(
    within(dialog).getByRole('checkbox', { name: 'Also delete the downloaded data' }),
  )
  await userEvent.click(within(dialog).getByRole('button', { name: 'Block and search' }))

  await waitFor(() => expect(sent(requests, 'POST', '/api/v1/blocklist')).toHaveLength(1))
  expect(await sent(requests, 'POST', '/api/v1/blocklist')[0]?.json()).toEqual({
    acquisitions: ['acq-1', 'acq-2'],
    delete_data: true,
    reason: '',
    remove: true,
    search: true,
  })
  const receipt = await screen.findByTestId('block-receipt')
  expect(receipt).toHaveTextContent('Blocked 1 of 2.')
  // Each line names the release it is about, never the acquisition number.
  expect(receipt).toHaveTextContent(`${RELEASE} was removed and its downloaded data deleted.`)
  expect(receipt).toHaveTextContent(`A search started for the items of ${RELEASE}.`)
  expect(receipt).toHaveTextContent(
    `${OTHER_RELEASE} was not blocked: this download has no release to block`,
  )
  expect(receipt).not.toHaveTextContent('acq-')
})

test('reopening the dialog resets choices and Escape sends nothing', async () => {
  const { requests } = stubHost({ '/api/v1/queue': json(page([queueRow()])) })
  renderApp(<QueuePage onSearch={vi.fn()} search={acquisitionSearch} />, {
    initialPath: '/queue',
  })
  const trigger = await screen.findByRole('button', { name: 'More actions for Babylon 5' })

  // Opened from the row's overflow, the dialog returns focus to its trigger.
  trigger.focus()
  await userEvent.keyboard('{Enter}')
  await userEvent.click(await screen.findByRole('menuitem', { name: 'Block release' }))
  const name = 'Also remove from Downloads and cancel the transfer'
  await userEvent.click(within(await screen.findByRole('dialog')).getByRole('checkbox', { name }))
  await userEvent.keyboard('{Escape}')
  await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
  await waitFor(() => expect(trigger).toHaveFocus())

  await userEvent.keyboard('{Enter}')
  await userEvent.click(await screen.findByRole('menuitem', { name: 'Block release' }))
  expect(
    within(await screen.findByRole('dialog')).getByRole('checkbox', { name }),
  ).not.toBeChecked()
  expect(sent(requests, 'POST', '/api/v1/blocklist')).toHaveLength(0)
})

test('history blocks without offering to clear the queue entry', async () => {
  stubHost({
    '/api/v1/history': json(
      page([
        {
          acquisition: 'acq-1',
          items: ['item:v1:W1sidHZkYiIsIjcwNzI2Il0sWyJlcGlzb2RlIiwiMXgxIl1d'],
          key: 'series:v1:W1sidHZkYiIsIjcwNzI2Il1d',
          message: 'transfer started',
          owner: 'tv',
          position: 4,
          quality: 'webdl-1080p',
          recorded: '2026-08-22T13:13:10Z',
          release_title: RELEASE,
          state: 'grabbed',
          target: 'tv/series:v1:W1sidHZkYiIsIjcwNzI2Il1d',
          title: 'Babylon 5',
        },
      ]),
    ),
  })
  renderApp(<HistoryPage onSearch={vi.fn()} search={acquisitionSearch} />, {
    initialPath: '/history',
  })

  // Block is a row action, in the row's overflow.
  await userEvent.click(await screen.findByRole('button', { name: 'More actions for Babylon 5' }))
  await userEvent.click(await screen.findByRole('menuitem', { name: 'Block release' }))
  const dialog = await screen.findByRole('dialog')
  expect(within(dialog).queryByRole('checkbox')).not.toBeInTheDocument()
  expect(within(dialog).getByRole('button', { name: 'Block and search' })).toBeEnabled()
})

test('history stops offering Block once the acquisition record is gone', async () => {
  const live = {
    acquisition: 'acq-1',
    items: ['item:v1:W1sidHZkYiIsIjcwNzI2Il0sWyJlcGlzb2RlIiwiMXgxIl1d'],
    key: 'series:v1:W1sidHZkYiIsIjcwNzI2Il1d',
    message: 'transfer started',
    owner: 'tv',
    position: 4,
    quality: 'webdl-1080p',
    recorded: '2026-08-22T13:13:10Z',
    release_title: RELEASE,
    removed: false,
    state: 'grabbed',
    target: 'tv/series:v1:W1sidHZkYiIsIjcwNzI2Il1d',
    title: 'Babylon 5',
  }
  let removed = false
  const { requests } = stubHost({
    '/api/v1/history': () => Response.json(page([{ ...live, removed }])),
    'POST /api/v1/blocklist': () => {
      removed = true
      return Response.json({
        blocked: 0,
        failed: 1,
        outcomes: [
          outcome({
            blocked: false,
            created: false,
            entry: null,
            error: 'this download is no longer recorded',
          }),
        ],
      })
    },
  })
  renderApp(<HistoryPage onSearch={vi.fn()} search={acquisitionSearch} />, {
    initialPath: '/history',
  })

  await userEvent.click(await screen.findByRole('button', { name: 'More actions for Babylon 5' }))
  await userEvent.click(await screen.findByRole('menuitem', { name: 'Block release' }))
  await userEvent.click(
    within(await screen.findByRole('dialog')).getByRole('button', { name: 'Block' }),
  )

  await waitFor(() => expect(sent(requests, 'POST', '/api/v1/blocklist')).toHaveLength(1))
  // The entry was removed elsewhere meanwhile. The refreshed row says so and
  // offers no action, nor a line about the missing one.
  expect(await screen.findByText('Removed from Downloads')).toBeInTheDocument()
  expect(screen.queryByRole('button', { name: /More actions for/ })).not.toBeInTheDocument()
})

test('the blocklist states identity, reason and date and unblocks what is chosen', async () => {
  const { requests } = stubHost({
    '/api/v1/blocklist': json(page([entry(), entry({ id: '8', release_title: 'Other.GRP' })])),
    'POST /api/v1/blocklist/unblock': json({ missing: ['8'], removed: [entry()] }),
  })
  const { container } = renderApp(<BlocklistPage onSearch={vi.fn()} search={blocklistSearch} />, {
    initialPath: '/blocklist',
  })

  const rows = await screen.findByTestId('blocklist-rows')
  expect(rows).toHaveTextContent(RELEASE)
  expect(rows).toHaveTextContent('fake release')
  expect(rows).toHaveTextContent('Babylon 5')
  expect(rows).toHaveTextContent('Controlled indexer')
  expect(rows).not.toHaveTextContent('sonarr:indexer:23')
  expect(within(rows).getAllByRole('time')[0]).toHaveAttribute('datetime', '2026-09-25T10:00:00Z')
  await expectNoAccessibilityViolations(container)

  await userEvent.click(screen.getByRole('checkbox', { name: 'Select all on this page' }))
  await userEvent.click(screen.getByRole('button', { name: 'Unblock selected' }))
  const dialog = await screen.findByRole('dialog', { name: /Unblock 2 releases\?/ })
  await userEvent.click(within(dialog).getByRole('button', { name: 'Unblock' }))

  await waitFor(() => expect(sent(requests, 'POST', '/api/v1/blocklist/unblock')).toHaveLength(1))
  expect(await sent(requests, 'POST', '/api/v1/blocklist/unblock')[0]?.json()).toEqual({
    ids: ['7', '8'],
  })
  expect(await screen.findByText('1 release unblocked.')).toBeInTheDocument()
  expect(screen.getByText('1 entry was already gone.')).toBeInTheDocument()
})

test('one entry unblocks from its own row and an empty blocklist says how to add one', async () => {
  const { requests } = stubHost({
    '/api/v1/blocklist': json(page([entry()])),
    'POST /api/v1/blocklist/unblock': json({ missing: [], removed: [entry()] }),
  })
  renderApp(<BlocklistPage onSearch={vi.fn()} search={blocklistSearch} />, {
    initialPath: '/blocklist',
  })

  await userEvent.click(await screen.findByRole('button', { name: `Unblock ${RELEASE}` }))
  await userEvent.click(
    within(await screen.findByRole('dialog')).getByRole('button', { name: 'Unblock' }),
  )
  await waitFor(() => expect(sent(requests, 'POST', '/api/v1/blocklist/unblock')).toHaveLength(1))
  expect(await sent(requests, 'POST', '/api/v1/blocklist/unblock')[0]?.json()).toEqual({
    ids: ['7'],
  })

  vi.unstubAllGlobals()
  stubHost({ '/api/v1/blocklist': json(page([])) })
  renderApp(<BlocklistPage onSearch={vi.fn()} search={blocklistSearch} />, {
    initialPath: '/blocklist',
  })
  expect(
    await screen.findByText(
      'No releases are blocked. Block a bad release from Downloads or History.',
    ),
  ).toBeInTheDocument()
})

test('a viewer reads the queue and the blocklist with nothing to act on', async () => {
  stubHost({
    '/api/v1/blocklist': json(page([entry()])),
    '/api/v1/queue': json(page([queueRow()])),
  })
  const queue = renderApp(<QueuePage onSearch={vi.fn()} search={acquisitionSearch} />, {
    initialPath: '/queue',
    session: sessionFor('viewer'),
  })

  expect(await screen.findAllByText('Babylon 5')).not.toHaveLength(0)
  expect(screen.queryByRole('checkbox')).not.toBeInTheDocument()
  expect(screen.queryByRole('button', { name: /More actions|Import/ })).not.toBeInTheDocument()
  queue.unmount()

  renderApp(<BlocklistPage onSearch={vi.fn()} search={blocklistSearch} />, {
    initialPath: '/blocklist',
    session: sessionFor('viewer'),
  })
  expect(await screen.findByTestId('blocklist-rows')).toHaveTextContent(RELEASE)
  expect(screen.queryByRole('checkbox')).not.toBeInTheDocument()
  expect(screen.queryByRole('button', { name: `Unblock ${RELEASE}` })).not.toBeInTheDocument()
  expect(screen.queryByRole('button', { name: 'Unblock selected' })).not.toBeInTheDocument()
})

test('a row cannot be blocked a second time while its first block is answered', async () => {
  let answer: (response: Response) => void = () => {}
  const { requests } = stubHost({
    'POST /api/v1/blocklist': () =>
      new Promise<Response>((resolve) => {
        answer = resolve
      }),
    '/api/v1/queue': json(page([queueRow()])),
  })
  renderApp(<QueuePage onSearch={vi.fn()} search={acquisitionSearch} />, {
    initialPath: '/queue',
  })

  const more = await screen.findByRole('button', { name: 'More actions for Babylon 5' })
  await userEvent.click(more)
  await userEvent.click(await screen.findByRole('menuitem', { name: 'Block release' }))
  await userEvent.click(
    within(await screen.findByRole('dialog')).getByRole('button', { name: 'Block' }),
  )
  await waitFor(() => expect(sent(requests, 'POST', '/api/v1/blocklist')).toHaveLength(1))

  // The overflow opened the dialog and drew no trigger to disable, so the row
  // holds its own actions until the host answers.
  await userEvent.click(more)
  expect(await screen.findByRole('menuitem', { name: 'Block release' })).toHaveAttribute(
    'aria-disabled',
    'true',
  )
  await userEvent.keyboard('{Escape}')
  answer(Response.json({ blocked: 1, failed: 0, outcomes: [outcome()] }))
  expect(await screen.findByText('Blocked 1 of 1.')).toBeInTheDocument()
  expect(sent(requests, 'POST', '/api/v1/blocklist')).toHaveLength(1)
})

test('unblocking the last blocklist row preserves the outcome beside the empty state', async () => {
  let reads = 0
  stubHost({
    '/api/v1/blocklist': () => {
      reads += 1
      return Response.json(page(reads === 1 ? [entry()] : []))
    },
    'POST /api/v1/blocklist/unblock': json({ missing: [], removed: [entry()] }),
  })
  renderApp(<BlocklistPage onSearch={vi.fn()} search={blocklistSearch} />, {
    initialPath: '/blocklist',
  })

  await userEvent.click(await screen.findByRole('button', { name: `Unblock ${RELEASE}` }))
  await userEvent.click(
    within(await screen.findByRole('dialog')).getByRole('button', { name: 'Unblock' }),
  )

  expect(
    await screen.findByText(
      'No releases are blocked. Block a bad release from Downloads or History.',
    ),
  ).toBeInTheDocument()
  expect(screen.getByText('1 release unblocked.')).toBeInTheDocument()
})

test('bulk blocking and removing the last queue row preserves the block receipt', async () => {
  let reads = 0
  stubHost({
    'POST /api/v1/blocklist': json({ blocked: 1, failed: 0, outcomes: [outcome()] }),
    '/api/v1/queue': () => {
      reads += 1
      return Response.json(page(reads === 1 ? [queueRow()] : []))
    },
  })
  renderApp(<QueuePage onSearch={vi.fn()} search={acquisitionSearch} />, {
    initialPath: '/queue',
  })

  await userEvent.click(
    await screen.findByRole('checkbox', { name: 'Select every entry on this page' }),
  )
  await userEvent.click(screen.getByRole('button', { name: 'Block selected' }))
  const dialog = await screen.findByRole('dialog', { name: 'Block 1 release?' })
  await userEvent.click(
    within(dialog).getByRole('checkbox', {
      name: 'Also remove from Downloads and cancel the transfer',
    }),
  )
  await userEvent.click(within(dialog).getByRole('button', { name: 'Block' }))

  expect(await screen.findByText('Nothing is downloading.')).toBeInTheDocument()
  const receipt = screen.getByTestId('block-receipt')
  expect(receipt).toBeVisible()
  expect(receipt).toHaveTextContent('Blocked 1 of 1.')
  expect(receipt.closest('[data-testid="selection-toolbar"]')).toBeNull()
})

test.each([
  ['a clean block passes by itself', null, false],
  ['a block whose search was refused stays to be read', 'no indexer answered', true],
])('%s', async (_, searchError, stays) => {
  stubHost({
    'POST /api/v1/blocklist': json({
      blocked: 1,
      failed: 0,
      outcomes: [outcome({ search_error: searchError })],
    }),
    '/api/v1/queue': json(page([queueRow()])),
  })
  vi.useFakeTimers({ shouldAdvanceTime: true })
  try {
    const user = userEvent.setup({ advanceTimers: (ms) => vi.advanceTimersByTime(ms) })
    renderApp(<QueuePage onSearch={vi.fn()} search={acquisitionSearch} />, {
      initialPath: '/queue',
    })
    await user.click(
      await screen.findByRole('checkbox', { name: 'Select every entry on this page' }),
    )
    await user.click(screen.getByRole('button', { name: 'Block selected' }))
    const dialog = await screen.findByRole('dialog', { name: 'Block 1 release?' })
    await user.click(within(dialog).getByRole('button', { name: 'Block and search' }))
    expect(await screen.findByTestId('block-receipt')).toBeVisible()
    await user.unhover(screen.getByTestId('block-receipt'))
    await act(() => vi.advanceTimersByTimeAsync(TOAST_MS * 2))
    expect(screen.queryByTestId('block-receipt') !== null).toBe(stays)
  } finally {
    vi.useRealTimers()
  }
})

test('unblocking a blocklist row keeps focus on the remaining row instead of document.body', async () => {
  let rows = [entry({ id: '7' }), entry({ id: '8', release_title: OTHER_RELEASE })]
  stubHost({
    'GET /api/v1/blocklist': () => Response.json(page(rows)),
    'POST /api/v1/blocklist/unblock': () => {
      const removed = rows.slice(0, 1)
      rows = rows.slice(1)
      return Response.json({ missing: [], removed })
    },
  })
  renderApp(<BlocklistPage onSearch={vi.fn()} search={blocklistSearch} />, {
    initialPath: '/blocklist',
  })

  await userEvent.click(await screen.findByRole('button', { name: `Unblock ${RELEASE}` }))
  await userEvent.click(await screen.findByRole('button', { name: 'Unblock' }))

  await waitFor(() =>
    expect(screen.queryByRole('button', { name: `Unblock ${RELEASE}` })).not.toBeInTheDocument(),
  )
  await waitFor(() => {
    expect(document.activeElement).not.toBe(document.body)
    expect(screen.getByRole('button', { name: `Unblock ${OTHER_RELEASE}` })).toHaveFocus()
  })
})
