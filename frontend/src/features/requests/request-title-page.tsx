import { useQuery } from '@tanstack/react-query'
import { Link, useLocation } from '@tanstack/react-router'
import { useEffect, useRef, useState } from 'react'

import {
  remainingRequestsQuery,
  requestableTitleExploreQuery,
  requestableTitleQuery,
} from '../../api/queries'
import type { RemainingRequests, RequestablePart, RequestableTitle } from '../../api/reads'
import { narrowDataQuery, useMediaQuery } from '../../design/use-media-query'
import { useTranslate } from '../../i18n/i18n-context'
import { popDetailState } from '../../routing/state'
import { PageHeader, useStatePageTitle } from '../../shell/page-title'
import { usePermission } from '../../shell/permissions'
import { ErrorState, Icon } from '../../ui'
import { ReadState } from '../read-state'
import { titleWithYear } from '../subject'
import { AddRequestModal } from './add-request-modal'
import { RequestPersonLink, RequestTitleLink } from './request-cells'
import { isNotFound, loadFailure, remainingLabel, titleLoadFailure } from './request-status'
import { SeasonGuide } from './season-guide'
import { SeasonRequestBar, TitleAction } from './title-action'
import { EditionDetails, ReleaseDates } from './title-details'
import { TitleExploreSections } from './title-explore'
import { TitleRequestOutcome, useTitleRequest } from './title-request'
import { type PersonLinkTarget, TitleStage } from './title-stage'
import { TrailerModal } from './trailer-modal'
import { useDockRoom } from './use-dock-room'
import { useSeasonChoice } from './use-season-choice'

export type RequestTitlePageProps = {
  kind: string
  namespace: string
  value: string
}

/**
 * One title as a Requester sees it, built from metadata, availability and the
 * reader's own requests. Reached by the metadata source's own id.
 */
export function RequestTitlePage({ kind, namespace, value }: Readonly<RequestTitlePageProps>) {
  const t = useTranslate()
  const titleQuery = useQuery(requestableTitleQuery(kind, namespace, value))
  const remainingQuery = useQuery(remainingRequestsQuery())
  const data = titleQuery.data
  const heading = data === undefined ? null : titleWithYear(data.title, data.year)
  useStatePageTitle(heading, { inPage: true })
  const origin = useLocation({ select: (location) => location.state.origin })
  const cameFrom = useLocation({ select: (location) => location.state.requests })
  const fromTitle = useLocation({ select: (location) => location.state.fromTitle })
  const fromPerson = useLocation({ select: (location) => location.state.fromPerson })
  const parentChain = useLocation({ select: (location) => location.state.parentChain })
  const backState = popDetailState({ origin, parentChain, requests: cameFrom })
  const discoverBackSearch = origin?.to === '/discover' ? origin.search : cameFrom
  const canViewAll = usePermission('requests.view')
  const quota = remainingQuery.data?.find((entry) => entry.kind === kind)
  const quotaLabel =
    data?.requestable && quota?.setUp && quota.canRequest ? remainingLabel(t, quota) : null

  return (
    <div className="grid grid-cols-[minmax(0,1fr)] gap-4">
      <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1">
        {fromPerson !== undefined ? (
          <RequestPersonLink
            backState={backState ?? null}
            className="-ms-1 inline-flex min-h-6 items-center gap-1 text-body-sm text-accent underline"
            person={fromPerson}
          >
            <Icon className="size-4 rotate-180 rtl:rotate-0" name="chevron" />
            {t('requests.backTo', { name: fromPerson.name })}
          </RequestPersonLink>
        ) : fromTitle !== undefined ? (
          <RequestTitleLink
            backState={backState ?? null}
            className="-ms-1 inline-flex min-h-6 items-center gap-1 text-body-sm text-accent underline"
            title={fromTitle}
          >
            <Icon className="size-4 rotate-180 rtl:rotate-0" name="chevron" />
            {t('requests.backTo', { name: fromTitle.title })}
          </RequestTitleLink>
        ) : origin?.to === '/requests' ? (
          <Link
            className="-ms-1 inline-flex min-h-6 items-center gap-1 text-body-sm text-accent underline"
            search={origin.search ?? {}}
            to="/requests"
          >
            <Icon className="size-4 rotate-180 rtl:rotate-0" name="chevron" />
            {t('requests.backTo', {
              name: t(canViewAll ? 'requests.all.title' : 'requests.list.title'),
            })}
          </Link>
        ) : (
          <Link
            className="-ms-1 inline-flex min-h-6 items-center gap-1 text-body-sm text-accent underline"
            search={discoverBackSearch ?? {}}
            to="/discover"
          >
            <Icon className="size-4 rotate-180 rtl:rotate-0" name="chevron" />
            {t(discoverBackSearch?.query ? 'requests.title.backToResults' : 'requests.title.back')}
          </Link>
        )}
        {quotaLabel === null ? null : (
          <p className="text-body-sm tabular-nums text-fg-muted">{quotaLabel}</p>
        )}
      </div>
      {data === undefined ? <PageHeader title={t('page.request.title')} /> : null}
      <ReadState
        data={data}
        describe={(error) => titleLoadFailure(t, error)}
        error={titleQuery.error}
        isPending={titleQuery.isPending}
        onRetry={isNotFound(titleQuery.error) ? undefined : () => void titleQuery.refetch()}
        pending="header"
        subject={t('requests.title.pending')}
      >
        {(title) => (
          <TitleDetail
            key={`${title.kind}:${title.namespace}:${title.value}`}
            remaining={remainingQuery.data}
            title={title}
          />
        )}
      </ReadState>
    </div>
  )
}

