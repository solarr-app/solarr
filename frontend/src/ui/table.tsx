import { Fragment, useId, useState, type MouseEvent, type ReactNode } from 'react'
import {
  Button as AriaButton,
  Dialog,
  DialogTrigger,
  Heading,
  Popover,
} from 'react-aria-components'

import { narrowDataQuery, useMediaQuery, wideDataQuery } from '../design/use-media-query'
import { Button } from './button'
import { Icon, type IconName } from './icon'
import { RowActionsInCard } from './row-actions'
import { Tooltip } from './tooltip'

export type ColumnMobilePriority = 'primary' | 'detail' | 'hidden'

export type Column<TRow> = {
  id: string
  header: string
  cell: (row: TRow, isOpen: boolean) => ReactNode
  /** Numbers, sizes and dates align to the inline end so they scan as a column. */
  numeric?: boolean
  /** Whether the header is a control that asks the caller to reorder the rows. */
  sortable?: boolean
  /**
   * A caveat about this column, for a caller whose columns do not all mean the
   * same thing — one ordered by the whole collection, another only by what is
   * on screen. It is part of the header's accessible name, so it is heard
   * before the click; on screen the header carries only a `*`, and the caller
   * explains the mark once, near the table, instead of under every header.
   */
  note?: string
  /**
   * Where this value belongs in the narrow ledger presentation. Unspecified
   * columns stay reachable: the first visible column is primary and the rest
   * are details. `hidden` is therefore an explicit opt-out, not the default.
   */
  mobilePriority?: ColumnMobilePriority
  /**
   * A column that is part of the row's anatomy rather than one of its facts.
   * `selection` holds the row's checkbox: its header is spoken but not drawn,
   * and on a phone the box sits beside the row's identity instead of on a line
   * of its own. `actions` holds a `RowActions` group: the column shrinks to its
   * buttons so they stay on one line, and on a phone they follow the primary
   * facts, before the details disclosure. `controls` holds a few icon buttons
   * that act on the row at once: they share its line at every width, so a list
   * of short rows stays one line each on a phone too.
   */
  role?: 'selection' | 'controls' | 'actions'
}

/** What a row keeps folded away, opened by a toggle at its trailing edge. */
export type RowDetail<TRow> = {
  /** The toggle's accessible name, naming the row: "Details for S01E01". */
  label: (row: TRow) => string
  tooltip: string
  /** Null where this row has nothing more to say; it then has no toggle. */
  render: (row: TRow) => ReactNode
  /**
   * What always stands under a phone card's line, across its whole width. On a
   * wider screen a column's cell has the room to say it.
   */
  cardSummary?: (row: TRow, isOpen: boolean) => ReactNode
  /** Whether opening the row shows more of what its cells already hold. */
  unfoldsCells?: (row: TRow) => boolean
  /** A press anywhere on the row opens it too, except on a control in it. */
  opensOnPress?: boolean
}

/** What in a row answers a press itself, or was opened by one. */
const ownPress =
  'a, button, input, label, select, textarea, [role="button"], [data-row-detail], [data-react-aria-pressable]'

/** Which column the rows are in the order of, and which way round. */
export type TableSort = {
  columnId: string
  descending: boolean
}

export type TableSortLabels = {
  ascending: string
  descending: string
  none: string
}

type DataTableBaseProps<TRow> = {
  /** What the table is, for a reader who arrives on it by landmark. */
  caption: string
  columns: readonly Column<TRow>[]
  rows: readonly TRow[]
  rowKey: (row: TRow) => string
  rowDetail?: RowDetail<TRow> | undefined
  /** The order in force, or null where the caller is not ordering by a column. */
  sort?: TableSort | null
  /** Tint the rows a person has picked, so a selection reads without scanning boxes. */
  isRowSelected?: ((row: TRow) => boolean) | undefined
  /**
   * A click anywhere on a row, seen in the capture phase so the caller may take
   * it over before the row's own box acts on it (a Shift-click range). A caller
   * that leaves it out keeps rows inert, as every list but the Library does;
   * a row that takes clicks shows the pointer cursor.
   */
  onRowClick?: ((row: TRow, event: MouseEvent<HTMLElement>) => void) | undefined
  className?: string
  'data-testid'?: string
  /** Every column as wide as the next, as a calendar's days are, whatever they hold. */
  equalColumns?: boolean
  /**
   * Below which width the rows become ledger cards. Most tables switch at the
   * design-system breakpoint; a table whose columns cannot share a
   * sidebar-wide screen (Downloads) switches at `wide` rather than hiding its
   * actions past the panel edge.
   */
  ledgerBelow?: 'narrow' | 'wide'
  /**
   * The table stands in a flat `Panel`: its phone rows run to the edges of the
   * screen with a line between, not each in a card.
   */
  isFlat?: boolean
}

