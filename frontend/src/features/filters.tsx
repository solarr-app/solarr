import { useQuery } from '@tanstack/react-query'
import { createContext, useContext, useId, useState, type ReactNode } from 'react'

import { mediaKindsQuery, targetQuery } from '../api/queries'
import { useMediaQuery } from '../design/use-media-query'
import { kindLabel, knownStates, stateLabel } from '../i18n/host-words'
import { useTranslate } from '../i18n/i18n-context'
import { Button, Icon, narrowDataQuery, Select, type SelectOption } from '../ui'
import {
  fieldLabelKeys,
  libraryFieldIds,
  type LibraryField,
  type LibraryFieldId,
} from './library-fields'

/**
 * Whether a collapsible filter bar is folded away on a narrow screen, and the
 * id its Filters control names as what it shows and hides.
 */
const CollapsedContext = createContext<{
  collapsed: boolean
  id: string | undefined
  toggle: ReactNode
}>({ collapsed: false, id: undefined, toggle: null })

/**
 * Part of the fields row that folds behind the Filters control on a phone.
 *
 * `contents` keeps the wrapped controls as items of the surrounding grid, so
 * the desktop layout is exactly what it was without the wrapper. The control
 * stands above what it opens, so opening never moves it from under the finger.
 */
export function FilterCollapsible({ children }: Readonly<{ children: ReactNode }>) {
  // One per bar: the id is the bar's, so a second wrapper would repeat it.
  const { collapsed, id, toggle } = useContext(CollapsedContext)
  return (
    <>
      {toggle}
      <div className="contents" hidden={collapsed} id={id}>
        {children}
      </div>
    </>
  )
}

/**
 * The filter controls the read routes share.
 *
 * Every control is a labelled form control over URL state: changing one is a
 * navigation, so the filtered view is shareable and the back button undoes it.
 * "Any" is a real option rather than an empty selection, because a select with
 * nothing chosen tells a screen-reader user nothing about what it is showing.
 */
export function FilterBar({
  children,
  chips,
  collapsible,
  view,
}: Readonly<{
  /**
   * Fold everything but search behind one Filters control below 48rem, so a
   * phone reaches the list first. `activeCount` is how many narrowing filters
   * are in force, shown on the control so a folded filter is never hidden state.
   * Wrap the facets that should fold in `FilterCollapsible`.
   */
  collapsible?: { activeCount: number }
  /** The fields that ask the question: search and the facet selects. */
  children?: ReactNode
  /** Refinements on one line under the fields: on/off chips, or selects without a visible caption. */
  chips?: ReactNode
  /**
   * How and where the answer is drawn — order, layout, columns, the calendar
   * window. Kept at the trailing edge, apart from the facets, so a reader
   * scanning the bar can tell what narrows the list from what moves or
   * rearranges it. A short toggle may sit with the facets instead of `chips`
   * when it is the only one, so it shares their row.
   */
  view?: ReactNode
}>) {
  const t = useTranslate()
  const narrow = useMediaQuery(narrowDataQuery)
  const [open, setOpen] = useState(false)
  const regionId = useId()
  const fieldsId = useId()
  const folding = collapsible !== undefined && narrow
  const collapsed = folding && !open
  // A conditional slot can arrive as `false` or `null`; neither is a row.
  const present = (slot: ReactNode) => slot !== undefined && slot !== null && slot !== false
  const hasFields = present(children)
  const hasChips = present(chips)
  const hasView = present(view)
  const hasSecondRow = hasChips || (hasView && !hasFields)
  const toggle = folding ? (
    <div className="w-full">
      <Button
        aria-controls={hasSecondRow ? `${fieldsId} ${regionId}` : fieldsId}
        aria-expanded={open}
        onPress={() => setOpen((current) => !current)}
        variant="secondary"
      >
        <Icon className="size-4 shrink-0" name="filter" />
        {t('filter.toggle')}
        {/* Separates the count in the accessible name; flex drops it visually. */}{' '}
        {collapsible.activeCount > 0 ? (
          <span className="rounded-full bg-accent px-1.5 text-label text-fg-on-accent tabular-nums">
            {t('filter.toggle.active', { count: collapsible.activeCount })}
          </span>
        ) : null}
        <Icon
          className={['size-4 shrink-0 text-fg-muted', open ? 'rotate-180' : ''].join(' ')}
          name="chevron-down"
        />
      </Button>
    </div>
  ) : null
  return (
    <div
      aria-label={t('filter.label')}
      className="grid min-w-0 gap-3 border-b border-border pb-4"
      role="group"
    >
      <CollapsedContext.Provider value={{ collapsed, id: folding ? fieldsId : undefined, toggle }}>
        {!hasFields ? null : (
          <div className="flex min-w-0 flex-wrap items-end gap-3">
            {children}
            {/* With no chip row, the view controls share the fields' row. */}
            {!hasChips && hasView && !collapsed ? (
              <div className="flex min-w-0 flex-wrap items-end gap-2 sm:ms-auto">{view}</div>
            ) : null}
          </div>
        )}
        {!hasSecondRow ? null : (
          <div
            className="flex min-w-0 flex-wrap items-center justify-between gap-x-6 gap-y-3"
            hidden={collapsed}
            id={regionId}
          >
            {!hasChips ? null : (
              <div className="flex min-w-0 flex-wrap items-center gap-2">{chips}</div>
            )}
            {!hasView ? null : (
              <div className="flex min-w-0 flex-wrap items-center gap-2 sm:ms-auto">{view}</div>
            )}
          </div>
        )}
      </CollapsedContext.Provider>
    </div>
  )
}

