import { useQuery } from '@tanstack/react-query'
import { Link } from '@tanstack/react-router'
import { useState } from 'react'

import { targetPosterUrl } from '../api/artwork'
import {
  libraryQuery,
  searchOperationsQuery,
  wantedItemsQuery,
  wantedTitlesQuery,
  type WantedScope,
} from '../api/queries'
import { useSearchWanted } from '../api/mutations'
import {
  searchOperationActive,
  type PageEnvelope,
  type SearchOperation,
  type WantedRow,
  type WantedTitle,
} from '../api/reads'
import { FilterBar, KindFilter } from './filters'
import { useAcquisition, useShownSearch } from './media-kinds'
import { EmptyLibrary } from './empty-library'
import { ReadState } from './read-state'
import { useResponsivePaging } from './responsive-paging'
import { itemName, itemSubject } from './subject'
import { GroupSearch } from './target-actions'
import { sectionsOf, wantedParts } from './target-parts'
import { WriteState } from './write-state'
import { SearchOperationStatus } from './search-operation-status'
import { groupLabel, kindLabel } from '../i18n/host-words'
import { useI18n, useTranslate, type Translate } from '../i18n/i18n-context'
import { useFailureMessage, usePermission } from '../shell/permissions'
import { librarySearchDefaults, type WantedSearch } from '../routing/state'
import {
  Button,
  Checkbox,
  DataTable,
  Disclosure,
  EmptyState,
  Icon,
  Pager,
  Panel,
  Poster,
  ModalDialog,
  SelectionToolbar,
  StatusLabel,
  Tooltip,
  type Column,
  type PagerSize,
} from '../ui'

export type WantedPageProps = {
  search: WantedSearch
  onSearch: (next: Partial<WantedSearch>) => void
}

/**
 * One list of everything a person should act on, across both media types.
 *
 * A row is a title with its items counted. Upstream lists every episode,
 * so one long series fills eight pages before the next title is seen, and the
 * answer a person came for, which titles lack what, has to be added up by hand.
 * The items are a fold away, divided as the title's own page divides them.
 *
 * Missing and below the cutoff are different work, so each is counted apart and
 * either can be asked for alone, as upstream's two pages do. The host applies
 * monitoring before answering: every row is work this host would actually do.
 *
 * Searching one title is one press, as it is on the title's own page. Searching
 * several goes through a named review step (ADR-0039 Decision 7): starting a
 * hundred searches is the one click here that costs real money on someone's
 * seedbox.
 */
export function WantedPage({ onSearch, search: asked }: WantedPageProps) {
  const search = useShownSearch(asked)
  const t = useTranslate()
  const scope: WantedScope = { cutoffUnmet: search.cutoffUnmet, missingOnly: search.missingOnly }
  return (
    <Panel description={t('wanted.description')} title={t('wanted.title')} titleHidden>
      <FilterBar>
        <KindFilter onChange={(kind) => onSearch({ kind })} value={search.kind} />
        {/* Nothing is both, so choosing one lets go of the other. */}
        <Checkbox
          isSelected={search.missingOnly}
          label={t('wanted.missingOnly')}
          onChange={(missingOnly) => onSearch({ cutoffUnmet: false, missingOnly })}
          variant="chip"
        />
        <Checkbox
          isSelected={search.cutoffUnmet}
          label={t('wanted.cutoffUnmet')}
          onChange={(cutoffUnmet) => onSearch({ cutoffUnmet, missingOnly: false })}
          variant="chip"
        />
      </FilterBar>
      {/* A selection is of what a title wants under this scope, so it ends with it. */}
      <WantedTitles
        key={`${search.missingOnly}/${search.cutoffUnmet}`}
        onPage={(page) => onSearch({ page })}
        scope={scope}
        search={search}
      />
    </Panel>
  )
}

/** Finished operations read per title; see the status read below. */
const WANTED_TERMINAL_LIMIT = 10

type PageRead = { at: number; rows: ReadonlySet<string> }

