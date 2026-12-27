import { useInfiniteQuery, useQuery } from '@tanstack/react-query'
import { Link, useNavigate } from '@tanstack/react-router'
import {
  useEffect,
  useId,
  useRef,
  useState,
  type KeyboardEvent,
  type MouseEvent,
  type ReactNode,
} from 'react'

import { targetPosterUrl } from '../api/artwork'
import { BUILT_IN_LIBRARY_LAYOUT, useInterfacePreferences } from '../api/preferences'
import { libraryInfiniteQuery, tagsQuery } from '../api/queries'
import type { LibraryRow } from '../api/reads'
import { libraryRemovalsQuery } from '../api/removals'
import { BulkEditPanel } from './bulk-edit'
import { TagChoices } from './tag-choices'
import {
  FilterBar,
  FilterCollapsible,
  KindFilter,
  MonitoredFilter,
  SortFilter,
  type LibrarySortValue,
} from './filters'
import { EmptyLibrary } from './empty-library'
import { ReadState } from './read-state'
import { FieldCell, FieldFact, MonitoredPill, numericField } from './library-field-values'
import {
  fieldLabelKeys,
  fieldSentenceKeys,
  useLibraryFields,
  type LibraryField,
} from './library-fields'
import { LibraryOptions, resolveViews, type ResolvedViews } from './library-options'
import { usePermission } from '../shell/permissions'
import type { MessageKey } from '../i18n/catalog'
import { useI18n, useTranslate, type Translate } from '../i18n/i18n-context'
import {
  hiddenLibraryColumns,
  libraryHostFilters,
  librarySearchDefaults,
  libraryViews,
  type LibrarySearch,
  type LibraryView,
} from '../routing/state'
import {
  Button,
  Checkbox,
  type Column,
  DataTable,
  EmptyState,
  Fact,
  FactLine,
  Icon,
  Panel,
  Poster,
  RadioGroup,
  TextField,
} from '../ui'
import { titleWithYear } from './subject'

export type LibraryPageProps = {
  search: LibrarySearch
  onSearch: (next: Partial<LibrarySearch>) => void
}

/**
 * The combined library.
 *
 * Movies and series are one list with a media-kind facet, and the host owns the
 * filtering, ordering and paging: the list scrolls without end, but the page
 * asks the host for one more page only as the reader nears the bottom, so it
 * holds what was scrolled through and never the whole collection.
 *
 * Three layouts draw those rows — rows, a table and cover art — and the
 * choice is URL state, so a link reproduces what the sender was looking at.
 * The route fills in what a URL leaves out from what the reader last chose
 * here (ADR-0068), and remembers each change made on the page.
 */