export type TitleFilterProps = {
  /** The narrowed title, as the URL carries it: `owner/key`. */
  target: string
  /**
   * The title's name as the narrowed rows already carry it: undefined while
   * they are read, null when there are none to name it.
   */
  named: string | null | undefined
  onClear: () => void
}

/**
 * The name the narrowed rows carry, if any: they are all the one title.
 *
 * Undefined while the rows are read, so the chip waits rather than asking.
 */
export function namedByRows(
  rows: readonly { title: string | null }[] | undefined,
): string | null | undefined {
  if (rows === undefined) return undefined
  return rows.find((row) => row.title !== null && row.title.length > 0)?.title ?? null
}

/**
 * The one title a list is narrowed to, named, with the way back to every title.
 *
 * A link from History opens Downloads for one title, and History itself can
 * be narrowed the same way; without this the list would be silently short.
 * The rows name the title; only an empty list asks the host for the title,
 * once, so the name is never the address's key.
 */
export function TitleFilter({ named, onClear, target }: TitleFilterProps) {
  const t = useTranslate()
  // The host's own split: the owner ends at the first slash (`OWNER/KEY`).
  const slash = target.indexOf('/')
  const malformed = slash < 1 || slash === target.length - 1
  const detail = useQuery({
    ...targetQuery(target.slice(0, slash), target.slice(slash + 1)),
    // Asked only when the rows cannot name it, and never polled: the name is
    // all this needs, not the title's live state.
    enabled: named === null && !malformed,
    refetchInterval: false,
  })
  const label =
    typeof named === 'string'
      ? t('filter.title', { title: named })
      : named === null && (malformed || detail.isError)
        ? t('filter.title.missing')
        : named === null && detail.data !== undefined
          ? t('filter.title', { title: detail.data.title })
          : t('filter.title.pending')
  return (
    <div className="flex min-w-0 flex-wrap items-center gap-2">
      <span className="min-w-0 rounded-sm border border-accent bg-accent-surface px-2 py-0.5 text-body-sm text-fg">
        {label}
      </span>
      <Button onPress={onClear} variant="ghost">
        {t('filter.title.clear')}
      </Button>
    </div>
  )
}

const ANY = 'any'

export type KindFilterProps = {
  value: string | undefined
  onChange: (kind: string | undefined) => void
}

export function KindFilter({ onChange, value }: KindFilterProps) {
  const t = useTranslate()
  const hostKinds = useQuery(mediaKindsQuery()).data
  // Until the host has said, or where it cannot, what every host has.
  const kinds = hostKinds?.map((kind) => kind.presentationKind) ?? ['movie', 'series']
  const options: SelectOption<string>[] = [
    { id: ANY, label: t('filter.kind.any') },
    ...[...new Set(kinds)].map((kind) => ({
      id: kind,
      label: kindLabel(t, kind),
    })),
  ]
  // A kind that arrived from a link but is not one we offer stays selectable,
  // so the URL and the control never disagree about what is being shown.
  if (value !== undefined && !options.some((option) => option.id === value)) {
    options.push({ id: value, label: kindLabel(t, value) })
  }
  return (
    <Select
      className="w-full sm:w-auto sm:min-w-40"
      isActive={value !== undefined}
      label={t('filter.kind')}
      onChange={(next) => onChange(next === ANY ? undefined : next)}
      options={options}
      value={value ?? ANY}
    />
  )
}

export type MonitoredFilterProps = {
  value: boolean | undefined
  onChange: (monitored: boolean | undefined) => void
}

