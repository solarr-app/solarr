/**
 * The host's change feed, as one subscription for the whole application.
 *
 * Without this the UI is only as fresh as the last thing the reader did: a
 * queue page mounted and then watched shows the queue as it was when it opened.
 * Polling narrows that window but never closes it, and closing it per page
 * would mean a stream opened and torn down on every navigation, losing exactly
 * the notices that arrive while a person is moving between screens.
 *
 * What arrives is never a row — see ADR-0037. Each notice names a scope in this
 * client's own query-key vocabulary, so the only thing this module does with it
 * is invalidate that key: the page then refetches through the same read it
 * already knows how to ask for, and the host stays the one account of every
 * document. A notice this client does not recognise is ignored rather than
 * guessed at, which is what lets the host grow a scope without breaking a
 * browser that is still running the old bundle.
 *
 * The endpoint is the generated client's, not a string written here: the SSE
 * operation comes from the same OpenAPI document every other read does, so a
 * moved route is a compile error rather than a silently dead stream.
 */

import { useQueryClient, type QueryClient } from '@tanstack/react-query'
import { useEffect, useState } from 'react'

import { hostBaseUrl } from './deployment'
import { readChangeFeed } from './generated/sdk.gen'
import type { ChangeEventResponse } from './generated/types.gen'
import { activityKey } from './activity'
import {
  libraryResolveBatchKey,
  libraryResolveKey,
  requestsEnabledKey,
  sessionKey,
} from './queries'
import { trackedRequestsKey } from './request-jobs'

/**
 * What the reader is told about the stream itself.
 *
 * `connecting` is deliberately not shown: it is also the state of a healthy
 * stream that has simply had nothing to say yet, and a badge that appears
 * before it means anything trains people to ignore it.
 */
export type LiveStatus = 'connecting' | 'live' | 'reconnecting'

/**
 * How long notices are collected before the invalidations are issued.
 *
 * One import fans out to five scopes, and a sweep fans out to as many as it
 * touched. Coalescing turns that into one refetch per affected read instead of
 * one per notice, which is the difference between a page that updates and a
 * page that thrashes.
 */
export const CHANGE_DEBOUNCE_MS = 250

/**
 * How long to wait before reopening a stream the host ended cleanly.
 *
 * A *failed* connection is the generated client's own business — it retries
 * with exponential backoff. This covers the other case: a host that closed the
 * response, on a restart or through a proxy that caps request duration.
 */
export const CHANGE_REOPEN_MS = 3_000

/** The query key one notice invalidates, or null when this client cannot place it. */
export function changeQueryKey(notice: ChangeEventResponse): readonly unknown[] | null {
  switch (notice.scope) {
    case 'target':
      // Both halves or neither: a target notice missing one of them addresses
      // nothing, and invalidating every target instead would be a refetch of
      // every detail page the reader has ever opened.
      return notice.owner === null || notice.key === null
        ? null
        : ['target', notice.owner, notice.key]
    case 'activity':
      // A nudge: the recent-activity read moved past this reader's cursor,
      // and asking it again is how the events arrive.
      return ['activity']
    case 'requests':
      // Only the switch itself and the session are always readable; other
      // request queries mount and fetch once enabled, and must not fire 403s
      // while off.
      return requestsEnabledKey
    case 'calendar':
    case 'history':
    case 'media-kinds':
    case 'library':
    case 'queue':
      // The prefix, not the exact key: these reads are keyed by their filters
      // too, and every cached variant of them is equally stale.
      return [notice.scope]
    default:
      return null
  }
}

/** The keys a scope's notice reaches besides its own. */
const alsoStale: Partial<Record<string, readonly (readonly unknown[])[]>> = {
  activity: [['search-operations'], ['requests'], libraryResolveBatchKey],
  library: [['requests'], libraryResolveKey],
  queue: [['requests'], libraryResolveBatchKey],
  target: [libraryResolveBatchKey],
  // Every other read that leaves out a kind switched off. The host publishes
  // this one scope for a switch, so the list is kept here alone.
  'media-kinds': [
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
    libraryResolveKey,
    // Switching on can add a quality profile, and the first time a metadata source.
    ['quality-profiles'],
    ['providers', 'metadata-provider'],
  ],
  // Switching requests or updating host-wide default allowances changes session
  // state, request defaults, and inherited allowances displayed in Users.
  requests: [sessionKey, ['requests', 'defaults'], ['users']],
}

/**
 * Every key one notice invalidates.
 *
 * A search starting or ending is published as activity, and the pages that
 * report on searches read them under a key of their own. Without the second
 * key they learn of a finish only from a poll. A media kind switching likewise
 * changes reads that no other scope names.
 */
export function changeQueryKeys(notice: ChangeEventResponse): readonly (readonly unknown[])[] {
  const queryKey = changeQueryKey(notice)
  if (queryKey === null) return []
  return [queryKey, ...(alsoStale[notice.scope] ?? [])]
}

/**
 * Read one streamed value as a notice, or reject it.
 *
 * The generated types describe the stream's payload as `unknown` — an SSE data
 * field is a string on the wire — so the shape is checked here rather than
 * asserted. A malformed notice is dropped: the alternative is an invalidation
 * of a key assembled out of `undefined`.
 */
