import { useQuery } from '@tanstack/react-query'
import { useRef, useState, type ReactNode } from 'react'

import { pendingMediaInterval, targetMediaQuery, type ItemMedia } from '../api/media-analysis'
import { targetItemImageUrl } from '../api/artwork'
import { itemDescriptionsQuery, searchOperationsQuery, type ItemDescription } from '../api/queries'
import type { FileRemovalResult, ItemRow, SearchOperation, TargetDetail } from '../api/reads'
import { groupLabel, trackLanguage } from '../i18n/host-words'
import { useI18n, useTranslate, type Translate } from '../i18n/i18n-context'
import type { LocaleTag } from '../i18n/locales'
import { useQualityName } from './quality-name'
import { usePermission } from '../shell/permissions'
import {
  Checkbox,
  DataTable,
  Disclosure,
  EmptyState,
  Fact,
  FactLine,
  Pager,
  Panel,
  useHeldRowFocus,
  type Column,
  type RowDetail,
} from '../ui'
import { ItemStill } from './item-still'
import { mediaSummary } from './media-summary'
import { useResponsivePaging } from './responsive-paging'
import { operationOverlaps, SearchOperationStatus } from './search-operation-status'
import { itemName } from './subject'
import { isIncomplete, isMissing, sectionsOf, type ItemSection } from './target-parts'
import {
  AcquisitionActions,
  GroupMonitoring,
  GroupSearch,
  ItemFileRemoval,
  ItemMonitoring,
  ItemSearch,
  QueueStatus,
} from './target-actions'
import { WriteState } from './write-state'

/** About what two lines of a phone card hold, in characters: a shorter description is all there. */
const TWO_LINES = 60

/** An open section stays short enough to leave its surrounding target context on screen. */
const SECTION_PAGE_SIZE = 24

/**
 * What the files these items actually have add up to, or null when saying.
 *
 * A file two items share, as a double episode does, is counted once, and one
 * that is missing is not counted: it is not on disk.
 *
 * Null unless every present file reports a size. The host records a file whose
 * size it was never told, and adding up the ones it does know produces a number
 * smaller than the truth — printed under "On disk" that is not a partial answer,
 * it is a wrong one.
 */
export function sizeOnDisk(items: readonly ItemRow[]): number | null {
  const files = items.flatMap((item) => (item.file === null ? [] : [item.file]))
  if (files.length === 0 || files.some((file) => file.size === null)) return null
  const sizes = new Map(
    files.flatMap((file) =>
      file.parts.filter((part) => !part.missing).map((part) => [part.path, part.size]),
    ),
  )
  return [...sizes.values()].reduce<number>((total, size) => total + (size ?? 0), 0)
}

/**
 * A target's items: one line each, with Monitor and Search on the line and the
 * rest of what is known about its file folded under it.
 *
 * How they are laid out is the host's answer. A media type that divides its
 * targets says so on every item it presents (ADR-0036), and the page renders
 * one collapsible section per division; one that divides nothing gets the flat
 * paged table. Neither branch asks what media type it is looking at, so a
 * division this client has never seen still gets a section.
 */