export function LibraryPage({ onSearch, search }: LibraryPageProps) {
  const t = useTranslate()
  const update = onSearch
  const query = useInfiniteQuery(libraryInfiniteQuery(libraryHostFilters(search)))
  const tags = useQuery(tagsQuery())
  // A layout change is not a new question: the rows already loaded are redrawn.
  const relayout = onSearch
  const preferences = useInterfacePreferences()
  // The route resolves the layout (ADR-0068); a bare search is the built-in one.
  const view = search.view ?? BUILT_IN_LIBRARY_LAYOUT
  const fields = useLibraryFields()
  // A link's own put-away columns win for this visit, as its `view` does.
  const resolved = resolveViews(
    fields,
    preferences?.libraryViews,
    search.hidden === undefined ? null : hiddenLibraryColumns(search.hidden),
  )
  // The selection holds whole rows rather than target strings, because the
  // review step names the titles a person is about to change and a row that
  // paged out of view still has to be nameable.
  const [selected, setSelected] = useState<readonly LibraryRow[]>([])
  // The title last toggled, which a Shift-click ranges from (Radarr's
  // `lastToggled`). Held here so every way the selection clears forgets it.
  const anchor = useRef<string | null>(null)
  // Selection exists for the bulk edit, which is a library write (ADR-0054).
  const canManage = usePermission('library.manage')
  const removals = useQuery({ ...libraryRemovalsQuery(), enabled: canManage })
  // Titles on their way out. One that failed is an ordinary title again.
  const removing = new Set(
    (removals.data ?? [])
      .filter((removal) => removal.running)
      .flatMap((removal) => removal.titles)
      .filter((title) => title.state !== 'failed')
      .map((title) => title.target),
  )
  // Dropped rather than hidden: it would come back once the removal is over,
  // naming a title that is gone.
  if (selected.some((row) => removing.has(row.target)))
    setSelected(selected.filter((row) => !removing.has(row.target)))

  return (
    <Panel title={t('library.title')} titleHidden>
      <FilterBar
        collapsible={{
          // Narrowing filters only: order and layout rearrange, they do not hide rows.
          activeCount:
            Number(search.kind !== undefined) +
            Number(search.monitored !== undefined) +
            Number(search.missingOnly ?? false) +
            Number(search.cutoffUnmet ?? false) +
            (search.tagIds ?? []).length,
        }}
        chips={
          <>
            <Checkbox
              isSelected={search.missingOnly ?? false}
              label={t('library.missingOnly')}
              onChange={(missingOnly) => update({ missingOnly })}
              variant="chip"
            />
            <Checkbox
              isSelected={search.cutoffUnmet ?? false}
              label={t('library.cutoffUnmet')}
              onChange={(cutoffUnmet) => update({ cutoffUnmet })}
              variant="chip"
            />
            <ReadState
              data={tags.data}
              error={tags.error}
              isPending={tags.isPending}
              onRetry={() => void tags.refetch()}
              subject={t('tags.pending')}
            >
              {(known) =>
                known.length === 0 ? null : (
                  <fieldset className="flex min-w-0 flex-wrap items-center gap-2 border-border sm:border-s sm:ps-3">
                    <legend className="float-start me-1 text-label text-fg-secondary">
                      {t('library.tags')}
                    </legend>
                    <TagChoices
                      onChange={(tagIds) => update({ tagIds })}
                      selected={search.tagIds ?? []}
                      tags={known}
                      variant="chip"
                    />
                  </fieldset>
                )
              }
            </ReadState>
            {(search.tagIds ?? []).length === 0 ? null : (
              <Button onPress={() => update({ tagIds: [] })} variant="ghost">
                {t('library.tags.clear')}
              </Button>
            )}
          </>
        }
        view={
          <>
            <Button
              isSelected={search.descending}
              onPress={() => update({ descending: !search.descending })}
              variant="secondary"
            >
              {search.descending ? null : <Icon className="size-4 shrink-0" name="sort" />}
              {t('filter.descending')}
            </Button>
            <RadioGroup
              label={t('library.view')}
              labelHidden
              onChange={(next: LibraryView) => relayout({ view: next })}
              options={libraryViews.map((one) => ({ label: t(viewKeys[one]), value: one }))}
              value={view}
            />
            {preferences === null ? null : (
              <LibraryOptions
                catalog={fields}
                // Choosing here replaces a link's put-away columns with the
                // reader's own saved choice.
                onChanged={() => {
                  if (search.hidden !== undefined) relayout({ hidden: undefined })
                }}
                resolved={resolved}
                view={view}
              />
            )}
          </>
        }
      >
        <div
          className="grid w-full items-start gap-3 sm:grid-cols-2 xl:grid-cols-[minmax(18rem,2fr)_repeat(3,minmax(0,1fr))]"
          data-testid="library-filter-fields"
        >
          <SearchForm onSearch={(query) => update({ query })} value={search.query} />
          <FilterCollapsible>
            <KindFilter onChange={(kind) => update({ kind })} value={search.kind} />
            <MonitoredFilter
              onChange={(monitored) => update({ monitored })}
              value={search.monitored}
            />
            <SortFilter
              fields={fields}
              onChange={(field) => update({ descending: field.descendingFirst, sort: field.id })}
              value={search.sort}
            />
          </FilterCollapsible>
        </div>
      </FilterBar>
      {canManage ? (
        <BulkEditPanel
          onClear={() => {
            anchor.current = null
            setSelected([])
          }}
          onStarted={(targets) => {
            const started = new Set(targets)
            if (anchor.current !== null && started.has(anchor.current)) anchor.current = null
            // Only those: a title chosen while the start was on its way stays.
            setSelected((current) => current.filter((row) => !started.has(row.target)))
          }}
          selection={selected}
        />
      ) : null}
      <ReadState
        data={query.data}
        // A later page that failed keeps the rows already loaded; its retry is
        // at the end of the list.
        // A failed refetch of loaded rows keeps them too: they are older, not gone.
        error={query.data === undefined ? query.error : null}
        isPending={query.isPending}
        onRetry={() => void query.refetch()}
        // The skeleton takes the shape the chosen layout will draw.
        pending={view === 'poster' ? 'posters' : 'rows'}
        subject={t('library.pending')}
      >
        {(loaded) => (
          <Rows
            filtered={
              search.query !== undefined ||
              search.kind !== undefined ||
              search.monitored !== undefined ||
              (search.missingOnly ?? false) ||
              (search.cutoffUnmet ?? false) ||
              (search.tagIds ?? []).length > 0
            }
            anchor={anchor}
            fields={fields}
            resolved={resolved}
            descending={search.descending}
            sort={search.sort}
            onOrder={(next) => update(next)}
            more={{
              failed: query.isFetchNextPageError,
              hasMore: query.hasNextPage,
              isBusy: query.isFetching,
              isLoading: query.isFetchingNextPage,
              // Never cancel a refetch of the loaded rows: its answer, say the
              // edit just made on a title, would be dropped for the old rows.
              load: () => void query.fetchNextPage({ cancelRefetch: false }),
              paged: loaded.pages.length > 1,
            }}
            onSelect={canManage ? setSelected : null}
            items={distinctRows(loaded.pages.flatMap((page) => page.items))}
            // The newest answer's count: the library may have changed since page one.
            total={loaded.pages.at(-1)?.total ?? 0}
            removing={removing}
            selected={selected}
            view={view}
          />
        )}
      </ReadState>
    </Panel>
  )
}