/** What a title is, and beneath it whatever its source knows more of. */
function TitleDetail({
  remaining,
  title,
}: Readonly<{ remaining: readonly RemainingRequests[] | undefined; title: RequestableTitle }>) {
  const t = useTranslate()
  const request = useTitleRequest(title, remaining)
  const exploreQuery = useQuery(
    requestableTitleExploreQuery(title.kind, title.namespace, title.value),
  )
  const choice = useSeasonChoice(title, request)
  const isNarrow = useMediaQuery(narrowDataQuery)
  const hasBar = isNarrow && choice.chosen.length > 0
  useDockRoom(hasBar)
  const [isTrailerOpen, setIsTrailerOpen] = useState(false)
  const [removeError, setRemoveError] = useState<string | null>(null)
  const [modalParts, setModalParts] = useState<readonly RequestablePart[] | null>(null)

  const openAddModal = (parts: readonly RequestablePart[]) => {
    request.resetError()
    setModalParts(parts)
  }

  const authorLinks = new Map<string, PersonLinkTarget>()
  const narratorLinks = new Map<string, PersonLinkTarget>()
  for (const member of exploreQuery.data?.crew ?? []) {
    if (member.namespace === null || member.value === null) continue
    if (member.role === 'Author') {
      authorLinks.set(member.name, { namespace: member.namespace, value: member.value })
    } else if (member.role === 'Narrator') {
      narratorLinks.set(member.name, { namespace: member.namespace, value: member.value })
    }
  }
  const hasCollection = (exploreQuery.data?.collection?.items.length ?? 0) > 0

  const handleRemoved = () => {
    setRemoveError(null)
    request.clearAnnouncement()
  }

  const outcome = useRef<HTMLDivElement>(null)
  // Asked for from far down a season, a refusal would be said out of sight.
  useEffect(() => {
    if (request.refusal !== null) outcome.current?.scrollIntoView?.({ block: 'center' })
  }, [request.refusal])

  const seasons = useRef<HTMLDivElement>(null)
  const showSeasons = () => {
    seasons.current?.scrollIntoView?.({ block: 'start' })
    const target =
      seasons.current?.querySelector<HTMLElement>('input[type="checkbox"]') ??
      seasons.current?.querySelector<HTMLElement>('h3, button')
    target?.focus({ preventScroll: true })
  }

  return (
    <div className={`grid grid-cols-[minmax(0,1fr)] gap-4 ${hasBar ? 'pb-20' : ''}`.trimEnd()}>
      <TitleStage
        action={
          <TitleAction
            choice={choice}
            hasBar={hasBar}
            onChoose={showSeasons}
            onOpenAddModal={openAddModal}
            onRemoveError={setRemoveError}
            onRemoved={handleRemoved}
            request={request}
            title={title}
          />
        }
        authorLinks={authorLinks}
        collectionHref={hasCollection ? '#collection' : undefined}
        onWatchTrailer={() => setIsTrailerOpen(true)}
        operatorTarget={request.operatorTarget}
        title={title}
      />
      {/* Out of the flow while it has nothing to say, but there to announce it. */}
      <div
        className={
          request.announcement === null && request.refusal === null && removeError === null
            ? 'absolute'
            : 'grid gap-2'
        }
        ref={outcome}
      >
        <TitleRequestOutcome request={request} />
        {removeError === null ? null : (
          <ErrorState description={removeError} title={t('requests.remove.failed')} />
        )}
      </div>
      {title.parts === null || title.parts.length === 0 ? null : (
        <div className="scroll-mt-20" ref={seasons}>
          <SeasonGuide
            choice={choice}
            onRemoveError={setRemoveError}
            onRemoved={handleRemoved}
            parts={title.parts}
            title={title}
          />
        </div>
      )}
      <ReleaseDates title={title} />
      <EditionDetails narratorLinks={narratorLinks} title={title} />
      {exploreQuery.data !== undefined ? (
        <TitleExploreSections explore={exploreQuery.data} title={title} />
      ) : exploreQuery.error !== null ? (
        <ErrorState
          description={loadFailure(t, exploreQuery.error)}
          onRetry={() => void exploreQuery.refetch()}
          title={t('requests.explore.failed')}
        />
      ) : null}
      {hasBar ? (
        <SeasonRequestBar choice={choice} onOpenAddModal={openAddModal} request={request} />
      ) : null}
      <AddRequestModal
        isOpen={modalParts !== null}
        onClose={() => setModalParts(null)}
        onSubmitted={() => {
          if (modalParts !== null && modalParts.length > 0) choice.clear()
        }}
        parts={modalParts ?? []}
        request={request}
        title={title}
      />
      {title.trailerId === null ? null : (
        <TrailerModal
          isOpen={isTrailerOpen}
          onClose={() => setIsTrailerOpen(false)}
          title={title.title}
          trailerId={title.trailerId}
        />
      )}
    </div>
  )
}
