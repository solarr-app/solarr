import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'

import { RSS_INTERVAL_MINUTES, rssSyncQuery, useUpdateRssSync, type RssSync } from '../api/rss-sync'
import {
  SWEEP_BUDGET,
  SWEEP_INTERVAL_HOURS,
  searchSweepQuery,
  useUpdateSearchSweep,
  type SearchSweep,
} from '../api/search-sweep'
import { useI18n, useTranslate } from '../i18n/i18n-context'
import { usePermission } from '../shell/permissions'
import { Button, Checkbox, Panel, TextField } from '../ui'
import { ReadState } from './read-state'
import { Facts, parsedWithin, rangeError, Row } from './settings-form'
import { WriteState } from './write-state'

/**
 * The scheduled search for monitored items that are missing or below cutoff
 * (ADR-0055).
 *
 * The host owns the schedule and the back-off, so this page only sets the
 * three numbers a person chooses and reports what the host says it did and
 * will do. A host started without scheduled tasks never runs a pass on its
 * own; saying so matters more than showing a "next pass" that will not happen.
 *
 * RSS sync (ADR-0057) is the other half of automatic search, so it shares the
 * page: its own section, read and saved on its own.
 */
export function SearchSweepPage() {
  const t = useTranslate()
  const query = useQuery(searchSweepQuery())
  return (
    <Panel description={t('searchSweep.description')} title={t('searchSweep.title')}>
      <div className="grid gap-8">
        <ReadState
          data={query.data}
          error={query.error}
          isPending={query.isPending}
          onRetry={() => void query.refetch()}
          subject={t('searchSweep.pending')}
        >
          {(sweep) => (
            <div className="grid gap-6">
              <SweepForm sweep={sweep} />
              <SweepStatus sweep={sweep} />
            </div>
          )}
        </ReadState>
        <RssSection />
      </div>
    </Panel>
  )
}

function SweepForm({ sweep }: Readonly<{ sweep: SearchSweep }>) {
  const t = useTranslate()
  const save = useUpdateSearchSweep()
  // Changing the schedule is settings.manage; every role reads it.
  const canManage = usePermission('settings.manage')
  const [enabled, setEnabled] = useState(sweep.enabled)
  const [interval, setInterval] = useState(String(sweep.intervalHours))
  const [budget, setBudget] = useState(String(sweep.budget))
  const intervalHours = parsedWithin(interval, SWEEP_INTERVAL_HOURS)
  const items = parsedWithin(budget, SWEEP_BUDGET)
  const intervalError =
    intervalHours === undefined ? rangeError(t, SWEEP_INTERVAL_HOURS) : undefined
  const budgetError = items === undefined ? rangeError(t, SWEEP_BUDGET) : undefined
  const valid = intervalError === undefined && budgetError === undefined
  const changed =
    enabled !== sweep.enabled || intervalHours !== sweep.intervalHours || items !== sweep.budget

  if (!canManage) {
    return (
      <Facts>
        <Row
          label={t('searchSweep.enabled')}
          value={sweep.enabled ? t('settings.on') : t('settings.off')}
        />
        <Row
          label={t('searchSweep.interval')}
          value={t('searchSweep.intervalValue', { hours: String(sweep.intervalHours) })}
        />
        <Row label={t('searchSweep.budget')} value={String(sweep.budget)} />
      </Facts>
    )
  }

  return (
    <form
      className="grid max-w-md gap-4"
      onSubmit={(event) => {
        event.preventDefault()
        // Fields stay focusable while a save is out; Enter again
        // must not send a second one.
        if (save.isPending || !changed || intervalHours === undefined || items === undefined) return
        save.mutate({ budget: items, enabled, intervalHours })
      }}
    >
      <Checkbox
        isDisabled={save.isPending}
        isSelected={enabled}
        label={t('searchSweep.enabled')}
        onChange={setEnabled}
      />
      <TextField
        description={t('searchSweep.interval.description')}
        errorMessage={intervalError}
        inputMode="numeric"
        isInvalid={intervalError !== undefined}
        isReadOnly={save.isPending}
        label={t('searchSweep.interval')}
        onChange={setInterval}
        value={interval}
      />
      <TextField
        description={t('searchSweep.budget.description')}
        errorMessage={budgetError}
        inputMode="numeric"
        isInvalid={budgetError !== undefined}
        isReadOnly={save.isPending}
        label={t('searchSweep.budget')}
        onChange={setBudget}
        value={budget}
      />
      <WriteState
        error={save.error}
        failedTitle={t('searchSweep.save.failed')}
        errorInPlace
        floating
        isPending={save.isPending}
        onDismiss={() => save.reset()}
        outcome={save.isSuccess ? t('searchSweep.saved') : null}
        subject={t('searchSweep.save.subject')}
      />
      <div className="flex">
        <Button
          isDisabled={!valid || !changed}
          isPending={save.isPending}
          type="submit"
          variant="primary"
        >
          {t('searchSweep.save')}
        </Button>
      </div>
    </form>
  )
}

