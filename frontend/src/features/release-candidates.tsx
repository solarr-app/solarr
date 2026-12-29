import { useQuery } from '@tanstack/react-query'
import { Link } from '@tanstack/react-router'
import { useCallback, useLayoutEffect, useRef, useState, type ReactNode } from 'react'

import { codedRefusal } from '../api/host-error'
import { useGrabRelease } from '../api/mutations'
import { qualityDefinitionsQuery, releaseCandidatesQuery } from '../api/queries'
import type { QualityDefinitionRow, ReleaseCandidateRow, TargetDetail } from '../api/reads'
import { useMediaQuery, wideDataQuery } from '../design/use-media-query'
import { languageLabel, stateLabel, stateTone } from '../i18n/host-words'
import { useI18n, useTranslate } from '../i18n/i18n-context'
import type { MessageKey } from '../i18n/message-manifest'
import { useFailureMessage, usePermission } from '../shell/permissions'
import {
  Button,
  Checkbox,
  DataTable,
  Disclosure,
  EmptyState,
  Fact,
  FactLine,
  ModalDialog,
  Pager,
  StatusLabel,
  StatusPill,
  TextField,
  ToastCard,
  ToastStack,
  type Column,
  type TableSort,
} from '../ui'
import { anyState } from './filters'
import { ReadState } from './read-state'
import { ReleaseName } from './release-name'
import { useResponsivePaging } from './responsive-paging'
import { itemSubject } from './subject'
import { WriteState } from './write-state'

/**
 * The manual search: every release the automatic search would have considered.
 *
 * A release the profile refused is listed with the reason it lost, because
 * "nothing was found" and "everything found was worse than what you have" are
 * different answers. One that never claimed this target is listed too, and is
 * explicitly not grabbable: overruling the profile is a person's to do,
 * overruling the claim would file the wrong file under this target's name.
 *
 * The host lists those last, and they stay collapsed behind their
 * count: with few releases accepted they would otherwise fill the list above
 * the refused releases worth overruling the profile for. Both lists are paged
 * here, since the search answers in one response.
 *
 * It is a comparison: what releases differ in has the columns, each of
 * which sorts the list, and the verdict is one short state under the name with
 * the host's full reason a fold away.
 *
 * A release already downloading says so and links to its download instead of
 * offering the grab again.
 */
type ReleaseCandidatesProps = {
  /** The title searched for: enough to name it, ask for it and grab for it. */
  detail: Pick<TargetDetail, 'key' | 'owner' | 'target' | 'title'>
  items: readonly string[]
  /** Off where the reader is on Downloads already. */
  linksToDownloads?: boolean
}

/**
 * The manual search in its dialog, the one way it opens everywhere.
 *
 * It is started from a toolbar that follows the reader down a long list, so
 * results placed in the page would land wherever the list begins, out of sight
 * of the button. A dialog is in front of the reader wherever they were, serves
 * a selection across sections, and gives the place and focus back when closed.
 */
export function ReleaseSearchDialog({
  isOpen,
  onOpenChange,
  subject,
  ...search
}: Readonly<
  ReleaseCandidatesProps & {
    isOpen: boolean
    onOpenChange: (open: boolean) => void
    /** What is searched for, as its reader knows it: "Babylon 5 — S01E02". */
    subject: string
  }
>) {
  const t = useTranslate()
  const failure = useFailureMessage()
  // Held outside the dialog's content, which is gone once it closes: a grab
  // still out then can fail, and has to say so.
  const grab = useGrabRelease()
  const { reset } = grab
  const dismiss = useCallback(() => reset(), [reset])
  return (
    <>
      <ModalDialog
        isOpen={isOpen}
        onOpenChange={(open) => {
          // A failure read in the dialog is not told again outside it.
          if (!open && grab.isError) reset()
          onOpenChange(open)
        }}
        size="xl"
        title={t('release.search.title', { title: subject })}
      >
        <ReleaseCandidates {...search} grab={grab} />
      </ModalDialog>
      {!isOpen && grab.isError ? (
        <ToastStack>
          <ToastCard
            detail={itemSubject(
              grab.variables.candidate.title,
              failure(grab.error, t('state.error.title')),
            )}
            message={t('release.grab.failed')}
            onDismiss={dismiss}
            persistent
            tone="critical"
          />
        </ToastStack>
      ) : null}
    </>
  )
}

