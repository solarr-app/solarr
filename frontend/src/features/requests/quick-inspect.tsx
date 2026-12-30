import { useQuery } from '@tanstack/react-query'
import { type ReactNode, useEffect, useEffectEvent, useId, useRef, useState } from 'react'

import { requestableBackdropUrl } from '../../api/artwork'
import { remainingRequestsQuery, requestableTitleQuery } from '../../api/queries'
import type { RequestCandidate, RequestableTitle } from '../../api/reads'
import type { MessageKey } from '../../i18n/catalog'
import { kindLabel } from '../../i18n/host-words'
import { useTranslate } from '../../i18n/i18n-context'
import type { RequestsSearch } from '../../routing/state'
import { Badge, BottomSheet, Button, Fact, FactLine, Icon } from '../../ui'
import { CandidateCredits } from '../add-page'
import { ReadState } from '../read-state'
import { titleWithYear } from '../subject'
import { Rating, RequestTitleLink } from './request-cells'
import {
  isCompleteHolding,
  isNotFound,
  remainingLabel,
  RequestStatusLabel,
  rollUpRequests,
  titleLoadFailure,
  TitleStateBadge,
} from './request-status'
import { TitleRequestOutcome, useTitleRequest, wholeRequestLabel } from './title-request'

type InspectMode = 'drawer' | 'sheet'

export type QuickInspectProps = {
  candidate: RequestCandidate
  /** A panel beside the feed on a wide screen, a sheet over it on others. */
  mode: InspectMode
  onClose: () => void
  /** Called with the trailer's video key. */
  onWatchTrailer: (trailerId: string) => void
  /** The feed or search the full page leads back to. */
  from: RequestsSearch
}

/** A look at one title without leaving the feed, and the request for it. */
export function QuickInspect({ mode, ...props }: Readonly<QuickInspectProps>) {
  const { candidate, onClose } = props
  const key = `${candidate.kind}:${candidate.namespace}:${candidate.value}`
  if (mode === 'drawer') return <InspectDrawer key={key} {...props} />
  return (
    <BottomSheet
      isOpen
      onOpenChange={(open) => {
        if (!open) onClose()
      }}
      title={titleWithYear(candidate.title, candidate.year)}
    >
      <InspectContent key={key} mode="sheet" {...props} />
    </BottomSheet>
  )
}

/**
 * The panel beside the feed. It is not modal: the feed stays in reach, so Escape
 * is heard from the whole page, unless a layer above has already taken it.
 */
function InspectDrawer(props: Readonly<Omit<QuickInspectProps, 'mode'>>) {
  const t = useTranslate()
  const headingId = useId()
  const panel = useRef<HTMLElement>(null)
  const { candidate, onClose } = props

  useEffect(() => {
    const element = panel.current
    const opener = document.activeElement
    element?.focus({ preventScroll: true })
    return () => {
      // Focus the reader has since taken elsewhere stays there.
      const active = document.activeElement
      const lost = active === null || active === document.body || element?.contains(active)
      if (lost && opener instanceof HTMLElement && opener.isConnected) opener.focus()
    }
  }, [])

  const closeOnEscape = useEffectEvent((event: KeyboardEvent) => {
    if (event.key === 'Escape' && !event.defaultPrevented && !event.isComposing) onClose()
  })
  useEffect(() => {
    const listen = (event: KeyboardEvent) => closeOnEscape(event)
    document.addEventListener('keydown', listen)
    return () => document.removeEventListener('keydown', listen)
  }, [])

  return (
    <aside
      aria-labelledby={headingId}
      className="sticky top-[calc(var(--shell-bar-h,3.5rem)+1rem)] max-h-[calc(100dvh-var(--shell-bar-h,3.5rem)-2rem)] w-72 max-w-full shrink-0 self-start overflow-y-auto xl:w-80 rounded-lg border border-border bg-surface-raised outline-none"
      ref={panel}
      tabIndex={-1}
    >
      {/* Over the art, and still in reach once that has scrolled away. */}
      <div className="sticky top-0 z-10 h-0">
        <Button
          aria-label={t('action.dismiss')}
          className="absolute end-2 top-2"
          onPress={onClose}
          shape="icon"
        >
          <Icon name="close" />
        </Button>
      </div>
      <InspectContent
        heading={
          <h2 className="text-heading text-fg" id={headingId}>
            {candidate.title}
          </h2>
        }
        mode="drawer"
        {...props}
      />
    </aside>
  )
}

