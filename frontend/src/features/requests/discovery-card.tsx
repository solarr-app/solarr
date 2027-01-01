import { memo } from 'react'

import { requestablePosterUrl } from '../../api/artwork'
import type { OperatorTarget, RequestCandidate } from '../../api/reads'
import { kindLabel } from '../../i18n/host-words'
import { useTranslate } from '../../i18n/i18n-context'
import { Poster } from '../../ui'
import { Rating } from './request-cells'
import { TitleStateBadge } from './request-status'

export type DiscoveryCardProps = {
  candidate: RequestCandidate
  /** Whether this is the title being inspected. */
  isSelected: boolean
  onSelect: (candidate: RequestCandidate, anchor?: HTMLElement | null) => void
  /** Reconciled live library status overlay for operators and viewers. */
  operatorTarget?: OperatorTarget | undefined
}

/**
 * One title of the feed: its poster, its state where it has one, and its facts.
 * Drawn again only when it changes: a feed holds hundreds, and a phone lands a
 * swipe while the page around them is drawn.
 */
export const DiscoveryCard = memo(function DiscoveryCard({
  candidate,
  isSelected,
  onSelect,
  operatorTarget,
}: Readonly<DiscoveryCardProps>) {
  const t = useTranslate()
  const {
    coverAspect,
    hasPoster,
    holding,
    kind,
    namespace,
    rating,
    requestStatus,
    title,
    value,
    year,
  } = candidate
  return (
    <button
      aria-pressed={isSelected}
      className="group flex w-full min-w-0 cursor-pointer flex-col gap-0.5 rounded-md text-start"
      data-discovery-card=""
      onClick={(event) => {
        // Safari does not focus a pressed button, and closing returns focus here.
        event.currentTarget.focus()
        onSelect(candidate, event.currentTarget)
      }}
      type="button"
    >
      <span
        className={[
          'relative mb-1.5 block w-full rounded-md transition-[translate,box-shadow] ease-standard',
          'duration-[var(--solarr-duration-fast)] motion-safe:group-hover:-translate-y-0.5',
          'group-hover:shadow-overlay',
          isSelected ? 'ring-2 ring-accent' : '',
        ]
          .join(' ')
          .trimEnd()}
      >
        {/* The title is in words below. */}
        <span aria-hidden="true" className="block">
          <Poster
            alt={title}
            aspect={coverAspect}
            size="fill"
            src={hasPoster ? requestablePosterUrl(kind, namespace, value) : null}
          />
        </span>
        <span className="absolute start-1.5 top-1.5 flex max-w-[calc(100%-0.75rem)] drop-shadow-sm">
          <TitleStateBadge
            holding={holding}
            operatorTarget={operatorTarget}
            requestStatus={requestStatus}
          />
        </span>
      </span>{' '}
      <span className="line-clamp-2 text-body font-medium text-fg">{title}</span>{' '}
      <span className="flex flex-wrap items-baseline justify-between gap-x-1 text-body-sm text-fg-muted">
        <span className="whitespace-nowrap tabular-nums">
          {year === null ? kindLabel(t, kind) : `${year} · ${kindLabel(t, kind)}`}
        </span>{' '}
        {rating === null || rating <= 0 ? null : <Rating value={rating} />}
      </span>
    </button>
  )
})
