import { useQueryClient } from '@tanstack/react-query'
import { type RefObject, useCallback, useEffect, useRef } from 'react'

import { requestableBackdropUrl } from '../../api/artwork'
import { requestableTitleQuery } from '../../api/queries'
import type { RequestCandidate } from '../../api/reads'
import { candidateKey } from './use-discovery-feed'

/** How long the cards must rest on the screen before their titles are read. */
const REST_MS = 400
/** How long a pointer stays on a card before it is taken to mean it. */
const DWELL_MS = 80
/** Titles read ahead at once: each can cost its source a few calls. */
const AT_ONCE = 2
/** A title read this recently is not read ahead again; opening it still asks. */
const FRESH_MS = 5 * 60_000

type Reader = {
  /** Reads one title now, with its art: a reader is about to open it. */
  now: (candidate: RequestCandidate) => void
  dwell: (candidate: RequestCandidate) => void
  leave: () => void
}

/**
 * Reads what the inspector shows before a card is pressed: of the cards the
 * reader has stopped at, two at a time, and at once of the one pointed at,
 * focused or touched. What scrolls by is not read, and the first title that
 * fails ends the reading ahead, so that a source in trouble is left alone.
 */
export function useTitlePrefetch(
  list: RefObject<HTMLElement | null>,
  candidates: readonly RequestCandidate[],
): Reader {
  const queryClient = useQueryClient()
  const latest = useRef(candidates)
  useEffect(() => {
    latest.current = candidates
  })
  const hasFailed = useRef(false)
  const dwelling = useRef<ReturnType<typeof setTimeout>>(undefined)
  useEffect(() => () => clearTimeout(dwelling.current), [])

  const read = useCallback(
    async (candidate: RequestCandidate) => {
      const query = requestableTitleQuery(candidate.kind, candidate.namespace, candidate.value)
      await queryClient.prefetchQuery({ ...query, staleTime: FRESH_MS })
      if (queryClient.getQueryState(query.queryKey)?.status === 'error') hasFailed.current = true
    },
    [queryClient],
  )

  const count = candidates.length
  useEffect(() => {
    const element = list.current
    if (element === null || typeof IntersectionObserver === 'undefined') return
    const inView = new Set<Element>()
    const asked = new Set<string>()
    let resting: ReturnType<typeof setTimeout> | undefined
    let isResting = false
    let running = 0
    const pump = () => {
      while (isResting && running < AT_ONCE && !hasFailed.current && !document.hidden) {
        const cards = [...element.children]
        const next = cards.findIndex((card, index) => {
          const candidate = latest.current[index]
          return inView.has(card) && candidate !== undefined && !asked.has(candidateKey(candidate))
        })
        const candidate = latest.current[next]
        if (candidate === undefined) return
        asked.add(candidateKey(candidate))
        running += 1
        void read(candidate).finally(() => {
          running -= 1
          pump()
        })
      }
    }
    const observer = new IntersectionObserver(
      (entries) => {
        for (const { isIntersecting, target } of entries) {
          if (isIntersecting) inView.add(target)
          else inView.delete(target)
        }
        isResting = false
        clearTimeout(resting)
        resting = setTimeout(() => {
          isResting = true
          pump()
        }, REST_MS)
      },
      { threshold: 0.25 },
    )
    for (const card of element.children) observer.observe(card)
    return () => {
      isResting = false
      clearTimeout(resting)
      observer.disconnect()
    }
  }, [count, list, read])

  const now = (candidate: RequestCandidate) => {
    clearTimeout(dwelling.current)
    if (hasFailed.current) return
    void read(candidate)
    if (candidate.hasBackdrop) {
      new Image().src = requestableBackdropUrl(candidate.kind, candidate.namespace, candidate.value)
    }
  }
  return {
    dwell: (candidate) => {
      clearTimeout(dwelling.current)
      dwelling.current = setTimeout(() => now(candidate), DWELL_MS)
    },
    leave: () => clearTimeout(dwelling.current),
    now,
  }
}
