import { QueryClient } from '@tanstack/react-query'
import { act, fireEvent, screen } from '@testing-library/react'
import { afterEach, expect, test, vi } from 'vite-plus/test'
import { useEffect, useState } from 'react'

import { useStartSearchOperation } from '../api/mutations'
import { toSearchOperation, type SearchOperation } from '../api/reads'
import { recordSubmittedSearch } from '../api/submitted-searches'
import { renderApp } from '../test/render'
import { SEARCH_OUTCOME_VISIBLE_MS, SearchOperationStatus } from './search-operation-status'

/**
 * The panel reports work in progress. It shows active operations and
 * ones this view watched finish, for a bounded time, and never resurrects
 * history on arrival.
 */

function operation(id: string, extra: Readonly<Record<string, unknown>> = {}): SearchOperation {
  return toSearchOperation({
    acquisition: null,
    cancel_requested: false,
    category: '',
    created: `2026-09-25T10:00:0${id.length % 10}Z`,
    deadline: '2026-09-25T10:05:00Z',
    ended: null,
    id,
    items: ['item:v1:W1sidHZkYiIsIjcwNzI2Il0sWyJlcGlzb2RlIiwiMXgxIl1d'],
    item_labels: ['S01E01'],
    item_summary: 'S01E01',
    key: 'series:v1:W1sidHZkYiIsIjcwNzI2Il1d',
    late_acquisition: null,
    message: '',
    outcome: 'pending',
    owner: 'tv',
    phase: 'searching',
    reused: false,
    started: '2026-09-25T10:00:01Z',
    state: 'running',
    target: 'tv/series:v1:W1sidHZkYiIsIjcwNzI2Il1d',
    title: 'Babylon 5',
    ...extra,
  })
}

function finished(id: string, outcome: string, extra: Readonly<Record<string, unknown>> = {}) {
  return operation(id, {
    ended: '2026-09-25T10:01:00Z',
    outcome,
    phase: outcome,
    state: outcome === 'started' ? 'completed' : 'failed',
    ...extra,
  })
}

type Read = { operations: readonly SearchOperation[]; isPending?: boolean; error?: unknown }

const control: { read?: (next: Read) => void; mount?: (mounted: boolean) => void } = {}

function Harness({ initial }: Readonly<{ initial: Read }>) {
  const [read, setRead] = useState(initial)
  const [mounted, setMounted] = useState(true)
  useEffect(() => {
    control.read = setRead
    control.mount = setMounted
  }, [])
  return (
    <>
      <button type="button">Before the panel</button>
      {mounted ? (
        <SearchOperationStatus
          error={read.error ?? null}
          isPending={read.isPending ?? false}
          onRetry={() => undefined}
          operations={read.operations}
        />
      ) : null}
      <button type="button">After the panel</button>
    </>
  )
}

async function mount(initial: Read, queryClient?: QueryClient) {
  const view = renderApp(
    <Harness initial={initial} />,
    queryClient === undefined ? {} : { queryClient },
  )
  await screen.findByRole('button', { name: 'After the panel' })
  return view
}

function read(next: Read) {
  act(() => control.read?.(next))
}

async function advance(ms: number) {
  await act(async () => {
    vi.advanceTimersByTime(ms)
  })
}

function panel() {
  return screen.queryByRole('region', { name: 'Automatic search status' })
}

afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

test('a finished success leaves after 4 s and a failure after 10 s', async () => {
  await mount({ operations: [operation('win'), operation('lose')] })
  vi.useFakeTimers()
  read({ operations: [finished('win', 'started'), finished('lose', 'failed')] })

  expect(screen.getByText('Download started')).toBeInTheDocument()
  expect(screen.getByText('Search failed')).toBeInTheDocument()
  await advance(SEARCH_OUTCOME_VISIBLE_MS.success - 1)
  expect(screen.getByText('Download started')).toBeInTheDocument()
  await advance(1)
  expect(screen.queryByText('Download started')).not.toBeInTheDocument()
  expect(screen.getByText('Search failed')).toBeInTheDocument()
  await advance(SEARCH_OUTCOME_VISIBLE_MS.failure - SEARCH_OUTCOME_VISIBLE_MS.success - 1)
  expect(screen.getByText('Search failed')).toBeInTheDocument()
  await advance(1)
  expect(screen.queryByText('Search failed')).not.toBeInTheDocument()
  // Nothing active or lingering: the panel takes no space at all.
  expect(panel()).not.toBeInTheDocument()
})