const viewKeys: Readonly<Record<LibraryView, MessageKey>> = {
  list: 'library.view.list',
  poster: 'library.view.poster',
  table: 'library.view.table',
}

/**
 * Search is submitted rather than typed into the URL.
 *
 * A navigation and a host read per keystroke would make the back button useless
 * and the list flicker; committing on submit keeps one history entry per
 * question asked, and the form is the keyboard path to it.
 */
function SearchForm({
  onSearch,
  value,
}: Readonly<{ onSearch: (query: string | undefined) => void; value: string | undefined }>) {
  const t = useTranslate()
  const [draft, setDraft] = useState(value ?? '')
  // A link with its own `query` is the source of truth when it changes.
  const [seen, setSeen] = useState(value ?? '')
  if ((value ?? '') !== seen) {
    setSeen(value ?? '')
    setDraft(value ?? '')
  }
  return (
    <form
      className="grid w-full min-w-0 gap-2"
      onSubmit={(event) => {
        event.preventDefault()
        onSearch(draft.trim().length > 0 ? draft.trim() : undefined)
      }}
    >
      <TextField
        action={
          <Button type="submit" variant="secondary">
            {t('filter.apply')}
          </Button>
        }
        className="min-w-0"
        description={t('filter.searchHint')}
        label={t('filter.search')}
        onChange={setDraft}
        type="search"
        value={draft}
        variant="search"
      />
    </form>
  )
}

/** The end of the loaded rows: whether more remain and how to ask for them. */
type MoreRows = {
  hasMore: boolean
  /** Asking for the next page. */
  isLoading: boolean
  /** Any read of these rows, including a refetch of those already loaded. */
  isBusy: boolean
  failed: boolean
  load: () => void
  /** Whether more than one page has loaded, so reaching the end is news. */
  paged: boolean
}

/**
 * The loaded rows, each title once. Host pages are offsets, so a title added
 * before the reader's place between two reads would come back at the top of
 * the next page as well.
 */
function distinctRows(rows: readonly LibraryRow[]): readonly LibraryRow[] {
  const seen = new Set<string>()
  return rows.filter((row) => !seen.has(row.target) && Boolean(seen.add(row.target)))
}

type RowsProps = {
  /** Every row loaded so far, in the host's order. */
  items: readonly LibraryRow[]
  /** The host's count of every title that matches, loaded or not. */
  total: number
  more: MoreRows
  /** Whether any narrowing filter is set, so an empty list means "no match". */
  filtered: boolean
  view: LibraryView
  /** What each layout draws: the table's columns, the facts, the poster size. */
  resolved: ResolvedViews
  /** The host's catalog: which columns the whole library can be ordered by. */
  fields: readonly LibraryField[]
  sort: LibrarySortValue
  descending: boolean
  /** A new order is a new question for the whole library, never a page reshuffle. */
  onOrder: (search: Pick<LibrarySearch, 'descending' | 'sort'>) => void
  selected: readonly LibraryRow[]
  /** Titles a removal is still working through, which take no selection. */
  removing: ReadonlySet<string>
  /** Null for a role with no bulk edit to select for. */
  onSelect: ((selection: readonly LibraryRow[]) => void) | null
  /** Whether the empty library may offer the add. */
  /** The title a Shift-click ranges from; the page resets it when the selection clears. */
  anchor: { current: string | null }
}