export type DataTableProps<TRow> = DataTableBaseProps<TRow> &
  (
    | {
        /** Asked for a new order; the caller decides whether that flips or replaces. */
        onSort: (columnId: string) => void
        /** Localized direction names announced by narrow sort controls. */
        sortLabels: TableSortLabels
      }
    | { onSort?: undefined; sortLabels?: undefined }
  )

// One baseline across the row: text of any size, pills, checkboxes and buttons
// read as one line, and a cell that runs on grows downwards from it.
const cellClass = 'px-2 align-baseline text-body text-fg'

// A header breaks between its words or not at all: the page's own rule may
// split one to make room for a long value beside it.
const headerClass =
  'px-2 py-row align-baseline text-label text-fg-secondary [overflow-wrap:normal] xl:whitespace-nowrap'

const sortButtonClass = [
  'flex w-full items-center gap-1 rounded-xs text-label outline-hidden',
  'data-hovered:text-fg data-focus-visible:outline-2 data-focus-visible:outline-offset-2',
  'data-focus-visible:outline-accent',
].join(' ')

/** ▲ and ▼ are decoration; `aria-sort` on the header cell is the announcement. */
const sortGlyph = { ascending: '▲', descending: '▼', none: '↕' } as const

export { narrowDataQuery, wideDataQuery }

/** A phone page of ledger cards should remain a useful scan, not a 50-card wall. */
export const narrowPageSize = 12

function sortDirection<TRow>(column: Column<TRow>, ordering: TableSort | null) {
  return ordering !== null && ordering.columnId === column.id
    ? ordering.descending
      ? ('descending' as const)
      : ('ascending' as const)
    : ('none' as const)
}

/** One row's fold: its toggle, and what it shows once opened. */
type RowFold = {
  toggle: ReactNode
  content: ReactNode
  isOpen: boolean
  summary: ReactNode
  /** Opens or closes the row, where a press anywhere on it does. */
  onPress: ((event: MouseEvent<HTMLElement>) => void) | undefined
}

/**
 * Which rows a person opened, by row key, so a re-read or a live breakpoint
 * change keeps them open.
 */
function useRowFolds<TRow>(
  detail: RowDetail<TRow> | undefined,
  rowKey: (row: TRow) => string,
): ((row: TRow, index: number) => RowFold) | null {
  const id = useId()
  const [opened, setOpened] = useState<ReadonlySet<string>>(new Set())
  if (detail === undefined) return null
  return (row, index) => {
    const held = detail.render(row)
    const key = rowKey(row)
    const canOpen = held !== null || (detail.unfoldsCells?.(row) ?? false)
    const isOpen = canOpen && opened.has(key)
    const summary = detail.cardSummary?.(row, isOpen) ?? null
    if (!canOpen) return { content: null, isOpen, onPress: undefined, summary, toggle: null }
    const regionId = `${id}-${index}`
    const change = () => {
      const next = new Set(opened)
      if (isOpen) next.delete(key)
      else next.add(key)
      setOpened(next)
    }
    return {
      isOpen,
      onPress:
        detail.opensOnPress === true
          ? (event) => {
              const pressed = event.target as Element
              // React also reports a press in a dialog or toast the row opened.
              if (!event.currentTarget.contains(pressed)) return
              if (pressed.closest(ownPress) !== null) return
              // Marking words to copy them is not a press.
              if (globalThis.getSelection()?.isCollapsed === false) return
              change()
            }
          : undefined,
      summary,
      content:
        isOpen && held !== null ? (
          <div data-row-detail="" id={regionId}>
            {held}
          </div>
        ) : null,
      toggle: (
        <Tooltip label={detail.tooltip}>
          <Button
            {...(isOpen && held !== null ? { 'aria-controls': regionId } : {})}
            aria-expanded={isOpen}
            aria-label={detail.label(row)}
            onPress={change}
            shape="icon"
            variant="ghost"
          >
            <Icon
              className={[
                'size-5 transition-transform ease-standard duration-[var(--solarr-duration-fast)]',
                isOpen ? 'rotate-90' : 'rtl:-rotate-180',
              ].join(' ')}
              name="chevron"
            />
          </Button>
        </Tooltip>
      ),
    }
  }
}

