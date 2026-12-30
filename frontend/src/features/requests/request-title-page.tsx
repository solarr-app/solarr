import { useQuery } from '@tanstack/react-query'
import { Link } from '@tanstack/react-router'
import { useRef, useState } from 'react'

import { requestablePosterUrl } from '../../api/artwork'
import { HostError } from '../../api/host-error'
import { useRequestTitle } from '../../api/mutations'
import { remainingRequestsQuery, requestableTitleQuery } from '../../api/queries'
import type {
  OwnRequest,
  RemainingRequests,
  RequestablePart,
  RequestableTitle,
} from '../../api/reads'
import { kindLabel } from '../../i18n/host-words'
import { type Translate, useI18n, useTranslate } from '../../i18n/i18n-context'
import { PageHeader, useStatePageTitle } from '../../shell/page-title'
import { Button, Checkbox, ErrorState, Fact, FactLine, Panel, Poster } from '../../ui'
import { CandidateCredits } from '../add-page'
import { ReadState } from '../read-state'
import { titleWithYear } from '../subject'
import {
  HoldingMark,
  isCompleteHolding,
  isSourceUnavailable,
  kindNotAllowedMessage,
  notSetUpMessage,
  refusalMessage,
  remainingLabel,
  RequestStatusLabel,
} from './request-status'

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

  return (
    <div className="grid gap-4">
      <div>
        <Link className="text-body-sm text-accent underline" to="/requests">
          {t('requests.title.back')}
        </Link>
      </div>
      {data === undefined ? <PageHeader title={t('page.request.title')} /> : null}
      {titleQuery.error !== null ? (
        <TitleReadError error={titleQuery.error} onRetry={() => void titleQuery.refetch()} />
      ) : (
        <ReadState
          data={data}
          error={null}
          isPending={titleQuery.isPending}
          onRetry={() => void titleQuery.refetch()}
          pending="header"
          subject={t('requests.title.pending')}
        >
          {(title) => (
            <TitleDetail
              heading={heading ?? title.title}
              key={`${title.kind}:${title.namespace}:${title.value}`}
              remaining={remainingQuery.data}
              title={title}
            />
          )}
        </ReadState>
      )}
    </div>
  )
}

function TitleReadError({ error, onRetry }: Readonly<{ error: Error; onRetry: () => void }>) {
  const t = useTranslate()
  const notFound = error instanceof HostError && error.status === 404
  const description = isSourceUnavailable(error)
    ? t('requests.sourceUnavailable')
    : notFound
      ? t('requests.title.notFound')
      : t('requests.refusal.generic')
  return (
    <ErrorState
      action={
        notFound ? undefined : (
          <Button onPress={onRetry} variant="secondary">
            {t('state.error.retry')}
          </Button>
        )
      }
      description={description}
      title={t('state.error.title')}
    />
  )
}

