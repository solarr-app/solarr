import { useQueries } from '@tanstack/react-query'
import { useMemo } from 'react'

import { libraryResolveBatchQuery } from '../../api/queries'
import type { LibraryResolveBatchEntry, OperatorTarget } from '../../api/reads'
import { usePermission } from '../../shell/permissions'

const BATCH_SIZE = 50
const EMPTY_OVERLAY: ReadonlyMap<string, OperatorTarget> = new Map()

/** Canonical lookup key matching a candidate to its resolved operator library target. */
export function operatorOverlayKey(kind: string, namespace: string, value: string): string {
  return JSON.stringify([kind, namespace, value])
}

function chunkResolveItems(
  candidates: readonly LibraryResolveBatchEntry[],
): readonly (readonly LibraryResolveBatchEntry[])[] {
  const unique: LibraryResolveBatchEntry[] = []
  const seen = new Set<string>()
  for (const candidate of candidates) {
    const key = operatorOverlayKey(candidate.kind, candidate.namespace, candidate.value)
    if (seen.has(key)) continue
    seen.add(key)
    unique.push({
      kind: candidate.kind,
      namespace: candidate.namespace,
      value: candidate.value,
    })
  }
  const chunks: LibraryResolveBatchEntry[][] = []
  for (let start = 0; start < unique.length; start += BATCH_SIZE) {
    chunks.push(unique.slice(start, start + BATCH_SIZE))
  }
  return chunks
}

/**
 * Live local library status overlays for Discovery cards, search results, and
 * spotlight slides. Deduplicates and chunks into bounded <=50-item batch
 * requests via unconditional `useQueries`; Requesters without `library.read`
 * issue zero requests and receive an empty map.
 */
export function useOperatorOverlay(
  candidates: readonly LibraryResolveBatchEntry[],
): ReadonlyMap<string, OperatorTarget> {
  const canReadLibrary = usePermission('library.read')
  const chunks = useMemo(
    () => (canReadLibrary ? chunkResolveItems(candidates) : []),
    [canReadLibrary, candidates],
  )
  return useQueries({
    combine: (results) => {
      if (!canReadLibrary || results.length === 0) return EMPTY_OVERLAY
      const overlay = new Map<string, OperatorTarget>()
      for (const result of results) {
        if (result.data === undefined) continue
        for (const entry of result.data) {
          overlay.set(operatorOverlayKey(entry.kind, entry.namespace, entry.value), entry)
        }
      }
      return overlay.size === 0 ? EMPTY_OVERLAY : overlay
    },
    queries: canReadLibrary ? chunks.map((chunk) => libraryResolveBatchQuery(chunk)) : [],
  })
}
