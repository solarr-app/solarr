import { useQuery } from '@tanstack/react-query'
import { Link } from '@tanstack/react-router'
import { useState, type ReactNode } from 'react'

import { downloadQuery } from '../api/queries'
import type { QueueRow, RejectionCategory } from '../api/reads'
import { useI18n, useTranslate, type Translate } from '../i18n/i18n-context'
import { Button, Icon, ModalDialog } from '../ui'
import { queueSubject } from './queue-actions'

/** Items a list shows before "Show all": a torrent lists hundreds of trackers or files. */
const LIST_SHOWN = 5

/** The order refusals are listed in when counts tie: the gates' own order. */
const categoryOrder: readonly RejectionCategory[] = [
  'mismatch',
  'quality',
  'language',
  'format_score',
  'not_upgrade',
  'size',
  'seeders',
  'blocklisted',
  'downloading',
  'other',
]

/** Where a person changes what refused releases of a category. */
const remedies: Partial<Record<RejectionCategory, 'profiles' | 'sizes' | 'blocklist'>> = {
  blocklisted: 'blocklist',
  format_score: 'profiles',
  language: 'profiles',
  not_upgrade: 'profiles',
  quality: 'profiles',
  size: 'sizes',
}

/** Refusal categories, most common first, each with its count. */
function rejectionGroups(row: QueueRow): [RejectionCategory, number][] {
  const counts = new Map<RejectionCategory, number>()
  for (const rejection of row.rejections) {
    counts.set(rejection.category, (counts.get(rejection.category) ?? 0) + 1)
  }
  return [...counts].sort(
    ([a, left], [b, right]) => right - left || categoryOrder.indexOf(a) - categoryOrder.indexOf(b),
  )
}

function rejectionSummary(t: Translate, row: QueueRow): string {
  return rejectionGroups(row)
    .map(([category, count]) => t(`queue.rejections.category.${category}`, { count }))
    .join(' · ')
}

/**
 * Why a failed acquisition grabbed nothing, as one line counted by reason: "38 not an
   upgrade · 4 blocklisted". The host states which gate
 * refused each release (`category`), so the count never reads the English
 * reasons. Every release and the setting behind them are in the row's
 * details dialog.
 */
export function RejectionSummary({ row }: Readonly<{ row: QueueRow }>) {
  const t = useTranslate()
  if (row.rejections.length === 0) return null
  return (
    <span
      className="text-body-sm text-fg-secondary"
      data-testid={`queue-rejection-summary-${row.id}`}
    >
      {rejectionSummary(t, row)}
    </span>
  )
}

/**
 * The row's details button and dialog.
 *
 * A row states what is scanned between rows; everything else, a live
 * transfer's client facts and a failed search's refused releases, sits behind
 * one icon in the Detail cell. Opened inline, a season pack's files or a
 * search's refusals made one row taller than the screen.
 */
export function DownloadDetails({ row }: Readonly<{ row: QueueRow }>) {
  const t = useTranslate()
  const [open, setOpen] = useState(false)
  const live = row.state === 'grabbed'
  if (!live && row.rejections.length === 0) return null
  const subject = queueSubject(t, row)
  return (
    <>
      <Button
        aria-label={t('download.info', { title: subject })}
        onPress={() => setOpen(true)}
        shape="icon"
        variant="ghost"
      >
        <Icon name="info" />
      </Button>
      <ModalDialog
        description={subject}
        isOpen={open}
        onOpenChange={setOpen}
        size="lg"
        title={t('download.info.title')}
      >
        <div className="grid gap-5">
          {/* Mounted only while open: the detailed read asks the client for
              every file and tracker, so it never polls behind a closed dialog. */}
          {live && open ? <TransferFacts row={row} /> : null}
          {row.rejections.length > 0 ? <RefusedReleases row={row} /> : null}
        </div>
      </ModalDialog>
    </>
  )
}