function MobileDataLedger<TRow>({
  caption,
  className,
  columns,
  fold,
  isFlat,
  isRowSelected,
  onRowClick,
  onSort,
  ordering,
  rowKey,
  rows,
  sortLabels,
  testId,
}: {
  caption: string
  className: string | undefined
  columns: readonly Column<TRow>[]
  fold: ((row: TRow, index: number) => RowFold) | null
  isFlat: boolean
  isRowSelected: ((row: TRow) => boolean) | undefined
  onRowClick: ((row: TRow, event: MouseEvent<HTMLElement>) => void) | undefined
  onSort: ((columnId: string) => void) | undefined
  ordering: TableSort | null
  rowKey: (row: TRow) => string
  rows: readonly TRow[]
  sortLabels: TableSortLabels | undefined
  testId: string | undefined
}) {
  const reachable = columns.filter((column) => column.mobilePriority !== 'hidden')
  const selection = reachable.filter((column) => column.role === 'selection')
  const controls = reachable.filter((column) => column.role === 'controls')
  const actions = reachable.filter((column) => column.role === 'actions')
  const facts = reachable.filter((column) => column.role === undefined)
  const explicitlyPrimary = facts.filter((column) => column.mobilePriority === 'primary')
  const primary = explicitlyPrimary.length > 0 ? explicitlyPrimary : facts.slice(0, 1)
  const primaryIds = new Set(primary.map((column) => column.id))
  const details = facts.filter((column) => !primaryIds.has(column.id))
  const gutter = isFlat ? 'px-panel' : 'px-3'
  const sortable = columns.filter((column) => (column.sortable ?? false) && onSort !== undefined)

  return (
    <section
      aria-label={caption}
      className={['min-w-0 max-w-full', className ?? ''].join(' ').trimEnd()}
    >
      {sortable.length === 0 ? null : (
        <div className="mb-2 flex flex-wrap gap-2" role="group" aria-label={caption}>
          {sortable.map((column) => {
            const sorted = sortDirection(column, ordering)
            return (
              <div className="min-w-0" key={column.id}>
                <AriaButton
                  aria-label={[`${column.header}: ${sortLabels?.[sorted] ?? sorted}`, column.note]
                    .filter((part) => part !== undefined)
                    .join(', ')}
                  aria-pressed={sorted !== 'none'}
                  className={[
                    sortButtonClass,
                    'min-h-6 w-auto border border-border px-2 py-1',
                  ].join(' ')}
                  onPress={() => onSort?.(column.id)}
                >
                  <span>{column.header}</span>
                  {column.note === undefined ? null : <span aria-hidden="true">*</span>}
                  <span aria-hidden="true" className={sorted === 'none' ? 'opacity-55' : ''}>
                    {sortGlyph[sorted]}
                  </span>
                </AriaButton>
              </div>
            )
          })}
        </div>
      )}
      <ul
        aria-label={caption}
        className={
          isFlat
            ? '-mx-panel grid min-w-0 divide-y divide-border border-y border-border'
            : 'grid min-w-0 gap-2'
        }
        data-testid={testId}
      >
        {rows.map((row, index) => {
          const folded = fold?.(row, index)
          const isOpen = folded?.isOpen ?? false
          return (
            <li
              className={[
                isFlat ? 'min-w-0' : 'min-w-0 rounded-sm border',
                folded?.onPress === undefined ? '' : 'cursor-pointer',
                onRowClick === undefined
                  ? ''
                  : 'cursor-pointer select-none [&_label]:cursor-pointer',
                (isRowSelected?.(row) ?? false)
                  ? 'border-accent bg-accent-surface'
                  : isFlat
                    ? ''
                    : 'border-border bg-surface-raised',
              ].join(' ')}
              data-row-key={rowKey(row)}
              key={rowKey(row)}
              onClick={folded?.onPress}
              onClickCapture={
                onRowClick === undefined ? undefined : (event) => onRowClick(row, event)
              }
            >
              <div
                className={`flex min-w-0 items-baseline gap-3 ${isFlat ? 'pt-3 pb-2' : 'py-2'} ${gutter}`}
              >
                {selection.map((column) => (
                  // A row with no box keeps its place, in line with the others.
                  <div className="min-w-5 shrink-0" key={column.id}>
                    {column.cell(row, isOpen)}
                  </div>
                ))}
                <dl className="grid min-w-0 flex-1 gap-1">
                  {primary.map((column) => (
                    <div className="min-w-0" key={column.id}>
                      <dt className="sr-only">{column.header}</dt>
                      <dd
                        className={[
                          'min-w-0 text-body text-fg',
                          (column.numeric ?? false) ? 'text-end' : 'text-start',
                        ].join(' ')}
                      >
                        {column.cell(row, isOpen)}
                      </dd>
                    </div>
                  ))}
                </dl>
                {controls.length === 0 && (folded?.toggle ?? null) === null ? null : (
                  <div className="-my-1.5 -me-1.5 flex shrink-0 items-center">
                    {controls.map((column) => (
                      <div key={column.id}>{column.cell(row, isOpen)}</div>
                    ))}
                    {folded?.toggle}
                  </div>
                )}
              </div>
              {folded === undefined || folded.summary === null ? null : (
                <div className={`${isFlat ? 'pb-3' : 'pb-2'} ${gutter}`}>{folded.summary}</div>
              )}
              {folded === undefined || folded.content === null ? null : (
                <div
                  className={
                    isFlat ? `pt-1 pb-4 ${gutter}` : `border-t border-border py-2 ${gutter}`
                  }
                >
                  {folded.content}
                </div>
              )}
              <RowActionsInCard.Provider value>
                {actions.map((column) => (
                  <div className="min-w-0 px-3 pb-2" data-row-actions key={column.id}>
                    {column.cell(row, isOpen)}
                  </div>
                ))}
              </RowActionsInCard.Provider>
              {details.length === 0 ? null : (
                <details className="border-t border-border">
                  <summary className="min-h-6 cursor-pointer px-3 py-2 text-label text-fg-secondary outline-hidden focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent">
                    {details.map((column) => column.header).join(' · ')}
                  </summary>
                  <dl className="grid min-w-0 gap-2 px-3 pb-3">
                    {details.map((column) => (
                      <div
                        className="grid min-w-0 grid-cols-[minmax(0,2fr)_minmax(0,3fr)] gap-2"
                        key={column.id}
                      >
                        <dt className="text-label text-fg-secondary">{column.header}</dt>
                        <dd
                          className={[
                            'min-w-0 text-body text-fg',
                            (column.numeric ?? false) ? 'text-end' : 'text-start',
                          ].join(' ')}
                        >
                          {column.cell(row, isOpen)}
                        </dd>
                      </div>
                    ))}
                  </dl>
                </details>
              )}
            </li>
          )
        })}
      </ul>
    </section>
  )
}