function ReleaseCandidates({
  detail,
  grab,
  items,
  linksToDownloads = true,
}: Readonly<ReleaseCandidatesProps & { grab: ReturnType<typeof useGrabRelease> }>) {
  const t = useTranslate()
  const canConfigure = usePermission('settings.manage')
  const definitions = useQuery(qualityDefinitionsQuery())
  const [hidesRefused, setHidesRefused] = useState(false)
  const [filterText, setFilterText] = useState('')
  const [qualityFilter, setQualityFilter] = useState<string | null>(null)
  const query = useQuery(releaseCandidatesQuery({ items, target: detail.target }))
  // A grab that landed after an earlier search was closed is not this one's news.
  const [openedAt] = useState(() => Date.now())
  const grabbed = grab.submittedAt < openedAt ? undefined : grab.data
  // When each release was grabbed here. The grab's own answer marks its row
  // until the list is read again: asking the indexers for the host's mark can
  // take as long as the first search did, and another grab starts it over.
  const [grabbedAt, setGrabbedAt] = useState<ReadonlyMap<string, number>>(new Map())
  const isJustGrabbed = (candidate: ReleaseCandidateRow) =>
    query.dataUpdatedAt <= (grabbedAt.get(releaseKey(candidate)) ?? -1)
  const isDownloading = (candidate: ReleaseCandidateRow) =>
    candidate.acquisition !== null || isJustGrabbed(candidate)

  return (
    <div className="grid min-w-0 grid-cols-1 gap-3">
      {/* A release far down the list is grabbed too: the answer stays in view,
          past the dialog body's own padding so no row shows above it. */}
      <div className="sticky -top-4 sm:-top-5 z-10 rounded-sm bg-surface-overlay shadow-overlay empty:hidden">
        <WriteState
          error={grab.error}
          failedTitle={t('release.grab.failed')}
          isPending={grab.isPending}
          onDismiss={() => grab.reset()}
          outcome={
            grabbed === undefined ? null : (
              <p className="text-body text-fg">
                {t('release.grabbed', {
                  message: grabbed.message,
                  state: stateLabel(t, grabbed.state),
                })}
              </p>
            )
          }
          subject={t('release.grab.subject')}
        />
      </div>
      <ReadState
        // Nothing was asked: what is missing is an indexer, set up elsewhere.
        action={
          canConfigure && codedRefusal(query.error, 'no_indexer_for_kind') !== null ? (
            <Link className="text-accent underline" to="/settings/indexers">
              {t('system.guidance.openIndexers')}
            </Link>
          ) : undefined
        }
        data={query.data}
        error={query.error}
        isPending={query.isPending}
        onRetry={() => void query.refetch()}
        subject={t('release.pending')}
      >
        {(candidates) => {
          if (candidates.length === 0)
            return (
              <EmptyState description={t('release.empty.description')} title={t('release.empty')} />
            )
          const action = (candidate: ReleaseCandidateRow) => {
            if (isDownloading(candidate)) {
              return linksToDownloads ? (
                <DownloadLink
                  target={detail.target}
                  title={candidate.title}
                  wasGrabbedHere={grabbedAt.has(releaseKey(candidate))}
                />
              ) : null
            }
            return (
              <Button
                aria-label={t('release.grab.label', { title: candidate.title })}
                isDisabled={
                  !candidate.grabbable || (grab.isPending && grab.variables.candidate !== candidate)
                }
                isPending={grab.isPending && grab.variables.candidate === candidate}
                onPress={() =>
                  grab.mutate(
                    { candidate, items: [...items], key: detail.key, owner: detail.owner },
                    {
                      onSuccess: (row) => {
                        if (row.state !== 'grabbed') return
                        setGrabbedAt((held) => new Map(held).set(releaseKey(candidate), Date.now()))
                      },
                    },
                  )
                }
                variant="secondary"
              >
                {t('release.grab')}
              </Button>
            )
          }
          const defs = definitions.data ?? []
          const table = { action, definitions: defs, isDownloading }
          const pickable = candidates.filter((candidate) => candidate.grabbable)
          const refused = pickable.filter((candidate) => !candidate.accepted).length
          const canHide = refused > 0 && refused < pickable.length
          const foreign = candidates.filter((candidate) => !candidate.grabbable)
          const qualityName = (id: string | null) =>
            defs.find((definition) => definition.id === id)?.name ?? id ?? t('common.none')
          const distinctQualities = [
            ...new Set(pickable.map((c) => c.quality).filter((q): q is string => q !== null)),
          ].toSorted(
            (a, b) => defs.findIndex((d) => d.id === b) - defs.findIndex((d) => d.id === a),
          )
          const activeQuality =
            qualityFilter !== null && distinctQualities.includes(qualityFilter)
              ? qualityFilter
              : null
          const needle = filterText.trim().toLowerCase()
          const filteredPickable = pickable.filter((candidate) => {
            if (canHide && hidesRefused && !candidate.accepted) return false
            if (activeQuality !== null && candidate.quality !== activeQuality) return false
            if (needle === '') return true
            return (
              candidate.title.toLowerCase().includes(needle) ||
              candidate.indexerName.toLowerCase().includes(needle) ||
              qualityName(candidate.quality).toLowerCase().includes(needle) ||
              candidate.matchedFormats.some((format) => format.toLowerCase().includes(needle))
            )
          })
          return (
            <>
              <div className="grid gap-2.5">
                <div className="flex min-h-control flex-wrap items-end justify-between gap-x-4 gap-y-2">
                  <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
                    <p aria-live="polite" className="tabular-nums text-body-sm text-fg-muted">
                      {t('release.count', { count: candidates.length })}
                    </p>
                    {canHide ? (
                      <Checkbox
                        isSelected={hidesRefused}
                        label={t('release.hideRefused', { count: refused })}
                        onChange={setHidesRefused}
                      />
                    ) : null}
                  </div>
                  {pickable.length > 1 ? (
                    <TextField
                      aria-label={t('release.filter.label')}
                      className="w-full sm:w-72"
                      label={t('release.filter.label')}
                      onChange={setFilterText}
                      placeholder={t('release.filter.placeholder')}
                      value={filterText}
                      variant="search"
                    />
                  ) : null}
                </div>
                {distinctQualities.length > 1 ? (
                  <div
                    aria-label={t('release.column.quality')}
                    className="flex flex-wrap items-center gap-1.5"
                    role="group"
                  >
                    <Button
                      className="min-h-7 px-2.5 py-0.5 text-label"
                      isSelected={activeQuality === null}
                      onPress={() => setQualityFilter(null)}
                      variant="secondary"
                    >
                      {t('release.filter.allQualities')}
                    </Button>
                    {distinctQualities.map((id) => (
                      <Button
                        className="min-h-7 px-2.5 py-0.5 text-label"
                        isSelected={activeQuality === id}
                        key={id}
                        onPress={() => setQualityFilter(activeQuality === id ? null : id)}
                        variant="secondary"
                      >
                        {qualityName(id)}
                      </Button>
                    ))}
                  </div>
                ) : null}
              </div>
              {pickable.length === 0 ? null : filteredPickable.length === 0 ? (
                <EmptyState title={t('release.filter.empty')} />
              ) : (
                <PagedReleases
                  caption={t('release.caption', { title: detail.title })}
                  {...table}
                  data-testid="release-candidates"
                  rows={filteredPickable}
                />
              )}
              {foreign.length === 0 ? null : (
                <Disclosure
                  data-testid="release-candidates-foreign"
                  hint={t('release.foreign.hint')}
                  label={t('release.foreign', { count: foreign.length })}
                >
                  <PagedReleases
                    caption={t('release.foreign.caption', { title: detail.title })}
                    {...table}
                    data-testid="release-candidates-foreign-table"
                    rows={foreign}
                  />
                </Disclosure>
              )}
            </>
          )
        }}
      </ReadState>
    </div>
  )
}

