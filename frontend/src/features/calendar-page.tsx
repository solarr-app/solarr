import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Link } from '@tanstack/react-router'
import { useState, type ReactNode } from 'react'

import { targetPosterUrl } from '../api/artwork'
import { useStartSearchOperation } from '../api/mutations'
import { calendarQuery, targetQuery } from '../api/queries'
import type { CalendarRow, CalendarWindow } from '../api/reads'
import { useMediaQuery } from '../design/use-media-query'
import { FilterBar, KindFilter, MonitoredFilter } from './filters'
import { useAcquisition, useShownSearch } from './media-kinds'
import { ReadState } from './read-state'
import { itemName } from './subject'
import { WriteState } from './write-state'
import type { MessageKey } from '../i18n/catalog'
import { kindLabel } from '../i18n/host-words'
import { useI18n, useTranslate } from '../i18n/i18n-context'
import {
  agendaLengths,
  type AgendaDays,
  calendarViews,
  calendarWindowOf,
  daysInWindow,
  localIsoDate,
  shiftCalendarAnchor,
  type CalendarView,
} from '../routing/search'
import { librarySearchDefaults, type CalendarSearch } from '../routing/state'
import { usePermission } from '../shell/permissions'
import {
  Badge,
  Button,
  DataTable,
  Disclosure,
  EmptyState,
  Icon,
  Panel,
  Poster,
  RadioGroup,
  Select,
  StatusLabel,
  statusRailClass,
  Toast,
  Tooltip,
  type Column,
  type StatusTone,
} from '../ui'

/**
 * The combined calendar.
 *
 * One window, both media types, and the host decides what is dated: an episode
 * by its air date, a target by a provider's release date. The arrangement and
 * the day it is anchored to are both URL state, so a month a person wants to
 * show someone else is a link to that month and not to "whatever is current".
 *
 * Condition is written, not painted. Colour is added to a word that already
 * says the same thing, which is what keeps the grid readable in a high-contrast
 * theme, under colour vision deficiency and to a screen reader — the failure
 * upstream apologises for with a colour-impaired toggle.
 */
export type CalendarPageProps = {
  search: CalendarSearch
  /** The day weeks open on, 1 (Monday) to 7 (Sunday): the reader's, else the locale's. */
  firstDay: number
  onSearch: (next: Partial<CalendarSearch>) => void
}

/**
 * Below this the month and week grids fall back to the agenda.
 *
 * Seven columns of three-line events at a phone's 390px is 55px a day: the
 * titles truncate to nothing and the grid stops answering the question it
 * exists for. A list of the same window is the honest narrow rendering.
 */
export const calendarGridQuery = '(min-width: 48rem)'

/** How many events a day cell shows before the rest become one count. */
const cellBudget: Readonly<Record<CalendarView, number>> = { agenda: 0, month: 3, week: 8 }

/**
 * What the host's answer says about one dated thing, as a word.
 *
 * The host derives it from `monitored`, `has_file` and `date` against its own
 * date, the one its search sweep and Wanted decide on: the browser's
 * date may differ near midnight. The row has no acquisition state, so
 * "downloading" is not among these: a grid cannot claim a download the read it
 * came from never mentioned.
 */
export type CalendarState = CalendarRow['state']

/** Reading order for the legend: earliest condition first, then settled ones. */
export const calendarStates = [
  'upcoming',
  'awaiting',
  'missing',
  'present',
  'notMonitored',
] as const satisfies readonly CalendarState[]

const stateTone: Readonly<Record<CalendarState, StatusTone>> = {
  awaiting: 'attention',
  missing: 'critical',
  notMonitored: 'idle',
  present: 'ok',
  upcoming: 'active',
}

const stateLabelKey: Readonly<Record<CalendarState, MessageKey>> = {
  awaiting: 'calendar.awaiting',
  missing: 'calendar.missing',
  notMonitored: 'library.notMonitored',
  present: 'calendar.present',
  upcoming: 'calendar.upcoming',
}