/**
 * Operational rows as a real table.
 *
 * Queue rows, history rows and calendar rows are tabular data, so they are a
 * `<table>` with a caption and header cells: that is what lets a screen reader
 * announce "state, column 3" instead of reading a wall of divs. Column
 * definitions carry their own translated header, so the table never translates.
 *
 * Ordering is the caller's: the table draws a header button and states the
 * current direction on the header cell with `aria-sort`, and hands back the
 * column that was asked for. It never sorts the rows itself, because a table
 * that reordered its own rows would be claiming the rows it holds are all the
 * rows there are.
 */
export function DataTable<TRow>({
  caption,
  className,
  columns,
  isFlat = false,
  isRowSelected,
  ledgerBelow = 'narrow',
  onRowClick,
  onSort,
  rowDetail,
  rowKey,
  rows,
  sort,
  sortLabels,
  equalColumns = false,
  'data-testid': testId,
}: DataTableProps<TRow>) {
  const ordering = sort ?? null
  // A list that is the page's subject breathes; one among other blocks stays dense.
  const rowPadding = isFlat ? 'py-[calc(var(--spacing-row)+0.25rem)]' : 'py-row'
  const fold = useRowFolds(rowDetail, rowKey)
  const isNarrow = useMediaQuery(ledgerBelow === 'wide' ? wideDataQuery : narrowDataQuery)

  if (isNarrow) {
    return (
      <MobileDataLedger
        caption={caption}
        className={className}
        columns={columns}
        fold={fold}
        isFlat={isFlat}
        isRowSelected={isRowSelected}
        onRowClick={onRowClick}
        onSort={onSort}
        ordering={ordering}
        rowKey={rowKey}
        rows={rows}
        sortLabels={sortLabels}
        testId={testId}
      />
    )
  }

  return (
    // A dense desktop table may still overflow its panel under zoom or with
    // unusually long host values. Its scroll region therefore remains named
    // and keyboard reachable even though phones use the ledger above.
    <div
      aria-label={caption}
      // `min-w-0`: a grid or flex item sizes to its content by default, so
      // without it the scroll container grows past a narrow screen instead of
      // scrolling inside it. `contain-paint`: the row checkboxes render an
      // input that is positioned rather than laid out, and a positioned
      // descendant is not clipped by `overflow` — at a phone's width it landed
      // outside the screen and the document scrolled sideways with nothing
      // visible out there.
      className={['min-w-0 max-w-full contain-paint overflow-x-auto', className ?? '']
        .join(' ')
        .trimEnd()}
      role="region"
      tabIndex={0}
    >
      <table
        className={[
          'w-full border-collapse text-start',
          equalColumns ? 'min-w-4xl table-fixed' : '',
        ]
          .join(' ')
          .trimEnd()}
        data-testid={testId}
      >
        <caption className="sr-only">{caption}</caption>
        <thead>
          <tr className="border-b border-border/80 bg-surface-sunken/35">
            {columns.map((column) => {
              const sorted = sortDirection(column, ordering)
              const align =
                (column.numeric ?? false) || column.role === 'actions' || column.role === 'controls'
                  ? 'text-end'
                  : 'text-start'
              return (
                <th
                  aria-sort={(column.sortable ?? false) ? sorted : undefined}
                  className={[headerClass, align, column.role === undefined ? '' : 'w-px']
                    .join(' ')
                    .trimEnd()}
                  key={column.id}
                  scope="col"
                >
                  {(column.sortable ?? false) && onSort !== undefined ? (
                    <AriaButton
                      className={[
                        sortButtonClass,
                        (column.numeric ?? false) ? 'justify-end' : 'justify-start',
                      ].join(' ')}
                      onPress={() => onSort(column.id)}
                    >
                      <span>{column.header}</span>
                      {column.note === undefined ? null : (
                        <>
                          <span aria-hidden="true">*</span>
                          <span className="sr-only">, {column.note}</span>
                        </>
                      )}
                      <span aria-hidden="true" className={sorted === 'none' ? 'opacity-55' : ''}>
                        {sortGlyph[sorted]}
                      </span>
                    </AriaButton>
                  ) : column.role === 'selection' || column.role === 'controls' ? (
                    <span className="sr-only">{column.header}</span>
                  ) : (
                    <>
                      {column.header}
                      {column.note === undefined ? null : (
                        <>
                          <span aria-hidden="true">*</span>
                          <span className="sr-only">, {column.note}</span>
                        </>
                      )}
                    </>
                  )}
                </th>
              )
            })}
            {rowDetail === undefined ? null : (
              <th className={`${headerClass} w-px`} scope="col">
                <span className="sr-only">{rowDetail.tooltip}</span>
              </th>
            )}
          </tr>
        </thead>
        <tbody>
          {rows.map((row, index) => {
            const folded = fold?.(row, index)
            const isOpen = folded?.isOpen ?? false
            const content = folded?.content ?? null
            return (
              <Fragment key={rowKey(row)}>
                <tr
                  className={[
                    content === null ? 'border-b border-border/50' : '',
                    folded?.onPress === undefined ? '' : 'cursor-pointer',
                    'transition-colors ease-standard duration-[var(--solarr-duration-fast)]',
                    'transition-colors ease-standard duration-[var(--solarr-duration-fast)]',
                    onRowClick === undefined
                      ? ''
                      : 'cursor-pointer select-none [&_label]:cursor-pointer',
                    (isRowSelected?.(row) ?? false)
                      ? 'bg-accent-surface'
                      : 'hover:bg-surface-sunken/60',
                  ].join(' ')}
                  data-row-key={rowKey(row)}
                  data-selected={(isRowSelected?.(row) ?? false) || undefined}
                  onClick={folded?.onPress}
                  onClickCapture={
                    onRowClick === undefined ? undefined : (event) => onRowClick(row, event)
                  }
                >
                  {columns.map((column) => (
                    <td
                      className={[
                        cellClass,
                        rowPadding,
                        (column.numeric ?? false) ||
                        column.role === 'actions' ||
                        column.role === 'controls'
                          ? 'text-end'
                          : 'text-start',
                        column.role === undefined ? '' : 'w-px',
                      ]
                        .join(' ')
                        .trimEnd()}
                      data-row-actions={column.role === 'actions' || undefined}
                      key={column.id}
                    >
                      {column.role === 'actions' || column.role === 'controls' ? (
                        // A control is taller than a line of text: without this
                        // the row would be as tall as the control and its padding.
                        <div className="-my-1.5">{column.cell(row, isOpen)}</div>
                      ) : (
                        column.cell(row, isOpen)
                      )}
                    </td>
                  ))}
                  {folded === undefined ? null : (
                    <td className={`${cellClass} ${rowPadding} w-px`}>
                      <div className="-my-1.5 flex justify-end">{folded.toggle}</div>
                    </td>
                  )}
                </tr>
                {content === null ? null : (
                  <tr className="border-b border-border">
                    <td className="px-2 pt-1 pb-4" colSpan={columns.length + 1}>
                      {content}
                    </td>
                  </tr>
                )}
              </Fragment>
            )
          })}
        </tbody>
      </table>
    </div>
  )
}

