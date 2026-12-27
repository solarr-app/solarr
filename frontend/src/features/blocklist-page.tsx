import { useQuery } from '@tanstack/react-query'
import { Link } from '@tanstack/react-router'
import { useRef, useState } from 'react'

import { useUnblockReleases, type UnblockResult } from '../api/mutations'
import { blocklistQuery } from '../api/queries'
import type { BlocklistRow, PageEnvelope } from '../api/reads'
import { useQualityName } from './quality-name'
import { ReadState } from './read-state'
import { ReleaseName } from './release-name'
import { useResponsivePaging } from './responsive-paging'
import { WriteState } from './write-state'
import { useI18n, useTranslate } from '../i18n/i18n-context'
import { usePermission } from '../shell/permissions'
import { librarySearchDefaults, type BlocklistSearch } from '../routing/state'
import {
  Button,
  Checkbox,
  ConfirmAction,
  DataTable,
  EmptyState,
  Fact,
  FactLine,
  Pager,
  Panel,
  RowActions,
  SelectionToolbar,
  useHeldRowFocus,
  type Column,
  type PagerSize,
} from '../ui'

/**
 * Every release a person refused, newest first (ADR-0046).
 *
 * A blocked release is skipped by automatic search, retry and upgrades until
 * it is unblocked here. Each row states what was blocked (the release and its
 * identity), for which title, why and when, so a person can tell a mistaken
 * block from a deliberate one before undoing it.
 */
export type BlocklistPageProps = {
  search: BlocklistSearch
  onSearch: (next: Partial<BlocklistSearch>) => void
}

export function BlocklistPage({ onSearch, search }: BlocklistPageProps) {
  const t = useTranslate()
  const paging = useResponsivePaging(search.page, (page) => onSearch({ page }), 'blocklist')
  const query = useQuery(
    blocklistQuery({ page: paging.page, pageSize: paging.pageSize, target: search.target }),
  )
  const [chosen, setChosen] = useState<ReadonlySet<string>>(new Set())
  const region = useRef<HTMLDivElement>(null)
  const held = useHeldRowFocus(region)

  return (
    <div className="contents" ref={region} {...held}>
      <Panel description={t('blocklist.description')} title={t('blocklist.title')} titleHidden>
        <ReadState
          data={query.data}
          error={query.error}
          isPending={query.isPending}
          onRetry={() => void query.refetch()}
          pending="rows"
          subject={t('blocklist.pending')}
        >
          {(page) => (
            <Rows
              chosen={chosen}
              onChosen={setChosen}
              onPage={(next) => onSearch({ page: next })}
              size={paging.size}
              page={page}
            />
          )}
        </ReadState>
      </Panel>
    </div>
  )
}

type RowsProps = {
  page: PageEnvelope<BlocklistRow>
  onPage: (page: number) => void
  /** The rows-per-page choice, where this list offers one. */
  size?: PagerSize | undefined
  chosen: ReadonlySet<string>
  onChosen: (chosen: ReadonlySet<string>) => void
}