export function TargetItems({ detail }: Readonly<{ detail: TargetDetail }>) {
  const t = useTranslate()
  const [page, setPage] = useState(1)
  const paging = useResponsivePaging(page, setPage)
  // Choosing items serves only the item actions; a role that cannot take
  // them is not offered the boxes (ADR-0054).
  const canManage = usePermission('library.manage')
  const [selected, setSelected] = useState<ReadonlySet<string>>(new Set())
  const [fileRemoval, setFileRemoval] = useState<FileRemovalResult | null>(null)
  const media = useItemMedia(detail)
  const operations = useQuery(searchOperationsQuery([detail.target]))
  const sections = sectionsOf(detail.items)
  // A provider describes a divided title item by item; an undivided one as a whole.
  const descriptions = useQuery({
    ...itemDescriptionsQuery(detail.owner, detail.key),
    enabled: sections !== null,
  })
  // The host joins a target to every one of its items in one read, so the page
  // bound is applied here.
  const pages = Math.max(1, Math.ceil(detail.items.length / paging.pageSize))
  const bounded = Math.min(paging.page, pages)
  const visible = detail.items.slice((bounded - 1) * paging.pageSize, bounded * paging.pageSize)

  function chooseAll(keys: readonly string[], isSelected: boolean): void {
    const next = new Set(selected)
    for (const key of keys) {
      if (isSelected) next.add(key)
      else next.delete(key)
    }
    setSelected(next)
  }

  // An item that scrolled off the page is still chosen, but an item the target
  // no longer has is not: the selection is intersected with what was read.
  const known = new Set(detail.items.map((item) => item.key))
  const chosen = [...selected].filter((key) => known.has(key))
  const { columns, rowDetail } = useItemRows({
    canManage,
    descriptions: descriptions.data,
    detail,
    isNarrow: paging.isNarrow,
    isSearchable: (key) =>
      operations.isFetchedAfterMount &&
      !operations.isError &&
      !operations.data?.some((operation) => operationOverlaps(operation, detail.target, [key])),
    media,
    onChoose: (key, isSelected) => chooseAll([key], isSelected),
    onFileRemoved: setFileRemoval,
    selected,
  })

  // A search within one section reports under that section's header, beside the
  // button that started it; the panel's own status keeps the rest.
  const sectionFor = (operation: SearchOperation): string | null => {
    const section = sections?.find((one) =>
      operation.items.every((key) => one.items.some((item) => item.key === key)),
    )
    return section === undefined || operation.items.length === 0 ? null : section.key
  }

  const rows = useRef<HTMLDivElement>(null)
  const heldRow = useHeldRowFocus(rows)

  return (
    <>
      <FileRemovalOutcome
        key={fileRemoval?.item}
        label={detail.items.find((one) => one.key === fileRemoval?.item)?.label}
        onDismiss={() => setFileRemoval(null)}
        outcome={fileRemoval}
      />

      <Panel
        isFlat
        title={t('target.items.title')}
        tone={detail.missingCount > 0 || detail.items.some(isIncomplete) ? 'attention' : 'ok'}
      >
        {detail.items.length === 0 ? (
          <EmptyState title={t('target.empty')} />
        ) : (
          // Removing a file folds away the button that did it.
          <div className="contents" ref={rows} {...heldRow}>
            <AcquisitionActions
              detail={detail}
              isReportedElsewhere={(operation) => sectionFor(operation) !== null}
              items={chosen}
              onClear={() => setSelected(new Set())}
            />
            {sections === null ? (
              <>
                <DataTable
                  caption={t('target.items.caption', { title: detail.title })}
                  columns={columns}
                  data-testid="target-items"
                  isRowSelected={(row) => selected.has(row.key)}
                  rowDetail={rowDetail}
                  rowKey={(row) => row.key}
                  rows={visible}
                />
                <Pager onPage={setPage} page={bounded} pages={pages} />
              </>
            ) : (
              <div data-testid="target-groups">
                {sections.map((section) => (
                  <Section
                    columns={columns}
                    detail={detail}
                    key={section.key === '' ? 'ungrouped' : section.key}
                    onChoose={canManage ? chooseAll : null}
                    rowDetail={rowDetail}
                    section={section}
                    selected={selected}
                    status={
                      <SearchOperationStatus
                        error={operations.error}
                        isInline
                        isPending={!operations.isFetchedAfterMount}
                        onRetry={() => void operations.refetch()}
                        operations={(operations.data ?? []).filter(
                          (operation) => sectionFor(operation) === section.key,
                        )}
                      />
                    }
                  />
                ))}
              </div>
            )}
          </div>
        )}
      </Panel>
    </>
  )
}

/**
 * What removing a file came to, held here because the row folds away with its file.
 * Keyed by the item, so each answer is up for its own full time.
 */
function FileRemovalOutcome({
  label,
  onDismiss,
  outcome,
}: Readonly<{
  /** The item as its row names it. */
  label: string | undefined
  onDismiss: () => void
  outcome: FileRemovalResult | null
}>) {
  const t = useTranslate()
  return (
    <WriteState
      error={null}
      about={label}
      failedTitle={t('target.file.remove.failed', { item: label ?? '' })}
      floating
      needsReading={outcome?.status === 'failed'}
      isPending={false}
      onDismiss={onDismiss}
      outcome={
        outcome === null ? null : (
          <>
            <p className="text-body-sm font-medium text-fg">{label}</p>
            <p
              className={
                outcome.status === 'failed'
                  ? 'text-body-sm text-status-critical'
                  : 'text-body-sm text-fg'
              }
            >
              {t(`target.file.remove.outcome.${outcome.status}`, { error: outcome.error ?? '' })}
            </p>
          </>
        )
      }
      subject={t('target.file.remove.subject')}
    />
  )
}

/**
 * The file of a title that is its one item, in place of a table of one row: its state,
 * its facts and its one action, with the title's search reported above them.
 */