function Rows({
  anchor,
  descending,
  fields,
  filtered,
  items,
  more,
  onOrder,
  onSelect,
  removing,
  resolved,
  selected,
  sort,
  total,
  view,
}: Readonly<RowsProps>) {
  const t = useTranslate()
  const navigate = useNavigate()
  const boxHint = useId()
  if (items.length === 0) {
    // An unfiltered empty library is the home of a new host: say so and offer
    // the add, rather than suggesting a filter hid something.
    return filtered ? <EmptyState title={t('library.empty')} /> : <EmptyLibrary />
  }
  const chosen = new Set(selected.map((row) => row.target))
  const selectable = items.filter((row) => !removing.has(row.target))
  const allShown = selectable.length > 0 && selectable.every((row) => chosen.has(row.target))
  const select =
    onSelect === null
      ? null
      : (row: LibraryRow, add: boolean) => {
          anchor.current = row.target
          onSelect(add ? [...selected, row] : selected.filter((one) => one.target !== row.target))
        }
  const open = (row: LibraryRow) =>
    void navigate({
      params: { key: row.key, owner: row.owner },
      search: librarySearchDefaults,
      state: { fromLibrary: true },
      to: '/library/$owner/$key',
    })
  /**
   * A click on a card or row while a selection exists.
   *
   * Building a selection one corner box at a time punished every miss with a
   * navigation that lost the work, so once something is selected the whole card
   * or row toggles, as Radarr's select mode covers its poster. The written title
   * stays a real link, and Shift ranges from the last toggled row in the order
   * on screen, setting each to the clicked row's new state (Sonarr and Radarr's
   * `toggleSelected`). Seen in the capture phase, so a Shift-click on a row's box
   * becomes the range rather than a single toggle as well.
   */
  const pick =
    onSelect === null || select === null || selected.length === 0
      ? null
      : (row: LibraryRow, event: MouseEvent<HTMLElement>) => {
          const target = event.target as Element
          if (target.closest('a[href]') !== null) return
          if (removing.has(row.target)) return
          // A drag that selected text is reading, not choosing.
          if (globalThis.getSelection()?.isCollapsed === false) return
          const add = !chosen.has(row.target)
          const from = items.findIndex((one) => one.target === anchor.current)
          if (event.shiftKey && from !== -1) {
            event.preventDefault()
            event.stopPropagation()
            const to = items.findIndex((one) => one.target === row.target)
            const range = items
              .slice(Math.min(from, to), Math.max(from, to) + 1)
              .filter((one) => !removing.has(one.target))
            const inRange = new Set(range.map((one) => one.target))
            anchor.current = row.target
            onSelect(
              add
                ? [...selected, ...range.filter((one) => !chosen.has(one.target))]
                : selected.filter((one) => !inRange.has(one.target)),
            )
            return
          }
          // The box toggles itself; anything else on the row is ours.
          if (target.closest('label') !== null) return
          select(row, add)
        }
  const sortable = new Map(
    fields.filter((field) => field.sortable).map((field) => [field.id as string, field]),
  )
  const order = (columnId: string) => {
    const field = sortable.get(columnId)
    if (field === undefined) return
    // A second press on the column in force reverses it; a new column starts
    // from the direction it is usually asked in.
    onOrder({
      descending: field.id === sort ? !descending : field.descendingFirst,
      sort: field.id,
    })
  }
  return (
    <>
      <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2">
        <div className="flex min-w-0 flex-wrap items-center gap-x-3 gap-y-1">
          <p aria-live="polite" className="tabular-nums text-body-sm font-medium text-fg">
            {t('library.total', { count: total })}
          </p>
          <p aria-live="polite" className="text-body-sm text-fg-muted">
            {t('library.order.whole', { field: t(fieldSentenceKeys[sort]) })}
          </p>
        </div>
        {onSelect === null ? null : (
          <p className="sr-only" id={boxHint}>
            {t('library.selection.boxHint')}
          </p>
        )}
        {onSelect === null ? null : (
          <Checkbox
            isSelected={allShown}
            label={t('library.selection.selectAll')}
            onChange={(select) => {
              // Selecting what is shown adds to what is already chosen and
              // clearing it removes only the shown rows: a selection may hold
              // titles from an earlier question, and the host edits them in one write.
              const shown = new Set(items.map((item) => item.target))
              const others = selected.filter((row) => !shown.has(row.target))
              // Everything shown is no single title to range from.
              anchor.current = null
              onSelect(select ? [...others, ...selectable] : others)
            }}
          />
        )}
      </div>
      {view === 'list' ? (
        <ul className="grid list-none gap-0 p-0" data-testid="library-targets">
          {items.map((row) => (
            <LibraryItem
              describedBy={boxHint}
              facts={resolved.listFacts}
              key={row.target}
              onOpen={() => open(row)}
              onPick={pick === null ? null : (event) => pick(row, event)}
              onSelect={select === null ? null : (add) => select(row, add)}
              removing={removing.has(row.target)}
              row={row}
              selected={chosen.has(row.target)}
            />
          ))}
        </ul>
      ) : null}
      {view === 'table' ? (
        <DataTable
          caption={t('library.table.caption')}
          columns={tableColumns(
            t,
            resolved.tableColumns,
            sortable,
            chosen,
            removing,
            select,
            open,
            boxHint,
          )}
          data-testid="library-targets-table"
          isRowSelected={(row) => chosen.has(row.target)}
          onRowClick={pick ?? undefined}
          onSort={order}
          rowKey={(row) => row.target}
          rows={items}
          sort={sortable.has(sort) ? { columnId: sort, descending } : null}
          sortLabels={{
            ascending: t('table.sort.ascending'),
            descending: t('table.sort.descending'),
            none: t('table.sort.none'),
          }}
        />
      ) : null}
      {view === 'poster' ? (
        <ul
          aria-label={t('library.poster.caption')}
          className={`grid list-none gap-3 p-0 ${posterGrid[resolved.posterSize]}`}
          data-testid="library-targets-posters"
        >
          {items.map((row) => (
            <PosterCard
              describedBy={boxHint}
              facts={resolved.posterFacts}
              key={row.target}
              onOpen={() => open(row)}
              onPick={pick === null ? null : (event) => pick(row, event)}
              onSelect={select === null ? null : (add) => select(row, add)}
              removing={removing.has(row.target)}
              row={row}
              selected={chosen.has(row.target)}
            />
          ))}
        </ul>
      ) : null}
      <LoadMore more={more} total={total} />
    </>
  )
}