export type OptionsPopoverProps = {
  /** The trigger's visible text, which is also its accessible name. */
  label: string
  /** A longer name for the trigger, holding its visible text, where that text alone is too short. */
  ariaLabel?: string | undefined
  /** The popover's heading, so the choices are announced inside something. */
  title: string
  /** Keep the heading for assistive technology only, where the trigger already says it. */
  titleHidden?: boolean
  icon?: IconName
  /**
   * The panel narrows what the page shows, so its trigger looks like the filter
   * selects it stands with: a chevron instead of an icon, in the accent while
   * `isActive`.
   */
  filter?: { isActive: boolean } | undefined
  children: ReactNode
  /** The trigger's edge the panel keeps to: `start` for one that stands among fields. */
  align?: 'start' | 'end'
  /** Optional width/layout override for the popover panel. */
  popoverClassName?: string
  'data-testid'?: string
}

const pickerTriggerClass = [
  'flex h-control items-center gap-2 rounded-sm border',
  'px-3 text-body text-fg shadow-raised outline-hidden',
  'transition-colors ease-standard duration-[var(--solarr-duration-fast)]',
  'data-focus-visible:outline-2 data-focus-visible:outline-offset-2 data-focus-visible:outline-accent',
].join(' ')

const pickerRestClass =
  'max-w-full border-border-strong bg-surface-raised font-medium data-hovered:bg-surface-sunken'
