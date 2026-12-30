import { useEffect, useRef } from 'react'

import type { DiscoveryFeed } from '../../api/reads'
import type { MessageKey } from '../../i18n/catalog'
import { useI18n } from '../../i18n/i18n-context'
import { Button, EmptyState, ErrorState, PendingSkeleton } from '../../ui'
import { CandidateGrid, type CandidateChoice, isAvailable, posterGridClass } from './candidate-grid'
import { loadFailure, requestKindSwitchLabel } from './request-status'
import { useDiscoveryFeed } from './use-discovery-feed'

export const feedLabelKeys: Readonly<Record<DiscoveryFeed, MessageKey>> = {
  popular: 'requests.feed.popular',
  top_rated: 'requests.feed.top_rated',
  trending: 'requests.feed.trending',
  upcoming: 'requests.feed.upcoming',
}

export type DiscoveryFeedListProps = CandidateChoice & {
  feed: DiscoveryFeed
  hideAvailable: boolean
  kind: string
  onShowAvailable: () => void
}

/** One feed as a grid of posters that grows page by page. */
export function DiscoveryFeedList({
  feed,
  hideAvailable,
  kind,
  onSelect,
  onShowAvailable,
  selectedKey,
}: Readonly<DiscoveryFeedListProps>) {
  const { formatList, t } = useI18n()
  const read = useDiscoveryFeed(kind, feed)
  const end = useRef<HTMLParagraphElement>(null)
  const { hasMore, items } = read

  // The button that loaded the last page is gone with it.
  const pressed = useRef(false)
  useEffect(() => {
    if (!pressed.current || read.isLoadingMore) return
    pressed.current = false
    if (!hasMore && document.activeElement === document.body) {
      end.current?.focus({ preventScroll: true })
    }
  }, [hasMore, read.isLoadingMore])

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
  const shown = hideAvailable ? items.filter((candidate) => !isAvailable(candidate)) : items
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

      {read.moreError !== null ? (
        <ErrorState description={loadFailure(t, read.moreError)} onRetry={read.retry} />
      ) : hasMore || read.isLoadingMore ? (
        <Button
          className="min-w-40 justify-self-center"
          isPending={read.isLoadingMore}
          onPress={() => {
            pressed.current = true
            read.loadMore()
          }}
        >
          {t('requests.feed.loadMore')}
        </Button>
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