const stateHintKey: Readonly<Record<CalendarState, MessageKey>> = {
  awaiting: 'calendar.legend.awaiting',
  missing: 'calendar.legend.missing',
  notMonitored: 'calendar.legend.notMonitored',
  present: 'calendar.legend.present',
  upcoming: 'calendar.legend.upcoming',
}

export function CalendarPage({ firstDay, onSearch, search: asked }: CalendarPageProps) {
  const search = useShownSearch(asked)
  const t = useTranslate()
  const { arrangement, controls, described, narrowNote, today, window } = useCalendarWindow(
    search,
    firstDay,
    onSearch,
  )
  const query = useQuery(
    calendarQuery({ ...window, kind: search.kind, monitored: search.monitored }),
  )

  return (
    <Panel description={described(window.start, window.end)} title={t('calendar.title')}>
      <FilterBar view={controls}>
        <KindFilter onChange={(kind) => onSearch({ kind })} value={search.kind} />
        <MonitoredFilter
          onChange={(monitored) => onSearch({ monitored })}
          value={search.monitored}
        />
      </FilterBar>
      {/* With the grid, not below it: a legend a reader has to scroll past the
          thing it explains to reach is the specific upstream failure. */}
      <CalendarLegend
        items={calendarStates.map((state) => ({
          hint: t(stateHintKey[state]),
          label: t(stateLabelKey[state]),
          tone: stateTone[state],
        }))}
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
        {(answer) => (
          <Entries
            answer={answer}
            described={described(answer.start, answer.end)}
            today={today}
            view={arrangement}
          />
        )}
      </ReadState>
    </Panel>
  )
}

/**
 * What both calendars make of the search: the days asked for, how they can be
 * arranged on this screen, and the controls that move through them.
 */
export function useCalendarWindow(
  search: CalendarSearch,
  firstDay: number,
  onSearch: CalendarPageProps['onSearch'],
) {
  const t = useTranslate()
  const { formatDateTime } = useI18n()
  const window = calendarWindowOf(search.view, search.anchor, {
    agendaDays: search.days,
    firstDay,
  })
  // A grid the reader's screen cannot hold falls back to the list of the same
  // window rather than to a narrower lie about the same seven columns.
  const roomForGrid = useMediaQuery(calendarGridQuery)
  const arrangement: CalendarView = search.view === 'agenda' || roomForGrid ? search.view : 'agenda'
  const today = localIsoDate(new Date())

  const move = (steps: number) => {
    onSearch({ anchor: shiftCalendarAnchor(search.view, search.anchor, steps, search.days) })
  }

  const described = (start: string, end: string) =>
    t('calendar.window', {
      end: formatDateTime(new Date(`${end}T00:00:00`), { dateStyle: 'medium' }),
      start: formatDateTime(new Date(`${start}T00:00:00`), { dateStyle: 'medium' }),
    })

  const controls = (
    <CalendarWindowControls
      days={search.days}
      onDays={(days) => onSearch({ days })}
      onMove={move}
      onToday={() => onSearch({ anchor: today })}
      onView={(view) => onSearch({ view })}
      view={search.view}
    />
  )
  const narrowNote =
    arrangement === search.view ? null : (
      <p className="text-body-sm text-fg-muted">{t('calendar.grid.narrow')}</p>
    )

  return { arrangement, controls, described, narrowNote, today, window }
}

/** Every condition a calendar can show, stated once, above the grid. */
export function CalendarLegend({
  items,
}: Readonly<{ items: readonly { hint: string; label: string; tone: StatusTone }[] }>) {
  const t = useTranslate()
  return (
    <div aria-label={t('calendar.legend')} className="grid gap-1.5" role="group">
      <p className="text-label text-fg-secondary">{t('calendar.legend')}</p>
      <ul className="flex flex-wrap gap-x-4 gap-y-1.5">
        {items.map((item) => (
          <li className="flex items-center gap-2" key={item.label}>
            <StatusLabel tone={item.tone}>{item.label}</StatusLabel>
            <span className="text-body-sm text-fg-muted">{item.hint}</span>
          </li>
        ))}
      </ul>
    </div>
  )
}

