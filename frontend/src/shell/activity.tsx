import { useQuery } from '@tanstack/react-query'
import { Link, useLocation } from '@tanstack/react-router'
import { useCallback, useEffect, useRef, useState } from 'react'

import {
  ACTIVITY_POLL_MS,
  useActivity,
  type ActivityEvent,
  type ActivityKind,
} from '../api/activity'
import type { LiveStatus } from '../api/live'
import { activeSearchesQuery, queueQuery, type MutableNotice } from '../api/queries'
import { importWaits, type QueueRow, type SearchOperation } from '../api/reads'
import type { MessageKey } from '../i18n/catalog'
import { translateRich, useTranslate, type Translate } from '../i18n/i18n-context'
import { acquisitionSearchDefaults, librarySearchDefaults } from '../routing/state'
import { Button, Icon, PopoverButton, ToastCard, ToastStack, type IconName } from '../ui'

/**
 * Events that arrive within this window become one toast per title and kind:
 * a season pack imports episode by episode, and five toasts for one action
 * are five interruptions where one would do.
 */
export const ACTIVITY_BATCH_MS = 1500

/** At most this many toasts show at once; the oldest passing one gives way. */
export const MAX_ACTIVITY_TOASTS = 4

/**
 * Past this many failure toasts they become one: a broken download client can
 * fail a dozen downloads at once, and a dozen persistent toasts would cover
 * the page. The summary leads to Downloads filtered to failures.
 */
export const MAX_FAILURE_TOASTS = 3

const FAILURE_SUMMARY = 'failure-summary'

type ToastKind = Exclude<ActivityKind, 'searching'>

/** One toast: every event of one kind for one title that arrived together. */
export type ActivityBatch = {
  id: string
  kind: ToastKind
  title: string
  target: { owner: string; key: string } | null
  /** Each event's own subject ("Show S01E02"), in arrival order. */
  subjects: readonly string[]
  /** Several titles' failures collapsed into one toast. */
  summary?: boolean
  /** False for a download removed since: there is nothing to link to. */
  named: boolean
}

/** How one event is named: its title, and with its items, its subject. */
export type Describe = (event: Pick<ActivityEvent, 'title' | 'itemSummary'>) => {
  title: string
  subject: string
}

function useDescribe(): Describe {
  const t = useTranslate()
  return useCallback(
    (event) => {
      // A download removed from the queue since has no name left.
      const title = event.title === '' ? t('activity.removedDownload') : event.title
      const subject = event.itemSummary === '' ? title : `${title} ${event.itemSummary}`
      return { subject, title }
    },
    [t],
  )
}

/**
 * Group fresh events into toasts. A search is never a toast: what is running
 * is the indicator's to show, and routine RSS and sweep searches would
 * otherwise interrupt all day. Muted kinds are dropped; a failure cannot be
 * muted, because it is the one notice that needs a person.
 */
export function batchActivity(
  events: readonly ActivityEvent[],
  muted: readonly MutableNotice[],
  describe: Describe,
): ActivityBatch[] {
  const batches = new Map<string, ActivityBatch>()
  for (const event of events) {
    if (event.kind === 'searching') continue
    if (event.kind !== 'failed' && muted.includes(event.kind)) continue
    const who =
      event.target === null ? `title:${event.title}` : `${event.target.owner}/${event.target.key}`
    const key = `${event.kind} ${who}`
    const batch = batches.get(key)
    const { subject, title } = describe(event)
    if (batch === undefined) {
      batches.set(key, {
        id: event.id,
        kind: event.kind,
        named: event.title !== '',
        subjects: [subject],
        target: event.target,
        title,
      })
    } else {
      batches.set(key, { ...batch, subjects: [...batch.subjects, subject] })
    }
  }
  return [...batches.values()]
}

/**
 * Keep the newest toasts. A failure is never pushed out by routine news, but
 * past {@link MAX_FAILURE_TOASTS} failures (or once a summary stands) every
 * failure joins one summary toast.
 */