export function TargetFile({
  detail,
  item,
}: Readonly<{
  detail: TargetDetail
  item: ItemRow
}>) {
  const t = useTranslate()
  const [removal, setRemoval] = useState<FileRemovalResult | null>(null)
  const media = useItemMedia(detail)
  const operations = useQuery(searchOperationsQuery([detail.target]))
  return (
    <Panel
      isFlat
      title={t('target.column.file')}
      tone={isMissing(detail, item) || isIncomplete(item) ? 'attention' : 'ok'}
    >
      <SearchOperationStatus
        error={operations.error}
        isPending={!operations.isFetchedAfterMount}
        onRetry={() => void operations.refetch()}
        operations={operations.data ?? []}
      />
      <FileRemovalOutcome
        key={removal?.item}
        label={item.label}
        onDismiss={() => setRemoval(null)}
        outcome={removal}
      />
      <div className="text-body">
        <ItemState detail={detail} row={item} />
      </div>
      {item.file === null ? null : (
        <ItemFileDetail
          detail={detail}
          file={item.file}
          onFileRemoved={setRemoval}
          reading={media?.get(item.key)}
          row={item}
        />
      )}
    </Panel>
  )
}

/**
 * What is inside each file (ADR-0070), read beside the detail so the detail's
 * own read does not grow; a row's fold shows it once it lands.
 *
 * Only files the host says are pending are asked about again, and less often
 * the longer they wait. The wait is counted from this visit, or from when the
 * pending files last changed, never from the cached query's life.
 */
function useItemMedia(detail: TargetDetail): ReadonlyMap<string, ItemMedia> | undefined {
  const pendingSince = useRef<{ files: string; updates: number } | null>(null)
  const media = useQuery({
    ...targetMediaQuery(detail.owner, detail.key),
    enabled: detail.items.some((item) => item.file !== null),
    refetchInterval: (query) => {
      const data = query.state.data
      if (data === undefined) return false
      // A file the detail names but the reading does not (an upgrade since
      // it was read) is as pending as one not read yet.
      const readings = new Map([
        ...data,
        ...detail.items.flatMap((item): [string, ItemMedia][] => {
          const reading = data.get(item.key)
          return item.file !== null && reading !== undefined && reading.path !== item.file.path
            ? [[item.key, { ...reading, state: 'pending' }]]
            : []
        }),
      ])
      const files = [...readings.values()]
        .filter((reading) => reading.state === 'pending')
        .map((reading) => `${reading.item}\u0000${reading.path}`)
        .sort()
        .join('\u0001')
      if (pendingSince.current?.files !== files) {
        pendingSince.current = { files, updates: query.state.dataUpdateCount - 1 }
      }
      return pendingMediaInterval(
        readings,
        query.state.dataUpdateCount - pendingSince.current.updates,
      )
    },
  })
  return media.data
}

type SectionProps = {
  columns: readonly Column<ItemRow>[]
  detail: TargetDetail
  /** Null for a role that cannot search, which is all choosing is for. */
  onChoose: ((keys: readonly string[], isSelected: boolean) => void) | null
  rowDetail: RowDetail<ItemRow>
  section: ItemSection
  selected: ReadonlySet<string>
  status: ReactNode
}

/**
 * One division of a target, headed by what it holds and what is moving for it.
 *
 * Its choosing and monitoring controls act on every item it holds, and
 * monitoring is one write rather than one per item, because "stop watching this
 * season" is a single editorial act (ADR-0035 Decision 6). Its search acts on
 * the monitored items only, as upstream's season search does.
 */