function releaseKey(row: ReleaseCandidateRow): string {
  return row.identity
}

/** Where the grab went. It takes the place, and the focus, of the button that made it. */
function DownloadLink({
  target,
  title,
  wasGrabbedHere,
}: Readonly<{ target: string; title: string; wasGrabbedHere: boolean }>) {
  const t = useTranslate()
  const link = useRef<HTMLAnchorElement>(null)
  // In the commit that removes the button: a frame later the dialog's focus
  // trap has already sent the focus to its first control.
  useLayoutEffect(() => {
    // Only focus the removed button left behind, never focus moved elsewhere.
    if (wasGrabbedHere && document.activeElement === document.body) link.current?.focus()
  }, [wasGrabbedHere])
  return (
    <Link
      aria-label={t('history.downloads.label', { title })}
      className="text-body-sm whitespace-nowrap text-accent underline"
      ref={link}
      search={{ page: 1, state: anyState, target }}
      to="/queue"
    >
      {t('history.downloads')}
    </Link>
  )
}

/** What a release was refused for, in a word or two beside its name. */
const refusalKeys: Readonly<Record<string, MessageKey>> = {
  blocklisted: 'release.blocklisted',
  downloading: 'release.refused.downloading',
  format_score: 'release.refused.formatScore',
  language: 'release.refused.language',
  // This title's, as a pack of more than was asked for is.
  mismatch: 'release.refused.mismatch',
  not_upgrade: 'release.refused.notUpgrade',
  quality: 'release.refused.quality',
  seeders: 'release.refused.seeders',
  size: 'release.refused.size',
}