function capped(toasts: readonly ActivityBatch[]): ActivityBatch[] {
  const failures = toasts.filter((toast) => toast.kind === 'failed')
  const summarised =
    failures.length > MAX_FAILURE_TOASTS ||
    (failures.length > 1 && failures.some((toast) => toast.summary === true))
  const kept = summarised
    ? [
        ...toasts.filter((toast) => toast.kind !== 'failed'),
        {
          id: FAILURE_SUMMARY,
          kind: 'failed' as const,
          named: false,
          subjects: failures.flatMap((toast) => toast.subjects),
          summary: true,
          target: null,
          title: '',
        },
      ]
    : [...toasts]
  while (kept.length > MAX_ACTIVITY_TOASTS) {
    const routine = kept.findIndex((toast) => toast.kind !== 'failed')
    if (routine === -1) break
    kept.splice(routine, 1)
  }
  return kept
}

/**
 * Where routine toasts would repeat the page: Downloads shows grabs and
 * imports as its rows move, and its own row notices already report what the
 * reader just did there. Failures still toast everywhere.
 */
export const ROUTINE_QUIET_PATHS: readonly string[] = ['/queue']

function useActivityToasts(muted: readonly MutableNotice[], quiet: boolean, describe: Describe) {
  const [toasts, setToasts] = useState<readonly ActivityBatch[]>([])
  const buffer = useRef<ActivityEvent[]>([])
  const timer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined)
  const mutedNow = useRef(muted)
  const quietNow = useRef(quiet)
  const describeNow = useRef(describe)
  useEffect(() => {
    mutedNow.current = muted
    quietNow.current = quiet
    describeNow.current = describe
  }, [muted, quiet, describe])
  useEffect(() => () => clearTimeout(timer.current), [])
  const push = useCallback((events: readonly ActivityEvent[]) => {
    buffer.current.push(...events)
    timer.current ??= setTimeout(() => {
      timer.current = undefined
      const batches = batchActivity(
        buffer.current,
        quietNow.current ? ['grabbed', 'imported'] : mutedNow.current,
        describeNow.current,
      )
      buffer.current = []
      if (batches.length > 0) setToasts((current) => capped([...current, ...batches]))
    }, ACTIVITY_BATCH_MS)
  }, [])
  const dismiss = useCallback(
    (id: string) => setToasts((current) => current.filter((toast) => toast.id !== id)),
    [],
  )
  const dismissAll = useCallback(() => setToasts([]), [])
  return { dismiss, dismissAll, push, toasts }
}

const toastMessage: Readonly<Record<ToastKind, { one: MessageKey; many: MessageKey }>> = {
  failed: { many: 'activity.toast.failedMany', one: 'activity.toast.failed' },
  grabbed: { many: 'activity.toast.grabbedMany', one: 'activity.toast.grabbed' },
  imported: { many: 'activity.toast.importedMany', one: 'activity.toast.imported' },
}

const linkClass = 'text-body-sm text-accent underline'