type EntriesProps = {
  answer: CalendarWindow
  described: string
  today: string
  view: CalendarView
}

function Entries({ answer, described, today, view }: Readonly<EntriesProps>) {
  const t = useTranslate()
  // The count is announced whichever arrangement is showing, and an imported
  // library whose source carried no air dates says so rather than showing an
  // empty grid with no explanation.
  const counted =
    answer.entries.length === 0 ? (
      <EmptyState title={t('calendar.empty')} />
    ) : (
      <p aria-live="polite" className="tabular-nums text-body-sm text-fg-muted">
        {t('calendar.total', { count: answer.entries.length })}
      </p>
    )
  return (
    <>
      {counted}
      {view === 'agenda' ? (
        answer.entries.length === 0 ? null : (
          <Agenda answer={answer} described={described} />
        )
      ) : (
        <Grid answer={answer} described={described} today={today} view={view} />
      )}
    </>
  )
}

function Agenda({ answer, described }: Readonly<Omit<EntriesProps, 'today' | 'view'>>) {
  const t = useTranslate()
  const { formatDateTime } = useI18n()
  const canManage = usePermission('library.manage')
  const columns: readonly Column<CalendarRow>[] = [
    {
      cell: (row: CalendarRow) =>
        // `dateStyle` cannot be combined with `weekday`, so the parts are
        // named: a calendar row is read by its day of the week. Today and
        // the days either side read as words, as Sonarr's agenda does,
        // unless the reader turned relative dates off.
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
      // The item under its title, as Wanted pairs them: a movie's one item
      // is its title, and an Item column repeated every film.
      cell: (row: CalendarRow) => (
        <div className="flex min-w-0 items-baseline gap-3">
          <Poster
            alt={row.title}
            className="self-center"
            size="sm"
            src={targetPosterUrl(row.owner, row.key)}
          />
          <span className="grid min-w-0 gap-0.5">
            <TargetLink row={row} />
            {row.label === row.title ? null : (
              <span className="text-body-sm text-fg-secondary">{itemName(row)}</span>
            )}
          </span>
        </div>
      ),
      header: t('calendar.column.title'),
      id: 'title',
      mobilePriority: 'primary',
    },
    {
      cell: (row: CalendarRow) => kindLabel(t, row.kind),
      header: t('filter.kind'),
      id: 'kind',
    },
    {
      cell: (row: CalendarRow) => <StatePill row={row} />,
      header: t('calendar.column.state'),
      id: 'state',
      mobilePriority: 'primary',
    },
    ...(canManage
      ? [
          {
            cell: (row: CalendarRow) => <CalendarSearchAction row={row} />,
            header: t('wanted.column.actions'),
            id: 'actions',
            role: 'actions' as const,
          },
        ]
      : []),
  ]
  return (
    <DataTable
      caption={t('calendar.caption', { window: described })}
      columns={columns}
      data-testid="calendar-entries"
      rowKey={(row) => `${row.date}/${row.target}/${row.label}`}
      rows={answer.entries}
    />
  )
}

