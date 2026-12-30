import { useQuery } from '@tanstack/react-query'
import { useRef, useState } from 'react'

import { requestablePosterUrl } from '../../api/artwork'
import { myRequestsQuery, remainingRequestsQuery, searchRequestableQuery } from '../../api/queries'
import type { OwnRequest, RemainingRequests, RequestCandidate } from '../../api/reads'
import { kindLabel } from '../../i18n/host-words'
import { useI18n, useTranslate } from '../../i18n/i18n-context'
import {
  Badge,
  Button,
  DataTable,
  EmptyState,
  Panel,
  Poster,
  RadioGroup,
  TextField,
  type Column,
} from '../../ui'
import { CandidateCredits } from '../add-page'
import { ReadState } from '../read-state'
import { titleWithYear } from '../subject'
import {
  HoldingMark,
  loadFailure,
  notSetUpMessage,
  remainingLabel,
  requestKindSwitchLabel,
} from './request-status'
import { RequestTitleLink, statusAndDateColumns, TitleCell } from './request-cells'

/**
 * A Requester's start page: search allowed media types, see what is left this
 * week, and follow the status of their own requests.
 */
export function MyRequestsPage() {
  const t = useTranslate()
  const remaining = useQuery(remainingRequestsQuery())
  const mine = useQuery(myRequestsQuery())
  const [selectedKind, setSelectedKind] = useState<string | null>(null)
  const [draft, setDraft] = useState('')
  const [submittedTerm, setSubmittedTerm] = useState('')
  const form = useRef<HTMLFormElement>(null)

  const allowed: readonly RemainingRequests[] = remaining.data ?? []
  const current = allowed.find((entry) => entry.kind === selectedKind) ?? allowed[0] ?? null
  const activeKind = current?.kind ?? ''
  const searching = current !== null && current.setUp && submittedTerm.length > 0

  const search = useQuery({
    ...searchRequestableQuery(activeKind, submittedTerm),
    enabled: searching,
  })

  const backToRequests = () => {
    setDraft('')
    setSubmittedTerm('')
    // The button goes with the results; the search field is where it led from.
    form.current?.querySelector('input')?.focus()
  }

  return (
    <div className="grid gap-4">
      <Panel title={t('requests.list.title')}>
        <ReadState
          data={remaining.data}
          describe={(error) => loadFailure(t, error)}
          error={remaining.error}
          isPending={remaining.isPending}
          onRetry={() => void remaining.refetch()}
          // The list below stands for the wait.
          pending="none"
          subject={t('requests.list.pending')}
        >
          {() =>
            allowed.length === 0 ? (
              <p className="text-body text-fg-secondary" role="status">
                {t('requests.noneAllowed')}
              </p>
            ) : (
              <div className="grid gap-3">
                <div className="flex flex-wrap items-end gap-3">
                  <RadioGroup
                    label={t('requests.kind.label')}
                    labelHidden
                    onChange={(kind) => {
                      setSelectedKind(kind)
                      // Switching media type clears any previous search results.
                      setSubmittedTerm('')
                    }}
                    options={allowed.map((entry) => ({
                      label: requestKindSwitchLabel(t, entry.kind),
                      value: entry.kind,
                    }))}
                    value={activeKind}
                  />
                  {current !== null && current.setUp ? (
                    <form
                      aria-label={t('requests.search.label')}
                      className="min-w-[16rem] flex-1 sm:max-w-[32rem]"
                      onSubmit={(event) => {
                        event.preventDefault()
                        const trimmed = draft.trim()
                        setSubmittedTerm(trimmed)
                      }}
                      ref={form}
                    >
                      <TextField
                        action={
                          <Button type="submit" variant="primary">
                            {t('requests.search.submit')}
                          </Button>
                        }
                        className="min-w-0"
                        label={t('requests.search.label')}
                        labelHidden
                        onChange={(value) => {
                          setDraft(value)
                          if (value.trim().length === 0) setSubmittedTerm('')
                        }}
                        placeholder={t('requests.search.placeholder')}
                        type="search"
                        value={draft}
                        variant="search"
                      />
                    </form>
                  ) : null}
                </div>
                {current === null ? null : current.setUp ? (
                  <p className="tabular-nums text-body-sm text-fg-muted">
                    {remainingLabel(t, current)}
                  </p>
                ) : (
                  <p className="text-body text-fg-secondary" role="status">
                    {notSetUpMessage(t, current.kind)}
                  </p>
                )}
              </div>
            )
          }
        </ReadState>

        {searching ? (
          <SearchResults
            candidates={search.data}
            error={search.error}
            isPending={search.isPending}
            onClear={backToRequests}
            onRetry={() => void search.refetch()}
            term={submittedTerm}
          />
        ) : (
          <ReadState
            data={mine.data}
            describe={(error) => loadFailure(t, error)}
            error={mine.error}
            isPending={mine.isPending}
            onRetry={() => void mine.refetch()}
            pending="rows"
            subject={t('requests.list.pending')}
          >
            {(rows) => <MyRequestsList rows={rows} />}
          </ReadState>
        )}
      </Panel>
    </div>
  )
}

