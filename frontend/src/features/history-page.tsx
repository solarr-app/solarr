import { useQuery } from '@tanstack/react-query'
import { Link } from '@tanstack/react-router'
import { useState } from 'react'

import { historyQuery } from '../api/queries'
import type { HistoryRow, PageEnvelope } from '../api/reads'
import { BlockRelease } from './block-release'
import { FilterBar, TitleFilter, namedByRows, anyState } from './filters'
import { useQualityName } from './quality-name'
import { ReadState } from './read-state'
import { ReleaseName } from './release-name'
import { useResponsivePaging } from './responsive-paging'
import type { MessageKey } from '../i18n/catalog'
import { stateLabel, stateTone } from '../i18n/host-words'
import { useI18n, useTranslate, type Translate } from '../i18n/i18n-context'
import { librarySearchDefaults, type AcquisitionSearch } from '../routing/state'
import { usePermission } from '../shell/permissions'
import {
  EmptyState,
  Fact,
  FactLine,
  LongText,
  Pager,
  Panel,
  RowActions,
  Select,
  StatusLabel,
  type SelectOption,
  type PagerSize,
} from '../ui'
import { itemSubject } from './subject'

/**
 * What happened, newest first.
 *
 * Deliberately not the queue in a different colour. The two pages answered the
 * same question in the same shape — one table, the same six columns, the same
 * "Any state / Downloading / Imported / Failed" select — and a reader could not
 * tell them apart at a glance. They are different questions: the queue is what
 * is happening now and is a grid of live operational facts you act on, and this
 * is what already happened and is a dated log you read. So this is a
 * chronological list under day headings, timed rather than positioned, and its
 * vocabulary is past-tense events rather than present-tense states — a row here
 * recording `grabbed` is the moment a release *was grabbed*, not something that
 * is downloading, and calling it "Downloading" was the shared select's word,
 * not this page's.
 *
 * The host joins every transition to the acquisition it belongs to, so a row
 * says which title it was about rather than only an opaque acquisition id, and
 * keeps saying it once the download is removed from Downloads. One
 * removed before the host kept that still appears, unnamed.
 */
export type HistoryPageProps = {
  search: AcquisitionSearch
  onSearch: (next: Partial<AcquisitionSearch>) => void
}

export function HistoryPage({ onSearch, search }: HistoryPageProps) {
  const t = useTranslate()
  const update = onSearch
  const paging = useResponsivePaging(search.page, (page) => update({ page }), 'history')
  const query = useQuery(historyQuery({ ...search, page: paging.page, pageSize: paging.pageSize }))

  return (
    <Panel description={t('history.description')} title={t('history.title')}>
      <FilterBar
        chips={
          search.target === undefined ? null : (
            <TitleFilter
              named={namedByRows(query.data?.items)}
              onClear={() => update({ target: undefined })}
              target={search.target}
            />
          )
        }
      >
        <EventFilter onChange={(state) => update({ state })} value={search.state} />
      </FilterBar>
      <ReadState
        data={query.data}
        error={query.error}
        isPending={query.isPending}
        onRetry={() => void query.refetch()}
        pending="rows"
        subject={t('history.pending')}
      >
        {(page) => (
          <HistoryLog
            emptyTitle={t('history.empty')}
            onPage={(next) => update({ page: next })}
            size={paging.size}
            page={page}
          />
        )}
      </ReadState>
    </Panel>
  )
}

const ANY = 'any'

/** The event vocabulary, which is the state vocabulary in the past tense. */
const eventKeys: Readonly<Record<string, MessageKey>> = {
  failed: 'history.event.failed',
  grabbed: 'history.event.grabbed',
  imported: 'history.event.imported',
}

const events = ['grabbed', 'imported', 'failed'] as const

function eventLabel(t: Translate, state: string): string {
  const key = eventKeys[state]
  // A state this client has never seen falls through to the shared vocabulary,
  // which shows the host's own word rather than inventing one for it.
  return key === undefined ? stateLabel(t, state) : t(key)
}

export type EventFilterProps = {
  value: string | undefined
  onChange: (state: string | undefined) => void
}

/**
 * History's own filter, over the same URL parameter the queue filters on.
 *
 * It is not `StateFilter`: the values are the host's states, but the question
 * is "which event" rather than "which state", and sharing the control was what
 * made the two pages read as one page twice.
 */
function EventFilter({ onChange, value }: EventFilterProps) {
  const t = useTranslate()
  const options: SelectOption<string>[] = [
    { id: ANY, label: t('history.filter.event.any') },
    ...events.map((state) => ({ id: state, label: eventLabel(t, state) })),
  ]
  // An event that arrived from a link but is not one we offer stays selectable,
  // so the URL and the control never disagree about what is being shown.
  if (value !== undefined && !options.some((option) => option.id === value)) {
    options.push({ id: value, label: eventLabel(t, value) })
  }
  return (
    <Select
      className="w-full sm:w-auto sm:min-w-40"
      isActive={value !== undefined}
      label={t('history.filter.event')}
      onChange={(next) => onChange(next === ANY ? undefined : next)}
      options={options}
      value={value ?? ANY}
    />
  )
}