const pickerFilterClass = 'max-w-[min(18rem,100%)]'

/**
 * A view's options, as a popover rather than a modal.
 *
 * Choosing a column or a fact is a change to the thing behind the control, so
 * the thing behind it should stay visible while the reader decides. React Aria
 * owns the dismissal, focus return and positioning; the contents are the
 * caller's. The panel scrolls inside the viewport, so a long list of choices
 * never pushes past a phone's edge.
 */
export function OptionsPopover({
  align = 'end',
  ariaLabel,
  children,
  'data-testid': testId,
  filter,
  icon = 'settings',
  label,
  popoverClassName = 'w-[min(24rem,calc(100vw-2rem))]',
  title,
  titleHidden = false,
}: OptionsPopoverProps) {
  return (
    <DialogTrigger>
      <AriaButton
        {...(ariaLabel === undefined ? {} : { 'aria-label': ariaLabel })}
        className={[
          pickerTriggerClass,
          filter === undefined
            ? pickerRestClass
            : filter.isActive
              ? `${pickerFilterClass} border-accent/45 bg-accent-surface`
              : `${pickerFilterClass} border-border-strong bg-surface data-hovered:border-border-control`,
        ].join(' ')}
      >
        {filter === undefined ? <Icon className="size-4 shrink-0" name={icon} /> : null}
        <span className="min-w-0 truncate">{label}</span>
        {filter === undefined ? null : (
          <Icon
            className={['size-4 shrink-0', filter.isActive ? 'text-accent' : 'text-fg-muted'].join(
              ' ',
            )}
            name="chevron-down"
          />
        )}
      </AriaButton>
      <Popover
        className={`max-h-[min(36rem,calc(100dvh-6rem))] ${popoverClassName} overflow-y-auto rounded-md border border-border bg-surface-overlay p-3 shadow-overlay`}
        data-testid={testId}
        placement={`bottom ${align}`}
      >
        <Dialog className="grid gap-3 outline-hidden">
          <Heading className={titleHidden ? 'sr-only' : 'text-title text-fg'} slot="title">
            {title}
          </Heading>
          {children}
        </Dialog>
      </Popover>
    </DialogTrigger>
  )
}
