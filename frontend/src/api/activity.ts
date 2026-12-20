/**
 * What the host is doing in the background, for every page.
 *
 * The host keeps a recent-activity read with a cursor. This module is the one
 * reader of it: it starts from the cursor the first answer gives ("now"), then
 * asks only for what came after. The change feed's `activity` notice is a
 * nudge to ask again (ADR-0037 amendment, ADR-0063); while the stream is not
 * live, the read is polled instead, and only while the tab is visible. Either
 * way the events arrive through this one read, so a reader on a stream and a
 * reader behind a buffering proxy see the same thing, none missed and none
 * twice, and a reconnect catches up from the cursor.
 *
 * Asking is serialised: a nudge that lands while a read is in flight waits for
 * it and then asks from the cursor that read answered. Two reads from one
 * cursor would announce the same events twice.
 */

import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useRef, useState } from 'react'

import { hostBaseUrl } from './deployment'
import { readActivity } from './generated/sdk.gen'
import type { ActivityEventResponse, ActivityResponse } from './generated/types.gen'
import { installHostErrors } from './host-error'
import type { LiveStatus } from './live'

export const activityKey = ['activity'] as const

/** How often the read is asked while the stream is not live. */
export const ACTIVITY_POLL_MS = 12_000

/** How many recent events the activity list keeps. */
export const RECENT_ACTIVITY = 30

/** Catch-up pages one read may follow before it waits for the next nudge. */
export const CATCH_UP_PAGES = 10

export type ActivityKind = ActivityEventResponse['kind']

export type ActivityEvent = {
  id: string
  kind: ActivityKind
  at: Date
  /** The title's page; null once the title is gone from the library. */
  target: { owner: string; key: string } | null
  title: string
  /** The items as a notice names them; empty when it is the whole title. */
  itemSummary: string
  acquisition: string | null
  message: string
}

export type ActivitySnapshot = {
  /** Newest first; grabs, imports and failures only. */
  recent: readonly ActivityEvent[]
}

export type FetchActivity = (since: string | undefined) => Promise<ActivityResponse>

function toEvent(event: ActivityEventResponse): ActivityEvent {
  return {
    acquisition: event.acquisition,
    at: new Date(event.at),
    id: event.id,
    itemSummary: event.item_summary,
    kind: event.kind,
    message: event.message,
    target:
      event.owner === null || event.key === null ? null : { key: event.key, owner: event.owner },
    title: event.title,
  }
}

const fetchHostActivity: FetchActivity = async (since) => {
  installHostErrors()
  const result = await readActivity({
    baseUrl: hostBaseUrl(),
    credentials: 'same-origin',
    query: since === undefined ? {} : { since },
    throwOnError: true,
  })
  return result.data
}

/**
 * The reader's cursor and what it has seen, outside React.
 *
 * `onFresh` hears only events that happened after the first answer: the first
 * answer fills the recent list but is history, and history is never news.
 */
export function createActivityTracker({
  fetch = fetchHostActivity,
  onBehind,
  onFresh,
}: {
  fetch?: FetchActivity
  onFresh: (events: readonly ActivityEvent[]) => void
  /** Still `more` after the last catch-up page: ask again soon. */
  onBehind?: () => void
}): { sync: () => Promise<ActivitySnapshot> } {
  let cursor: string | undefined
  let recent: readonly ActivityEvent[] = []
  let queue: Promise<unknown> = Promise.resolve()

  const read = async (): Promise<ActivitySnapshot> => {
    const first = cursor === undefined
    for (let page = 0; page < CATCH_UP_PAGES; page += 1) {
      const answer = await fetch(cursor)
      const seen = new Set(recent.map((event) => event.id))
      const fresh = answer.events.map(toEvent).filter((event) => !seen.has(event.id))
      cursor = answer.cursor
      // A search shows as in progress while it runs; once done it is not news.
      // Routine sweeps would otherwise bury every grab and import.
      const happened = fresh.filter((event) => event.kind !== 'searching')
      // Newest first. A page interleaves both sources in the host's (at, id)
      // order, but a later page can hold an older search; the stable sort by
      // time keeps answer order (newest answered first) among equal instants.
      recent = [...happened.toReversed(), ...recent]
        .toSorted((left, right) => right.at.getTime() - left.at.getTime())
        .slice(0, RECENT_ACTIVITY)
      if (!first && fresh.length > 0) onFresh(fresh)
      if (!answer.more) return { recent }
    }
    onBehind?.()
    return { recent }
  }

  return {
    sync: () => {
      const next = queue.then(read)
      queue = next.catch(() => undefined)
      return next
    },
  }
}

/**
 * The background activity, read once per application and kept current.
 *
 * `live` decides how: pushed nudges while the stream is live, a poll every
 * {@link ACTIVITY_POLL_MS} otherwise (never in a hidden tab), and a catch-up
 * read when the stream comes back.
 */
export function useActivity({
  enabled,
  live,
  onFresh,
}: {
  enabled: boolean
  live: LiveStatus
  onFresh: (events: readonly ActivityEvent[]) => void
}): ActivitySnapshot | undefined {
  const queryClient = useQueryClient()
  const listener = useRef(onFresh)
  useEffect(() => {
    listener.current = onFresh
  }, [onFresh])
  // One cursor per signed-in stretch: a new session starts from "now" again.
  const track = () =>
    createActivityTracker({
      // Still behind after a full catch-up: read again once this one settles.
      onBehind: () =>
        void setTimeout(() => void queryClient.invalidateQueries({ queryKey: activityKey }), 0),
      onFresh: (events) => listener.current(events),
    })
  const [tracker, setTracker] = useState(track)
  const [trackedFor, setTrackedFor] = useState(enabled)
  if (trackedFor !== enabled) {
    setTrackedFor(enabled)
    setTracker(track())
  }
  const query = useQuery({
    enabled,
    queryFn: tracker.sync,
    queryKey: activityKey,
    refetchInterval: live === 'live' ? false : ACTIVITY_POLL_MS,
    refetchIntervalInBackground: false,
    refetchOnWindowFocus: true,
    staleTime: 0,
  })
  const previous = useRef(live)
  useEffect(() => {
    // Notices sent while the stream was down are gone; the cursor is not.
    if (enabled && live === 'live' && previous.current === 'reconnecting') {
      void queryClient.invalidateQueries({ queryKey: activityKey })
    }
    previous.current = live
  }, [enabled, live, queryClient])
  return enabled ? query.data : undefined
}