/**
 * The end of the list, which asks for the next page.
 *
 * Reaching it while scrolling loads more before the reader arrives, and the
 * button is the same request for a keyboard, for a browser without an
 * intersection observer and for a load that failed. A load in flight is
 * announced rather than only redrawn.
 */
function LoadMore({ more, total }: Readonly<{ more: MoreRows; total: number }>) {
  const t = useTranslate()
  const end = useRef<HTMLDivElement>(null)
  const note = useRef<HTMLParagraphElement>(null)
  // Whether the button held focus, so loading the last page, which removes
  // it, hands focus to the note that replaces it rather than to the document.
  const focused = useRef(false)
  const { failed, hasMore, isBusy, isLoading, load, paged } = more
  // A failed load waits for the button, so a broken host is not asked again
  // every time the end scrolls past; a refetch in flight is waited for, so its
  // answer lands before the next page is asked.
  const watching = hasMore && !isBusy && !failed
  // The latest `load` without re-observing on every render.
  const loadRef = useRef(load)
  loadRef.current = load
  useEffect(() => {
    const target = end.current
    if (!watching || target === null || typeof IntersectionObserver === 'undefined') return
    const observer = new IntersectionObserver(
      (entries) => {
        if (entries.some((entry) => entry.isIntersecting)) loadRef.current()
      },
      // The page column scrolls, not the document, and a margin on the
      // viewport is clipped by it; watching the column starts the read early.
      { root: scrollParent(target), rootMargin: '0px 0px 800px 0px' },
    )
    observer.observe(target)
    return () => observer.disconnect()
  }, [watching])
  useEffect(() => {
    if (!hasMore && focused.current && document.activeElement === document.body)
      note.current?.focus({ preventScroll: true })
  }, [hasMore])
  if (!hasMore && !paged) return null
  return (
    <div
      className="flex flex-col items-center gap-2 py-4"
      data-testid="library-more"
      // Removing the focused button blurs it toward nothing; only focus that
      // moved to another element means the reader left.
      onBlur={(event) => {
        if (event.relatedTarget !== null) focused.current = false
      }}
      onFocus={() => {
        focused.current = true
      }}
      ref={end}
    >
      <p
        aria-live="polite"
        className="text-body-sm text-fg-muted outline-none"
        ref={note}
        tabIndex={hasMore ? undefined : -1}
      >
        {!hasMore
          ? t('library.more.end', { count: total })
          : isLoading
            ? t('library.more.loading')
            : failed
              ? t('library.more.failed')
              : null}
      </p>
      {/* Pending rather than removed, so a keyboard reader keeps their place. */}
      {hasMore ? (
        <Button isPending={isLoading} onPress={load} variant="secondary">
          {failed ? t('library.more.retry') : t('library.more')}
        </Button>
      ) : null}
    </div>
  )
}