function TitleDetail({
  heading,
  remaining,
  title,
}: Readonly<{
  heading: string
  remaining: readonly RemainingRequests[] | undefined
  title: RequestableTitle
}>) {
  const { formatNumber, t } = useI18n()
  const requestMutation = useRequestTitle()
  const [selected, setSelected] = useState<readonly string[]>([])
  const [announcement, setAnnouncement] = useState<string | null>(null)
  const statusRef = useRef<HTMLDivElement>(null)

  const kindRemaining = remaining?.find((entry) => entry.kind === title.kind)
  const remainingKnown = remaining !== undefined
  const anyAllowed = remaining !== undefined && remaining.length > 0
  const kindAllowed = !remainingKnown || kindRemaining !== undefined
  const kindSetUp = kindRemaining?.setUp ?? true
  const left = kindRemaining?.left ?? null

  const activeRequests = title.requests.filter((row) => row.status !== 'removed')
  const hasAnyAvailable =
    isCompleteHolding(title.holding) ||
    (title.parts?.some((part) => isCompleteHolding(part.holding)) ?? false) ||
    activeRequests.some((row) => row.status === 'available' && !row.soFar)

  const facts: readonly string[] = [
    kindLabel(t, title.kind),
    title.runtimeMinutes !== null && title.runtimeMinutes > 0
      ? t('target.metadata.runtimeValue', { count: title.runtimeMinutes })
      : '',
    title.rating !== null && title.rating > 0 ? formatNumber(title.rating) : '',
    title.genres.join(t('target.metadata.separator')),
  ].filter((fact) => fact.length > 0)

  const submit = (parts: readonly string[]) => {
    setAnnouncement(null)
    requestMutation.mutate(
      {
        kind: title.kind,
        namespace: title.namespace,
        parts,
        value: title.value,
      },
      {
        onSuccess: () => {
          setSelected([])
          setAnnouncement(
            parts.length === 0
              ? t('requests.title.requested.whole', { title: title.title })
              : t('requests.title.requested.seasons', {
                  count: parts.length,
                  title: title.title,
                }),
          )
          // Keep keyboard focus off <body> when controls are replaced by status.
          requestAnimationFrame(() => statusRef.current?.focus())
        },
      },
    )
  }

  return (
    <div className="grid gap-4">
      <Panel headingLevel={1} title={heading}>
        <div className="flex flex-col gap-4 sm:flex-row sm:items-start">
          <Poster
            alt={title.title}
            size="md"
            src={
              title.hasPoster
                ? requestablePosterUrl(title.kind, title.namespace, title.value)
                : null
            }
          />
          <div className="grid min-w-0 flex-1 gap-3">
            <FactLine className="text-body">
              {facts.map((fact, index) => (
                <Fact key={index}>{fact}</Fact>
              ))}
            </FactLine>
            <CandidateCredits
              candidate={{
                abridged: null,
                authors: title.authors,
                narrators: title.narrators,
              }}
            />
            {title.holding === null ? null : (
              <div>
                <HoldingMark holding={title.holding} />
              </div>
            )}
            {title.overview.trim().length === 0 ? null : (
              <p className="max-w-prose text-body text-fg-secondary">{title.overview}</p>
            )}
          </div>
        </div>
      </Panel>

      <div className="outline-none" ref={statusRef} role="status" tabIndex={-1}>
        {announcement === null ? null : (
          <p className="text-body font-medium text-status-ok">{announcement}</p>
        )}
      </div>

      {requestMutation.error === null ? null : (
        <ErrorState
          description={refusalMessage(t, title.kind, requestMutation.error)}
          title={t('requests.refusal.title')}
        />
      )}

      {title.parts === null ? (
        <WholeTitleAction
          activeRequest={activeRequests[0]}
          anyAllowed={anyAllowed}
          isPending={requestMutation.isPending}
          kindAllowed={kindAllowed}
          kindRemaining={kindRemaining}
          kindSetUp={kindSetUp}
          left={left}
          onRequest={() => submit([])}
          title={title}
        />
      ) : (
        <DividedTitleActions
          activeRequests={activeRequests}
          anyAllowed={anyAllowed}
          isPending={requestMutation.isPending}
          kindAllowed={kindAllowed}
          kindRemaining={kindRemaining}
          kindSetUp={kindSetUp}
          left={left}
          onRequest={submit}
          onSelect={setSelected}
          parts={title.parts}
          selected={selected}
          title={title}
        />
      )}

      {hasAnyAvailable ? (
        <p className="text-body-sm text-fg-muted">{t('requests.available.cantFind')}</p>
      ) : null}
    </div>
  )
}

function wholeRequestLabel(t: Translate, kind: string): string {
  if (kind === 'movie') return t('requests.title.request.movie')
  if (kind === 'audiobook') return t('requests.title.request.audiobook')
  return t('requests.title.request.other')
}

function WholeTitleAction({
  activeRequest,
  anyAllowed,
  isPending,
  kindAllowed,
  kindRemaining,
  kindSetUp,
  left,
  onRequest,
  title,
}: Readonly<{
  activeRequest: OwnRequest | undefined
  anyAllowed: boolean
  isPending: boolean
  kindAllowed: boolean
  kindRemaining: RemainingRequests | undefined
  kindSetUp: boolean
  left: number | null
  onRequest: () => void
  title: RequestableTitle
}>) {
  const t = useTranslate()
  if (activeRequest !== undefined) {
    return (
      <Panel title={t('requests.list.column.status')}>
        <RequestStatusLabel request={activeRequest} />
      </Panel>
    )
  }
  if (isCompleteHolding(title.holding)) {
    return null
  }
  if (!kindAllowed) {
    return (
      <Panel title={t('page.request.title')}>
        <p className="text-body text-fg-secondary">
          {anyAllowed ? kindNotAllowedMessage(t, title.kind) : t('requests.noneAllowed')}
        </p>
      </Panel>
    )
  }
  if (!kindSetUp) {
    return (
      <Panel title={t('page.request.title')}>
        <p className="text-body text-fg-secondary">{notSetUpMessage(t, title.kind)}</p>
      </Panel>
    )
  }
  const atLimit = left !== null && left < 1
  return (
    <Panel title={t('page.request.title')}>
      <div className="flex flex-wrap items-center gap-3">
        <Button isDisabled={atLimit} isPending={isPending} onPress={onRequest} variant="primary">
          {wholeRequestLabel(t, title.kind)}
        </Button>
        {kindRemaining === undefined ? null : (
          <span className="tabular-nums text-body-sm text-fg-muted">
            {remainingLabel(t, kindRemaining)}
          </span>
        )}
      </div>
      {atLimit ? (
        <p className="text-body-sm text-fg-secondary">{t('requests.title.noneLeft')}</p>
      ) : null}
    </Panel>
  )
}