function WantedTitles({
  onPage,
  scope,
  search,
}: Readonly<{ onPage: (page: number) => void; scope: WantedScope; search: WantedSearch }>) {
  const t = useTranslate()
  const paging = useResponsivePaging(search.page, onPage, 'wanted')
  const wanted = wantedTitlesQuery({
    ...scope,
    kind: search.kind,
    page: paging.page,
    pageSize: paging.pageSize,
  })
  const query = useQuery(wanted)
  // Whole rows rather than keys: the review step names what is about to happen,
  // and a title that paged out of view still has to be nameable.
  const [selected, setSelected] = useState<readonly WantedTitle[]>([])
  const acquires = useAcquisition()
  // Selection exists for Search, a library write (ADR-0054).
  const canManage = usePermission('library.manage')
  // The last host read of each page (filters included) this view has seen.
  const [reads, setReads] = useState<ReadonlyMap<string, PageRead>>(new Map())
  const readKey = JSON.stringify(wanted.queryKey)
  if (query.data !== undefined && reads.get(readKey)?.at !== query.dataUpdatedAt) {
    // A selection outlives paging, until its searches start. A selected title is
    // dropped only when a newer read of the same page and filters no longer
    // lists it: the host no longer reports it as wanted there (imported,
    // unmonitored). Titles chosen on other pages or of another kind have no
    // such evidence and stay. A title pushed onto the next page by new wanted
    // ones is indistinguishable and is dropped too, which narrows the
    // selection and never widens it. The ones still listed take their new counts.
    const previous = reads.get(readKey)?.rows
    const current = new Map(query.data.items.map((row) => [row.target, row]))
    const kept = selected
      .filter((row) => previous?.has(row.target) !== true || current.has(row.target))
      .map((row) => current.get(row.target) ?? row)
    setSelected(kept)
    setReads(
      new Map(reads).set(readKey, { at: query.dataUpdatedAt, rows: new Set(current.keys()) }),
    )
  }
  // One ticked before the host said what it searches for is not sent.
  const chosen = selected.filter((row) => acquires(row.owner))
  const statusTargets = [
    ...new Set([...(query.data?.items ?? []), ...selected].map((row) => row.target)),
  ]
  // Terminal history is not shown on arrival, but a poll must still carry the
  // outcome of work that just left the active set. A title's sections are
  // searched apart, so several of its searches can finish between two polls.
  const operations = useQuery(searchOperationsQuery(statusTargets, WANTED_TERMINAL_LIMIT))
  const statusPending = !operations.isFetchedAfterMount

  return (
    <>
      <SearchOperationStatus
        error={operations.error}
        isPending={query.isPending || statusPending}
        onRetry={() => void operations.refetch()}
        operations={operations.data ?? []}
      />
      {canManage ? (
        <WantedActions
          onClear={() => setSelected([])}
          onStarted={(targets) =>
            setSelected((current) => current.filter((row) => !targets.includes(row.target)))
          }
          scope={scope}
          selection={chosen}
          statusUnavailable={statusPending || operations.isError}
        />
      ) : null}
      <ReadState
        data={query.data}
        error={query.error}
        isPending={query.isPending}
        onRetry={() => void query.refetch()}
        pending="rows"
        subject={t('wanted.pending')}
      >
        {(page) => (
          <Rows
            onPage={onPage}
            onSelect={canManage ? setSelected : null}
            operations={operations.data ?? []}
            page={page}
            scope={scope}
            selected={chosen}
            size={paging.size}
            statusUnavailable={statusPending || operations.isError}
          />
        )}
      </ReadState>
    </>
  )
}

type RowsProps = {
  page: PageEnvelope<WantedTitle>
  onPage: (page: number) => void
  /** The rows-per-page choice, where this list offers one. */
  size?: PagerSize | undefined
  scope: WantedScope
  operations: readonly SearchOperation[]
  statusUnavailable: boolean
  selected: readonly WantedTitle[]
  /** Null for a role that cannot search, which is all selecting is for. */
  onSelect: ((selection: readonly WantedTitle[]) => void) | null
}