/** The nearest ancestor that scrolls, or null for the viewport. */
function scrollParent(element: HTMLElement): HTMLElement | null {
  for (let parent = element.parentElement; parent !== null; parent = parent.parentElement) {
    if (/(auto|scroll)/u.test(getComputedStyle(parent).overflowY)) return parent
  }
  return null
}

/**
 * The table's columns. A header sorts only where the host's catalog says it can
 * order the whole library by that field: there is no page-only order (R06).
 */
function tableColumns(
  t: Translate,
  fields: readonly LibraryField[],
  sortable: ReadonlyMap<string, LibraryField>,
  chosen: ReadonlySet<string>,
  removing: ReadonlySet<string>,
  select: ((row: LibraryRow, add: boolean) => void) | null,
  open: (row: LibraryRow) => void,
  describedBy: string,
): readonly Column<LibraryRow>[] {
  const fixed: readonly Column<LibraryRow>[] = [
    {
      cell: (row) => (
        <Checkbox
          aria-describedby={describedBy}
          isDisabled={removing.has(row.target)}
          isSelected={chosen.has(row.target)}
          label={t('library.selection.select', { title: row.title })}
          labelHidden
          onChange={(add) => select?.(row, add)}
          onKeyDown={openOnEnter(() => open(row))}
        />
      ),
      header: t('library.selection.column'),
      id: 'select',
      mobilePriority: 'primary',
      role: 'selection',
    },
    {
      cell: (row) => (
        <span className="inline-flex flex-wrap items-baseline gap-x-2">
          <TargetLink row={row} />
          {removing.has(row.target) ? <Removing /> : null}
        </span>
      ),
      header: t('library.column.title'),
      id: 'title',
      mobilePriority: 'primary',
    },
  ]
  // The chosen columns in the reader's order, each drawn as the field draws.
  const chosenColumns = fields.map((field): Column<LibraryRow> => ({
    cell: (row) => <FieldCell field={field.id} row={row} />,
    header: t(fieldLabelKeys[field.id]),
    id: field.id,
    ...(field.id === 'monitored' ? { mobilePriority: 'primary' as const } : {}),
    numeric: numericField(field.id),
  }))
  return [...fixed, ...chosenColumns]
    .map((column) => ({ ...column, sortable: sortable.has(column.id) }))
    .filter((column) => select !== null || column.id !== 'select')
}

/**
 * Each poster size's grid: the narrowest card at that size, from the tokens.
 * Below `sm` a phone has room for two cards at most: three crowd a 390px
 * screen (titles break mid-word, the monitoring pill spills) and overflow at
 * 360px, so small and medium share two columns there.
 */
const posterGrid: Readonly<Record<ResolvedViews['posterSize'], string>> = {
  large: 'grid-cols-1 sm:grid-cols-[repeat(auto-fill,minmax(var(--spacing-poster-card-lg),1fr))]',
  medium: 'grid-cols-2 sm:grid-cols-[repeat(auto-fill,minmax(var(--spacing-poster-card-md),1fr))]',
  small: 'grid-cols-2 sm:grid-cols-[repeat(auto-fill,minmax(var(--spacing-poster-card-sm),1fr))]',
}

/** Said on a title a background removal has not finished with. */
function Removing() {
  const t = useTranslate()
  return <span className="text-body-sm text-status-attention">{t('removals.removing')}</span>
}

function TargetLink({ row }: Readonly<{ row: LibraryRow }>) {
  return (
    <Link
      className="text-title text-fg underline decoration-transparent hover:decoration-current"
      params={{ key: row.key, owner: row.owner }}
      search={librarySearchDefaults}
      state={{ fromLibrary: true }}
      to="/library/$owner/$key"
    >
      {row.title}
    </Link>
  )
}

/**
 * The artwork as a second way into the title, for the pointer: cover art is the
 * biggest thing on a card and the first thing a reader aims at. The title link
 * stays the one a keyboard or screen-reader user meets, so this duplicate is
 * kept out of the tab order and the accessibility tree. While a selection
 * exists the art is a toggle target like the rest of the card, so it is no
 * link at all.
 */