function Section({
  columns,
  detail,
  onChoose,
  rowDetail,
  section,
  selected,
  status,
}: Readonly<SectionProps>) {
  const t = useTranslate()
  const { formatFileSize } = useI18n()
  const [page, setPage] = useState(1)
  const paging = useResponsivePaging(page, setPage)
  const items = section.items
  const pageSize = Math.min(SECTION_PAGE_SIZE, paging.pageSize)
  const pages = Math.max(1, Math.ceil(items.length / pageSize))
  const bounded = Math.min(paging.page, pages)
  const visible = items.slice((bounded - 1) * pageSize, bounded * pageSize)
  const keys = items.map((item) => item.key)
  const label = section.group === null ? t('target.group.ungrouped') : groupLabel(t, section.group)
  const size = sizeOnDisk(items)
  const present = items.filter((item) => item.file !== null).length
  const total = items.length
  const hasMissing = items.some((item) => isMissing(detail, item) || isIncomplete(item))
  const downloading = items.filter((item) => item.acquisitionState === 'grabbed').length
  const unreleased = items.filter((item) => item.unreleased && item.file === null).length
  const monitoredKeys = items.filter((item) => item.monitored !== false).map((item) => item.key)
  const facts = [
    t('target.group.counts', {
      files: present,
      items: total,
    }),
    size === null ? '' : formatFileSize(size),
    downloading === 0 ? '' : t('target.group.downloading', { count: downloading }),
    unreleased === 0 ? '' : t('target.group.unreleased', { count: unreleased }),
  ].filter((fact) => fact !== '')
  const ratio = total === 0 ? 0 : Math.min(100, Math.round((present / total) * 100))
  const barTone =
    downloading > 0 && !hasMissing
      ? 'bg-status-active'
      : hasMissing
        ? 'bg-status-attention'
        : present > 0
          ? 'bg-status-ok'
          : 'bg-border-strong'

  return (
    <Disclosure
      actions={
        <>
          {onChoose === null ? null : (
            <Checkbox
              aria-label={t('target.group.choose', { group: label })}
              className="text-body-sm text-fg-secondary"
              isSelected={keys.every((key) => selected.has(key))}
              label={t('target.group.choose.short')}
              onChange={(isSelected) => onChoose(keys, isSelected)}
            />
          )}
          <GroupMonitoring
            detail={detail}
            group={label}
            items={keys}
            monitored={monitoredKeys.length}
          />
          <GroupSearch detail={detail} group={label} items={monitoredKeys} />
        </>
      }
      data-testid={`target-group-${section.key === '' ? 'ungrouped' : section.key}`}
      hint={facts.join(' · ')}
      isFlat
      indicator={
        total === 0 ? undefined : (
          <span className="h-1.5 w-16 overflow-hidden rounded-full bg-surface-sunken ring-1 ring-inset ring-border/70">
            <span
              className={[
                'block h-full rounded-full transition-[width] ease-standard duration-[var(--solarr-duration-slow)]',
                barTone,
              ].join(' ')}
              style={{ width: `${ratio}%` }}
            />
          </span>
        )
      }
      label={label}
      status={status}
      tone={hasMissing ? 'attention' : 'ok'}
    >
      <div className="grid gap-3">
        <DataTable
          caption={t('target.group.caption', { group: label, title: detail.title })}
          columns={columns}
          data-testid={`target-items-${section.key === '' ? 'ungrouped' : section.key}`}
          isFlat
          isRowSelected={(row) => selected.has(row.key)}
          rowDetail={rowDetail}
          rowKey={(row) => row.key}
          rows={visible}
        />
        <Pager onPage={setPage} page={bounded} pages={pages} />
      </div>
    </Disclosure>
  )
}

type ItemRowsOptions = {
  canManage: boolean
  /** By item key; undefined until read, and for a title nothing is told of. */
  descriptions: ReadonlyMap<string, ItemDescription> | undefined
  detail: TargetDetail
  isNarrow: boolean
  /** Asked once for the page: a read per row would hold each Search back while it lands. */
  isSearchable: (key: string) => boolean
  media: ReadonlyMap<string, ItemMedia> | undefined
  onChoose: (key: string, isSelected: boolean) => void
  onFileRemoved: (outcome: FileRemovalResult) => void
  selected: ReadonlySet<string>
}