function InspectContent({
  candidate,
  from,
  heading,
  mode,
  onWatchTrailer,
}: Readonly<
  Omit<QuickInspectProps, 'onClose'> & {
    /** The drawer's own; a sheet has one already. */
    heading?: ReactNode
  }
>) {
  const t = useTranslate()
  const { kind, namespace, value } = candidate
  const titleQuery = useQuery(requestableTitleQuery(kind, namespace, value))
  const title = titleQuery.data
  const isDrawer = mode === 'drawer'
  const trailerId = title?.trailerId ?? null
  const overview = title?.overview.trim() || candidate.overview

  // A whole title's own request says more than a badge: a date, whom to ask.
  const wholeRequest =
    title?.parts === null ? title.requests.find((row) => row.status !== 'removed') : undefined
  const state =
    wholeRequest === undefined ? (
      <TitleStateBadge
        holding={title === undefined ? candidate.holding : title.holding}
        requestStatus={
          title === undefined ? candidate.requestStatus : rollUpRequests(title.requests)
        }
      />
    ) : (
      <RequestStatusLabel request={wholeRequest} />
    )

  return (
    <>
      <div className={isDrawer ? 'relative' : 'relative -mx-4'}>
        <Backdrop
          isDrawer={isDrawer}
          src={
            candidate.hasBackdrop || title?.hasBackdrop
              ? requestableBackdropUrl(kind, namespace, value)
              : null
          }
        />
        {trailerId === null ? null : (
          <Button className="absolute start-4 bottom-2" onPress={() => onWatchTrailer(trailerId)}>
            <Icon className="size-4" filled name="play" />
            {t('requests.inspect.trailer')}
          </Button>
        )}
      </div>
      <div className={isDrawer ? 'grid gap-3 p-4' : 'grid gap-3 pt-3'}>
        <div className="grid gap-1">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="text-body-sm text-fg-muted">{kindLabel(t, kind)}</span>
            {state}
          </div>
          {heading}
          <InspectFacts candidate={candidate} title={title} withYear={isDrawer} />
          <CandidateCredits
            candidate={{
              abridged: title?.abridged ?? candidate.abridged,
              authors: title?.authors ?? candidate.authors,
              narrators: title?.narrators ?? candidate.narrators,
            }}
          />
        </div>
        {title === undefined || title.genres.length === 0 ? null : (
          <ul className="flex list-none flex-wrap gap-1.5 p-0">
            {title.genres.map((genre) => (
              <li key={genre}>
                <Badge>{genre}</Badge>
              </li>
            ))}
          </ul>
        )}
        {overview.length === 0 ? null : (
          <p className="max-w-prose text-body text-fg-secondary">{overview}</p>
        )}
        <div className={isDrawer ? 'grid gap-2' : sheetActionsClass}>
          <ReadState
            data={title}
            describe={(error) => titleLoadFailure(t, error)}
            error={titleQuery.error}
            isPending={titleQuery.isPending}
            onRetry={isNotFound(titleQuery.error) ? undefined : () => void titleQuery.refetch()}
            subject={t('requests.title.pending')}
          >
            {(loaded) => <InspectRequest from={from} title={loaded} />}
          </ReadState>
          <div className="grid" data-half="">
            <RequestTitleLink className={secondaryLinkClass} from={from} title={candidate}>
              {t(fullPageKey(kind, mode))}
            </RequestTitleLink>
          </div>
        </div>
      </div>
    </>
  )
}

// A sheet's two actions share a line, or the one there is takes it; all else in
// the block has a line of its own.
const sheetActionsClass =
  'flex flex-wrap gap-2 *:min-w-0 *:grow *:basis-full *:data-half:basis-[calc(50%-0.25rem)]'

const linkClass =
  'inline-flex min-h-control items-center justify-center rounded-sm border px-3 py-0.5 text-center text-body font-medium shadow-raised transition-colors ease-standard duration-[var(--solarr-duration-fast)]'
const primaryLinkClass = `${linkClass} border-accent bg-accent text-fg-on-accent hover:border-accent-hover hover:bg-accent-hover`
const secondaryLinkClass = `${linkClass} border-border-strong bg-surface-raised text-fg hover:bg-surface-sunken`