function TargetArtLink({
  children,
  row,
  selecting,
}: Readonly<{ children: ReactNode; row: LibraryRow; selecting: boolean }>) {
  if (selecting)
    return (
      <div aria-hidden="true" className="block rounded-sm">
        {children}
      </div>
    )
  return (
    <Link
      aria-hidden="true"
      className="block rounded-sm focus-visible:outline-none"
      params={{ key: row.key, owner: row.owner }}
      search={librarySearchDefaults}
      state={{ fromLibrary: true }}
      tabIndex={-1}
      to="/library/$owner/$key"
    >
      {children}
    </Link>
  )
}

/** The facts the reader chose for this layout, each written as its field writes it. */
function RowFacts({
  facts,
  row,
  withYear = false,
}: Readonly<{ facts: readonly LibraryField[]; row: LibraryRow; withYear?: boolean }>) {
  const { formatNumber } = useI18n()
  const year = withYear && needsYear(row) ? row.year : null
  if (facts.length === 0 && year === null) return null
  return (
    <FactLine>
      {year === null ? null : (
        <Fact className="tabular-nums">{formatNumber(year, { useGrouping: false })}</Fact>
      )}
      {facts.map((field) => (
        <FieldFact field={field.id} key={field.id} row={row} />
      ))}
    </FactLine>
  )
}

/** Whether the year is said beside the title: "Castle (2009)" states its own. */
function needsYear(row: LibraryRow): boolean {
  return row.year !== null && titleWithYear(row.title, row.year) !== row.title
}

function YearLabel({ row }: Readonly<{ row: LibraryRow }>) {
  const { formatNumber } = useI18n()
  if (row.year === null || !needsYear(row)) return null
  return (
    <span className="tabular-nums text-body-sm text-fg-muted">
      {formatNumber(row.year, { useGrouping: false })}
    </span>
  )
}

type LibraryItemProps = {
  row: LibraryRow
  /** The facts under the title, in the reader's order. */
  facts: readonly LibraryField[]
  selected: boolean
  /** A removal is still working through it: it can be read, not selected. */
  removing: boolean
  /** Null where the reader's role has nothing to select for. */
  onSelect: ((selected: boolean) => void) | null
  /** A click on the card while a selection exists; null when clicks navigate. */
  onPick: ((event: MouseEvent<HTMLElement>) => void) | null
  /** Enter on the row's box opens the title, as Space toggles it. */
  onOpen: () => void
  /** The id of the hint that tells a box's reader Enter opens the title. */
  describedBy: string
}

/**
 * Enter on a title's box opens the title, while Space toggles it. A held
 * key or a modified Enter does nothing, so one press opens one title.
 */
function openOnEnter(onOpen: () => void) {
  return (event: KeyboardEvent) => {
    if (
      event.key !== 'Enter' ||
      event.repeat ||
      event.altKey ||
      event.ctrlKey ||
      event.metaKey ||
      event.shiftKey
    )
      return
    onOpen()
  }
}

/** A row that takes clicks: the pointer over all of it, box included, and no text drag. */
const pickingClass = 'cursor-pointer select-none [&_label]:cursor-pointer'

function LibraryItem({
  describedBy,
  facts,
  onOpen,
  onPick,
  onSelect,
  removing,
  row,
  selected,
}: Readonly<LibraryItemProps>) {
  const t = useTranslate()
  return (
    <li
      className={[
        // On a phone the box and the cover stand beside both the facts and the pill.
        'grid min-w-0 items-center gap-x-3 gap-y-1.5 border-b border-border px-2 py-row',
        onSelect === null
          ? 'grid-cols-[auto_minmax(0,1fr)] sm:grid-cols-[auto_minmax(0,1fr)_auto]'
          : 'grid-cols-[auto_auto_minmax(0,1fr)] sm:grid-cols-[auto_auto_minmax(0,1fr)_auto]',
        'transition-colors ease-standard duration-[var(--solarr-duration-fast)]',
        onPick === null ? '' : pickingClass,
        selected ? 'bg-accent-surface' : 'hover:bg-surface-sunken/60',
      ].join(' ')}
      data-selected={selected || undefined}
      onClickCapture={onPick ?? undefined}
    >
      {onSelect === null ? null : (
        <Checkbox
          aria-describedby={describedBy}
          isDisabled={removing}
          isSelected={selected}
          className="max-sm:row-span-2"
          label={t('library.selection.select', { title: row.title })}
          labelHidden
          onChange={onSelect}
          onKeyDown={openOnEnter(onOpen)}
        />
      )}
      <div className={removing ? 'opacity-50 max-sm:row-span-2' : 'max-sm:row-span-2'}>
        <TargetArtLink row={row} selecting={onPick !== null}>
          <Poster
            alt={row.title}
            src={row.poster ? targetPosterUrl(row.owner, row.key) : null}
            size="sm"
          />
        </TargetArtLink>
      </div>
      <div className="min-w-0 max-sm:self-end">
        <div className="flex flex-wrap items-baseline gap-2">
          <TargetLink row={row} />
          <YearLabel row={row} />
          {removing ? <Removing /> : null}
        </div>
        <RowFacts facts={facts} row={row} />
      </div>
      <div
        className={[
          'justify-self-start max-sm:self-start sm:row-start-1',
          onSelect === null ? 'col-start-2 sm:col-start-3' : 'col-start-3 sm:col-start-4',
        ].join(' ')}
      >
        <MonitoredPill row={row} />
      </div>
    </li>
  )
}