function Rows({
  onPage,
  onSelect,
  operations,
  page,
  scope,
  selected,
  size,
  statusUnavailable,
}: Readonly<RowsProps>) {
  const t = useTranslate()
  const acquires = useAcquisition()
  if (page.items.length === 0) return <NothingWanted scope={scope} />
  const chosen = new Set(selected.map((row) => row.target))
  // Selecting is for searching: a title nothing is searched for has neither.
  const searchable = page.items.filter((row) => acquires(row.owner))
  const wholePage = searchable.every((row) => chosen.has(row.target))
  return (
    <>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p aria-live="polite" className="tabular-nums text-body-sm text-fg-muted">
          {t('wanted.total', { count: page.total })}
        </p>
        {onSelect === null || searchable.length === 0 ? null : (
          <Checkbox
            isSelected={wholePage}
            label={t('wanted.selection.selectAll')}
            onChange={(select) => {
              // Selecting a page adds to what is already chosen and clearing it
              // removes only this page's titles, so a selection spanning two
              // pages survives paging back and forth.
              const listed = new Set(page.items.map((row) => row.target))
              const others = selected.filter((row) => !listed.has(row.target))
              onSelect(select ? [...others, ...searchable] : others)
            }}
          />
        )}
      </div>
      <DataTable
        caption={t('wanted.title')}
        isRowSelected={(row: WantedTitle) => chosen.has(row.target)}
        columns={(
          [
            {
              cell: (row: WantedTitle) =>
                !acquires(row.owner) ? null : (
                  <Checkbox
                    isSelected={chosen.has(row.target)}
                    label={t('wanted.selection.select', { title: row.title })}
                    labelHidden
                    onChange={(select) => {
                      onSelect?.(
                        select
                          ? [...selected, row]
                          : selected.filter((other) => other.target !== row.target),
                      )
                    }}
                  />
                ),
              header: t('wanted.selection.column'),
              id: 'selected',
              mobilePriority: 'primary',
              role: 'selection',
            },
            {
              cell: (row: WantedTitle) => (
                <div className="flex min-w-0 items-baseline gap-3">
                  <Poster
                    alt={row.title}
                    className="self-center"
                    size="sm"
                    src={targetPosterUrl(row.owner, row.key)}
                  />
                  <span className="grid min-w-0 gap-0.5">
                    <Link
                      className="wrap-anywhere text-body font-medium text-fg underline decoration-transparent hover:decoration-current"
                      params={{ key: row.key, owner: row.owner }}
                      search={librarySearchDefaults}
                      to="/library/$owner/$key"
                    >
                      {row.title}
                    </Link>
                    {row.only !== null && row.only.label !== row.title ? (
                      <span className="text-body-sm text-fg-secondary">{itemName(row.only)}</span>
                    ) : null}
                  </span>
                </div>
              ),
              header: t('wanted.column.title'),
              id: 'title',
              mobilePriority: 'primary',
            },
            {
              cell: (row: WantedTitle) => <Wants row={row} />,
              header: t('wanted.column.wants'),
              id: 'wants',
              mobilePriority: 'primary',
            },
            {
              cell: (row: WantedTitle) => kindLabel(t, row.kind),
              header: t('filter.kind'),
              id: 'kind',
              // On a phone each would be one more line per title to say what
              // the filter and the title's own page say.
              mobilePriority: 'hidden',
            },
            {
              // Wide enough that "HD-1080p" is not two words.
              cell: (row: WantedTitle) => (
                <span className="block min-w-24 break-words">{row.profileName}</span>
              ),
              header: t('wanted.column.profile'),
              id: 'profile',
              mobilePriority: 'hidden',
            },
            {
              cell: (row: WantedTitle) =>
                !acquires(row.owner) ? null : (
                  <TitleSearch
                    operations={operations}
                    row={row}
                    scope={scope}
                    statusUnavailable={statusUnavailable}
                  />
                ),
              header: t('wanted.column.actions'),
              id: 'actions',
              mobilePriority: 'primary',
              role: 'controls',
            },
          ] satisfies readonly Column<WantedTitle>[]
        ).filter((column) => onSelect !== null || !['actions', 'selected'].includes(column.id))}
        data-testid="wanted-rows"
        rowDetail={{
          label: (row) => t('wanted.items.label', { title: row.title }),
          render: (row) => (row.only === null ? <TitleItems row={row} scope={scope} /> : null),
          tooltip: t('wanted.items'),
        }}
        rowKey={(row) => row.target}
        rows={page.items}
      />
      <Pager onPage={onPage} page={page.page} pages={page.pages} size={size} total={page.total} />
    </>
  )
}

/** How much a title wants, or the one thing it does. */
function Wants({ row }: Readonly<{ row: WantedTitle }>) {
  const t = useTranslate()
  if (row.only !== null) {
    if (row.only.present === null) {
      return <StatusLabel tone="critical">{t('wanted.noFile')}</StatusLabel>
    }
    return (
      <div className="grid min-w-0 gap-1">
        <StatusLabel tone="attention">{t('wanted.below', { count: 1 })}</StatusLabel>
        <ItemNeed item={row.only} />
      </div>
    )
  }
  return (
    <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
      {row.missing === 0 ? null : (
        <StatusLabel tone="critical">{t('wanted.missing', { count: row.missing })}</StatusLabel>
      )}
      {row.cutoffUnmet === 0 ? null : (
        <StatusLabel tone="attention">{t('wanted.below', { count: row.cutoffUnmet })}</StatusLabel>
      )}
    </div>
  )
}