/** Previous/Today/Next, view switch and agenda-length controls. */
function CalendarWindowControls({
  days,
  onDays,
  onMove,
  onToday,
  onView,
  view,
}: Readonly<{
  days: AgendaDays
  onDays: (days: AgendaDays) => void
  onMove: (steps: number) => void
  onToday: () => void
  onView: (view: CalendarView) => void
  view: CalendarView
}>) {
  const t = useTranslate()
  return (
    <>
      <div aria-label={t('calendar.moveWindow')} className="flex items-center gap-1" role="group">
        <Button onPress={() => onMove(-1)} variant="secondary">
          {t('calendar.previousWindow')}
        </Button>
        <Button onPress={onToday} variant="secondary">
          {t('calendar.today')}
        </Button>
        <Button onPress={() => onMove(1)} variant="secondary">
          {t('calendar.nextWindow')}
        </Button>
      </div>
      <RadioGroup
        label={t('calendar.view')}
        labelHidden
        onChange={onView}
        options={calendarViews.map((option) => ({
          label: t(`calendar.view.${option}`),
          value: option,
        }))}
        value={view}
      />
      {view === 'agenda' ? (
        <Select
          label={t('calendar.agendaDays')}
          labelHidden
          onChange={(next) => onDays(Number(next) as AgendaDays)}
          options={agendaLengths.map((option) => ({
            id: String(option),
            label: t('calendar.agendaDays.option', { count: option }),
          }))}
          value={String(days)}
        />
      ) : null}
    </>
  )
}

/** One row of the grid: the seven days of one week, in the locale's order. */
type GridWeek = { key: string; days: readonly string[] }

/**
 * The window as a real table, one column per weekday.
 *
 * Generic over the entry shape so both the library calendar and the Requester's
 * calendar share the same grid geometry, day cells and overflow disclosure.
 */
export function CalendarGridTable<TEntry extends { date: string }>({
  described,
  end,
  entries,
  eventKey,
  renderEvent,
  start,
  today,
  view,
}: Readonly<{
  described: string
  end: string
  entries: readonly TEntry[]
  eventKey: (entry: TEntry) => string
  renderEvent: (entry: TEntry) => ReactNode
  start: string
  today: string
  view: CalendarView
}>) {
  const t = useTranslate()
  const { formatDateTime } = useI18n()
  const days = daysInWindow(start, end)
  const dated = new Map<string, TEntry[]>()
  for (const row of entries) {
    const day = dated.get(row.date)
    if (day === undefined) dated.set(row.date, [row])
    else day.push(row)
  }
  const weeks: GridWeek[] = []
  for (let index = 0; index < days.length; index += 7) {
    const week = days.slice(index, index + 7)
    weeks.push({ days: week, key: week[0] ?? String(index) })
  }
  const heading = weeks[0]?.days ?? []
  const month = view === 'month' ? monthOf(days) : ''
  const columns: readonly Column<GridWeek>[] = heading.map((day, index) => ({
    cell: (week: GridWeek) => {
      const date = week.days[index]
      if (date === undefined) return null
      return (
        <DayCell
          budget={cellBudget[view]}
          date={date}
          eventKey={eventKey}
          month={month}
          renderEvent={renderEvent}
          rows={dated.get(date) ?? []}
          today={today}
        />
      )
    },
    header: formatDateTime(new Date(`${day}T00:00:00`), { weekday: 'short' }),
    id: day,
  }))
  return (
    <DataTable
      caption={t('calendar.grid.caption', { window: described })}
      columns={columns}
      data-testid="calendar-grid"
      equalColumns
      rowKey={(week) => week.key}
      rows={weeks}
    />
  )
}

function Grid({ answer, described, today, view }: Readonly<EntriesProps>) {
  return (
    <CalendarGridTable
      described={described}
      end={answer.end}
      entries={answer.entries}
      eventKey={(row) => `${row.target}/${row.label}`}
      renderEvent={(row) => <Event row={row} />}
      start={answer.start}
      today={today}
      view={view}
    />
  )
}

/**
 * The month the window is mostly about.
 *
 * A month grid opens and closes on days belonging to the months either side of
 * it. Naming the majority month lets those days be shown as what they are —
 * present, dateable, but not part of the month being read.
 */
