import { useQuery } from '@tanstack/react-query'

import { requestablePosterUrl } from '../../api/artwork'
import { myRequestDatesQuery } from '../../api/queries'
import type { RequestDate } from '../../api/reads'
import { kindLabel } from '../../i18n/host-words'
import { useI18n, useTranslate } from '../../i18n/i18n-context'
import {
  DataTable,
  EmptyState,
  Panel,
  Poster,
  StatusLabel,
  statusRailClass,
  type Column,
  type StatusTone,
} from '../../ui'
import {
  CalendarGridTable,
  CalendarLegend,
  useCalendarWindow,
  type CalendarPageProps,
} from '../calendar-page'
import { FilterBar } from '../filters'
import { ReadState } from '../read-state'
import { RequestTitleLink, TitleCell } from './request-cells'

/**
 * The Requester's calendar: dates of what they requested (audiobooks included)
 * and whether each is available, reusing the calendar grid and window controls
 * without any library reads or search buttons.
 */
export function RequestCalendar({ firstDay, onSearch, search }: Readonly<CalendarPageProps>) {
  const t = useTranslate()
  const { arrangement, controls, described, narrowNote, today, window } = useCalendarWindow(
    search,
    firstDay,
    onSearch,
  )
  const query = useQuery(myRequestDatesQuery(window.start, window.end))

  return (
    <Panel description={described(window.start, window.end)} title={t('calendar.title')}>
      <FilterBar view={controls}>{null}</FilterBar>
      <CalendarLegend
        items={[
          {
            hint: t('requests.calendar.legend.available'),
            label: t('requests.status.available'),
            tone: 'ok',
          },
          {
            hint: t('requests.calendar.legend.upcoming'),
            label: t('calendar.upcoming'),
            tone: 'active',
          },
          {
            hint: t('requests.calendar.legend.notAvailable'),
            label: t('requests.calendar.notAvailable'),
            tone: 'idle',
          },
        ]}
      />
      {narrowNote}
      <ReadState
        data={query.data}
        error={query.error}
        isPending={query.isPending}
        onRetry={() => void query.refetch()}
        pending="rows"
        subject={t('calendar.pending')}
      >
        {(entries) =>
          entries.length === 0 && arrangement === 'agenda' ? (
            <EmptyState title={t('requests.calendar.empty')} />
          ) : (
            <>
              {entries.length === 0 ? (
                <EmptyState title={t('requests.calendar.empty')} />
              ) : (
                <p aria-live="polite" className="tabular-nums text-body-sm text-fg-muted">
                  {t('calendar.total', { count: entries.length })}
                </p>
              )}
              {arrangement === 'agenda' ? (
                <RequestAgenda
                  described={described(window.start, window.end)}
                  entries={entries}
                  today={today}
                />
              ) : (
                <CalendarGridTable
                  described={described(window.start, window.end)}
                  end={window.end}
                  entries={entries}
                  eventKey={requestDateKey}
                  renderEvent={(row) => <RequestEvent row={row} today={today} />}
                  start={window.start}
                  today={today}
                  view={arrangement}
                />
              )}
            </>
          )
        }
      </ReadState>
    </Panel>
  )
}

function requestDateKey(row: RequestDate): string {
  return `${row.date}/${row.kind}/${row.namespace}/${row.value}/${row.part ?? ''}/${row.label ?? ''}`
}

function availabilityTone(row: RequestDate, today: string): StatusTone {
  if (row.available) return 'ok'
  return row.date > today ? 'active' : 'idle'
}

function AvailabilityPill({ row, today }: Readonly<{ row: RequestDate; today: string }>) {
  const t = useTranslate()
  const tone = availabilityTone(row, today)
  const label = row.available
    ? t('requests.status.available')
    : row.date > today
      ? t('calendar.upcoming')
      : t('requests.calendar.notAvailable')
  return <StatusLabel tone={tone}>{label}</StatusLabel>
}

function RequestAgenda({
  described,
  entries,
  today,
}: Readonly<{
  described: string
  entries: readonly RequestDate[]
  today: string
}>) {
  const t = useTranslate()
  const { formatDateTime } = useI18n()
  const columns: readonly Column<RequestDate>[] = [
    {
      cell: (row) =>
        formatDateTime(new Date(`${row.date}T00:00:00`), {
          day: 'numeric',
          month: 'short',
          relative: true,
          weekday: 'short',
          year: 'numeric',
        }),
      header: t('calendar.column.date'),
      id: 'date',
      mobilePriority: 'primary',
    },
    {
      cell: (row) => {
        const sub = row.label ?? row.partLabel
        return (
          <div className="flex min-w-0 items-baseline gap-3">
            <Poster
              alt={row.title}
              className="self-center"
              size="sm"
              src={requestablePosterUrl(row.kind, row.namespace, row.value)}
            />
            <TitleCell part={sub}>
              <RequestTitleLink
                className="text-body font-medium text-fg underline decoration-transparent hover:decoration-current"
                title={row}
              >
                {row.title}
              </RequestTitleLink>
            </TitleCell>
          </div>
        )
      },
      header: t('calendar.column.title'),
      id: 'title',
      mobilePriority: 'primary',
    },
    {
      cell: (row) => kindLabel(t, row.kind),
      header: t('filter.kind'),
      id: 'kind',
    },
    {
      cell: (row) => <AvailabilityPill row={row} today={today} />,
      header: t('calendar.column.state'),
      id: 'state',
      mobilePriority: 'primary',
    },
  ]
  return (
    <DataTable
      caption={t('calendar.caption', { window: described })}
      columns={columns}
      data-testid="calendar-entries"
      rowKey={requestDateKey}
      rows={entries}
    />
  )
}

function RequestEvent({ row, today }: Readonly<{ row: RequestDate; today: string }>) {
  const tone = availabilityTone(row, today)
  const sub = row.label ?? row.partLabel
  return (
    <div
      className={['grid gap-1.5 rounded-md px-2 py-1.5 wrap-anywhere', statusRailClass[tone]].join(
        ' ',
      )}
    >
      <div className="grid min-w-0 gap-0.5">
        <RequestTitleLink
          className="text-body font-medium text-fg underline decoration-transparent hover:decoration-current"
          title={row}
        >
          {row.title}
        </RequestTitleLink>
        {sub === null ? null : <span className="text-body-sm text-fg-secondary">{sub}</span>}
      </div>
      <div className="flex flex-wrap items-center gap-1">
        <AvailabilityPill row={row} today={today} />
      </div>
    </div>
  )
}