function ActivityToast({
  batch,
  onDismiss,
}: Readonly<{ batch: ActivityBatch; onDismiss: (id: string) => void }>) {
  const t = useTranslate()
  const count = batch.subjects.length
  const keys = toastMessage[batch.kind]
  const message = batch.summary
    ? t('activity.toast.failedSummary', { count })
    : count === 1
      ? t(keys.one, { subject: batch.subjects[0] ?? batch.title })
      : t(keys.many, { count, title: batch.title })
  const dismiss = useCallback(() => onDismiss(batch.id), [batch.id, onDismiss])
  // An import is seen on its title; a grab or a failure where downloads are.
  // A download removed since has neither, so nothing is linked.
  const action = batch.summary ? (
    <Link
      className={linkClass}
      search={{ ...acquisitionSearchDefaults, state: 'failed' }}
      to="/queue"
    >
      {t('activity.openFailed')}
    </Link>
  ) : !batch.named ? undefined : batch.kind === 'imported' && batch.target !== null ? (
    <Link
      className={linkClass}
      params={batch.target}
      search={librarySearchDefaults}
      to="/library/$owner/$key"
    >
      {t('activity.openTitle', { title: batch.title })}
    </Link>
  ) : (
    <Link
      className={linkClass}
      search={{
        ...acquisitionSearchDefaults,
        // Downloads' default view leaves out failures tried again since; a failure's link
        // asks for failures so it never lands empty.
        state: batch.kind === 'failed' ? 'failed' : undefined,
        target: batch.target === null ? undefined : `${batch.target.owner}/${batch.target.key}`,
      }}
      to="/queue"
    >
      {t(count === 1 ? 'activity.openDownload' : 'activity.openDownloads')}
    </Link>
  )
  // What failed and where to look, never why: a failure's reason is the
  // host's own text (every unavailable indexer, timestamps, a client's error)
  // and made each toast a paragraph. It stays on the Downloads row the toast
  // links to, and in History.
  return (
    <ToastCard
      action={action}
      message={message}
      onDismiss={dismiss}
      persistent={batch.kind === 'failed'}
      tone={batch.kind === 'failed' ? 'critical' : 'neutral'}
    />
  )
}

function TitleLink({
  onNavigate,
  target,
  text,
}: Readonly<{
  onNavigate: () => void
  target: { owner: string; key: string } | null
  text: string
}>) {
  if (target === null) return <span className="min-w-0 break-words text-fg">{text}</span>
  return (
    <Link
      className="min-w-0 break-words font-medium text-fg underline decoration-transparent hover:decoration-current"
      onClick={onNavigate}
      params={target}
      search={librarySearchDefaults}
      to="/library/$owner/$key"
    >
      {text}
    </Link>
  )
}

function InProgress({
  icon,
  message,
  onNavigate,
  subject,
}: Readonly<{
  icon: IconName
  message: MessageKey
  onNavigate: () => void
  subject: InProgressSubject
}>) {
  const t = useTranslate()
  const describe = useDescribe()
  return (
    <li className="flex min-w-0 items-center gap-2 text-body">
      <Icon className="size-4 shrink-0 text-accent motion-safe:animate-pulse" name={icon} />
      <span className="min-w-0">
        {translateRich(t, message, {
          subject: (
            <TitleLink
              onNavigate={onNavigate}
              target={subject.target}
              text={describe(subject).subject}
            />
          ),
        })}
      </span>
    </li>
  )
}

/** The panel lists at most this many downloads; Downloads has the rest. */
const DOWNLOADS_SHOWN = 10

/** One search or download in progress, named like an activity event. */
type InProgressSubject = {
  id: string
  target: { owner: string; key: string }
  title: string
  itemSummary: string
}

function fromSearch(operation: SearchOperation): InProgressSubject {
  return {
    id: operation.id,
    itemSummary: operation.itemSummary,
    target: { key: operation.key, owner: operation.owner },
    title: operation.title ?? operation.target,
  }
}

function fromDownload(row: QueueRow): InProgressSubject & { waits: boolean } {
  return {
    waits: importWaits(row),
    id: row.id,
    itemSummary: row.itemSummary,
    target: { key: row.key, owner: row.owner },
    title: row.title ?? row.releaseTitle ?? row.target,
  }
}

/**
 * Searches and downloads still in progress, from the reads their own pages
 * use. The change feed refreshes both; they are polled only when it is not live.
 */
function useInProgress(live: LiveStatus) {
  const refetchInterval = live === 'live' ? false : ACTIVITY_POLL_MS
  const searches = useQuery({ ...activeSearchesQuery(), refetchInterval })
  const downloads = useQuery({
    ...queueQuery({ current: true, pageSize: DOWNLOADS_SHOWN, states: ['grabbed'] }),
    refetchInterval,
  })
  return {
    downloads: downloads.data?.items.map(fromDownload) ?? [],
    loaded: searches.data !== undefined,
    searches: searches.data?.map(fromSearch) ?? [],
    total: (searches.data?.length ?? 0) + (downloads.data?.total ?? 0),
  }
}

