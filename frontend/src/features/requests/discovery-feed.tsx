import { useEffect, useRef } from 'react'

import type { DiscoveryFeed, RequestCandidate } from '../../api/reads'
import type { MessageKey } from '../../i18n/catalog'
import { useI18n } from '../../i18n/i18n-context'
import { Button, EmptyState, ErrorState, PendingSkeleton } from '../../ui'
import { CandidateGrid, type CandidateChoice, isAvailable, posterGridClass } from './candidate-grid'
import { loadFailure, requestKindSwitchLabel } from './request-status'
import { useDiscoveryFeed } from './use-discovery-feed'
import { useOperatorOverlay } from './use-operator-overlay'

const EMPTY_CANDIDATES: readonly RequestCandidate[] = []

export const feedLabelKeys: Readonly<Record<DiscoveryFeed, MessageKey>> = {
  popular: 'requests.feed.popular',
  top_rated: 'requests.feed.top_rated',
  trending: 'requests.feed.trending',
  upcoming: 'requests.feed.upcoming',
}

export type DiscoveryFeedListProps = CandidateChoice & {
  feed: DiscoveryFeed
  hideAvailable: boolean
  kinds: readonly string[]
  onShowAvailable: () => void
  scope?: string
}

/** One feed as a grid of posters that grows page by page. */
export function DiscoveryFeedList({
  feed,
  hideAvailable,
  kinds: selectedKinds,
  onSelect,
  onShowAvailable,
  scope,
  selectedKey,
}: Readonly<DiscoveryFeedListProps>) {
  const { formatList, t } = useI18n()
  const read = useDiscoveryFeed(selectedKinds, feed, scope)
  const end = useRef<HTMLParagraphElement>(null)
  const more = useRef<HTMLDivElement>(null)
  const { hasMore, isLoadingMore, items, loadMore, moreError } = read
  const operatorTargets = useOperatorOverlay(items ?? EMPTY_CANDIDATES)
  const shown =
    items === undefined
      ? []
      : hideAvailable
        ? items.filter((candidate) => !isAvailable(candidate))
        : items

  // Load the next page before the reader reaches the foot; a failed load waits
  // for Retry, and an all-hidden page waits for "Show available" or the button.
  const watching = hasMore && !isLoadingMore && moreError === null && shown.length > 0
  const loadMoreRef = useRef(loadMore)
  loadMoreRef.current = loadMore
  useEffect(() => {
    const target = more.current
    if (!watching || target === null || typeof IntersectionObserver === 'undefined') return
    const observer = new IntersectionObserver(
      (entries) => {
        if (entries.some((entry) => entry.isIntersecting)) loadMoreRef.current()
      },
      { root: scrollParent(target), rootMargin: '0px 0px 800px 0px' },
    )
    observer.observe(target)
    return () => observer.disconnect()
  }, [watching])

  // The button that loaded the last page is gone with it.
  const pressed = useRef(false)
  useEffect(() => {
    if (!pressed.current || isLoadingMore) return
    pressed.current = false
    if (!hasMore && document.activeElement === document.body) {
      end.current?.focus({ preventScroll: true })
    }
  }, [hasMore, isLoadingMore])

  if (items === undefined) {
    return read.error === null ? (
      <PendingSkeleton
        gridClassName={posterGridClass}
        shape="posters"
        subject={t('requests.feed.pending')}
      />
    ) : (
      <ErrorState description={loadFailure(t, read.error)} onRetry={read.retry} />
    )
  }

  const kinds = (names: readonly string[]) =>
    formatList(names.map((name) => requestKindSwitchLabel(t, name)))
  const { unavailableKinds, unsupportedKinds } = read
  // With nothing at all to browse, the prompt below says it.
  const isSearchOnly =
    items.length === 0 && unsupportedKinds.length > 0 && unavailableKinds.length === 0

  return (
    <div className="grid gap-5">
      {unavailableKinds.length === 0 ? null : (
        <div
          className="flex flex-wrap items-center justify-between gap-x-3 gap-y-2 rounded-md border border-status-attention/25 bg-status-attention-surface px-3 py-2"
          role="status"
        >
          <p className="text-body text-fg">
            {t('requests.feed.unavailable', { kinds: kinds(unavailableKinds) })}
          </p>
          <Button isPending={read.isRetrying} onPress={read.retry}>
            {t('state.error.retry')}
          </Button>
        </div>
      )}

      {shown.length > 0 ? (
        <CandidateGrid
          candidates={shown}
          onSelect={onSelect}
          operatorTargets={operatorTargets}
          selectedKey={selectedKey}
          testId="discovery-grid"
        />
      ) : isSearchOnly ? (
        <EmptyState
          description={t('requests.feed.searchOnly.detail')}
          title={t('requests.feed.searchOnly')}
        />
      ) : items.length > 0 ? (
        <EmptyState
          action={<Button onPress={onShowAvailable}>{t('requests.feed.showAvailable')}</Button>}
          title={t('requests.feed.allHidden')}
        />
      ) : unavailableKinds.length > 0 ? null : (
        <EmptyState title={t('requests.feed.empty')} />
      )}

      {isSearchOnly || unsupportedKinds.length === 0 ? null : (
        <p className="text-center text-body-sm text-fg-muted">
          {t('requests.feed.unsupported', { kinds: kinds(unsupportedKinds) })}
        </p>
      )}

      {moreError !== null ? (
        <ErrorState description={loadFailure(t, moreError)} onRetry={read.retry} />
      ) : hasMore || isLoadingMore ? (
        <div className="grid justify-items-center" ref={more}>
          <Button
            className="min-w-40"
            isPending={isLoadingMore}
            onPress={() => {
              pressed.current = true
              loadMore()
            }}
          >
            {t('requests.feed.loadMore')}
          </Button>
        </div>
      ) : items.length === 0 ? null : (
        <p
          className="justify-self-center text-body-sm text-fg-muted outline-none"
          ref={end}
          tabIndex={-1}
        >
          {t('requests.feed.end')}
        </p>
      )}
    </div>
  )
}

function scrollParent(element: HTMLElement): HTMLElement | null {
  for (let parent = element.parentElement; parent !== null; parent = parent.parentElement) {
    if (/(auto|scroll)/u.test(getComputedStyle(parent).overflowY)) return parent
  }
  return null
}