export function MonitoredFilter({ onChange, value }: MonitoredFilterProps) {
  const t = useTranslate()
  const options: SelectOption<string>[] = [
    { id: ANY, label: t('filter.monitored.any') },
    { id: 'yes', label: t('filter.monitored.yes') },
    { id: 'no', label: t('filter.monitored.no') },
  ]
  return (
    <Select
      className="w-full sm:w-auto sm:min-w-40"
      isActive={value !== undefined}
      label={t('filter.monitored')}
      onChange={(next) => onChange(next === ANY ? undefined : next === 'yes')}
      options={options}
      value={value === undefined ? ANY : value ? 'yes' : 'no'}
    />
  )
}

type FilesScope = { missingOnly: boolean; cutoffUnmet: boolean }

export type FilesFilterProps = FilesScope & {
  onChange: (scope: FilesScope) => void
}

/**
 * What a title's files leave to be done: some missing, or some below the cutoff.
 *
 * The choices name the question, so the caption is for assistive technology only.
 */
export function FilesFilter({ cutoffUnmet, missingOnly, onChange }: FilesFilterProps) {
  const t = useTranslate()
  const options: SelectOption<string>[] = [
    { id: ANY, label: t('library.files.any') },
    { id: 'missing', label: t('library.files.missing') },
    { id: 'cutoff', label: t('library.files.cutoff') },
  ]
  // A link can still ask for both, which is not worth a choice of its own; it
  // is offered while in force, so the control never disagrees with the list.
  if (missingOnly && cutoffUnmet) options.push({ id: 'both', label: t('library.files.both') })
  return (
    <Select
      isActive={missingOnly || cutoffUnmet}
      label={t('library.files')}
      labelHidden
      onChange={(next) =>
        onChange({
          cutoffUnmet: next === 'cutoff' || next === 'both',
          missingOnly: next === 'missing' || next === 'both',
        })
      }
      options={options}
      value={missingOnly ? (cutoffUnmet ? 'both' : 'missing') : cutoffUnmet ? 'cutoff' : ANY}
    />
  )
}

export type StateFilterProps = {
  value: string | undefined
  onChange: (state: string | undefined) => void
}

/** The URL value that asks Downloads for every state, finished imports included. */
export const anyState = ANY

const UNFINISHED = 'unfinished'

/**
 * The acquisition states Downloads asks the host for.
 *
 * With no state chosen it is the work still in flight or needing attention,
 * as Sonarr's queue drops a download once it is imported
 * (`DownloadMonitoringService.DownloadIsTrackable`); finished imports are
 * History's. That view also asks the host for current failures only, leaving
 * out searches that grabbed nothing and attempts tried again since;
 * choosing *Failed* shows every one. *Any* is a choice of its own so it
 * survives a reload.
 */
export function queueStates(value: string | undefined): readonly string[] | undefined {
  if (value === undefined) return ['grabbed', 'failed']
  return value === ANY ? undefined : [value]
}

export function StateFilter({ onChange, value }: StateFilterProps) {
  const t = useTranslate()
  const options: SelectOption<string>[] = [
    { id: UNFINISHED, label: t('filter.state.unfinished') },
    { id: ANY, label: t('filter.state.any') },
    ...knownStates.map((state) => ({ id: state, label: stateLabel(t, state) })),
  ]
  if (value !== undefined && !options.some((option) => option.id === value)) {
    options.push({ id: value, label: stateLabel(t, value) })
  }
  return (
    <Select
      className="w-full sm:w-auto sm:min-w-40"
      isActive={value !== undefined}
      label={t('filter.state')}
      onChange={(next) => onChange(next === UNFINISHED ? undefined : next)}
      options={options}
      value={value ?? UNFINISHED}
    />
  )
}

export const librarySorts = libraryFieldIds

export type LibrarySortValue = LibraryFieldId

export type SortFilterProps = {
  /** The host's catalog; only its sortable fields are offered. */
  fields: readonly LibraryField[]
  value: LibrarySortValue
  onChange: (field: LibraryField) => void
}

/**
 * The library's order: every field the host can order the whole library by,
 * and nothing it cannot (R06). Choosing a field starts from the direction the
 * field is usually asked in — the largest size, the latest release — as the
 * catalog states it.
 */
export function SortFilter({ fields, onChange, value }: SortFilterProps) {
  const t = useTranslate()
  const sortable = fields.filter((field) => field.sortable)
  // The order in force stays nameable while the catalog loads.
  const ids = sortable.some((field) => field.id === value)
    ? sortable.map((field) => field.id)
    : [value, ...sortable.map((field) => field.id)]
  return (
    <Select
      className="w-full sm:w-auto sm:min-w-40"
      label={t('filter.sort')}
      onChange={(id) => {
        const field = sortable.find((one) => one.id === id)
        if (field !== undefined) onChange(field)
      }}
      options={ids.map((id) => ({ id, label: t(fieldLabelKeys[id]) }))}
      value={value}
    />
  )
}