/** What one item lacks: a file, or a better one than the host says it has. */
function ItemNeed({ item }: Readonly<{ item: WantedRow }>) {
  const t = useTranslate()
  const { formatFileSize } = useI18n()
  if (item.present === null) {
    return <span className="text-body-sm text-fg-secondary">{t('wanted.noFile')}</span>
  }
  // The host's own words. A browser that re-derived this would be guessing at
  // a decision it did not make.
  return (
    <span className="inline-block break-words text-body-sm text-fg-secondary first-letter:uppercase">
      {item.present.size === null
        ? item.reason
        : t('wanted.need', { reason: item.reason, size: formatFileSize(item.present.size) })}
    </span>
  )
}

/** A title's wanted items, divided as its own page divides them. */
function TitleItems({ row, scope }: Readonly<{ row: WantedTitle; scope: WantedScope }>) {
  const t = useTranslate()
  const query = useQuery(wantedItemsQuery(row.target, scope))
  return (
    <ReadState
      data={query.data}
      error={query.error}
      isPending={query.isPending}
      onRetry={() => void query.refetch()}
      subject={t('wanted.pending')}
    >
      {(items) => {
        const sections = sectionsOf(items)
        if (sections === null) return <ItemList items={items} />
        return (
          <div className="grid gap-2">
            {sections.map((section) => {
              const label =
                section.group === null ? t('wanted.ungrouped') : groupLabel(t, section.group)
              return (
                <Disclosure
                  actions={
                    <GroupSearch
                      detail={row}
                      group={itemSubject(row.title, label)}
                      items={section.items.map((item) => item.item)}
                      text={t('wanted.search')}
                    />
                  }
                  defaultExpanded={sections.length === 1}
                  hint={countsOf(t, section.items)}
                  key={section.key}
                  label={label}
                >
                  <ItemList items={section.items} />
                </Disclosure>
              )
            })}
          </div>
        )
      }}
    </ReadState>
  )
}

function countsOf(t: Translate, items: readonly WantedRow[]): string {
  const missing = items.filter((item) => item.present === null).length
  const below = items.length - missing
  return [
    missing === 0 ? null : t('wanted.missing', { count: missing }),
    below === 0 ? null : t('wanted.below', { count: below }),
  ]
    .filter((part) => part !== null)
    .join(' · ')
}

function ItemList({ items }: Readonly<{ items: readonly WantedRow[] }>) {
  return (
    <ul className="grid list-none gap-1 p-0">
      {items.map((item) => (
        <li
          className="flex min-w-0 flex-wrap items-baseline justify-between gap-x-4"
          key={item.item}
        >
          <span className="min-w-0 break-words text-body">{itemName(item)}</span>
          {item.present === null ? null : <ItemNeed item={item} />}
        </li>
      ))}
    </ul>
  )
}

/** One press for everything a title wants, as on the title's own page. */
function TitleSearch({
  operations,
  row,
  scope,
  statusUnavailable,
}: Readonly<{
  operations: readonly SearchOperation[]
  row: WantedTitle
  scope: WantedScope
  statusUnavailable: boolean
}>) {
  const t = useTranslate()
  const search = useSearchWanted(wantedParts)
  const running = operations.some(
    (operation) => operation.target === row.target && searchOperationActive(operation),
  )
  const refused = search.data?.find((outcome) => outcome.error !== null)
  return (
    <div className="grid gap-1">
      <Tooltip label={t(running ? 'wanted.search.running' : 'wanted.search')}>
        <Button
          aria-label={t(running ? 'wanted.search.running.label' : 'wanted.search.label', {
            title: row.title,
          })}
          isDisabled={statusUnavailable || running}
          isPending={search.isPending}
          onPress={() => search.mutate({ scope, titles: [row] })}
          shape="icon"
          variant="secondary"
        >
          <Icon className="size-4 shrink-0" name="search" />
        </Button>
      </Tooltip>
      {/* The button itself reads as pending. */}
      <WriteState
        about={row.title}
        error={refused?.error ?? null}
        failedTitle={t('wanted.selection.search.failed')}
        floating
        isPending={false}
        onDismiss={() => search.reset()}
        subject={t('wanted.selection.search.applying')}
      />
    </div>
  )
}

type WantedActionsProps = {
  selection: readonly WantedTitle[]
  onClear: () => void
  /** The titles whose searches started, and so are no longer waiting for an action. */
  onStarted: (targets: readonly string[]) => void
  scope: WantedScope
  statusUnavailable: boolean
}