/** The line each item gets, and what opens under it. */
function useItemRows({
  canManage,
  descriptions,
  detail,
  isNarrow,
  isSearchable,
  media,
  onChoose,
  onFileRemoved,
  selected,
}: ItemRowsOptions): { columns: readonly Column<ItemRow>[]; rowDetail: RowDetail<ItemRow> } {
  const t = useTranslate()
  const { formatDateTime } = useI18n()
  const date = (row: ItemRow) =>
    row.dated === null
      ? ''
      : formatDateTime(new Date(`${row.dated}T00:00:00`), { dateStyle: 'medium', relative: true })
  const hasImages = [...(descriptions?.values() ?? [])].some((one) => one.hasImage)
  const still = (row: ItemRow, className: string) =>
    hasImages ? (
      <ItemStill
        className={className}
        src={
          descriptions?.get(row.key)?.hasImage === true
            ? targetItemImageUrl(detail.owner, detail.key, row.key)
            : null
        }
      />
    ) : null
  const overview = (row: ItemRow, isOpen: boolean) => {
    const words = descriptions?.get(row.key)?.overview ?? ''
    return words === '' ? null : (
      <p
        className={`max-w-prose text-body-sm text-pretty text-fg-secondary ${isOpen ? '' : 'line-clamp-2'}`.trimEnd()}
      >
        {words}
      </p>
    )
  }
  const choose: Column<ItemRow> = {
    cell: (row) => (
      <Checkbox
        aria-label={t('target.items.choose', { item: row.label })}
        isSelected={selected.has(row.key)}
        label=""
        onChange={(isSelected) => onChoose(row.key, isSelected)}
      />
    ),
    header: t('target.column.choose'),
    id: 'choose',
    mobilePriority: 'primary',
    role: 'selection',
  }
  const controls: Column<ItemRow> = {
    cell: (row) => (
      <div className="flex items-center justify-end">
        <ItemMonitoring
          detail={detail}
          item={row.key}
          label={row.label}
          monitored={row.monitored !== false}
        />
        {canManage ? (
          <ItemSearch
            detail={detail}
            isDisabled={!isSearchable(row.key)}
            item={row.key}
            label={row.label}
          />
        ) : null}
      </div>
    ),
    header: t('target.column.actions'),
    id: 'controls',
    mobilePriority: 'primary',
    role: 'controls',
  }
  const facts: readonly Column<ItemRow>[] = isNarrow
    ? [
        {
          // Its date and file stand below, beside the still (`cardSummary`).
          cell: (row) => <span className="wrap-anywhere">{itemName(row)}</span>,
          header: t('target.column.item'),
          id: 'item',
          mobilePriority: 'primary',
        },
      ]
    : [
        {
          cell: (row, isOpen) => (
            // The words set the row's baseline, beside an image that starts at its top.
            <div className="flex min-w-48 items-start gap-3">
              {still(row, 'w-28 shrink-0 xl:w-32')}
              <div className="grid min-w-0 flex-1 gap-0.5 self-baseline">
                <span className="block wrap-anywhere">{itemName(row)}</span>
                {overview(row, isOpen)}
              </div>
            </div>
          ),
          header: t('target.column.item'),
          id: 'item',
        },
        // Nothing in the whole target is dated: an empty column is furniture.
        ...(detail.items.every((item) => item.dated === null)
          ? []
          : [
              {
                cell: (row: ItemRow) => <span className="whitespace-nowrap">{date(row)}</span>,
                header: t('target.column.aired'),
                id: 'dated',
              },
            ]),
        {
          cell: (row) => <ItemState detail={detail} row={row} />,
          header: t('target.column.file'),
          id: 'file',
        },
      ]
  return {
    columns: [...(canManage ? [choose] : []), ...facts, controls],
    rowDetail: {
      cardSummary: (row, isOpen) => (
        <div className="flex items-start gap-3">
          {still(row, 'w-28 shrink-0')}
          <div
            className={`grid min-w-0 flex-1 gap-0.5 ${hasImages || !canManage ? '' : 'ps-7'}`.trimEnd()}
          >
            <FactLine>
              {date(row) === '' ? null : <Fact>{date(row)}</Fact>}
              <Fact>
                <ItemState detail={detail} row={row} />
              </Fact>
            </FactLine>
            {overview(row, isOpen)}
          </div>
        </div>
      ),
      opensOnPress: true,
      unfoldsCells: (row) => (descriptions?.get(row.key)?.overview.length ?? 0) > TWO_LINES,
      label: (row) => t('target.item.details', { item: row.label }),
      render: (row) =>
        row.file === null ? null : (
          <ItemFileDetail
            // Under the item's words, clear of its box.
            className={canManage ? 'md:ps-10' : ''}
            detail={detail}
            file={row.file}
            onFileRemoved={onFileRemoved}
            reading={media?.get(row.key)}
            row={row}
          />
        ),
      tooltip: t('target.item.details.short'),
    },
  }
}

/**
 * What is here for an item, or why nothing is, in a few words.
 *
 * Only the exception is marked: an item nobody watches says so, where
 * "Monitored" down every row said nothing.
 */