function announcer() {
  return screen.getByTestId('search-operation-announcer')
}

test('the outcome is announced through the polite live region and keeps its links', async () => {
  await mount({ operations: [operation('grab')] })
  const region = announcer()
  expect(region).toHaveAttribute('aria-live', 'polite')
  expect(region).toHaveTextContent('Babylon 5 — S01E01: Searching')
  read({ operations: [finished('grab', 'started', { acquisition: 'acq-1' })] })

  // The same live region that held the running row now holds its outcome.
  expect(announcer()).toBe(region)
  expect(region).toHaveTextContent('Babylon 5 — S01E01: Download started')
  expect(screen.getByRole('link', { name: 'Open the download' })).toBeVisible()
})

test('Dismiss removes a finished row and focus moves to the next row, then beside the panel', async () => {
  await mount({ operations: [operation('first'), operation('second-one')] })
  read({ operations: [finished('first', 'failed'), finished('second-one', 'no_result')] })

  const rows = screen.getAllByRole('listitem')
  expect(rows).toHaveLength(2)
  const [top, bottom] = rows
  const dismissTop = screen.getAllByRole('button', { name: /^Dismiss Babylon 5 — S01E01/ })[0]
  expect(dismissTop).toBeDefined()
  act(() => dismissTop?.focus())
  fireEvent.click(dismissTop!)
  expect(top).not.toBeInTheDocument()
  expect(document.activeElement).toBe(bottom)

  const dismissBottom = screen.getByRole('button', { name: /^Dismiss/ })
  act(() => dismissBottom.focus())
  fireEvent.click(dismissBottom)
  expect(panel()).not.toBeInTheDocument()
  // Never <body>: the nearest control beside the vanished panel.
  expect(document.activeElement).toBe(screen.getByRole('button', { name: 'After the panel' }))
})

test('hover or focus holds a finished row until the reader leaves it', async () => {
  await mount({ operations: [operation('held')] })
  vi.useFakeTimers()
  read({ operations: [finished('held', 'started')] })
  const row = screen.getByRole('listitem')

  fireEvent.mouseEnter(row)
  await advance(SEARCH_OUTCOME_VISIBLE_MS.failure * 2)
  expect(row).toBeInTheDocument()
  const dismiss = screen.getByRole('button', { name: /^Dismiss/ })
  act(() => dismiss.focus())
  fireEvent.mouseLeave(row)
  await advance(SEARCH_OUTCOME_VISIBLE_MS.failure * 2)
  expect(row).toBeInTheDocument()

  act(() => screen.getByRole('button', { name: 'After the panel' }).focus())
  await advance(SEARCH_OUTCOME_VISIBLE_MS.success - 1)
  expect(row).toBeInTheDocument()
  await advance(1)
  expect(row).not.toBeInTheDocument()
})

test('finished operations present on arrival are never shown', async () => {
  await mount({ operations: [finished('old', 'failed')] })
  expect(panel()).not.toBeInTheDocument()
  expect(screen.queryByText('Search failed')).not.toBeInTheDocument()
})

test('a cached active row that finished before the first fresh read is history', async () => {
  await mount({ isPending: true, operations: [operation('cached')] })
  // Last-known state is shown honestly, but is no evidence of this view.
  expect(screen.getByText('Last known status')).toBeInTheDocument()
  read({ operations: [finished('cached', 'started')] })
  expect(panel()).not.toBeInTheDocument()
})