function SweepStatus({ sweep }: Readonly<{ sweep: SearchSweep }>) {
  const t = useTranslate()
  const { formatDateTime } = useI18n()
  const when = (iso: string) => (
    <time className="tabular-nums" dateTime={iso}>
      {formatDateTime(new Date(iso), { dateStyle: 'medium', timeStyle: 'short' })}
    </time>
  )
  return (
    <section aria-labelledby="search-sweep-status" className="grid gap-2">
      <h2 className="text-title" id="search-sweep-status">
        {t('searchSweep.status')}
      </h2>
      {sweep.running ? null : (
        <p className="text-body-sm text-status-attention" role="status">
          {t('searchSweep.notRunning')}
        </p>
      )}
      <Facts>
        <Row
          label={t('searchSweep.lastPass')}
          value={sweep.lastFinished === null ? t('searchSweep.never') : when(sweep.lastFinished)}
        />
        <Row
          label={t('searchSweep.nextPass')}
          value={sweep.nextDue === null ? t('settings.off') : when(sweep.nextDue)}
        />
      </Facts>
      {sweep.lastSummary === '' ? null : <p className="text-body-sm">{sweep.lastSummary}</p>}
    </section>
  )
}

function RssSection() {
  const t = useTranslate()
  const query = useQuery(rssSyncQuery())
  return (
    <section aria-labelledby="rss-sync-title" className="grid gap-4">
      <div className="grid gap-1">
        <h2 className="text-title" id="rss-sync-title">
          {t('rssSync.title')}
        </h2>
        <p className="text-body-sm text-fg-secondary">{t('rssSync.description')}</p>
      </div>
      <ReadState
        data={query.data}
        error={query.error}
        isPending={query.isPending}
        onRetry={() => void query.refetch()}
        subject={t('rssSync.pending')}
      >
        {(sync) => (
          <div className="grid gap-6">
            <RssForm sync={sync} />
            <RssStatus sync={sync} />
          </div>
        )}
      </ReadState>
    </section>
  )
}

function RssForm({ sync }: Readonly<{ sync: RssSync }>) {
  const t = useTranslate()
  const save = useUpdateRssSync()
  const canManage = usePermission('settings.manage')
  const [enabled, setEnabled] = useState(sync.enabled)
  const [interval, setInterval] = useState(String(sync.intervalMinutes))
  const intervalMinutes = parsedWithin(interval, RSS_INTERVAL_MINUTES)
  const changed = enabled !== sync.enabled || intervalMinutes !== sync.intervalMinutes
  const intervalError =
    intervalMinutes === undefined ? rangeError(t, RSS_INTERVAL_MINUTES) : undefined

  if (!canManage) {
    return (
      <Facts>
        <Row
          label={t('rssSync.enabled')}
          value={sync.enabled ? t('settings.on') : t('settings.off')}
        />
        <Row
          label={t('rssSync.interval')}
          value={t('rssSync.intervalValue', { minutes: String(sync.intervalMinutes) })}
        />
      </Facts>
    )
  }

  return (
    <form
      className="grid max-w-md gap-4"
      onSubmit={(event) => {
        event.preventDefault()
        if (save.isPending || !changed || intervalMinutes === undefined) return
        save.mutate({ enabled, intervalMinutes })
      }}
    >
      <Checkbox
        isDisabled={save.isPending}
        isSelected={enabled}
        label={t('rssSync.enabled')}
        onChange={setEnabled}
      />
      <TextField
        description={t('rssSync.interval.description')}
        errorMessage={intervalError}
        inputMode="numeric"
        isInvalid={intervalError !== undefined}
        isReadOnly={save.isPending}
        label={t('rssSync.interval')}
        onChange={setInterval}
        value={interval}
      />
      <WriteState
        error={save.error}
        failedTitle={t('rssSync.save.failed')}
        errorInPlace
        floating
        isPending={save.isPending}
        onDismiss={() => save.reset()}
        outcome={save.isSuccess ? t('rssSync.saved') : null}
        subject={t('rssSync.save.subject')}
      />
      <div className="flex">
        <Button
          isDisabled={!changed || intervalError !== undefined}
          isPending={save.isPending}
          type="submit"
          variant="primary"
        >
          {t('rssSync.save')}
        </Button>
      </div>
    </form>
  )
}

function RssStatus({ sync }: Readonly<{ sync: RssSync }>) {
  const t = useTranslate()
  const { formatDateTime } = useI18n()
  const when = (iso: string) => (
    <time className="tabular-nums" dateTime={iso}>
      {formatDateTime(new Date(iso), { dateStyle: 'medium', timeStyle: 'short' })}
    </time>
  )
  return (
    <div className="grid gap-2">
      {sync.running ? null : (
        <p className="text-body-sm text-status-attention" role="status">
          {t('rssSync.notRunning')}
        </p>
      )}
      <Facts>
        <Row
          label={t('searchSweep.lastPass')}
          value={sync.lastFinished === null ? t('searchSweep.never') : when(sync.lastFinished)}
        />
        <Row
          label={t('searchSweep.nextPass')}
          value={sync.nextDue === null ? t('settings.off') : when(sync.nextDue)}
        />
      </Facts>
      {sync.lastSummary === '' ? null : <p className="text-body-sm">{sync.lastSummary}</p>}
    </div>
  )
}