function ReleaseVerdict({ row }: Readonly<{ row: ReleaseCandidateRow }>) {
  const t = useTranslate()
  return (
    <StatusLabel tone={row.accepted ? 'ok' : row.grabbable ? 'attention' : 'critical'}>
      {t(
        row.accepted
          ? 'release.accepted'
          : row.grabbable
            ? (refusalKeys[row.category ?? ''] ?? 'release.refused')
            : 'release.unpickable',
      )}
    </StatusLabel>
  )
}

/** Sorted by one column, what each row is worth; null where the host does not know. */
type SortValue = number | string | null

/** Which way a column is wanted first: the newest, the most, the best. */
const ascendingFirst: ReadonlySet<string> = new Set(['languages', 'age'])

type PagedReleasesProps = {
  action: (candidate: ReleaseCandidateRow) => ReactNode
  caption: string
  'data-testid': string
  definitions: readonly QualityDefinitionRow[]
  isDownloading: (candidate: ReleaseCandidateRow) => boolean
  rows: readonly ReleaseCandidateRow[]
}

/**
 * One page of releases, in the host's order until a column is asked for.
 *
 * The host's order is the automatic search's own, best first, so a third press
 * on a header gives it back rather than only ever flipping.
 */
function PagedReleases({
  action,
  caption,
  'data-testid': testId,
  definitions,
  isDownloading,
  rows,
}: PagedReleasesProps) {
  const t = useTranslate()
  const { formatDateTime, formatFileSize, formatNumber } = useI18n()
  const isLedger = useMediaQuery(wideDataQuery)
  const [page, setPage] = useState(1)
  const [sort, setSort] = useState<TableSort | null>(null)
  const paging = useResponsivePaging(page, setPage)
  const pages = Math.max(1, Math.ceil(rows.length / paging.pageSize))
  const bounded = Math.min(paging.page, pages)

  const quality = (row: ReleaseCandidateRow) =>
    definitions.find((definition) => definition.id === row.quality)?.name ??
    row.quality ??
    t('common.none')
  const size = (row: ReleaseCandidateRow) =>
    row.size === null ? t('common.none') : formatFileSize(row.size)
  const languages = (row: ReleaseCandidateRow) =>
    row.languages.length === 0
      ? t('release.languages.unstated')
      : row.languages.map(languageLabel).join(', ')
  const age = (row: ReleaseCandidateRow) =>
    row.published === null ? t('common.none') : ageLabel(formatNumber, row.published)

  const order: Readonly<Record<string, (row: ReleaseCandidateRow) => SortValue>> = {
    age: (row) => (row.published === null ? null : -Date.parse(row.published)),
    languages: (row) => (row.languages.length === 0 ? null : languages(row)),
    quality: (row) => {
      // The host lists its qualities worst to best.
      const rank = definitions.findIndex((definition) => definition.id === row.quality)
      return rank === -1 ? null : rank
    },
    score: (row) => row.formatScore,
    seeders: (row) => row.seeders,
    size: (row) => row.size,
  }
  const value = sort === null ? undefined : order[sort.columnId]
  const ordered =
    sort === null || value === undefined
      ? rows
      : rows.toSorted((a, b) => compare(value(a), value(b), sort.descending))
  const onSort = (columnId: string) => {
    const first = !ascendingFirst.has(columnId)
    setPage(1)
    setSort(
      sort?.columnId !== columnId
        ? { columnId, descending: first }
        : sort.descending === first
          ? { columnId, descending: !first }
          : null,
    )
  }

  // In a ledger the facts are one line under the name, and the rest is folded.
  const fact = (
    id: string,
    header: MessageKey,
    cell: (row: ReleaseCandidateRow) => ReactNode,
    numeric = false,
  ): Column<ReleaseCandidateRow> => ({
    cell: (row) => <span className={numeric ? 'whitespace-nowrap' : ''}>{cell(row)}</span>,
    header: t(header),
    id,
    mobilePriority: 'hidden',
    numeric,
    sortable: true,
  })
  const columns: readonly Column<ReleaseCandidateRow>[] = [
    {
      cell: (row) => (
        <div className="grid min-w-0 gap-1">
          <ReleaseName>{row.title}</ReleaseName>
          <div className="flex min-w-0 flex-wrap items-center gap-x-2 gap-y-1">
            {isDownloading(row) ? (
              // The verdict answered whether to grab it, which is settled.
              <StatusPill tone={stateTone('grabbed')}>{stateLabel(t, 'grabbed')}</StatusPill>
            ) : (
              <ReleaseVerdict row={row} />
            )}
            <span className="min-w-0 break-words text-body-sm text-fg-muted">
              {row.indexerName}
            </span>
            {row.matchedFormats.map((format) => (
              <span
                className="rounded-xs border border-border/70 bg-surface-raised/85 px-1.5 py-0.5 text-label text-fg-secondary"
                key={format}
              >
                {format}
              </span>
            ))}
          </div>
          {isLedger ? (
            <FactLine>
              <Fact>{quality(row)}</Fact>
              <Fact>{size(row)}</Fact>
              {row.published === null ? null : <Fact>{age(row)}</Fact>}
              {row.seeders === null ? null : (
                <Fact>{t('release.fact.seeders', { count: row.seeders })}</Fact>
              )}
            </FactLine>
          ) : null}
        </div>
      ),
      header: t('release.column.release'),
      id: 'release',
      mobilePriority: 'primary',
    },
    fact('quality', 'release.column.quality', (row) => (
      <span className="inline-block rounded-xs border border-border/70 bg-surface-sunken px-2 py-0.5 text-label font-medium whitespace-nowrap text-fg">
        {quality(row)}
      </span>
    )),
    fact('languages', 'release.column.languages', languages),
    fact(
      'score',
      'release.column.score',
      (row) => (
        <span
          className={
            row.formatScore > 0
              ? 'font-medium text-status-ok'
              : row.formatScore < 0
                ? 'font-medium text-status-critical'
                : 'text-fg-muted'
          }
        >
          {formatNumber(row.formatScore)}
        </span>
      ),
      true,
    ),
    fact('size', 'release.column.size', size, true),
    fact('age', 'release.column.age', age, true),
    fact(
      'seeders',
      'release.column.seeders',
      (row) => (row.seeders === null ? t('common.none') : formatNumber(row.seeders)),
      true,
    ),
    { cell: action, header: t('release.column.action'), id: 'action', role: 'actions' },
  ]

  return (
    <div className="grid gap-3">
      <DataTable
        caption={caption}
        columns={columns}
        data-testid={testId}
        // Eight columns leave a release name a sliver beside the sidebar.
        ledgerBelow="wide"
        onSort={onSort}
        rowDetail={{
          label: (row) => t('release.details.label', { title: row.title }),
          render: (row) => (
            <div className="grid gap-1 text-body-sm text-fg-secondary">
              <p className="break-words text-fg">{row.reason}</p>
              <FactLine>
                {isLedger ? (
                  <>
                    <Fact>{t('release.fact.languages', { languages: languages(row) })}</Fact>
                    <Fact>{t('release.fact.score', { score: row.formatScore })}</Fact>
                  </>
                ) : null}
                {row.matchedFormats.length === 0 ? null : (
                  <Fact>
                    {t('release.fact.formats', { formats: row.matchedFormats.join(', ') })}
                  </Fact>
                )}
                {row.published === null ? null : (
                  <Fact>
                    {t('release.fact.published', {
                      date: formatDateTime(new Date(row.published), {
                        dateStyle: 'medium',
                        timeStyle: 'short',
                      }),
                    })}
                  </Fact>
                )}
              </FactLine>
            </div>
          ),
          tooltip: t('release.details'),
        }}
        rowKey={releaseKey}
        rows={ordered.slice((bounded - 1) * paging.pageSize, bounded * paging.pageSize)}
        sort={sort}
        sortLabels={{
          ascending: t('table.sort.ascending'),
          descending: t('table.sort.descending'),
          none: t('table.sort.none'),
        }}
      />
      <Pager onPage={setPage} page={bounded} pages={pages} />
    </div>
  )
}

/** Unknown values last whichever way round, since no order places them. */
function compare(a: SortValue, b: SortValue, descending: boolean): number {
  if (a === null || b === null) return a === b ? 0 : a === null ? 1 : -1
  const order =
    typeof a === 'string' && typeof b === 'string' ? a.localeCompare(b) : Number(a) - Number(b)
  return descending ? -order : order
}

/** How long ago it was posted, in the one unit a person compares by. */
function ageLabel(
  formatNumber: (value: number, options?: Intl.NumberFormatOptions) => string,
  published: string,
): string {
  const hours = Math.max(0, (Date.now() - Date.parse(published)) / 3_600_000)
  const [value, unit] =
    hours < 1
      ? [hours * 60, 'minute']
      : hours < 48
        ? [hours, 'hour']
        : hours < 24 * 730
          ? [hours / 24, 'day']
          : [hours / 24 / 365, 'year']
  return formatNumber(Math.floor(value), { style: 'unit', unit, unitDisplay: 'short' })
}
