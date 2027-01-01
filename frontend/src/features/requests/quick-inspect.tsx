import { useQuery } from '@tanstack/react-query'
import { type ReactNode, useCallback, useEffect, useId, useRef, useState } from 'react'
import { Dialog, Popover } from 'react-aria-components'

import { requestableBackdropUrl, requestablePosterUrl } from '../../api/artwork'
import {
  remainingRequestsQuery,
  requestablePartItemsQuery,
  requestableTitleQuery,
} from '../../api/queries'
import type { RequestablePart, RequestCandidate, RequestableTitle } from '../../api/reads'
import type { MessageKey } from '../../i18n/catalog'
import { kindLabel } from '../../i18n/host-words'
import { useTranslate } from '../../i18n/i18n-context'
import type { DiscoverSearch } from '../../routing/state'
import { BottomSheet, Button, Fact, FactLine, Icon } from '../../ui'
import { CandidateCredits } from '../add-page'
import { ReadState } from '../read-state'
import { titleWithYear } from '../subject'
import { Rating, RequestTitleLink, runtimeLabel } from './request-cells'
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
  /** The card or button to anchor the desktop popover beside. */
  anchor?: HTMLElement | null | undefined
  candidate: RequestCandidate
  /** A popover beside the card on a wide screen, a sheet over the feed on others. */
  mode: InspectMode
  onClose: () => void
  /** Called with the trailer's video key. */
  onWatchTrailer: (trailerId: string) => void
  /** The feed or search the full page leads back to. */
  from: DiscoverSearch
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

const popoverClass = [
  'z-30 flex max-h-[min(36rem,calc(100dvh-var(--shell-bar-h,3.5rem)-2rem))] w-80',
  'max-w-[calc(100vw-2rem)] flex-col overflow-hidden rounded-lg border border-border',
  'bg-surface-overlay shadow-overlay outline-hidden xl:w-96',
  'transition-[opacity,transform] ease-standard duration-[var(--solarr-duration-fast)]',
  'data-entering:scale-95 data-entering:opacity-0 data-exiting:scale-95 data-exiting:opacity-0',
].join(' ')

/**
 * Non-modal popover anchored beside the clicked card on desktop: zero layout
 * shift, keeps the page scrollable, flips automatically near viewport edges,
 * and closes on outside click or Escape.
 */
function InspectDrawer(props: Readonly<Omit<QuickInspectProps, 'mode'>>) {
  const t = useTranslate()
  const headingId = useId()
  const { anchor, candidate, onClose } = props
  const fallbackAnchor = useRef<HTMLElement | null>(null)
  if (
    anchor === undefined &&
    fallbackAnchor.current === null &&
    document.activeElement instanceof HTMLElement
  ) {
    fallbackAnchor.current = document.activeElement
  }
  const triggerRef = useRef<HTMLElement | null>(anchor ?? fallbackAnchor.current)
  triggerRef.current = anchor ?? fallbackAnchor.current
  const popoverRef = useRef<HTMLDivElement>(null)

  const closesOn = useCallback((element: Element) => {
    // Interactions inside another dialog (such as TrailerModal) must not close this popover.
    if (element.closest('[role="dialog"]') !== null) return false
    // The trigger card toggles on its own press; another card switches directly to that title.
    if (triggerRef.current?.contains(element) ?? false) return false
    if (element.closest('[data-discovery-card]') !== null) return false
    return true
  }, [])

  // Non-modal Popover closes on focus blur, which does not fire when clicking
  // non-focusable whitespace; handle outside pointerdown directly too.
  useEffect(() => {
    const onPointerDown = (event: PointerEvent) => {
      const target = event.target
      if (!(target instanceof Element)) return
      if (popoverRef.current?.contains(target)) return
      if (!closesOn(target)) return
      onClose()
    }
    document.addEventListener('pointerdown', onPointerDown)
    return () => document.removeEventListener('pointerdown', onPointerDown)
  }, [closesOn, onClose])

  return (
    <Popover
      className={popoverClass}
      containerPadding={16}
      isNonModal
      isOpen
      offset={12}
      onOpenChange={(open) => {
        if (!open) onClose()
      }}
      placement="end top"
      ref={popoverRef}
      shouldCloseOnInteractOutside={closesOn}
      shouldFlip
      // Override React Aria's inline zIndex: 100000 so ModalDialog (z-40, e.g. TrailerModal) stacks above it.
      style={{ zIndex: 30 }}
      triggerRef={triggerRef}
    >
      <Dialog aria-labelledby={headingId} className="min-h-0 flex-1 overflow-y-auto outline-hidden">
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
      </Dialog>
    </Popover>
  )
}

