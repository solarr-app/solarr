import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useRef, useState } from 'react'

import {
  libraryRemovalsQuery,
  refreshAfterRemoval,
  startedRemovalsQuery,
  type LibraryRemoval,
  type RemovalTitle,
} from '../api/removals'
import { useTranslate, type Translate } from '../i18n/i18n-context'
import { IndeterminateBar, ToastCard, ToastStack } from '../ui'

/** One removal this tab follows, and whether the host stopped knowing it. */
type Followed = { removal: LibraryRemoval; stopped: boolean }

/**
 * The library removals under way, on whatever page the reader went to.
 *
 * A removal is followed from the moment it is seen running or was started
 * here, until its outcome is dismissed or passes. One that had already finished
 * when the page opened is not news. One the host no longer lists was ended by a
 * restart: the host keeps them in memory (ADR-0088).
 */
export function RemovalNotices() {
  const queryClient = useQueryClient()
  const { data, dataUpdatedAt } = useQuery(libraryRemovalsQuery())
  const started = useQuery(startedRemovalsQuery()).data
  const followed = useRef(new Map<string, Followed>())
  const dismissed = useRef(new Set<string>())
  const [shown, setShown] = useState<readonly Followed[]>([])

  useEffect(() => {
    if (data === undefined) return
    const known = followed.current
    const listed = new Map(data.map((removal) => [removal.id, removal]))
    const follow = [...started, ...data.filter((removal) => removal.running)]
    for (const removal of follow)
      if (!known.has(removal.id) && !dismissed.current.has(removal.id))
        known.set(removal.id, { removal, stopped: false })
    for (const [id, { removal, stopped }] of known) {
      if (!removal.running || stopped) continue
      const latest = listed.get(id)
      const next = { removal: latest ?? removal, stopped: latest === undefined }
      known.set(id, next)
      if (next.stopped || !next.removal.running) refreshAfterRemoval(queryClient, next.removal)
    }
    setShown(inHostOrder(known))
  }, [data, dataUpdatedAt, queryClient, started])

  if (shown.length === 0) return null
  const dismiss = (id: string) => {
    dismissed.current.add(id)
    followed.current.delete(id)
    setShown(inHostOrder(followed.current))
  }
  const first = shown.find((one) => one.removal.running && !one.stopped)
  return (
    <ToastStack>
      {shown.map((one) =>
        one.removal.running && !one.stopped ? (
          <Progress key={one.removal.id} removal={one.removal} waiting={one !== first} />
        ) : (
          <Outcome
            key={one.removal.id}
            onDismiss={() => dismiss(one.removal.id)}
            removal={one.removal}
            stopped={one.stopped}
          />
        ),
      )}
    </ToastStack>
  )
}

/**
 * In the order the host takes them, of which only the first is being worked on:
 * one started here is known before those another tab started earlier.
 */
function inHostOrder(followed: ReadonlyMap<string, Followed>): readonly Followed[] {
  return [...followed.values()].sort((a, b) => a.removal.created.localeCompare(b.removal.created))
}

function name(t: Translate, title: RemovalTitle | undefined): string {
  return title === undefined || title.title === '' ? t('queue.unknownTitle') : title.title
}

function Progress({ removal, waiting }: Readonly<{ removal: LibraryRemoval; waiting: boolean }>) {
  const t = useTranslate()
  const { titles } = removal
  const only = titles.length === 1
  const current = titles.find((title) => title.state === 'removing')
  const over = titles.filter((title) => title.state === 'removed' || title.state === 'failed')
  const heading = waiting
    ? only
      ? t('removals.waiting.one', { title: name(t, titles[0]) })
      : t('removals.waiting', { count: titles.length })
    : only
      ? t('removals.running.one', { title: name(t, titles[0]) })
      : t('removals.running', {
          current: Math.min(over.length + 1, titles.length),
          total: titles.length,
        })
  const counts = { done: current?.filesDone ?? 0, total: current?.filesTotal ?? 0 }
  return (
    <div className="grid gap-2 rounded-sm border border-border-strong bg-surface-raised p-3 text-fg shadow-raised">
      <p className="text-body break-words" role="status">
        {heading}
      </p>
      {/* Outside the live region: read when asked for, not announced every second. */}
      {current === undefined || current.filesTotal < 2 ? null : (
        <p className="text-body-sm break-words tabular-nums text-fg-secondary">
          {only
            ? t('removals.files', counts)
            : t('removals.files.of', { ...counts, title: name(t, current) })}
        </p>
      )}
      <IndeterminateBar />
    </div>
  )
}

function Outcome({
  onDismiss,
  removal,
  stopped,
}: Readonly<{ removal: LibraryRemoval; stopped: boolean; onDismiss: () => void }>) {
  const t = useTranslate()
  const { titles } = removal
  if (stopped)
    return (
      <ToastCard message={t('removals.stopped')} onDismiss={onDismiss} persistent tone="critical" />
    )
  const only = titles.length === 1
  const failed = titles.filter((title) => title.state === 'failed')
  return (
    <ToastCard
      message={
        <div className="grid gap-1">
          <p>
            {only
              ? t(failed.length === 0 ? 'removals.removed.one' : 'removals.failed.one', {
                  title: name(t, titles[0]),
                })
              : t('library.selection.remove.outcome', {
                  removed: removal.removed,
                  total: titles.length,
                })}
          </p>
          {failed.map((title) => (
            <div className="grid gap-0.5 text-body-sm text-status-critical" key={title.target}>
              <p>
                {only
                  ? title.error
                  : t('library.selection.outcome.failed', {
                      error: title.error ?? '',
                      title: name(t, title),
                    })}
              </p>
              {title.failedFiles.map((file) => (
                <p key={file.item}>
                  {t('target.remove.file.failed', { error: file.error ?? '', path: file.path })}
                </p>
              ))}
            </div>
          ))}
        </div>
      }
      onDismiss={onDismiss}
      persistent={failed.length > 0}
      tone={failed.length > 0 ? 'critical' : 'neutral'}
    />
  )
}