function TransferFacts({ row }: Readonly<{ row: QueueRow }>) {
  const { t, formatFileSize, formatNumber } = useI18n()
  // Dropped once the dialog closes, so opening it again never shows a reading
  // from minutes ago while the new one is on its way.
  const query = useQuery({ ...downloadQuery(row.id, true), gcTime: 0 })
  const heading = <h3 className="text-title text-fg">{t('download.info.transfer')}</h3>
  if (query.isPending) {
    return (
      <section className="grid gap-2">
        {heading}
        <span className="text-fg-muted">{t('download.loading')}</span>
      </section>
    )
  }
  if (query.isError || !query.data?.available) {
    return (
      <section className="grid gap-2">
        {heading}
        <span className="text-status-attention">{t('download.unavailable')}</span>
      </section>
    )
  }
  const { message, telemetry } = query.data
  const unknown = t('download.unknown')
  const speed = (value: number | null | undefined) =>
    value == null ? unknown : t('download.rate', { size: formatFileSize(value) })
  const number = (value: number | null | undefined) =>
    value == null ? unknown : formatNumber(value, { maximumFractionDigits: 2 })
  return (
    <section className="grid gap-2">
      {heading}
      <dl className="grid min-w-0 gap-x-4 gap-y-1 break-words sm:grid-cols-[max-content_minmax(0,1fr)]">
        <dt className="text-fg-muted">{t('download.name')}</dt>
        <dd>{telemetry?.name ?? unknown}</dd>
        <dt className="text-fg-muted">{t('download.clientState')}</dt>
        <dd>{message || unknown}</dd>
        <dt className="text-fg-muted">{t('download.upload')}</dt>
        <dd>{speed(telemetry?.upload_speed)}</dd>
        <dt className="text-fg-muted">{t('download.seedsPeers')}</dt>
        <dd>
          {t('download.pair', {
            seeds: number(telemetry?.seeds),
            peers: number(telemetry?.peers),
          })}
        </dd>
        <dt className="text-fg-muted">{t('download.ratio')}</dt>
        <dd>{number(telemetry?.ratio)}</dd>
        <dt className="text-fg-muted">{t('download.trackers')}</dt>
        <dd>
          {/* Hosts, not announce URLs, so a tracker listed per tier or per
              protocol is one chip; chips wrap so a dozen read on two lines. */}
          <ShortList
            empty={unknown}
            inline
            items={[...new Set(telemetry?.tracker_hosts ?? [])].sort()}
            limit={8}
            render={(host) => (
              <span className="rounded-sm bg-surface-sunken px-1.5 font-mono text-body-sm break-all">
                {host}
              </span>
            )}
            testId={`download-trackers-${row.id}`}
          />
        </dd>
        <dt className="text-fg-muted">{t('download.files')}</dt>
        <dd>
          <FileList
            empty={unknown}
            names={telemetry?.file_names ?? []}
            testId={`download-files-${row.id}`}
          />
        </dd>
      </dl>
    </section>
  )
}

function RefusedReleases({ row }: Readonly<{ row: QueueRow }>) {
  const t = useTranslate()
  const remedy = rejectionGroups(row)
    .map(([category]) => remedies[category])
    .find((next) => next !== undefined)
  return (
    <section className="grid gap-2">
      <h3 className="text-title text-fg">{t('queue.rejections.title')}</h3>
      {remedy === 'profiles' ? (
        <Link className="text-body-sm text-accent underline" to="/settings/profiles">
          {t('queue.rejections.profiles')}
        </Link>
      ) : remedy === 'sizes' ? (
        <Link className="text-body-sm text-accent underline" to="/settings/quality-sizes">
          {t('queue.rejections.sizes')}
        </Link>
      ) : remedy === 'blocklist' ? (
        <Link
          className="text-body-sm text-accent underline"
          search={{ page: 1, target: row.target }}
          to="/blocklist"
        >
          {t('queue.rejections.blocklist')}
        </Link>
      ) : null}
      {/* One entry per reason, most common first: forty releases refused
          for the same cutoff state it once, with the releases under it. */}
      <ul className="grid list-none gap-3 p-0" data-testid={`queue-rejections-${row.id}`}>
        {reasonGroups(row).map(({ reason, titles }) => (
          <li className="grid gap-1" key={reason}>
            <p className="text-body-sm text-fg">
              <span className="me-1.5 font-mono tabular-nums text-fg-secondary">
                {t('queue.rejections.times', { count: titles.length })}
              </span>
              {reason}
            </p>
            <ShortList
              empty={null}
              items={titles}
              render={(title) => (
                <span className="min-w-0 break-all font-mono text-body-sm text-fg-muted">
                  {title}
                </span>
              )}
            />
          </li>
        ))}
      </ul>
    </section>
  )
}