function InspectContent({
  candidate,
  from,
  heading,
  mode,
  onClose,
  onWatchTrailer,
}: Readonly<
  QuickInspectProps & {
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

  const hasBackdrop = candidate.hasBackdrop || title?.hasBackdrop === true
  const hasPoster = candidate.hasPoster || title?.hasPoster === true
  const coverAspect = title?.coverAspect ?? candidate.coverAspect
  const squareCover = !hasBackdrop && coverAspect === 'square' && hasPoster
  const backdropSrc = hasBackdrop
    ? requestableBackdropUrl(kind, namespace, value)
    : squareCover
      ? requestablePosterUrl(kind, namespace, value)
      : null

  return (
    <>
      <div className={isDrawer ? 'relative' : 'relative -mx-4'}>
        <Backdrop isDrawer={isDrawer} squareCover={squareCover} src={backdropSrc} />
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
          <p className="text-body-sm text-fg-muted">{title.genres.join(' · ')}</p>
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
            {(loaded) => (
              <InspectRequest
                from={from}
                onRequested={mode === 'sheet' ? onClose : undefined}
                title={loaded}
              />
            )}
          </ReadState>
          <div className="grid" data-half="">
            <RequestTitleLink className={secondaryLinkClass} from={from} title={candidate}>
              {t(fullPageKey(kind, mode))}
            </RequestTitleLink>
          </div>
        </div>
        {isDrawer && title !== undefined && title.parts !== null && title.parts.length > 0 ? (
          <InspectSeasons parts={title.parts} title={title} />
        ) : null}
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
  const runtime = runtimeLabel(t, title?.runtimeMinutes ?? null)
  const maker = title?.network || title?.studio || null
  return (
    <FactLine className="tabular-nums text-body-sm">
      {withYear && candidate.year !== null ? <Fact>{candidate.year}</Fact> : null}
      {rating === null || rating <= 0 ? null : (
        <Fact>
          <Rating value={rating} />
        </Fact>
      )}
      {runtime === null ? null : <Fact>{runtime}</Fact>}
      {maker === null ? null : <Fact>{maker}</Fact>}
    </FactLine>
  )
}

/** Wide art fading into the panel, an uncropped square cover with a soft wash, or a plain band. */
function Backdrop({
  isDrawer,
  squareCover,
  src,
}: Readonly<{ isDrawer: boolean; squareCover: boolean; src: string | null }>) {
  const [failed, setFailed] = useState(false)
  if (squareCover && src !== null && !failed) {
    return (
      <div className="relative flex items-center justify-center overflow-hidden bg-accent-surface px-4 py-4">
        <img
          alt=""
          aria-hidden="true"
          className="pointer-events-none absolute inset-0 size-full scale-110 object-cover opacity-30 blur-xl"
          decoding="async"
          src={src}
        />
        <div
          className={[
            'pointer-events-none absolute inset-0 bg-linear-to-b from-transparent',
            isDrawer ? 'to-surface-raised' : 'to-surface-overlay',
          ].join(' ')}
        />
        <div className="relative aspect-square w-28 shrink-0 overflow-hidden rounded-md border border-border bg-surface-sunken shadow-raised">
          <img
            alt=""
            className="size-full object-contain"
            decoding="async"
            onError={() => setFailed(true)}
            src={src}
          />
        </div>
      </div>
    )
  }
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
  onRequested,
  title,
}: Readonly<{
  from: DiscoverSearch
  onRequested?: (() => void) | undefined
  title: RequestableTitle
}>) {
  const t = useTranslate()
  const remaining = useQuery(remainingRequestsQuery())
  const request = useTitleRequest(title, remaining.data)
  const { activeRequests, blocked, canRemove, canSubmit, kindRemaining, left } = request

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
  // Viewers are read-only rather than blocked.
  const reason = !canRemove
    ? null
    : title.requestable === false && !isCompleteHolding(title.holding)
      ? t('requests.inspect.notRequestable')
      : settled
        ? title.parts?.length === 0 && title.holding === null
          ? t('requests.inspect.noParts')
          : null
        : blocked
  const canRequest = canSubmit && !settled && title.requestable !== false && reason === null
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
              onPress={() =>
                request.submit(onlyPart === undefined ? [] : [onlyPart.key], onRequested)
              }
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

/** Compact expandable season/episode overview inside the wide QuickInspect drawer. */
function InspectSeasons({
  parts,
  title,
}: Readonly<{ parts: readonly RequestablePart[]; title: RequestableTitle }>) {
  const t = useTranslate()
  const [expanded, setExpanded] = useState<string | null>(null)
  return (
    <div className="grid gap-1.5 border-t border-border pt-3">
      <h3 className="text-body-sm font-semibold text-fg">{t('requests.title.seasons')}</h3>
      <ul className="grid list-none gap-1 p-0">
        {parts.map((part) => {
          const isOpen = expanded === part.key
          return (
            <li
              className="overflow-hidden rounded-sm border border-border bg-surface-sunken/40"
              key={part.key}
            >
              <button
                aria-expanded={isOpen}
                className="flex min-h-9 w-full cursor-pointer items-center justify-between gap-2 px-2.5 py-1.5 text-start text-body-sm font-medium text-fg hover:bg-surface-sunken"
                onClick={() => setExpanded(isOpen ? null : part.key)}
                type="button"
              >
                <span className="truncate">{part.label}</span>
                <Icon
                  className={`size-4 shrink-0 text-fg-muted transition-transform duration-[var(--solarr-duration-fast)] ${
                    isOpen ? 'rotate-90' : ''
                  }`.trimEnd()}
                  name="chevron"
                />
              </button>
              {isOpen ? <InspectSeasonEpisodes part={part} title={title} /> : null}
            </li>
          )
        })}
      </ul>
    </div>
  )
}

function InspectSeasonEpisodes({
  part,
  title,
}: Readonly<{ part: RequestablePart; title: RequestableTitle }>) {
  const t = useTranslate()
  const items = useQuery(
    requestablePartItemsQuery(title.kind, title.namespace, title.value, part.key),
  )
  return (
    <div className="border-t border-border bg-surface-raised px-2.5 py-2">
      <ReadState
        data={items.data}
        describe={(error) => titleLoadFailure(t, error)}
        error={items.error}
        isPending={items.isPending}
        onRetry={() => void items.refetch()}
        pending="rows"
        subject={t('requests.guide.pending')}
      >
        {(episodes) =>
          episodes.length === 0 ? (
            <p className="text-body-sm text-fg-muted">{t('requests.guide.empty')}</p>
          ) : (
            <ol className="grid list-none gap-2 p-0">
              {episodes.map((episode, index) => (
                <li
                  className="grid gap-0.5 border-b border-border pb-2 last:border-b-0 last:pb-0"
                  key={`${episode.code}:${index}`}
                >
                  <div className="flex items-baseline gap-1.5">
                    <span className="shrink-0 font-mono text-label text-fg-muted">
                      {episode.code}
                    </span>
                    <span className="text-body-sm font-medium text-fg">
                      {episode.title.trim() ||
                        t('requests.guide.untitled', { number: episode.number })}
                    </span>
                  </div>
                  {episode.overview.trim().length === 0 ? null : (
                    <p className="text-body-sm text-pretty text-fg-secondary">{episode.overview}</p>
                  )}
                </li>
              ))}
            </ol>
          )
        }
      </ReadState>
    </div>
  )
}