export function ItemState({ detail, row }: Readonly<{ detail: TargetDetail; row: ItemRow }>) {
  const t = useTranslate()
  const { formatFileSize } = useI18n()
  const qualityName = useQualityName()
  // The record's size counts files that are gone; an incomplete item has less.
  const size = isIncomplete(row) ? sizeOnDisk([row]) : (row.file?.size ?? null)
  return (
    <span className="inline-flex max-w-full flex-wrap items-center gap-x-2 gap-y-0.5">
      {isIncomplete(row) ? (
        <>
          <span className="font-medium text-status-attention">{t('target.item.incomplete')}</span>
          <span className="text-status-attention">
            {t('target.item.incomplete.count', {
              count:
                row.file?.parts.filter((part) => part.missing && part.role === 'primary').length ??
                0,
            })}
          </span>
        </>
      ) : null}
      {row.file !== null ? (
        <span>
          {size === null
            ? qualityName(row.file.quality)
            : `${qualityName(row.file.quality)} · ${formatFileSize(size)}`}
        </span>
      ) : isMissing(detail, row) ? (
        <span className="font-medium text-status-attention">{t('target.item.missing')}</span>
      ) : (
        <span className="text-fg-muted">
          {t(row.unreleased ? 'target.item.unreleased' : 'target.noFile')}
        </span>
      )}
      {row.monitored === false || (!detail.monitored && detail.itemCount === 1) ? (
        <span className="text-fg-muted">{t('library.notMonitored')}</span>
      ) : null}
      {/* A finished download is the file beside it. Work in progress is news,
          and so is why a missing item is still missing. */}
      {row.acquisitionState === 'grabbed' ||
      (row.acquisitionState === 'failed' && isMissing(detail, row)) ? (
        <QueueStatus state={row.acquisitionState} />
      ) : null}
    </span>
  )
}

/** What a person opens a row for: what the file is, where it is, and letting it go. */
function ItemFileDetail({
  className = '',
  detail,
  file,
  onFileRemoved,
  reading,
  row,
}: Readonly<{
  className?: string
  detail: TargetDetail
  file: NonNullable<ItemRow['file']>
  onFileRemoved: (outcome: FileRemovalResult) => void
  reading: ItemMedia | undefined
  row: ItemRow
}>) {
  const t = useTranslate()
  const { locale } = useI18n()
  const media = mediaLines(t, locale, reading)
  const gone = file.parts.filter((part) => part.missing)
  return (
    <div className={`grid justify-items-start gap-3 ${className}`.trimEnd()}>
      <dl className="grid min-w-0 gap-x-4 gap-y-1 text-body-sm sm:grid-cols-[auto_minmax(0,1fr)]">
        {row.wantedReason === null ? null : (
          <ItemFact label={t('target.column.wanted')}>{row.wantedReason}</ItemFact>
        )}
        {media.length === 0 ? null : (
          <ItemFact label={t('target.item.media')}>
            {media.map((line) => (
              <span className="block" key={line}>
                {line}
              </span>
            ))}
          </ItemFact>
        )}
        {file.releaseTitle === '' ? null : (
          <ItemFact label={t('target.item.release')}>
            <span className="font-mono wrap-anywhere">{file.releaseTitle}</span>
          </ItemFact>
        )}
        <ItemFact label={t('target.path')}>
          <span className="font-mono wrap-anywhere">{file.path}</span>
        </ItemFact>
        {gone.length === 0 ? null : (
          <ItemFact label={t('target.item.missing')}>
            {gone.map((part) => (
              <span className="block font-mono wrap-anywhere" key={part.path}>
                {part.path}
              </span>
            ))}
          </ItemFact>
        )}
      </dl>
      <ItemFileRemoval detail={detail} item={row.key} label={row.label} onOutcome={onFileRemoved} />
    </div>
  )
}

function ItemFact({ children, label }: Readonly<{ children: ReactNode; label: string }>) {
  return (
    <>
      <dt className="text-fg-muted">{label}</dt>
      <dd className="min-w-0 text-fg">{children}</dd>
    </>
  )
}

function mediaLines(
  t: Translate,
  locale: LocaleTag,
  reading: ItemMedia | undefined,
): readonly string[] {
  if (reading === undefined) return []
  if (reading.media === null) return reading.error === null ? [] : [t('target.media.unreadable')]
  const summary = mediaSummary(reading.media)
  const languages = (codes: readonly string[]) =>
    [...new Set(codes.map((code) => trackLanguage(locale, code)))].join(', ')
  return [
    summary.technical.join(' · '),
    summary.audioLanguages.length === 0
      ? ''
      : t('target.media.audio', { languages: languages(summary.audioLanguages) }),
    summary.subtitleLanguages.length === 0
      ? ''
      : t('target.media.subtitles', { languages: languages(summary.subtitleLanguages) }),
  ].filter((line) => line !== '')
}
