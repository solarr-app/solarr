import { QueryClient } from '@tanstack/react-query'
import { afterEach, beforeEach, expect, test, vi } from 'vite-plus/test'

import {
  changeQueryKey,
  changeQueryKeys,
  startChangeFeed,
  toChangeNotice,
  type LiveStatus,
  type OpenChangeStream,
} from './live'

/**
 * The change feed is the only thing in the client that acts on the cache
 * without a reader asking it to, so what it does with a notice has to be exact:
 * the right key, once per burst, and nothing at all for a notice it cannot
 * place. A wrong key here is a page that silently stops updating.
 */

/** A stream the test pushes notices into, standing in for the host's. */
function fakeStream() {
  const queue: unknown[] = []
  let wake: (() => void) | undefined
  let ended = false
  return {
    end() {
      ended = true
      wake?.()
    },
    push(value: unknown) {
      queue.push(value)
      wake?.()
    },
    async *[Symbol.asyncIterator]() {
      while (!ended) {
        while (queue.length > 0) yield queue.shift()
        if (ended) return
        await new Promise<void>((resolve) => {
          wake = resolve
        })
      }
    },
  }
}

function harness() {
  const stream = fakeStream()
  const statuses: LiveStatus[] = []
  const queryClient = new QueryClient()
  const invalidate = vi.spyOn(queryClient, 'invalidateQueries').mockReturnValue(Promise.resolve())
  let hooks: Parameters<OpenChangeStream>[0] | undefined
  const open: OpenChangeStream = (given) => {
    hooks = given
    return Promise.resolve(stream)
  }
  const stop = startChangeFeed({
    onStatus: (status) => statuses.push(status),
    open,
    queryClient,
    reopenMs: 10_000,
  })
  return {
    hooks: () => hooks,
    invalidate,
    statuses,
    stop,
    stream,
  }
}

/** Let the subscription's own promises settle without advancing the clock. */
async function settle() {
  for (let index = 0; index < 5; index += 1) await Promise.resolve()
}

beforeEach(() => {
  vi.useFakeTimers()
})

afterEach(() => {
  vi.useRealTimers()
  vi.restoreAllMocks()
})

test('every scope the host publishes maps to the key that read is cached under', () => {
  const notice = (scope: string, owner: string | null = null, key: string | null = null) => ({
    key,
    owner,
    scope,
    seq: 1,
  })

  expect(changeQueryKey(notice('queue'))).toEqual(['queue'])
  expect(changeQueryKey(notice('history'))).toEqual(['history'])
  expect(changeQueryKey(notice('library'))).toEqual(['library'])
  expect(changeQueryKey(notice('calendar'))).toEqual(['calendar'])
  expect(changeQueryKey(notice('activity'))).toEqual(['activity'])
  expect(changeQueryKey(notice('target', 'movie', 'arrival'))).toEqual([
    'target',
    'movie',
    'arrival',
  ])
})

test('a media kind switching asks again for every read that depends on kinds', () => {
  const switched = { key: null, owner: null, scope: 'media-kinds', seq: 1 }

  expect(changeQueryKeys(switched)).toEqual([
    ['media-kinds'],
    ['library'],
    ['calendar'],
    ['history'],
    ['activity'],
    ['search-operations'],
    ['wanted'],
    ['blocklist'],
    ['naming'],
    ['metadata-search'],
    ['requests'],
    ['users'],
    ['library-resolve'],
    ['quality-profiles'],
    ['providers', 'metadata-provider'],
  ])
})

test('activity, queue, and target notices invalidate library-resolve batch while library keeps library-resolve', () => {
  const notice = (scope: string, owner: string | null = null, key: string | null = null) => ({
    key,
    owner,
    scope,
    seq: 1,
  })

  expect(changeQueryKeys(notice('activity'))).toContainEqual(['library-resolve', 'batch'])
  expect(changeQueryKeys(notice('activity'))).not.toContainEqual(['library-resolve'])
  expect(changeQueryKeys(notice('library'))).toContainEqual(['library-resolve'])
  expect(changeQueryKeys(notice('queue'))).toContainEqual(['library-resolve', 'batch'])
  expect(changeQueryKeys(notice('queue'))).not.toContainEqual(['library-resolve'])
  expect(changeQueryKeys(notice('target', 'movie', 'arrival'))).toEqual([
    ['target', 'movie', 'arrival'],
    ['library-resolve', 'batch'],
  ])
  expect(changeQueryKeys(notice('target', 'movie', null))).toEqual([])
})

test('requests switching asks again for the switch, defaults, users and the session', () => {
  expect(changeQueryKeys({ key: null, owner: null, scope: 'requests', seq: 2 })).toEqual([
    ['requests', 'enabled'],
    ['session'],
    ['requests', 'defaults'],
    ['users'],
  ])
})