test('a search submitted here that finishes before the first fresh read is shown', async () => {
  const queryClient = new QueryClient()
  await mount({ isPending: true, operations: [] }, queryClient)
  act(() => recordSubmittedSearch(queryClient, 'mine'))
  read({ operations: [finished('mine', 'failed'), finished('old', 'started')] })
  expect(screen.getByText('Search failed')).toBeInTheDocument()
  // The one beside it was nobody's here: still history.
  expect(screen.queryByText('Download started')).not.toBeInTheDocument()

  // Arriving again later, it is history too.
  act(() => control.mount?.(false))
  act(() => control.mount?.(true))
  expect(panel()).not.toBeInTheDocument()
})

function StartSearch() {
  const start = useStartSearchOperation()
  return (
    <button
      type="button"
      onClick={() => start.mutate({ items: ['one'], key: 'babylon-5', owner: 'tv' })}
    >
      {start.isSuccess ? 'Search accepted' : 'Start a search'}
    </button>
  )
}

test('pressing Search is what makes an already finished search reportable', async () => {
  const accepted = {
    acquisition: null,
    cancel_requested: false,
    category: '',
    created: '2026-09-25T10:00:00Z',
    deadline: '2026-09-25T10:05:00Z',
    ended: null,
    id: 'pressed',
    item_labels: ['S01E01'],
    item_summary: 'S01E01',
    items: ['one'],
    key: 'babylon-5',
    late_acquisition: null,
    message: '',
    outcome: 'pending',
    owner: 'tv',
    phase: 'queued',
    reused: false,
    started: null,
    state: 'queued',
    target: 'tv/babylon-5',
    title: 'Babylon 5',
  }
  vi.stubGlobal(
    'fetch',
    vi.fn(async () => Response.json(accepted, { status: 202 })),
  )
  renderApp(
    <>
      <StartSearch />
      <Harness initial={{ isPending: true, operations: [] }} />
    </>,
  )
  fireEvent.click(await screen.findByRole('button', { name: 'Start a search' }))
  await screen.findByRole('button', { name: 'Search accepted' })

  read({ operations: [finished('pressed', 'failed'), finished('old', 'started')] })
  expect(screen.getByText('Search failed')).toBeInTheDocument()
  expect(screen.queryByText('Download started')).not.toBeInTheDocument()
})

test('a start answered after the read that saw it finish is still shown', async () => {
  const queryClient = new QueryClient()
  await mount({ isPending: true, operations: [] }, queryClient)
  read({ operations: [finished('mine', 'failed')] })
  expect(panel()).not.toBeInTheDocument()
  act(() => recordSubmittedSearch(queryClient, 'mine'))
  expect(screen.getByText('Search failed')).toBeInTheDocument()
})

test('an outcome watched before navigating away does not return on remount', async () => {
  await mount({ operations: [operation('watched')] })
  read({ operations: [finished('watched', 'started')] })
  expect(screen.getByText('Download started')).toBeInTheDocument()
  act(() => control.mount?.(false))
  read({ isPending: true, operations: [finished('watched', 'started')] })
  act(() => control.mount?.(true))
  read({ operations: [finished('watched', 'started')] })
  expect(panel()).not.toBeInTheDocument()
})

test('a failed refresh is not a new arrival: the next finish is still reported', async () => {
  await mount({ operations: [] })
  read({ error: new Error('host unavailable'), operations: [] })
  read({ operations: [finished('meanwhile', 'no_result')] })
  expect(screen.getByText('No matching download started')).toBeInTheDocument()
})

test('a search that finished before its first poll is reported and announced', async () => {
  await mount({ operations: [] })
  // The live region exists before any row, so the new panel is spoken.
  const region = announcer()
  expect(panel()).not.toBeInTheDocument()
  read({ operations: [finished('instant', 'started')] })
  expect(screen.getByText('Download started')).toBeInTheDocument()
  expect(announcer()).toBe(region)
  expect(region).toHaveTextContent('Babylon 5 — S01E01: Download started')
})