/** Search missing files and allowed upgrades for exactly the selected titles. */
function WantedActions({
  onClear,
  onStarted,
  scope,
  selection,
  statusUnavailable,
}: Readonly<WantedActionsProps>) {
  const t = useTranslate()
  const failure = useFailureMessage()
  const search = useSearchWanted(wantedParts)
  const [review, setReview] = useState(false)
  const busy = search.isPending
  const items = selection.reduce((sum, row) => sum + row.missing + row.cutoffUnmet, 0)

  return (
    <>
      <SelectionToolbar active={selection.length > 0} label={t('wanted.selection.title')}>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-wrap items-center gap-2">
            <p aria-live="polite" className="text-body-sm text-fg-muted">
              {t('wanted.selection.count', { count: selection.length })}
            </p>
            <Button isDisabled={busy} onPress={onClear} variant="ghost">
              {t('wanted.selection.clear')}
            </Button>
          </div>
          <div className="flex flex-wrap gap-2">
            <Button
              isDisabled={busy || statusUnavailable}
              onPress={() => setReview(true)}
              variant="secondary"
            >
              {t('wanted.selection.search')}
            </Button>
          </div>
        </div>
      </SelectionToolbar>
      <ModalDialog
        isOpen={review}
        onOpenChange={(open) => {
          if (!open && !busy) setReview(false)
        }}
        title={t('wanted.selection.title')}
      >
        {review ? (
          <div className="grid gap-3">
            <p className="text-body text-fg">
              {t('wanted.selection.search.review', { count: items })}
            </p>
            <p className="text-body-sm text-fg-secondary">{t('wanted.selection.search.scope')}</p>
            <ul className="grid list-none gap-0.5 p-0 text-body-sm text-fg-secondary">
              {selection.map((row) => (
                <li key={row.target}>
                  {t('wanted.selection.search.title', {
                    count: row.missing + row.cutoffUnmet,
                    title: row.title,
                  })}
                </li>
              ))}
            </ul>
            <div className="flex flex-wrap gap-2">
              <Button
                isDisabled={statusUnavailable}
                isPending={busy}
                onPress={() => {
                  search.mutate(
                    { scope, titles: selection },
                    // Sonarr's Missing keeps the whole selection. Here only a
                    // refused title stays selected, ready to be tried again.
                    {
                      onSuccess: (outcomes) => {
                        setReview(false)
                        onStarted(
                          outcomes.flatMap((outcome) =>
                            outcome.error === null ? [outcome.target] : [],
                          ),
                        )
                      },
                    },
                  )
                }}
                variant="primary"
              >
                {t('wanted.selection.search.apply', { count: selection.length })}
              </Button>
              <Button isDisabled={busy} onPress={() => setReview(false)} variant="ghost">
                {t('wanted.selection.cancel')}
              </Button>
            </div>
          </div>
        ) : null}
      </ModalDialog>
      <WriteState
        error={search.error}
        failedTitle={t('wanted.selection.search.failed')}
        floating
        isPending={search.isPending}
        needsReading={search.data?.some((outcome) => outcome.error !== null) ?? false}
        onDismiss={() => search.reset()}
        outcome={
          search.data === undefined ? null : (
            <div className="grid gap-1">
              <p>
                {t('wanted.selection.search.outcome', {
                  started: search.data.reduce((sum, outcome) => sum + outcome.started, 0),
                  titles: search.data.length,
                })}
              </p>
              {search.data
                .filter((outcome) => outcome.error !== null)
                .map((outcome) => (
                  <p className="text-body-sm text-status-critical" key={outcome.target}>
                    {t('wanted.selection.search.outcome.failed', {
                      error: failure(outcome.error, t('wanted.selection.search.failed')),
                      title: outcome.title,
                    })}
                  </p>
                ))}
            </div>
          )
        }
        subject={t('wanted.selection.search.applying')}
      />
    </>
  )
}

/** Nothing is wanted because all of it is here, or because there is no library yet. */
function NothingWanted({ scope }: Readonly<{ scope: RowsProps['scope'] }>) {
  const t = useTranslate()
  const library = useQuery(libraryQuery({ pageSize: 1 }))
  if (library.isPending) return null
  if (library.data?.total === 0) return <EmptyLibrary />
  return (
    <EmptyState
      title={t(
        scope.missingOnly
          ? 'wanted.empty.missing'
          : scope.cutoffUnmet
            ? 'wanted.empty.cutoff'
            : 'wanted.empty',
      )}
    />
  )
}