export function toChangeNotice(value: unknown): ChangeEventResponse | null {
  if (typeof value !== 'object' || value === null) return null
  const record = value as Record<string, unknown>
  if (typeof record.seq !== 'number' || typeof record.scope !== 'string') return null
  return {
    key: typeof record.key === 'string' ? record.key : null,
    owner: typeof record.owner === 'string' ? record.owner : null,
    scope: record.scope,
    seq: record.seq,
  }
}

/** Every read a reconnect asks again: all but those with their own catch-up or client-only state. */
function caughtUp(query: { queryKey: readonly unknown[] }): boolean {
  const [scope] = query.queryKey
  return scope !== activityKey[0] && scope !== sessionKey[0] && scope !== trackedRequestsKey[0]
}

export type ChangeStreamHooks = {
  signal: AbortSignal
  /** Any byte from the host, keepalive comments included: the stream is alive. */
  onChunk: () => void
  onError: (error: unknown) => void
}

export type OpenChangeStream = (hooks: ChangeStreamHooks) => Promise<AsyncIterable<unknown>>

const openHostStream: OpenChangeStream = async ({ onChunk, onError, signal }) => {
  const { stream } = await readChangeFeed({
    baseUrl: hostBaseUrl(),
    credentials: 'same-origin',
    onSseError: onError,
    onSseEvent: onChunk,
    signal,
  })
  return stream
}

export type ChangeFeedOptions = {
  queryClient: QueryClient
  onStatus?: (status: LiveStatus) => void
  /** Injected by tests. Production uses the generated SSE operation. */
  open?: OpenChangeStream
  debounceMs?: number
  reopenMs?: number
}

function sleep(milliseconds: number, signal: AbortSignal): Promise<void> {
  return new Promise((resolve) => {
    const timer = setTimeout(resolve, milliseconds)
    signal.addEventListener(
      'abort',
      () => {
        clearTimeout(timer)
        resolve()
      },
      { once: true },
    )
  })
}

/**
 * Subscribe to the host's change feed until the returned function is called.
 *
 * Deliberately not a query: there is nothing here to cache, and the thing that
 * arrives is an instruction about the cache rather than an entry in it.
 */
export function startChangeFeed({
  debounceMs = CHANGE_DEBOUNCE_MS,
  onStatus,
  open = openHostStream,
  queryClient,
  reopenMs = CHANGE_REOPEN_MS,
}: ChangeFeedOptions): () => void {
  const controller = new AbortController()
  // Keyed by the serialised key so a burst naming one read twice invalidates it
  // once, while the value keeps the real key react-query has to be handed.
  const pending = new Map<string, readonly unknown[]>()
  let timer: ReturnType<typeof setTimeout> | undefined
  let status: LiveStatus = 'connecting'

  const report = (next: LiveStatus) => {
    if (next === status) return
    const back = status === 'reconnecting' && next === 'live'
    status = next
    onStatus?.(next)
    // Notices sent while the stream was down are gone (ADR-0037), so the
    // reads on screen are asked again once, as a reload would.
    // Invalidating marks the rest stale without fetching them. Background
    // activity catches up from its own cursor, and the session was read again
    // when the stream dropped.
    if (back) void queryClient.invalidateQueries({ predicate: caughtUp })
  }

  const flush = () => {
    timer = undefined
    const keys = [...pending.values()]
    pending.clear()
    for (const queryKey of keys) {
      void queryClient.invalidateQueries({ queryKey })
    }
  }

  const collect = (notice: ChangeEventResponse) => {
    const queryKeys = changeQueryKeys(notice)
    if (queryKeys.length === 0) return
    for (const queryKey of queryKeys) pending.set(JSON.stringify(queryKey), queryKey)
    timer ??= setTimeout(flush, debounceMs)
  }

  // The host ends an open feed when its session is revoked, and refuses the
  // reconnect with 401. Either way the session is the thing to read again: the
  // root gate then signs the reader out instead of leaving the page to wait on
  // a feed that will never come back.
  const checkSession = () => void queryClient.invalidateQueries({ queryKey: sessionKey })

  const run = async () => {
    while (!controller.signal.aborted) {
      try {
        const stream = await open({
          onChunk: () => report('live'),
          onError: () => {
            report('reconnecting')
            checkSession()
          },
          signal: controller.signal,
        })
        for await (const value of stream) {
          report('live')
          const notice = toChangeNotice(value)
          if (notice !== null) collect(notice)
        }
      } catch {
        // The generated client swallows and retries connection failures itself;
        // anything reaching here ended the stream for good.
        report('reconnecting')
      }
      if (controller.signal.aborted) return
      report('reconnecting')
      checkSession()
      await sleep(reopenMs, controller.signal)
    }
  }

  void run()

  return () => {
    controller.abort()
    if (timer !== undefined) clearTimeout(timer)
  }
}

/**
 * One subscription for the authenticated application, mounted by the shell.
 *
 * `enabled` is the caller's, because the shell also renders the sign-in page:
 * a stream opened without a session is a 401 the client would then retry on a
 * backoff, and a reader who has not connected yet has no cache to invalidate.
 */
export function useChangeFeed(enabled = true): LiveStatus {
  const queryClient = useQueryClient()
  const [status, setStatus] = useState<LiveStatus>('connecting')
  useEffect(() => {
    if (!enabled) {
      setStatus('connecting')
      return
    }
    return startChangeFeed({ onStatus: setStatus, queryClient })
  }, [enabled, queryClient])
  return status
}