function SearchResults({
  candidates,
  error,
  isPending,
  onClear,
  onRetry,
  term,
}: Readonly<{
  candidates: readonly RequestCandidate[] | undefined
  error: Error | null
  isPending: boolean
  onClear: () => void
  onRetry: () => void
  term: string
}>) {
  const t = useTranslate()
  return (
    <div className="grid gap-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <Button onPress={onClear} variant="secondary">
          {t('requests.search.back')}
        </Button>
      </div>
      <ReadState
        data={candidates}
        describe={(failure) => loadFailure(t, failure)}
        error={error}
        isPending={isPending}
        onRetry={onRetry}
        pending="rows"
        subject={t('requests.search.pending')}
      >
        {(list) =>
          list.length === 0 ? (
            <EmptyState title={t('requests.search.empty', { term })} />
          ) : (
            <>
              <p aria-live="polite" className="tabular-nums text-body-sm text-fg-muted">
                {t('requests.search.count', { count: list.length })}
              </p>
              <ul className="grid list-none gap-0 p-0" data-testid="request-search-results">
                {list.map((candidate) => (
                  <CandidateRow
                    candidate={candidate}
                    key={`${candidate.kind}:${candidate.namespace}:${candidate.value}`}
                  />
                ))}
              </ul>
            </>
          )
        }
      </ReadState>
    </div>
  )
}

function CandidateRow({ candidate }: Readonly<{ candidate: RequestCandidate }>) {
  const t = useTranslate()
  const title = titleWithYear(candidate.title, candidate.year)
  return (
    <li className="grid min-w-0 grid-cols-[auto_minmax(0,1fr)] items-start gap-3 border-b border-border py-row">
      <Poster
        alt={candidate.title}
        size="sm"
        src={
          candidate.hasPoster
            ? requestablePosterUrl(candidate.kind, candidate.namespace, candidate.value)
            : null
        }
      />
      <div className="grid min-w-0 gap-1">
        <div className="flex flex-wrap items-baseline gap-2">
          <RequestTitleLink
            className="text-title text-fg underline decoration-transparent hover:text-accent hover:decoration-current"
            title={candidate}
          >
            {title}
          </RequestTitleLink>
          <Badge>{kindLabel(t, candidate.kind)}</Badge>
          <HoldingMark holding={candidate.holding} />
        </div>
        <CandidateCredits candidate={candidate} />
        {candidate.overview.length === 0 ? null : (
          <p className="text-body-sm text-fg-secondary">{candidate.overview}</p>
        )}
      </div>
    </li>
  )
}

function MyRequestsList({ rows }: Readonly<{ rows: readonly OwnRequest[] }>) {
  const { formatDateTime, t } = useI18n()
  if (rows.length === 0) {
    return <EmptyState title={t('requests.list.empty')} />
  }
  const columns: readonly Column<OwnRequest>[] = [
    {
      cell: (row) => (
        <TitleCell part={row.partLabel}>
          <RequestTitleLink
            className="text-body font-medium text-fg underline decoration-transparent hover:text-accent hover:decoration-current"
            title={row}
          >
            {titleWithYear(row.title, row.year)}
          </RequestTitleLink>
        </TitleCell>
      ),
      header: t('requests.list.column.title'),
      id: 'title',
      mobilePriority: 'primary',
    },
    {
      cell: (row) => <Badge>{kindLabel(t, row.kind)}</Badge>,
      header: t('requests.list.column.kind'),
      id: 'kind',
    },
    ...statusAndDateColumns<OwnRequest>(t, formatDateTime),
  ]
  return (
    <DataTable
      caption={t('requests.list.caption')}
      columns={columns}
      data-testid="my-requests-list"
      rowKey={(row) => String(row.id)}
      rows={rows}
    />
  )
}