test('finishing while Cancel has focus hands focus to Dismiss, not <body>', async () => {
  await mount({ operations: [operation('focused')] })
  act(() => screen.getByRole('button', { name: 'Cancel search' }).focus())
  read({ operations: [finished('focused', 'cancelled')] })
  expect(document.activeElement).toBe(screen.getByRole('button', { name: /^Dismiss/ }))
})

test('with nothing to report, reading and failed status take no panel', async () => {
  await mount({ isPending: true, operations: [] })
  expect(panel()).not.toBeInTheDocument()
  // Announced to assistive technology without drawing a box.
  expect(screen.getByRole('status')).toHaveTextContent('Reading automatic search status…')
  expect(screen.getByRole('status')).toHaveClass('sr-only')

  read({ error: new Error('host unavailable'), operations: [] })
  expect(panel()).not.toBeInTheDocument()
  expect(screen.queryByRole('alert')).not.toBeInTheDocument()
  expect(screen.getByRole('status')).toHaveTextContent('Automatic search status unavailable')
  expect(screen.getByRole('button', { name: 'Try again' })).toBeEnabled()

  // A live operation keeps the full, honest stale-state panel.
  read({ error: new Error('host unavailable'), operations: [operation('live')] })
  expect(panel()).toBeInTheDocument()
  expect(screen.getByRole('alert')).toHaveTextContent('could not confirm')
  expect(screen.getByText('Last known status')).toBeInTheDocument()
})

test('an operation is named by its title and items, never by its keys', async () => {
  const items = [
    'item:v1:W1sidHZkYiIsIjcwNzI2Il0sWyJlcGlzb2RlIiwiMXgxIl1d',
    'item:v1:W1sidHZkYiIsIjcwNzI2Il0sWyJlcGlzb2RlIiwiMXg5Il1d',
  ]
  await mount({
    operations: [
      operation('season', { item_summary: 'Season 1', items }),
      operation('film', { item_summary: '', title: 'Blade Runner' }),
      // Searched for before its title left the library.
      operation('gone', { item_labels: [], item_summary: '', title: null }),
    ],
  })
  expect(announcer()).toHaveTextContent('Babylon 5 — Season 1: Searching')
  expect(announcer()).toHaveTextContent('Blade Runner: Searching')
  expect(announcer()).toHaveTextContent('A title no longer in the library: Searching')
})

test('a title’s many searches show the ones at work, and count the line behind them', async () => {
  const queued = Array.from({ length: 34 }, (_, index) =>
    operation(`queued-${index}`, {
      created: `2026-09-25T10:00:${String(10 + index).padStart(2, '0')}Z`,
      item_summary: `Season ${index + 1}`,
      state: 'queued',
    }),
  )
  await mount({ operations: [operation('running', { item_summary: 'Season 35' }), ...queued] })

  expect(screen.getAllByRole('listitem')).toHaveLength(4)
  expect(screen.getAllByText('Babylon 5 — Season 35')).not.toHaveLength(0)
  // Next in line are the ones asked for first.
  expect(screen.getAllByText('Babylon 5 — Season 1')).not.toHaveLength(0)
  expect(screen.getByText('31 more searches are waiting.')).toBeInTheDocument()
  // Two more finish while someone is on that row: it keeps its place.
  const next = screen.getAllByRole('button', { name: 'Cancel search' }).at(-1)
  act(() => next?.focus())
  read({
    operations: [
      operation('running', { item_summary: 'Season 35' }),
      ...queued.map((row, index) =>
        index > 29
          ? operation(row.id, { created: row.created, item_summary: row.itemSummary })
          : row,
      ),
    ],
  })
  expect(next).toHaveFocus()
  // Only what is moving has a bar.
  expect(screen.getAllByRole('progressbar')).toHaveLength(5)
})
