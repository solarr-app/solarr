import type { RequestCandidate } from '../../api/reads'
import { DiscoveryCard } from './discovery-card'
import { candidateKey } from './use-discovery-feed'

/** Two columns on a phone; beyond it as many as fit the room beside the inspector. */
export const posterGridClass = [
  'grid list-none grid-cols-2 gap-x-3 gap-y-5 p-0',
  // Three beside the inspector on a small desktop.
  'sm:grid-cols-3',
  // A little over the smallest card, which cannot hold a year, a media type and a rating.
  '@xl:grid-cols-[repeat(auto-fill,minmax(calc(var(--spacing-poster-card-sm)+1rem),1fr))] @xl:gap-x-4',
  '@5xl:grid-cols-[repeat(auto-fill,minmax(var(--spacing-poster-card-md),1fr))]',
].join(' ')

/** What a grid of titles needs of the page around it. */
export type CandidateChoice = {
  /** The title being inspected, by its key. */
  selectedKey: string | null
  onSelect: (candidate: RequestCandidate) => void
}

/** Titles as posters, in the order they came. */
export function CandidateGrid({
  candidates,
  onSelect,
  selectedKey,
  testId,
}: Readonly<CandidateChoice & { candidates: readonly RequestCandidate[]; testId: string }>) {
  return (
    <ul className={posterGridClass} data-testid={testId}>
      {candidates.map((candidate) => {
        const key = candidateKey(candidate)
        return (
          <li className="min-w-0" key={key}>
            <DiscoveryCard
              candidate={candidate}
              isSelected={key === selectedKey}
              onSelect={onSelect}
            />
          </li>
        )
      })}
    </ul>
  )
}

/**
 * Whether the library holds the whole of a title. One season that arrived does
 * not count, whoever asked for it.
 */
export function isAvailable(candidate: Pick<RequestCandidate, 'holding'>): boolean {
  return candidate.holding?.status === 'available'
}