/**
 * One title as cover art.
 *
 * Upstream's poster view is artwork and a coloured corner and nothing else,
 * which answers no operational question (parity report §5.4.6). This one is the
 * list's card with a bigger image: the title is always written out — including
 * for a title this host has no artwork for — and the counts, and that a title is
 * not monitored, are text under it, never a colour or a shape on its own (§5.4.5).
 *
 * A card takes its three rows (art, title, facts) from the grid, so the cards
 * beside each other are equally tall and their titles and facts start on one
 * line, however long one title is.
 */
function PosterCard({
  describedBy,
  facts,
  onOpen,
  onPick,
  onSelect,
  removing,
  row,
  selected,
}: Readonly<LibraryItemProps>) {
  const t = useTranslate()
  return (
    <li
      className={[
        'group/card row-span-3 grid min-w-0 grid-rows-subgrid gap-y-2 rounded-lg border shadow-raised transition-colors ease-standard duration-[var(--solarr-duration-fast)]',
        onPick === null ? '' : pickingClass,
        selected
          ? 'border-accent/60 bg-accent-surface ring-1 ring-accent/50'
          : 'border-border/75 bg-surface-raised hover:border-border-strong hover:bg-surface-sunken/35',
      ].join(' ')}
      data-selected={selected || undefined}
      onClickCapture={onPick ?? undefined}
    >
      {/* The art bleeds edge-to-edge across the top of the card; selection sits over its corner. */}
      <div className="relative overflow-hidden rounded-t-[calc(var(--radius-lg)-1px)]">
        <TargetArtLink row={row} selecting={onPick !== null}>
          <Poster
            alt={row.title}
            className={[
              'rounded-none border-0 shadow-none transition-transform duration-[var(--solarr-duration-slow)] ease-standard group-hover/card:scale-[1.03]',
              removing ? 'opacity-50' : '',
            ]
              .join(' ')
              .trimEnd()}
            src={row.poster ? targetPosterUrl(row.owner, row.key) : null}
            size="fill"
          />
        </TargetArtLink>
        {onSelect === null ? null : (
          <Checkbox
            aria-describedby={describedBy}
            className="absolute start-2 top-2 rounded-sm bg-surface-raised/90 shadow-raised backdrop-blur-xs"
            isDisabled={removing}
            isSelected={selected}
            label={t('library.selection.select', { title: row.title })}
            labelHidden
            onChange={onSelect}
            onKeyDown={openOnEnter(onOpen)}
          />
        )}
      </div>
      <div className="min-w-0 px-3">
        {/* Two lines at most. A focused title is whole, over the facts below it, so
            tabbing along the cards moves none of them. */}
        <span
          className="line-clamp-2 text-title focus-within:line-clamp-none focus-within:max-h-[2lh] focus-within:overflow-visible focus-within:*:relative focus-within:*:z-10 focus-within:*:bg-surface-raised"
          title={row.title}
        >
          <TargetLink row={row} />
        </span>
      </div>
      <div className="grid min-w-0 content-start justify-items-start gap-2 px-3 pb-3">
        {removing ? <Removing /> : null}
        <RowFacts facts={facts} row={row} withYear />
        {/* Watched is what a title in the library is: only the exception is said. */}
        {row.monitored ? null : <MonitoredPill row={row} />}
      </div>
    </li>
  )
}
