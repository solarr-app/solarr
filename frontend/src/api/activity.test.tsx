import { focusManager, QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { act, renderHook } from '@testing-library/react'
import type { ReactNode } from 'react'
import { afterEach, beforeEach, expect, test, vi } from 'vite-plus/test'

import {
  ACTIVITY_POLL_MS,
  activityKey,
  CATCH_UP_PAGES,
  createActivityTracker,
  useActivity,
  type ActivityEvent,
} from './activity'
import type { ActivityEventResponse, ActivityResponse } from './generated/types.gen'
import type { LiveStatus } from './live'

function event(id: string, kind: ActivityEventResponse['kind'] = 'grabbed'): ActivityEventResponse {
  return {
    acquisition: kind === 'searching' ? null : '7',
    at: '2026-10-11T12:00:00+00:00',
    id,
    item_summary: 'S01E01',
    items: ['S01E01'],
    key: 'show',
    kind,
    message: '',
    owner: 'tv',
    title: 'The Show',
  }
}

function answer(cursor: string, events: ActivityEventResponse[] = [], more = false) {
  return { cursor, events, more } satisfies ActivityResponse
}

test('the first answer is history: listed, never announced; later answers are news', async () => {
  const asked: (string | undefined)[] = []
  const answers = [answer('1.0', [event('old')]), answer('2.0', [event('new')])]
  const fresh: string[][] = []
  const tracker = createActivityTracker({
    fetch: (since) => {
      asked.push(since)
      return Promise.resolve(answers.shift() ?? answer('2.0'))
    },
    onFresh: (events) => fresh.push(events.map((one) => one.id)),
  })

  const first = await tracker.sync()
  const second = await tracker.sync()

  expect(asked).toEqual([undefined, '1.0'])
  expect(first.recent.map((one) => one.id)).toEqual(['old'])
  expect(fresh).toEqual([['new']])
  // Newest first in the list.
  expect(second.recent.map((one) => one.id)).toEqual(['new', 'old'])
})

test('a nudge during a read waits and asks from the cursor that read answered', async () => {
  const asked: (string | undefined)[] = []
  let release: (() => void) | undefined
  const fresh: ActivityEvent[] = []
  const tracker = createActivityTracker({
    fetch: (since) => {
      asked.push(since)
      if (since === undefined) return Promise.resolve(answer('1.0'))
      if (since === '1.0')
        return new Promise((resolve) => {
          release = () => resolve(answer('2.0', [event('a')]))
        })
      // A second read from the same cursor would answer `a` again.
      return Promise.resolve(answer('2.0'))
    },
    onFresh: (events) => fresh.push(...events),
  })
  await tracker.sync()

  const one = tracker.sync()
  const two = tracker.sync()
  await Promise.resolve()
  release?.()
  await Promise.all([one, two])

  expect(asked).toEqual([undefined, '1.0', '2.0'])
  expect(fresh.map((one) => one.id)).toEqual(['a'])
})

test('an answer cut at its limit is followed until caught up', async () => {
  const answers = [
    answer('1.0'),
    answer('2.0', [event('a')], true),
    answer('3.0', [event('b')], true),
    answer('4.0', [event('c')]),
  ]
  const fresh: string[] = []
  const tracker = createActivityTracker({
    fetch: () => Promise.resolve(answers.shift() ?? answer('4.0')),
    onFresh: (events) => fresh.push(...events.map((one) => one.id)),
  })
  await tracker.sync()

  await tracker.sync()

  expect(fresh).toEqual(['a', 'b', 'c'])
  expect(answers).toEqual([])
})

test('a reader still behind after the last catch-up page asks to read again', async () => {
  let behind = 0
  let pages = 0
  const tracker = createActivityTracker({
    fetch: () => {
      pages += 1
      return Promise.resolve(answer(`${pages}.0`, [event(`e${pages}`)], pages > 1))
    },
    onBehind: () => (behind += 1),
    onFresh: () => undefined,
  })
  await tracker.sync()
  expect(behind).toBe(0)

  await tracker.sync()

  expect(pages).toBe(1 + CATCH_UP_PAGES)
  expect(behind).toBe(1)
})

test('the recent list is newest first and leaves finished searches out', async () => {
  const at = (time: string) => ({ at: `2026-10-11T${time}+00:00` })
  const answers = [
    answer('1.0', [{ ...event('grab'), ...at('12:00:00') }]),
    // A failure answered later, but recorded before the grab; a search that
    // is over is not recent activity (it showed as in progress while it ran).
    answer('2.1', [
      { ...event('fail', 'failed'), ...at('11:59:00') },
      { ...event('search', 'searching'), ...at('12:01:00') },
    ]),
  ]
  const tracker = createActivityTracker({
    fetch: () => Promise.resolve(answers.shift() ?? answer('2.1')),
    onFresh: () => undefined,
  })
  await tracker.sync()

  const { recent } = await tracker.sync()

  expect(recent.map((one) => one.id)).toEqual(['grab', 'fail'])
})

// -- the hook: pushed, polled, paused, caught up ----------------------------

function stubHost() {
  const asked: (string | null)[] = []
  vi.stubGlobal(
    'fetch',
    vi.fn((request: Request) => {
      const url = new URL(request.url)
      if (url.pathname !== '/api/v1/activity')
        return Promise.resolve(Response.json({ detail: 'no route' }, { status: 404 }))
      asked.push(url.searchParams.get('since'))
      return Promise.resolve(Response.json(answer('1.0')))
    }),
  )
  return asked
}

function mount(live: LiveStatus) {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const wrapper = ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
  )
  const view = renderHook(
    ({ status }: { status: LiveStatus }) =>
      useActivity({ enabled: true, live: status, onFresh: () => undefined }),
    { initialProps: { status: live }, wrapper },
  )
  return { queryClient, view }
}

async function advance(milliseconds: number) {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(milliseconds)
  })
}

beforeEach(() => {
  vi.useFakeTimers()
})

afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllGlobals()
  focusManager.setFocused(undefined)
})

test('while the stream is down the read is polled, and not while the tab is hidden', async () => {
  const asked = stubHost()
  mount('reconnecting')
  await advance(0)
  expect(asked).toEqual([null])

  await advance(ACTIVITY_POLL_MS)
  expect(asked).toEqual([null, '1.0'])

  act(() => focusManager.setFocused(false))
  await advance(ACTIVITY_POLL_MS * 3)
  expect(asked).toHaveLength(2)

  // Visible again: it catches up at once and resumes polling.
  act(() => focusManager.setFocused(true))
  await advance(0)
  expect(asked).toHaveLength(3)
})

test('a live stream is not polled: its nudge asks, and a reconnect catches up', async () => {
  const asked = stubHost()
  const { queryClient, view } = mount('live')
  await advance(0)

  await advance(ACTIVITY_POLL_MS * 3)
  expect(asked).toEqual([null])

  // The change feed's `activity` notice invalidates this key.
  await act(() => queryClient.invalidateQueries({ queryKey: activityKey }))
  expect(asked).toEqual([null, '1.0'])

  view.rerender({ status: 'reconnecting' })
  view.rerender({ status: 'live' })
  await advance(0)
  expect(asked).toEqual([null, '1.0', '1.0'])
})