function ActivityPanel({
  close,
  downloads,
  searches,
}: Readonly<{
  close: () => void
  downloads: readonly (InProgressSubject & { waits: boolean })[]
  searches: readonly InProgressSubject[]
}>) {
  const t = useTranslate()
  return (
    <>
      <section aria-labelledby="activity-running" className="grid gap-2">
        <h3 className="text-label text-fg-muted" id="activity-running">
          {t('activity.running.title')}
        </h3>
        {searches.length + downloads.length === 0 ? (
          <p className="text-body-sm text-fg-muted">{t('activity.running.none')}</p>
        ) : (
          <ul className="grid gap-1.5">
            {searches.map((search) => (
              <InProgress
                icon="search"
                key={`search-${search.id}`}
                message="activity.running.searching"
                onNavigate={close}
                subject={search}
              />
            ))}
            {downloads.map((download) => (
              <InProgress
                icon="import"
                key={`download-${download.id}`}
                message={
                  download.waits ? 'activity.running.importWaiting' : 'activity.running.downloading'
                }
                onNavigate={close}
                subject={download}
              />
            ))}
          </ul>
        )}
      </section>
      <div className="flex flex-wrap gap-x-4 gap-y-1 border-t border-border pt-2">
        <Link className={linkClass} onClick={close} search={acquisitionSearchDefaults} to="/queue">
          {t('activity.openDownloads')}
        </Link>
        <Link
          className={linkClass}
          onClick={close}
          search={acquisitionSearchDefaults}
          to="/history"
        >
          {t('activity.openHistory')}
        </Link>
      </div>
    </>
  )
}

function indicatorLabel(t: Translate, running: number): string {
  return running === 0
    ? t('activity.indicator')
    : t('activity.indicator.running', { count: running })
}

/**
 * The top bar's activity: what is in progress now, and toasts for
 * what happens while a person is elsewhere.
 * Mounted once by the root shell for a signed-in reader.
 */
export function ActivityCenter({
  live,
  muted,
}: Readonly<{ live: LiveStatus; muted: readonly MutableNotice[] }>) {
  const t = useTranslate()
  const { pathname } = useLocation()
  const describe = useDescribe()
  const { dismiss, dismissAll, push, toasts } = useActivityToasts(
    muted,
    ROUTINE_QUIET_PATHS.includes(pathname),
    describe,
  )
  useActivity({ enabled: true, live, onFresh: push })
  const { downloads, loaded, searches, total } = useInProgress(live)
  // Searches and downloads alike: everything still in progress.
  const running = total
  return (
    <>
      {!loaded ? null : (
        <PopoverButton
          label={indicatorLabel(t, running)}
          title={t('activity.title')}
          tooltip={indicatorLabel(t, running)}
          trigger={
            <>
              <Icon
                className={[
                  'size-5 shrink-0',
                  running === 0 ? '' : 'text-accent motion-safe:animate-pulse',
                ]
                  .join(' ')
                  .trimEnd()}
                name="pulse"
              />
              {running === 0 ? null : (
                <span aria-hidden="true" className="text-label tabular-nums text-fg">
                  {running}
                </span>
              )}
            </>
          }
        >
          {(close) => <ActivityPanel close={close} downloads={downloads} searches={searches} />}
        </PopoverButton>
      )}
      {toasts.length === 0 ? null : (
        <ToastStack>
          {toasts.length > 1 ? (
            <div className="flex justify-end">
              <Button onPress={dismissAll} variant="secondary">
                {t('activity.dismissAll')}
              </Button>
            </div>
          ) : null}
          {toasts.map((batch) => (
            <ActivityToast batch={batch} key={batch.id} onDismiss={dismiss} />
          ))}
        </ToastStack>
      )}
    </>
  )
}
