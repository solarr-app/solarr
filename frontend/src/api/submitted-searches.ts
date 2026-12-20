/**
 * The automatic searches this client asked for, by operation id.
 *
 * A view tells a search's outcome from history by having watched it run. One
 * that finishes before the view's first fresh read was never seen running, yet
 * the person who pressed Search is owed its outcome. What was
 * submitted is therefore its own fact, held beside the query cache rather than
 * derived from it: a read can replace a cached row, but not this.
 */

import { useQueryClient, type QueryClient } from '@tanstack/react-query'
import { useSyncExternalStore } from 'react'

type Ledger = { ids: ReadonlySet<string>; listeners: Set<() => void> }

const ledgers = new WeakMap<QueryClient, Ledger>()

function ledgerOf(queryClient: QueryClient): Ledger {
  let ledger = ledgers.get(queryClient)
  if (ledger === undefined) {
    ledger = { ids: new Set(), listeners: new Set() }
    ledgers.set(queryClient, ledger)
  }
  return ledger
}

export function recordSubmittedSearch(queryClient: QueryClient, id: string): void {
  const ledger = ledgerOf(queryClient)
  if (ledger.ids.has(id)) return
  ledger.ids = new Set(ledger.ids).add(id)
  for (const listener of ledger.listeners) listener()
}

/** Every search submitted so far; a new set whenever one is added. */
export function useSubmittedSearches(): ReadonlySet<string> {
  const ledger = ledgerOf(useQueryClient())
  return useSyncExternalStore(
    (listener) => {
      ledger.listeners.add(listener)
      return () => ledger.listeners.delete(listener)
    },
    () => ledger.ids,
  )
}