type ShortListProps<T> = {
  items: readonly T[]
  render: (item: T) => ReactNode
  /** What an empty list says; null says nothing. */
  empty: ReactNode
  /** Items shown before "Show all". */
  limit?: number
  /** Items wrap on a line, as chips, instead of one per line. */
  inline?: boolean
  testId?: string
}

/**
 * A list that shows its first few items and expands to all of them in place.
 * The same item can repeat (a release refused twice), so an item's place in
 * the host's list is its identity.
 */
function ShortList<T>({
  empty,
  inline = false,
  items,
  limit = LIST_SHOWN,
  render,
  testId,
}: ShortListProps<T>) {
  const t = useTranslate()
  const [all, setAll] = useState(false)
  if (items.length === 0) return empty
  const shown = all ? items : items.slice(0, limit)
  return (
    <div className="grid gap-1">
      <ul
        className={inline ? 'flex list-none flex-wrap gap-1 p-0' : 'grid list-none gap-0.5 p-0'}
        data-testid={testId}
      >
        {shown.map((item, index) => (
          <li className="min-w-0" key={index}>
            {render(item)}
          </li>
        ))}
      </ul>
      {items.length > limit ? (
        <Button className="-ms-3 justify-self-start" onPress={() => setAll(!all)} variant="ghost">
          {all ? t('list.fewer') : t('list.all', { count: items.length })}
        </Button>
      ) : null}
    </div>
  )
}

/**
 * A torrent's files: a season pack's names all start with the same folder,
 * so it is stated once and each line is what tells the files apart.
 */
function FileList({
  empty,
  names,
  testId,
}: Readonly<{ empty: ReactNode; names: readonly string[]; testId: string }>) {
  const t = useTranslate()
  const folder = sharedFolder(names)
  return (
    <div className="grid gap-1">
      {folder === '' ? null : (
        <p className="font-mono text-body-sm break-all text-fg-secondary">
          {t('download.files.in', { folder })}
        </p>
      )}
      <ShortList
        empty={empty}
        items={names.map((name) => name.slice(folder.length))}
        render={(name) => <span className="font-mono text-body-sm break-all">{name}</span>}
        testId={testId}
      />
    </div>
  )
}

/** The folder every name sits in, with its trailing slash, or '' when there is none. */
export function sharedFolder(names: readonly string[]): string {
  if (names.length < 2) return ''
  const parts = names.map((name) => name.split('/').slice(0, -1))
  const shared: string[] = []
  for (const [index, part] of (parts[0] ?? []).entries()) {
    if (parts.some((other) => other[index] !== part)) break
    shared.push(part)
  }
  return shared.length === 0 ? '' : `${shared.join('/')}/`
}

/** Refused releases grouped by the host's reason, most common first. */
function reasonGroups(row: QueueRow): { reason: string; titles: string[] }[] {
  const groups = new Map<string, string[]>()
  for (const rejection of row.rejections) {
    const titles = groups.get(rejection.reason) ?? []
    titles.push(rejection.title)
    groups.set(rejection.reason, titles)
  }
  return [...groups]
    .map(([reason, titles]) => ({ reason, titles }))
    .sort((a, b) => b.titles.length - a.titles.length)
}