/**
 * The instant a row was written, or null where there is none to read.
 *
 * Null covers both a row the host never dated — every row written before it
 * recorded a time, which no migration can date afterwards — and a value this
 * client cannot parse. Both are "the time is unknown", and neither is worth
 * guessing at: a substitute would read as a measurement.
 */
function instantOf(row: HistoryRow): Date | null {
  const recorded = row.recorded ?? null
  if (recorded === null) return null
  const at = new Date(recorded)
  return Number.isNaN(at.getTime()) ? null : at
}

type DayGroup = {
  key: string
  day: Date | null
  rows: HistoryRow[]
}

/**
 * Consecutive rows that share a calendar day, in the order the host answered.
 *
 * Consecutive, not gathered: the host orders history and this page never
 * reorders it, so a day that appears twice in one page is shown twice rather
 * than silently merged into a single heading that would misstate the sequence.
 * Undated rows group together the same way, which is what gives them a heading
 * that states the fact instead of a blank cell that hides it.
 */
function dayGroups(rows: readonly HistoryRow[]): DayGroup[] {
  const groups: DayGroup[] = []
  for (const row of rows) {
    const at = instantOf(row)
    const key = at === null ? 'unknown' : at.toDateString()
    const open = groups.at(-1)
    if (open !== undefined && open.key === key) open.rows.push(row)
    else groups.push({ day: at, key, rows: [row] })
  }
  return groups
}

export type HistoryLogProps = {
  page: PageEnvelope<HistoryRow>
  onPage: (page: number) => void
  /** The rows-per-page choice, where this list offers one. */
  size?: PagerSize | undefined
  emptyTitle: string
  /**
   * The log is one title's own, so the title goes without saying and each row
   * leads with the items it concerns: an episode, where the title is a series.
   */
  isOneTitle?: boolean
}

/** The dated log, shared by the History page and a title's own history. */
export function HistoryLog({
  emptyTitle,
  isOneTitle = false,
  onPage,
  page,
  size,
}: Readonly<HistoryLogProps>) {
  const t = useTranslate()
  const { formatDateTime } = useI18n()
  if (page.items.length === 0) return <EmptyState title={emptyTitle} />
  return (
    <>
      <p aria-live="polite" className="tabular-nums text-body-sm text-fg-muted">
        {t('history.total', { count: page.total })}
      </p>
      {/* A named region, so the log is somewhere a screen reader can jump to
          rather than something it walks into. */}
      <div
        aria-label={t('history.caption')}
        className="grid min-w-0 gap-4"
        data-testid="history-rows"
        role="region"
      >
        {dayGroups(page.items).map((group, index) => (
          <section className="grid min-w-0 gap-1" key={`${group.key}:${index}`}>
            <h3 className="text-label text-fg-secondary">
              {group.day === null
                ? t('history.day.unknown')
                : formatDateTime(group.day, { dateStyle: 'full', relative: true })}
            </h3>
            <ol className="grid min-w-0 list-none gap-0 p-0">
              {group.rows.map((row) => (
                <Entry
                  isOneTitle={isOneTitle}
                  key={`${row.acquisition}/${row.position}`}
                  row={row}
                />
              ))}
            </ol>
          </section>
        ))}
      </div>
      <Pager onPage={onPage} page={page.page} pages={page.pages} size={size} total={page.total} />
    </>
  )
}