function DividedTitleActions({
  activeRequests,
  anyAllowed,
  isPending,
  kindAllowed,
  kindRemaining,
  kindSetUp,
  left,
  onRequest,
  onSelect,
  parts,
  selected,
  title,
}: Readonly<{
  activeRequests: readonly OwnRequest[]
  anyAllowed: boolean
  isPending: boolean
  kindAllowed: boolean
  kindRemaining: RemainingRequests | undefined
  kindSetUp: boolean
  left: number | null
  onRequest: (parts: readonly string[]) => void
  onSelect: (parts: readonly string[]) => void
  parts: readonly RequestablePart[]
  selected: readonly string[]
  title: RequestableTitle
}>) {
  const t = useTranslate()
  const requestedByPart = new Map<string, OwnRequest>()
  for (const row of activeRequests) {
    if (row.part !== null) requestedByPart.set(row.part, row)
  }
  const choosable = new Set(
    parts
      .filter((part) => !requestedByPart.has(part.key) && !isCompleteHolding(part.holding))
      .map((part) => part.key),
  )
  const chosen = selected.filter((key) => choosable.has(key))
  const canChoose = kindAllowed && kindSetUp && choosable.size > 0
  const overLimit = left !== null && chosen.length > left
  const toggle = (key: string, checked: boolean) => {
    onSelect(checked ? [...chosen, key] : chosen.filter((item) => item !== key))
  }

  return (
    <Panel title={t('requests.title.seasons')}>
      <ul className="grid list-none gap-0 p-0">
        {parts.map((part) => {
          const requested = requestedByPart.get(part.key)
          const complete = isCompleteHolding(part.holding)
          return (
            <li
              className="flex flex-wrap items-baseline justify-between gap-2 border-b border-border py-row last:border-b-0"
              key={part.key}
            >
              {requested !== undefined ? (
                <>
                  <span className="text-body font-medium text-fg">{part.label}</span>
                  <RequestStatusLabel request={requested} />
                </>
              ) : complete ? (
                <>
                  <span className="text-body font-medium text-fg">{part.label}</span>
                  <HoldingMark holding={part.holding} />
                </>
              ) : kindAllowed && kindSetUp ? (
                <div className="flex flex-wrap items-baseline gap-3">
                  <Checkbox
                    isSelected={chosen.includes(part.key)}
                    label={part.label}
                    onChange={(checked) => toggle(part.key, checked)}
                  />
                  <HoldingMark holding={part.holding} showEpisodeCount />
                </div>
              ) : (
                <>
                  <span className="text-body font-medium text-fg">{part.label}</span>
                  <HoldingMark holding={part.holding} showEpisodeCount />
                </>
              )}
            </li>
          )
        })}
      </ul>

      {!kindAllowed ? (
        <p className="text-body text-fg-secondary">
          {anyAllowed ? kindNotAllowedMessage(t, title.kind) : t('requests.noneAllowed')}
        </p>
      ) : !kindSetUp ? (
        <p className="text-body text-fg-secondary">{notSetUpMessage(t, title.kind)}</p>
      ) : canChoose ? (
        <div className="grid gap-2">
          <div className="flex flex-wrap items-center gap-3">
            <Button
              isDisabled={chosen.length === 0 || overLimit}
              isPending={isPending}
              onPress={() => onRequest(chosen)}
              variant="primary"
            >
              {chosen.length === 0
                ? t('requests.title.request.seasons.none')
                : t('requests.title.request.seasons.count', { count: chosen.length })}
            </Button>
            {kindRemaining === undefined ? null : (
              <span className="tabular-nums text-body-sm text-fg-muted">
                {remainingLabel(t, kindRemaining)}
              </span>
            )}
          </div>
          {overLimit ? (
            <p className="text-body-sm text-fg-secondary" role="status">
              {left === 0 ? t('requests.title.noneLeft') : t('requests.title.overLimit', { left })}
            </p>
          ) : null}
        </div>
      ) : null}
    </Panel>
  )
}