test('a notice this client cannot place invalidates nothing', () => {
  // A host that grows a scope must not make an older bundle clear its cache.
  expect(changeQueryKey({ key: null, owner: null, scope: 'plugins', seq: 1 })).toBeNull()
  // The host still publishes the overview scope; no read in this client uses it.
  expect(changeQueryKey({ key: null, owner: null, scope: 'overview', seq: 1 })).toBeNull()
  // A target notice missing a half addresses nothing at all.
  expect(changeQueryKey({ key: null, owner: 'movie', scope: 'target', seq: 1 })).toBeNull()
  expect(toChangeNotice({ scope: 'queue' })).toBeNull()
  expect(toChangeNotice('queue')).toBeNull()
  expect(toChangeNotice(null)).toBeNull()
})

test('a burst is coalesced into one invalidation per read', async () => {
  const live = harness()
  // What one import publishes: five notices, three of them naming the same two
  // reads. A page that refetched once per notice would thrash.
  live.stream.push({ key: null, owner: null, scope: 'queue', seq: 1 })
  live.stream.push({ key: null, owner: null, scope: 'history', seq: 2 })
  live.stream.push({ key: null, owner: null, scope: 'queue', seq: 3 })
  live.stream.push({ key: 'arrival', owner: 'movie', scope: 'target', seq: 4 })
  live.stream.push({ key: 'arrival', owner: 'movie', scope: 'target', seq: 5 })
  await settle()

  expect(live.invalidate).not.toHaveBeenCalled()

  await vi.advanceTimersByTimeAsync(250)

  expect(live.invalidate.mock.calls.map(([call]) => call?.queryKey)).toEqual([
    ['queue'],
    ['requests'],
    ['library-resolve', 'batch'],
    ['history'],
    ['target', 'movie', 'arrival'],
  ])
  live.stop()
})

test('a search starting or ending also refreshes the pages that report on it', async () => {
  const live = harness()
  live.stream.push({ key: null, owner: null, scope: 'activity', seq: 1 })
  live.stream.push({ key: null, owner: null, scope: 'activity', seq: 2 })
  await settle()
  await vi.advanceTimersByTimeAsync(250)

  expect(live.invalidate.mock.calls.map(([call]) => call?.queryKey)).toEqual([
    ['activity'],
    ['search-operations'],
    ['requests'],
    ['library-resolve', 'batch'],
  ])
  live.stop()
})

test('the stream reports itself live on any byte and reconnecting on an error', async () => {
  const live = harness()
  await settle()

  // A keepalive comment carries no notice but proves the host is still there.
  live.hooks()?.onChunk()
  expect(live.statuses).toEqual(['live'])

  live.hooks()?.onError(new Error('network'))
  expect(live.statuses).toEqual(['live', 'reconnecting'])
  live.stop()
})

test('stopping the subscription abandons a burst that has not been applied', async () => {
  const live = harness()
  live.stream.push({ key: null, owner: null, scope: 'library', seq: 1 })
  await settle()
  live.stop()
  await vi.advanceTimersByTimeAsync(1_000)

  expect(live.invalidate).not.toHaveBeenCalled()
  expect(live.hooks()?.signal.aborted).toBe(true)
})

test('a feed the host ends, or refuses to reopen, sends the session to be read again', async () => {
  // The host closes an open feed when its session is revoked and answers the
  // reconnect with 401; the session read is what turns that into a sign-out.
  const live = harness()
  await settle()
  expect(live.invalidate).not.toHaveBeenCalled()

  live.stream.end()
  await settle()
  expect(live.invalidate.mock.calls.map(([call]) => call?.queryKey)).toEqual([['session']])

  live.hooks()?.onError(new Error('401'))
  expect(live.invalidate.mock.calls.map(([call]) => call?.queryKey)).toEqual([
    ['session'],
    ['session'],
  ])
  live.stop()
})

test('a reconnect asks the reads on screen again, once, but not a first connect', async () => {
  // Notices sent while the stream was down are gone: a page left
  // open over the gap would otherwise keep what it read before it.
  const live = harness()
  await settle()
  live.hooks()?.onChunk()
  expect(live.invalidate).not.toHaveBeenCalled()

  live.hooks()?.onError(new Error('network'))
  live.invalidate.mockClear()
  live.hooks()?.onChunk()
  live.hooks()?.onChunk()

  expect(live.invalidate).toHaveBeenCalledTimes(1)
  const [options] = live.invalidate.mock.calls[0] ?? []
  const asked = (queryKey: readonly unknown[]) =>
    options?.predicate?.({ queryKey } as unknown as Parameters<
      NonNullable<NonNullable<typeof options>['predicate']>
    >[0])
  expect(options?.queryKey).toBeUndefined()
  expect(asked(['queue', { page: 1 }])).toBe(true)
  expect(asked(['target', 'tv', 'show'])).toBe(true)
  // These catch up on their own: activity from its cursor, the session when
  // the stream dropped, and request-jobs hold client-only tab notices.
  expect(asked(['activity'])).toBe(false)
  expect(asked(['session'])).toBe(false)
  expect(asked(['request-jobs'])).toBe(false)
  live.stop()
})