function Entry({ isOneTitle, row }: Readonly<{ row: HistoryRow; isOneTitle: boolean }>) {
  const t = useTranslate()
  const { formatDateTime, formatNumber } = useI18n()
  const qualityName = useQualityName()
  const canManage = usePermission('library.manage')
  const [blocking, setBlocking] = useState(false)
  const at = instantOf(row)
  const title = row.title.length > 0 ? row.title : t('queue.unknownTitle')
  // Blocking needs the acquisition record (ADR-0046 Decision 7), which is gone
  // once the row says the download was removed.
  const blockable = canManage && !row.removed && row.releaseTitle !== null
  return (
    // One event reads as one sentence: when, what happened, to which title,
    // then which release in which quality and, for a failure, the host's
    // reason. Everything a person can do sits at the trailing edge; the rest
    // of the record stays one disclosure away.
    <li className="grid min-w-0 gap-1 border-b border-border py-row">
      <div className="flex min-w-0 flex-wrap items-baseline justify-between gap-x-3 gap-y-1">
        {/* On a phone the actions go under the sentence, which needs the width. */}
        <div className="grid min-w-0 flex-1 basis-full gap-0.5 sm:basis-0">
          <div className="flex min-w-0 flex-wrap items-baseline gap-x-3 gap-y-1">
            {at === null ? (
              // Stated on the row as well as on the heading above it: a row
              // read on its own still has to say nobody measured when it
              // happened.
              <span className="text-body-sm text-fg-muted">{t('history.time.unknown')}</span>
            ) : (
              <time
                className="text-body-sm text-fg-secondary tabular-nums"
                dateTime={row.recorded ?? ''}
              >
                {formatDateTime(at, { timeStyle: 'short' })}
              </time>
            )}
            <StatusLabel tone={stateTone(row.state)}>{eventLabel(t, row.state)}</StatusLabel>
            {isOneTitle ? (
              row.itemSummary === '' ? null : (
                <span className="min-w-0 font-medium text-fg">{row.itemSummary}</span>
              )
            ) : row.owner === null || row.key === null ? (
              <span className="text-fg-muted">{t('history.removed')}</span>
            ) : (
              <Link
                className="min-w-0 font-medium text-fg underline decoration-transparent hover:decoration-current"
                params={{ key: row.key, owner: row.owner }}
                search={librarySearchDefaults}
                to="/library/$owner/$key"
              >
                {title}
              </Link>
            )}
            {isOneTitle || row.itemSummary === '' ? null : (
              <span className="min-w-0 text-fg-secondary">{row.itemSummary}</span>
            )}
          </div>
          {row.releaseTitle === null && row.quality === null ? null : (
            // Which release, in which quality, on one line: the question
            // History answers is as often "which one was that" as "what
            // happened".
            <FactLine>
              {row.releaseTitle === null ? null : (
                <Fact className="text-fg">
                  <ReleaseName>{row.releaseTitle}</ReleaseName>
                </Fact>
              )}
              {row.quality === null ? null : <Fact>{qualityName(row.quality)}</Fact>}
            </FactLine>
          )}
          {row.state === 'failed' && row.message.length > 0 ? (
            // Its own line, outside the fact line's clipped gutter, so a long
            // reason's disclosure keeps its whole focus ring.
            <LongText className="text-body-sm text-status-critical" text={row.message} />
          ) : null}
        </div>
        {row.target === null && !blockable ? null : (
          <div className="flex min-w-min items-baseline gap-2">
            {row.target === null ? null : row.removed ? (
              <span className="text-body-sm whitespace-nowrap text-fg-muted">
                {t('history.removed')}
              </span>
            ) : (
              // To the download behind the event, where it can still be acted
              // on: Downloads narrowed to this title, finished ones included.
              <Link
                aria-label={t('history.downloads.label', { title })}
                className="text-body-sm whitespace-nowrap text-accent underline"
                search={{ page: 1, state: anyState, target: row.target }}
                to="/queue"
              >
                {t('history.downloads')}
              </Link>
            )}
            {blockable ? (
              <div className="-my-2">
                <RowActions
                  more={{
                    actions: [
                      {
                        icon: 'block',
                        id: 'block',
                        label: t('block.action'),
                        onAction: () => setBlocking(true),
                      },
                    ],
                    label: t('row.more.label', { subject: itemSubject(title, row.itemSummary) }),
                    tooltip: t('row.more'),
                  }}
                />
              </div>
            ) : null}
            {blockable && row.releaseTitle !== null ? (
              // Blocking from history never clears the queue entry: this is a
              // log, and whether that entry still exists is the queue's to say.
              <BlockRelease
                canRemove={false}
                isOpen={blocking}
                onOpenChange={setBlocking}
                subjects={[{ id: row.acquisition, label: row.releaseTitle }]}
              />
            ) : null}
          </div>
        )}
      </div>
      <details className="grid min-w-0 gap-1">
        <summary className="w-fit cursor-default text-body-sm text-fg-secondary">
          <span aria-hidden="true">{t('history.detail.summary')}</span>
          <span className="sr-only">
            {t('history.detail', { event: eventLabel(t, row.state), title })}
          </span>
        </summary>
        {/* The record's technical details: item keys and the acquisition
            number stay here, one disclosure away from the sentence.
            The release, quality and a failure's reason are on the row. */}
        <dl
          className="grid min-w-0 grid-cols-[auto_minmax(0,1fr)] gap-x-3 gap-y-0.5 pt-1"
          data-identifiers="allowed"
          data-testid={`history-detail-${row.acquisition}-${row.position}`}
        >
          <DetailFact
            label={t('history.detail.items')}
            value={row.items.length === 0 ? t('common.none') : row.items.join(', ')}
          />
          {row.state === 'failed' && row.message.length > 0 ? null : (
            <DetailFact
              label={t('history.detail.message')}
              value={row.message.length > 0 ? row.message : t('history.detail.silent')}
            />
          )}
          <DetailFact label={t('history.detail.acquisition')} value={row.acquisition} />
          <DetailFact
            label={t('history.column.position')}
            value={formatNumber(row.position, { useGrouping: false })}
          />
        </dl>
      </details>
    </li>
  )
}

function DetailFact({ label, value }: Readonly<{ label: string; value: string }>) {
  return (
    <>
      <dt className="text-body-sm text-fg-muted">{label}</dt>
      <dd className="m-0 min-w-0 break-words text-body-sm text-fg">{value}</dd>
    </>
  )
}