function Rows({ chosen, onChosen, onPage, page, size }: Readonly<RowsProps>) {
  const t = useTranslate()
  const { formatDateTime, formatFileSize } = useI18n()
  const qualityName = useQualityName()
  const unblock = useUnblockReleases()
  // Unblocking is a library write; a role without it reads the list only.
  const canManage = usePermission('library.manage')
  const [result, setResult] = useState<UnblockResult | null>(null)
  // Resolved against the page the host last answered, so an entry unblocked
  // elsewhere leaves the selection instead of being asked for twice.
  const selection = page.items.filter((row) => chosen.has(row.id))
  const wholePage = selection.length === page.items.length

  function run(ids: readonly string[]): void {
    setResult(null)
    unblock.mutate(ids, {
      onSuccess: (answer) => {
        setResult(answer)
        onChosen(new Set())
      },
    })
  }

  return (
    <>
      <WriteState
        error={unblock.error}
        failedTitle={t('blocklist.unblock.failed')}
        floating
        isPending={unblock.isPending}
        onDismiss={() => {
          unblock.reset()
          setResult(null)
        }}
        outcome={
          result === null ? null : (
            <div className="grid gap-1">
              <p className="text-body text-fg">
                {t('blocklist.unblock.outcome', { count: result.removed.length })}
              </p>
              {result.missing.length === 0 ? null : (
                <p className="text-body-sm text-fg-muted">
                  {t('blocklist.unblock.missing', { count: result.missing.length })}
                </p>
              )}
            </div>
          )
        }
        subject={t('blocklist.unblock.subject')}
      />
      {page.items.length === 0 ? (
        <EmptyState title={t('blocklist.empty')} />
      ) : (
        <>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p aria-live="polite" className="tabular-nums text-body-sm text-fg-muted">
              {t('blocklist.total', { count: page.total })}
            </p>
            {canManage ? (
              <Checkbox
                isSelected={wholePage}
                label={t('blocklist.selection.selectAll')}
                onChange={(select) =>
                  onChosen(new Set(select ? page.items.map((row) => row.id) : []))
                }
              />
            ) : null}
          </div>
          {canManage ? (
            <SelectionToolbar active={selection.length > 0} label={t('blocklist.selection.title')}>
              <p aria-live="polite" className="text-body-sm text-fg-muted">
                {t('blocklist.selection.count', { count: selection.length })}
              </p>
              <div className="flex min-w-0 flex-wrap items-center gap-2">
                <Button
                  isDisabled={unblock.isPending}
                  onPress={() => onChosen(new Set())}
                  variant="ghost"
                >
                  {t('blocklist.selection.clear')}
                </Button>
                <ConfirmAction
                  confirmLabel={t('blocklist.unblock')}
                  isPending={unblock.isPending}
                  label={t('blocklist.selection.unblock')}
                  onConfirm={() => run(selection.map((row) => row.id))}
                  question={t('blocklist.selection.question', { count: selection.length })}
                  tone="critical"
                >
                  <ul className="grid max-h-64 list-none gap-0.5 overflow-auto p-0 text-body-sm text-fg-secondary">
                    {selection.map((row) => (
                      <li className="break-all font-mono" key={row.id}>
                        {row.releaseTitle}
                      </li>
                    ))}
                  </ul>
                </ConfirmAction>
              </div>
            </SelectionToolbar>
          ) : null}
          <DataTable
            caption={t('blocklist.caption')}
            columns={(
              [
                {
                  cell: (row: BlocklistRow) => (
                    <Checkbox
                      isSelected={chosen.has(row.id)}
                      label={t('blocklist.selection.select', { release: row.releaseTitle })}
                      labelHidden
                      onChange={(select) => onChosen(toggle(chosen, row.id, select))}
                    />
                  ),
                  header: t('blocklist.column.select'),
                  id: 'select',
                  mobilePriority: 'primary',
                  role: 'selection',
                },
                {
                  cell: (row: BlocklistRow) => (
                    <div className="grid min-w-48 max-w-80 gap-0.5">
                      {row.title === null ? (
                        <span className="text-fg-muted">{t('blocklist.forgotten')}</span>
                      ) : (
                        <Link
                          className="font-medium text-fg underline decoration-transparent hover:decoration-current"
                          params={{ key: row.key, owner: row.owner }}
                          search={librarySearchDefaults}
                          to="/library/$owner/$key"
                        >
                          {row.title}
                        </Link>
                      )}
                      <span className="font-mono text-body-sm text-fg-secondary">
                        <ReleaseName>{row.releaseTitle}</ReleaseName>
                      </span>
                      {row.itemSummary === '' ? null : (
                        <span className="text-body-sm text-fg-muted">{row.itemSummary}</span>
                      )}
                    </div>
                  ),
                  header: t('blocklist.column.release'),
                  id: 'release',
                  mobilePriority: 'primary',
                },
                {
                  cell: (row: BlocklistRow) => (
                    // One fact line, quality first as in the Downloads row, rather
                    // than four unlabelled lines whose meaning had to be guessed.
                    <FactLine className="min-w-40 max-w-64">
                      {row.quality === null ? null : <Fact>{qualityName(row.quality)}</Fact>}
                      <Fact>{row.protocol}</Fact>
                      {row.indexerName === null ? null : (
                        <Fact className="[overflow-wrap:anywhere]">{row.indexerName}</Fact>
                      )}
                      {row.size === null ? null : (
                        <Fact className="font-mono">{formatFileSize(row.size)}</Fact>
                      )}
                    </FactLine>
                  ),
                  header: t('blocklist.column.identity'),
                  id: 'identity',
                },
                {
                  cell: (row: BlocklistRow) => <span className="wrap-anywhere">{row.reason}</span>,
                  header: t('blocklist.column.reason'),
                  id: 'reason',
                  mobilePriority: 'primary',
                },
                {
                  cell: (row: BlocklistRow) => (
                    <time
                      className="text-body-sm whitespace-nowrap tabular-nums"
                      dateTime={row.created}
                    >
                      {formatDateTime(new Date(row.created), {
                        dateStyle: 'medium',
                        timeStyle: 'short',
                      })}
                    </time>
                  ),
                  header: t('blocklist.column.date'),
                  id: 'date',
                },
                {
                  cell: (row: BlocklistRow) => (
                    <RowActions>
                      <ConfirmAction
                        confirmLabel={t('blocklist.unblock')}
                        isPending={unblock.isPending}
                        label={t('blocklist.unblock')}
                        onConfirm={() => run([row.id])}
                        question={t('blocklist.unblock.question', { release: row.releaseTitle })}
                        tone="critical"
                        triggerLabel={t('blocklist.unblock.label', { release: row.releaseTitle })}
                      />
                    </RowActions>
                  ),
                  header: t('blocklist.column.actions'),
                  id: 'actions',
                  mobilePriority: 'primary',
                  role: 'actions',
                },
              ] satisfies readonly Column<BlocklistRow>[]
            ).filter((column) => canManage || (column.id !== 'select' && column.id !== 'actions'))}
            data-testid="blocklist-rows"
            isRowSelected={(row: BlocklistRow) => chosen.has(row.id)}
            rowKey={(row) => row.id}
            rows={page.items}
          />
          <Pager
            onPage={onPage}
            page={page.page}
            pages={page.pages}
            size={size}
            total={page.total}
          />
        </>
      )}
    </>
  )
}

/** The selection with one id added or taken out, as a new set. */
function toggle(chosen: ReadonlySet<string>, id: string, select: boolean): ReadonlySet<string> {
  const next = new Set(chosen)
  if (select) next.add(id)
  else next.delete(id)
  return next
}