function fullPageKey(kind: string, mode: InspectMode): MessageKey {
  if (kind === 'series') {
    return mode === 'drawer'
      ? 'requests.inspect.fullPage.series'
      : 'requests.inspect.fullPage.seriesShort'
  }
  return kind === 'movie' && mode === 'drawer'
    ? 'requests.inspect.fullPage.movie'
    : 'requests.inspect.fullPage.other'
}

function InspectFacts({
  candidate,
  title,
  withYear,
}: Readonly<{
  candidate: RequestCandidate
  title: RequestableTitle | undefined
  withYear: boolean
}>) {
  const t = useTranslate()
  const rating = title?.rating ?? candidate.rating
  const runtime = title?.runtimeMinutes ?? null
  const maker = title?.network || title?.studio || null
  return (
    <FactLine className="tabular-nums text-body-sm">
      {withYear && candidate.year !== null ? <Fact>{candidate.year}</Fact> : null}
      {rating === null || rating <= 0 ? null : (
        <Fact>
          <Rating value={rating} />
        </Fact>
      )}
      {runtime === null || runtime <= 0 ? null : (
        <Fact>{t('target.metadata.runtimeValue', { count: runtime })}</Fact>
      )}
      {maker === null ? null : <Fact>{maker}</Fact>}
    </FactLine>
  )
}

/** Wide art fading into the panel; a plain band where there is none. */
function Backdrop({ isDrawer, src }: Readonly<{ isDrawer: boolean; src: string | null }>) {
  const [failed, setFailed] = useState(false)
  return (
    <div className="relative h-28 overflow-hidden bg-accent-surface">
      {src === null || failed ? null : (
        <>
          <img
            alt=""
            className="size-full object-cover"
            decoding="async"
            onError={() => setFailed(true)}
            src={src}
          />
          <div
            className={[
              'absolute inset-0 bg-linear-to-b from-transparent',
              isDrawer ? 'to-surface-raised' : 'to-surface-overlay',
            ].join(' ')}
          />
        </>
      )}
    </div>
  )
}

/**
 * The request itself: one press for a whole title, or for the one part still
 * open. Several open parts are a choice, and that is made on the full page.
 */
function InspectRequest({
  from,
  title,
}: Readonly<{ from: RequestsSearch; title: RequestableTitle }>) {
  const t = useTranslate()
  const remaining = useQuery(remainingRequestsQuery())
  const request = useTitleRequest(title, remaining.data)
  const { activeRequests, blocked, kindRemaining, left } = request

  const openParts = (title.parts ?? []).filter(
    (part) =>
      !isCompleteHolding(part.holding) && !activeRequests.some((row) => row.part === part.key),
  )
  const settled =
    title.parts === null
      ? activeRequests.length > 0 || isCompleteHolding(title.holding)
      : openParts.length === 0
  const [onlyPart] = openParts

  // Why there is no button, where neither a badge nor a request says it.
  const reason =
    title.requestable === false && !isCompleteHolding(title.holding)
      ? t('requests.inspect.notRequestable')
      : settled
        ? title.parts?.length === 0 && title.holding === null
          ? t('requests.inspect.noParts')
          : null
        : blocked
  const canRequest = !settled && title.requestable !== false && reason === null
  const atLimit = left !== null && left < 1

  return (
    <>
      {/* Out of the flow while it has nothing to say, but there to announce it. */}
      <div
        className={
          request.announcement === null && request.refusal === null ? 'absolute' : 'grid gap-2'
        }
      >
        <TitleRequestOutcome request={request} />
      </div>
      {reason === null ? null : <p className="text-body text-fg-secondary">{reason}</p>}
      {canRequest ? (
        <div className="grid" data-half="">
          {openParts.length > 1 ? (
            <RequestTitleLink className={primaryLinkClass} from={from} title={title}>
              {t('requests.inspect.chooseSeasons')}
            </RequestTitleLink>
          ) : (
            <Button
              isDisabled={atLimit}
              isPending={request.isPending}
              onPress={() => request.submit(onlyPart === undefined ? [] : [onlyPart.key])}
              variant="primary"
            >
              {onlyPart === undefined
                ? wholeRequestLabel(t, title.kind)
                : t('requests.inspect.requestPart', { part: onlyPart.label })}
            </Button>
          )}
        </div>
      ) : null}
      {canRequest && kindRemaining !== undefined ? (
        <p className="order-last tabular-nums text-body-sm text-fg-muted">
          {atLimit ? t('requests.title.noneLeft') : remainingLabel(t, kindRemaining)}
        </p>
      ) : null}
    </>
  )
}