function monthOf(days: readonly string[]): string {
  const counts = new Map<string, number>()
  for (const day of days) {
    const month = day.slice(0, 7)
    counts.set(month, (counts.get(month) ?? 0) + 1)
  }
  let best = ''
  let seen = 0
  for (const [month, count] of counts) {
    if (count > seen) {
      best = month
      seen = count
    }
  }
  return best
}

type DayCellProps<TEntry> = {
  date: string
  month: string
  rows: readonly TEntry[]
  today: string
  budget: number
  eventKey: (entry: TEntry) => string
  renderEvent: (entry: TEntry) => ReactNode
}

/**
 * One day of the grid, bounded.
 *
 * A season premiere week can put a dozen episodes on one day, and a cell that
 * grows to hold them stretches every other cell in its row. So the cell shows
 * a fixed few and collapses the rest behind their own count, the same budget
 * rule the target page applies to its sections — including that the collapsed
 * events are absent from the document until someone opens them.
 */
function DayCell<TEntry>({
  budget,
  date,
  eventKey,
  month,
  renderEvent,
  rows,
  today,
}: Readonly<DayCellProps<TEntry>>) {
  const t = useTranslate()
  const { formatDateTime } = useI18n()
  const shown = rows.slice(0, budget)
  const rest = rows.slice(budget)
  const outside = month !== '' && !date.startsWith(month)
  const isToday = date === today
  return (
    <div
      className={[
        'grid min-w-0 gap-1.5',
        isToday ? 'rounded-md bg-accent-surface/25 p-1.5 ring-1 ring-inset ring-accent/35' : '',
      ]
        .join(' ')
        .trimEnd()}
    >
      <p className="flex flex-wrap items-baseline gap-x-2 gap-y-1">
        <span
          className={[
            'text-label',
            // A day of a neighbouring month is quieter, not faded: faded text
            // falls below text contrast.
            isToday ? 'font-semibold text-accent' : outside ? 'text-fg-muted' : 'text-fg-secondary',
          ].join(' ')}
        >
          {formatDateTime(new Date(`${date}T00:00:00`), { day: 'numeric', month: 'short' })}
        </span>
        {isToday ? <Badge tone="accent">{t('calendar.today')}</Badge> : null}
        <span className="sr-only">
          {t('calendar.grid.day', {
            count: rows.length,
            date: formatDateTime(new Date(`${date}T00:00:00`), { dateStyle: 'full' }),
          })}
        </span>
      </p>
      {shown.map((row) => (
        <div key={eventKey(row)}>{renderEvent(row)}</div>
      ))}
      {rest.length === 0 ? null : (
        <Disclosure
          data-testid={`calendar-more-${date}`}
          label={t('calendar.grid.more', { count: rest.length })}
        >
          <div className="grid gap-1.5">
            {rest.map((row) => (
              <div key={eventKey(row)}>{renderEvent(row)}</div>
            ))}
          </div>
        </Disclosure>
      )}
    </div>
  )
}

/**
 * One dated thing in a cell, read top to bottom.
 *
 * Series first, then the item's own label — the order people scan. The item's key is the host's, not a word a
 * person reads, so it is not shown. There is no time line: the
 * host's calendar row carries a date and no clock, so printing one would be an
 * invention.
 */
function Event({ row }: Readonly<{ row: CalendarRow }>) {
  const state = row.state
  const canManage = usePermission('library.manage')
  // The rail repeats what the pill below already says in words. It is the
  // shape that lets a week be skimmed; the words are what carry the meaning.
  return (
    <div
      className={[
        'grid gap-1.5 rounded-md px-2 py-1.5 wrap-anywhere',
        statusRailClass[stateTone[state]],
      ].join(' ')}
    >
      <div className="grid min-w-0 gap-0.5">
        <Tooltip content={<EventPreview row={row} />} placement="top" trigger="element">
          <Link
            className="text-body font-medium text-fg underline decoration-transparent hover:decoration-current"
            params={{ key: row.key, owner: row.owner }}
            search={librarySearchDefaults}
            to="/library/$owner/$key"
          >
            {row.title}
          </Link>
        </Tooltip>
        {row.label === row.title ? null : (
          <span className="text-body-sm text-fg-secondary">{itemName(row)}</span>
        )}
      </div>
      <div className="flex flex-wrap items-center justify-between gap-1">
        <StatePill row={row} />
        {canManage ? <CalendarSearchAction compact row={row} /> : null}
      </div>
    </div>
  )
}

function EventPreview({ row }: Readonly<{ row: CalendarRow }>) {
  const t = useTranslate()
  const { formatDateTime } = useI18n()
  return (
    <div className="flex w-64 max-w-[calc(100vw-2rem)] items-start gap-3">
      <Poster
        alt={row.title}
        className="w-14 shrink-0"
        size="sm"
        src={targetPosterUrl(row.owner, row.key)}
      />
      <div className="grid min-w-0 flex-1 gap-1">
        <p className="text-body font-semibold text-fg">{row.title}</p>
        {row.label === row.title ? null : (
          <p className="text-body-sm text-fg-secondary">{itemName(row)}</p>
        )}
        <p className="text-label text-fg-muted">
          {kindLabel(t, row.kind)} ·{' '}
          {formatDateTime(new Date(`${row.date}T00:00:00`), {
            day: 'numeric',
            month: 'short',
            weekday: 'short',
          })}
        </p>
        <div>
          <StatePill row={row} />
        </div>
      </div>
    </div>
  )
}

function CalendarSearchAction({
  compact = false,
  row,
}: Readonly<{ compact?: boolean; row: CalendarRow }>) {
  const t = useTranslate()
  const queryClient = useQueryClient()
  const search = useStartSearchOperation()
  const [resolving, setResolving] = useState(false)
  const acquires = useAcquisition()
  if ((row.state !== 'missing' && row.state !== 'awaiting') || !acquires(row.owner)) return null
  const subject = row.label === row.title ? row.title : `${row.title} ${row.label}`
  const start = async () => {
    let itemKey = row.item
    if (itemKey === null) {
      setResolving(true)
      try {
        const detail = await queryClient.fetchQuery(targetQuery(row.owner, row.key))
        itemKey = detail.items[0]?.key ?? null
      } finally {
        setResolving(false)
      }
    }
    if (itemKey === null) return
    search.mutate({ items: [itemKey], key: row.key, owner: row.owner })
  }
  return (
    <>
      <Tooltip label={t('target.search')}>
        <Button
          aria-label={t('calendar.search.label', { subject })}
          className={compact ? 'size-7 min-h-7' : undefined}
          isPending={resolving || search.isPending}
          onPress={() => void start()}
          shape="icon"
          variant={compact ? 'ghost' : 'secondary'}
        >
          <Icon className="size-4" name="search" />
        </Button>
      </Tooltip>
      {search.error === null ? null : (
        <WriteState
          error={search.error}
          about={subject}
          failedTitle={t('target.search.failed')}
          floating
          isPending={false}
          onDismiss={() => search.reset()}
          subject={t('target.search.subject')}
        />
      )}
      {search.isSuccess ? (
        <Toast key={search.submittedAt} message={t('calendar.search.started', { subject })} />
      ) : null}
    </>
  )
}

function TargetLink({ row }: Readonly<{ row: CalendarRow }>) {
  return (
    <Link
      className="text-body font-medium text-fg underline decoration-transparent hover:decoration-current"
      params={{ key: row.key, owner: row.owner }}
      search={librarySearchDefaults}
      to="/library/$owner/$key"
    >
      {row.title}
    </Link>
  )
}

function StatePill({ row }: Readonly<{ row: CalendarRow }>) {
  const t = useTranslate()
  const state = row.state
  return <StatusLabel tone={stateTone[state]}>{t(stateLabelKey[state])}</StatusLabel>
}
