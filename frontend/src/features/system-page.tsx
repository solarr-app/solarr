import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Link } from '@tanstack/react-router'
import { Fragment, useEffect, useRef, type ReactNode } from 'react'

import {
  diagnosticEntriesQuery,
  ENTRY_REFRESH_INTERVAL,
  entryLevels,
  healthReportQuery,
  hostStatusQuery,
  logFileUrl,
  logLevels,
  logSettingsQuery,
  needsAttention,
  useRunHealthChecks,
  useUpdateLogLevel,
  type DiagnosticEntry,
  type DiagnosticEntryPage,
  type DiskSpace,
  type EntryLevel,
  type HealthCategory,
  type HealthCheck,
  type HealthReport,
  type LogFile,
  type LogLevel,
} from '../api/diagnostics'
import { deploymentBasePath } from '../api/deployment'
import { providerKinds, type ProviderKind } from '../api/providers'
import type { MessageKey } from '../i18n/catalog'
import { useI18n, useTranslate, type Translate } from '../i18n/i18n-context'
import { useFailureMessage, usePermission } from '../shell/permissions'
import type { SystemSearch } from '../routing/system'
import {
  Button,
  DataTable,
  Disclosure,
  EmptyState,
  Fact,
  FactLine,
  Pager,
  Panel,
  Select,
  StatusLabel,
  StatusPill,
  type Column,
  type SelectOption,
  type StatusTone,
} from '../ui'
import { FilterBar } from './filters'
import { ReadState } from './read-state'
import { SectionNav } from './section-nav'
import { providerSectionRoutes } from './settings-sections'
import { UpdatesPanel } from './updates-panel'

export type SystemEventsPageProps = {
  search: SystemSearch
  onSearch: (next: Partial<SystemSearch>) => void
}

/** System's pages, reached from each other the way Settings' sections are. */
export function SystemNav() {
  const t = useTranslate()
  return (
    <SectionNav
      items={[
        { label: t('system.section.status'), to: '/system/status' },
        { label: t('system.section.events'), to: '/system/events' },
        { label: t('system.section.parse'), to: '/system/parse' },
      ]}
      label={t('system.sectionNavigation')}
    />
  )
}

/**
 * Is every part of this host working, how full is it, and what is it.
 *
 * Health comes first because it is the answer; Sonarr's Status page has the
 * same order (health, disk space, about). Updates, a page of its own there,
 * follow health. Every value is the host's own
 * redacted answer (ADR-0049).
 */
export function SystemStatusPage() {
  return (
    <div className="grid gap-4">
      <HealthPanel />
      <UpdatesPanel />
      <DiskSpacePanel />
      <HostPanel />
      <CreditsPanel />
    </div>
  )
}

/**
 * What the host has been saying: the diagnostic log, newest first, then the
 * log files that outlive a restart (ADR-0049), as Sonarr's Logs pages offer.
 */
export function SystemEventsPage({ onSearch, search }: SystemEventsPageProps) {
  return (
    <div className="grid gap-4">
      <LogPanel onSearch={onSearch} search={search} />
      <LogFilesPanel />
    </div>
  )
}

const statusKey: Record<HealthCheck['status'], MessageKey> = {
  disabled: 'system.status.disabled',
  error: 'system.status.error',
  ok: 'system.status.ok',
  unknown: 'system.status.unknown',
  warning: 'system.status.warning',
}

const statusTone: Record<HealthCheck['status'], StatusTone> = {
  disabled: 'idle',
  error: 'critical',
  ok: 'ok',
  unknown: 'attention',
  warning: 'attention',
}

const categoryKey: Record<HealthCategory, MessageKey> = {
  host: 'system.category.host',
  provider: 'system.category.provider',
  storage: 'system.category.storage',
}

const kindKey: Record<ProviderKind, MessageKey> = {
  'download-client': 'system.kind.downloadClient',
  indexer: 'system.kind.indexer',
  'media-server': 'system.kind.mediaServer',
  'metadata-provider': 'system.kind.metadataProvider',
  notifier: 'system.kind.notifier',
}

const guidanceKey: Readonly<Record<string, MessageKey>> = {
  'check-failed': 'system.guidance.checkFailed',
  'host-database': 'system.guidance.hostDatabase',
  'host-ffprobe': 'system.guidance.hostFfprobe',
  'host-plugins': 'system.guidance.hostPlugins',
  'host-space': 'system.guidance.hostSpace',
  'indexers-shared-source': 'system.guidance.indexersSharedSource',
  'provider-timeout': 'system.guidance.providerTimeout',
  'provider-unavailable': 'system.guidance.providerUnavailable',
  'provider-unreachable': 'system.guidance.providerUnreachable',
  'storage-missing': 'system.guidance.storageMissing',
  'storage-permissions': 'system.guidance.storagePermissions',
  'storage-space': 'system.guidance.storageSpace',
}

/** Guidance whose steps are longer than a row: the documentation that has them. */
const guidanceDocs: Readonly<Record<string, readonly [MessageKey, string]>> = {
  'indexers-shared-source': [
    'system.guidance.indexersSharedSource.steps',
    'https://github.com/solarr-app/solarr/blob/main/docs/setup.md#prowlarr-indexers-fail-together',
  ],
}

function providerKind(kind: string | null): ProviderKind | undefined {
  return providerKinds.find((candidate) => candidate === kind)
}

/** The whole host's state in one word; healthy only when nothing needs a person. */
function overall(report: HealthReport): { tone: StatusTone; label: MessageKey } {
  if (report.running) return { label: 'system.overall.running', tone: 'active' }
  if (report.checks.some((check) => check.status === 'error'))
    return { label: 'system.overall.problems', tone: 'critical' }
  if (report.checks.some(needsAttention))
    return { label: 'system.overall.attention', tone: 'attention' }
  return { label: 'system.overall.healthy', tone: 'ok' }
}

function HealthPanel() {
  const t = useTranslate()
  const query = useQuery(healthReportQuery())
  const run = useRunHealthChecks()
  const failure = useFailureMessage()
  // Running the checks is settings.manage; every role reads their results.
  const canRun = usePermission('settings.manage')
  const queryClient = useQueryClient()
  const running = query.data?.running === true
  // A finished run writes its results to the log, so a cached Events page is
  // re-read when a run the page watched comes to an end.
  const wasRunning = useRef(running)
  useEffect(() => {
    if (wasRunning.current && !running) {
      void queryClient.invalidateQueries({ queryKey: ['diagnostics', 'entries'] })
    }
    wasRunning.current = running
  }, [queryClient, running])
  const state = query.data === undefined ? null : overall(query.data)
  return (
    <Panel
      actions={
        <div className="flex flex-wrap items-center gap-2">
          {state === null ? null : <StatusPill tone={state.tone}>{t(state.label)}</StatusPill>}
          {canRun ? (
            <Button
              isPending={running || run.isPending}
              onPress={() => run.mutate()}
              variant="secondary"
            >
              {running || run.isPending ? t('system.health.running') : t('system.health.run')}
            </Button>
          ) : null}
        </div>
      }
      description={t('system.health.description')}
      title={t('system.health.title')}
      tone={state?.tone ?? 'idle'}
    >
      {run.isError ? (
        <p className="text-body-sm text-status-critical" role="alert">
          {failure(run.error, t('system.health.runFailed'))}
        </p>
      ) : null}
      <ReadState
        data={query.data}
        error={query.error}
        isPending={query.isPending}
        onRetry={() => void query.refetch()}
        pending="rows"
        subject={t('system.health.pending')}
      >
        {(report) => <HealthResults report={report} />}
      </ReadState>
    </Panel>
  )
}

/**
 * One row of the health view: checks that report the same fault about the same
 * named component. A Prowlarr indexer pushed to both compatibility surfaces is
 * two provider instances with one address, so its fault is one problem that
 * names both instances rather than two identical rows.
 */
type CheckGroup = {
  check: HealthCheck
  keys: readonly string[]
  /**
   * Set on a row that stands for several failing providers of one kind; its
   * `check` is then the worst of them, which the row's status shows.
   */
  members?: readonly CheckGroup[]
}

function groupChecks(checks: readonly HealthCheck[]): CheckGroup[] {
  const groups = new Map<string, { check: HealthCheck; keys: string[] }>()
  for (const check of checks) {
    // Only a provider can have several instances under one name; host and
    // storage components are distinct by construction.
    const identity =
      check.category === 'provider'
        ? JSON.stringify([
            check.kind,
            check.component,
            check.status,
            check.stale,
            check.message,
            check.guidance,
          ])
        : check.id
    const group = groups.get(identity)
    if (group === undefined)
      groups.set(identity, { check, keys: check.key === null ? [] : [check.key] })
    else if (check.key !== null) group.keys.push(check.key)
  }
  return [...groups.values()]
}

const failingKindKey: Record<ProviderKind, MessageKey> = {
  'download-client': 'system.health.failing.downloadClient',
  indexer: 'system.health.failing.indexer',
  'media-server': 'system.health.failing.mediaServer',
  'metadata-provider': 'system.health.failing.metadataProvider',
  notifier: 'system.health.failing.notifier',
}

/** The provider kind a current failure belongs to; stale and unknown are not failures. */
function failingKind(check: HealthCheck): ProviderKind | undefined {
  if (check.category !== 'provider' || check.stale) return undefined
  if (check.status !== 'error' && check.status !== 'warning') return undefined
  return providerKind(check.kind)
}

/**
 * Failing providers of one kind share one row, grouped as Sonarr's
 * IndexerStatusCheck and DownloadClientStatusCheck report every failing
 * instance in one result. The row's status is its worst member's, where
 * Sonarr's is an error only when every enabled instance fails.
 * The kind is the host's label on each check, so the client only counts rows
 * the host already sorted; a lone failure keeps its own row. The rows arrive
 * sorted by severity, so a kind's row sits where its worst member would.
 */
function groupFailingKinds(problems: readonly CheckGroup[]): CheckGroup[] {
  const byKind = new Map<ProviderKind, CheckGroup[]>()
  for (const group of problems) {
    const kind = failingKind(group.check)
    if (kind !== undefined) byKind.set(kind, [...(byKind.get(kind) ?? []), group])
  }
  return problems.flatMap((group) => {
    const kind = failingKind(group.check)
    const members = kind === undefined ? undefined : byKind.get(kind)
    if (members === undefined || members.length < 2) return [group]
    // Errors sort before warnings, so the first member is the worst.
    if (members[0] !== group) return []
    return [{ check: group.check, keys: [], members }]
  })
}

/** Failures first, then warnings, then observations too old or too new to trust. */
function severity(check: HealthCheck): number {
  if (check.status === 'error') return 0
  if (check.status === 'warning') return 1
  if (check.stale) return 2
  return 3
}

function passed(check: HealthCheck): boolean {
  return check.status === 'ok' && !check.stale
}

function HealthResults({ report }: Readonly<{ report: HealthReport }>) {
  const t = useTranslate()
  const { formatDateTime } = useI18n()
  const lastRun = report.run
  const groups = groupChecks(report.checks)
  const problems = groups
    .filter((group) => needsAttention(group.check))
    .sort((a, b) => severity(a.check) - severity(b.check))
  // Distinct faults are counted once; passing and disabled checks are counted
  // as the host reported them, so "N checks" means what the host checked.
  const passing = report.checks.filter(passed).length
  const disabled = report.checks.filter((check) => check.status === 'disabled').length
  // Before the first run every check is unknown, which the status line says.
  const counted = report.checkedAt !== null || report.running
  const columns = checkColumns(t)
  const categoryColumns = checkColumns(t, true)
  const empty = (['storage', 'provider'] as const).filter(
    (category) => !report.checks.some((check) => check.category === category),
  )
  return (
    <>
      <p aria-live="polite" className="text-body-sm text-fg-muted" role="status">
        {report.running
          ? t('system.health.inProgress')
          : report.checkedAt === null
            ? t('system.health.never')
            : t('system.health.lastChecked', {
                time: formatDateTime(new Date(report.checkedAt), {
                  dateStyle: 'medium',
                  timeStyle: 'short',
                }),
              })}
        {lastRun !== null && lastRun.state === 'failed'
          ? ` ${t('system.health.lastRunFailed', { message: lastRun.message })}`
          : ''}
      </p>
      {!counted || groups.length === 0 ? null : (
        <div data-testid="health-summary">
          <FactLine className="tabular-nums">
            {problems.length === 0 ? (
              <Fact>{t('system.health.summary.allPassed', { count: passing })}</Fact>
            ) : (
              <>
                <Fact>{t('system.health.summary.attention', { count: problems.length })}</Fact>
                {passing === 0 ? null : (
                  <Fact>{t('system.health.summary.passed', { count: passing })}</Fact>
                )}
              </>
            )}
            {disabled === 0 ? null : (
              <Fact>{t('system.health.summary.disabled', { count: disabled })}</Fact>
            )}
          </FactLine>
        </div>
      )}
      {problems.length === 0 ? null : (
        <section className="grid min-w-0 gap-2">
          <h3 className="text-label text-fg-secondary">{t('system.health.problems')}</h3>
          <DataTable
            caption={t('system.health.problems')}
            columns={columns}
            data-testid="health-problems"
            rowKey={(group) =>
              group.members === undefined ? group.check.id : `kind:${group.check.kind ?? ''}`
            }
            rows={groupFailingKinds(problems)}
          />
        </section>
      )}
      {empty.map((category) => (
        <EmptyState
          action={<EmptyAction category={category} />}
          key={category}
          title={t(category === 'storage' ? 'system.storage.empty' : 'system.provider.empty')}
        />
      ))}
      {groups.length === 0 ? null : (
        <Disclosure
          data-testid="health-all"
          hint={t('system.health.all.hint', { count: report.checks.length })}
          label={t('system.health.all')}
        >
          {(['host', 'storage', 'provider'] as const).map((category) => {
            const rows = groups.filter((group) => group.check.category === category)
            if (rows.length === 0) return null
            return (
              <section className="grid min-w-0 gap-2" key={category}>
                <h4 className="text-label text-fg-secondary">{t(categoryKey[category])}</h4>
                <DataTable
                  caption={t(categoryKey[category])}
                  columns={categoryColumns}
                  data-testid={`health-${category}`}
                  rowKey={(group) => group.check.id}
                  rows={rows}
                />
              </section>
            )
          })}
        </Disclosure>
      )}
    </>
  )
}

function EmptyAction({ category }: Readonly<{ category: HealthCategory }>) {
  const t = useTranslate()
  // The fixes are settings; a role that cannot change them is not sent there.
  const canConfigure = usePermission('settings.manage')
  if (!canConfigure) return null
  if (category === 'storage')
    return (
      <Link
        className="text-body-sm text-accent underline"
        hash="root-folders"
        to="/settings/media-management"
      >
        {t('system.guidance.openRootFolders')}
      </Link>
    )
  if (category === 'provider')
    return (
      <Link className="text-body-sm text-accent underline" to={providerSectionRoutes.indexer}>
        {t('system.guidance.openIndexers')}
      </Link>
    )
  return null
}

/**
 * No per-row checked time: every stored result comes from the run that the
 * panel's "Last checked" line names, so it would repeat on every row.
 */
function checkColumns(t: Translate, inCategory = false): readonly Column<CheckGroup>[] {
  return [
    {
      cell: ({ check, keys, members }) => {
        const kind = providerKind(check.kind)
        if (members !== undefined && kind !== undefined)
          return (
            <span className="font-medium">
              {t(failingKindKey[kind], { count: members.length })}
            </span>
          )
        return (
          <span className="grid min-w-0 gap-0.5">
            <span className="min-w-0 break-words font-medium [overflow-wrap:anywhere]">
              {check.component}
            </span>
            {/* Under its category's own heading the category goes without
              saying; a provider's kind still tells indexers from clients. */}
            {kind === undefined && inCategory ? null : (
              <span className="text-body-sm text-fg-muted">
                {kind === undefined ? t(categoryKey[check.category]) : t(kindKey[kind])}
              </span>
            )}
            {keys.length < 2 ? null : (
              <span className="min-w-0 break-words text-body-sm text-fg-muted [overflow-wrap:anywhere]">
                {t('system.instances', { count: keys.length, keys: keys.join(', ') })}
              </span>
            )}
          </span>
        )
      },
      header: t('system.column.component'),
      id: 'component',
      mobilePriority: 'primary',
    },
    {
      cell: ({ check }) => <CheckStatus check={check} />,
      header: t('system.column.status'),
      id: 'status',
      mobilePriority: 'primary',
    },
    {
      cell: ({ check, members }) =>
        members === undefined ? <CheckDetail check={check} /> : <MemberDetails members={members} />,
      header: t('system.column.detail'),
      id: 'detail',
      // What failed and how to recover is the point of the row, so a phone
      // shows it without opening the row's details.
      mobilePriority: 'primary',
    },
  ]
}

/**
 * The status, with staleness stated rather than blended in: an old "healthy"
 * reads as stale first, with what it last was beside it.
 */
function CheckStatus({ check }: Readonly<{ check: HealthCheck }>) {
  const t = useTranslate()
  if (check.stale)
    return (
      <span className="flex flex-wrap items-center gap-1.5">
        <StatusPill tone="attention">{t('system.status.stale')}</StatusPill>
        <span className="text-body-sm text-fg-muted">
          {t('system.status.lastKnown', { status: t(statusKey[check.status]) })}
        </span>
      </span>
    )
  return <StatusPill tone={statusTone[check.status]}>{t(statusKey[check.status])}</StatusPill>
}

function CheckDetail({
  check,
  withGuidance = true,
}: Readonly<{ check: HealthCheck; withGuidance?: boolean }>) {
  const t = useTranslate()
  const guidance =
    !withGuidance || check.guidance === null ? undefined : guidanceKey[check.guidance]
  const docs =
    guidance === undefined || check.guidance === null ? undefined : guidanceDocs[check.guidance]
  const refresh: MessageKey | null = check.stale
    ? 'system.guidance.refresh'
    : check.status === 'unknown'
      ? 'system.guidance.firstRun'
      : null
  return (
    <span className="grid min-w-0 gap-1">
      {check.message.length > 0 ? (
        <span className="min-w-0 break-words text-body-sm [overflow-wrap:anywhere]">
          {check.message}
        </span>
      ) : null}
      {guidance === undefined ? null : (
        <span className="text-body-sm text-fg-secondary">{t(guidance)}</span>
      )}
      {docs === undefined ? null : (
        <a
          className="text-body-sm text-accent underline"
          href={docs[1]}
          rel="noreferrer noopener"
          target="_blank"
        >
          {t(docs[0])}
        </a>
      )}
      {refresh === null ? null : (
        <span className="text-body-sm text-fg-secondary">{t(refresh)}</span>
      )}
      <FixLink check={check} />
    </span>
  )
}

/**
 * Each failing provider of a grouped row, named in the toggle so the row reads
 * at a glance, with its own message, guidance and fix one disclosure away.
 */
function MemberDetails({ members }: Readonly<{ members: readonly CheckGroup[] }>) {
  const t = useTranslate()
  // Providers of one kind usually fail with the same advice; said once above
  // them rather than under each, where it was the same sentence three times.
  const advice = new Set(members.map(({ check }) => check.guidance))
  const [only] = advice
  const shared =
    advice.size === 1 && only !== null && only !== undefined ? guidanceKey[only] : undefined
  return (
    <Disclosure
      // One fault on both compatibility surfaces is two members with one name.
      hint={[...new Set(members.map((member) => member.check.component))].join(', ')}
      label={t('system.health.failing.details')}
    >
      {shared === undefined ? null : <p className="text-body-sm text-fg-secondary">{t(shared)}</p>}
      <ul className="grid min-w-0 list-none gap-3 p-0">
        {members.map(({ check, keys }) => (
          <li className="grid min-w-0 gap-1" key={check.id}>
            <span className="flex flex-wrap items-center gap-2">
              <span className="min-w-0 break-words font-medium [overflow-wrap:anywhere]">
                {check.component}
              </span>
              <CheckStatus check={check} />
            </span>
            {keys.length < 2 ? null : (
              <span className="min-w-0 break-words text-body-sm text-fg-muted [overflow-wrap:anywhere]">
                {t('system.instances', { count: keys.length, keys: keys.join(', ') })}
              </span>
            )}
            <CheckDetail check={check} withGuidance={shared === undefined} />
          </li>
        ))}
      </ul>
    </Disclosure>
  )
}

function FixLink({ check }: Readonly<{ check: HealthCheck }>) {
  const t = useTranslate()
  const className = 'text-body-sm text-accent underline'
  const canConfigure = usePermission('settings.manage')
  if (!canConfigure || check.status === 'ok' || check.status === 'disabled') return null
  const kind = providerKind(check.kind)
  if (kind !== undefined)
    return (
      <Link className={className} to={providerSectionRoutes[kind]}>
        {t('system.guidance.openProvider', { name: check.component })}
      </Link>
    )
  if (check.kind === 'root-folder')
    return (
      <Link className={className} hash="root-folders" to="/settings/media-management">
        {t('system.guidance.openRootFolders')}
      </Link>
    )
  return null
}

/** The attribution each metadata service's terms ask of an application using it. */
function CreditsPanel() {
  const t = useTranslate()
  const linkClass = 'text-accent underline'
  return (
    <Panel description={t('system.credits.description')} title={t('system.credits.title')}>
      <ul className="grid min-w-0 list-none gap-3 p-0 text-body-sm">
        <li className="grid gap-1">
          <a href="https://www.themoviedb.org" rel="noreferrer noopener" target="_blank">
            <img alt="TMDB" className="h-3 w-auto" src={`${deploymentBasePath()}/tmdb-logo.svg`} />
          </a>
          <span>{t('system.credits.tmdb')}</span>
        </li>
        <li className="grid gap-1">
          <a
            className={linkClass}
            href="https://thetvdb.com"
            rel="noreferrer noopener"
            target="_blank"
          >
            TheTVDB.com
          </a>
          <span>{t('system.credits.tvdb')}</span>
        </li>
        <li className="grid gap-1">
          <a
            className={linkClass}
            href="https://www.tvmaze.com"
            rel="noreferrer noopener"
            target="_blank"
          >
            TVmaze
          </a>
          <span>{t('system.credits.tvmaze')}</span>
        </li>
        <li className="grid gap-1">
          <a
            className={linkClass}
            href="https://thexem.info"
            rel="noreferrer noopener"
            target="_blank"
          >
            TheXEM
          </a>
          <span>{t('system.credits.thexem')}</span>
        </li>
      </ul>
    </Panel>
  )
}

/**
 * Free and total space per filesystem, as Sonarr's Disk Space table lists it.
 * Low space itself is a health problem above; this answers "how full".
 */
function DiskSpacePanel() {
  const t = useTranslate()
  const query = useQuery(hostStatusQuery())
  return (
    <Panel description={t('system.disk.description')} title={t('system.disk.title')}>
      <ReadState
        data={query.data}
        error={query.error}
        isPending={query.isPending}
        onRetry={() => void query.refetch()}
        pending="rows"
        subject={t('system.disk.pending')}
      >
        {(status) => <DiskSpaceTable disks={status.disks} />}
      </ReadState>
    </Panel>
  )
}

function DiskSpaceTable({ disks }: Readonly<{ disks: readonly DiskSpace[] }>) {
  const t = useTranslate()
  const { formatFileSize } = useI18n()
  const columns: readonly Column<DiskSpace>[] = [
    {
      cell: (disk) => (
        <ul className="grid min-w-0 list-none gap-0.5 p-0">
          {disk.locations.map((location) => (
            <li
              className="min-w-0 [overflow-wrap:anywhere]"
              key={`${location.kind}:${location.key ?? ''}`}
            >
              <span className="font-mono text-body-sm">{location.path}</span>
              {location.kind === 'data-directory' ? (
                <span className="text-body-sm text-fg-muted">
                  {' '}
                  {t('system.disk.dataDirectory')}
                </span>
              ) : null}
            </li>
          ))}
        </ul>
      ),
      header: t('system.disk.column.location'),
      id: 'location',
      mobilePriority: 'primary',
    },
    {
      // One self-describing value rather than Free and Total columns: a phone
      // shows a row's primary cells without their headers.
      cell: (disk) =>
        disk.freeBytes === null || disk.totalBytes === null ? (
          <span className="text-body-sm text-fg-muted">{t('system.disk.unreadable')}</span>
        ) : (
          <span className="whitespace-nowrap tabular-nums">
            {t('system.disk.space', {
              free: formatFileSize(disk.freeBytes),
              total: formatFileSize(disk.totalBytes),
            })}
          </span>
        ),
      header: t('system.disk.column.space'),
      id: 'space',
      mobilePriority: 'primary',
    },
  ]
  return (
    <DataTable
      caption={t('system.disk.title')}
      columns={columns}
      data-testid="disk-space"
      rowKey={(disk) =>
        disk.locations.map((location) => `${location.kind}:${location.key ?? ''}`).join('|')
      }
      rows={disks}
    />
  )
}

function uptime(t: Translate, seconds: number): string {
  const minutes = Math.floor(seconds / 60)
  const days = Math.floor(minutes / 1440)
  const hours = Math.floor((minutes % 1440) / 60)
  if (days > 0) return t('system.host.uptime.days', { days, hours })
  if (hours > 0) return t('system.host.uptime.hours', { hours, minutes: minutes % 60 })
  return t('system.host.uptime.minutes', { minutes })
}

/** What this host is, as Sonarr's About section states it. */
function HostPanel() {
  const t = useTranslate()
  const { formatDateTime } = useI18n()
  const query = useQuery(hostStatusQuery())
  return (
    <Panel title={t('system.host.title')}>
      <ReadState
        data={query.data}
        error={query.error}
        isPending={query.isPending}
        onRetry={() => void query.refetch()}
        pending="rows"
        subject={t('system.host.pending')}
      >
        {(status) => {
          const started = new Date(status.startedAt)
          const facts: readonly [MessageKey, ReactNode][] = [
            ['system.host.version', status.version],
            [
              'system.host.uptime',
              <>
                {uptime(t, status.uptimeSeconds)}{' '}
                <span className="text-fg-muted">
                  {t('system.host.since', {
                    time: formatDateTime(started, { dateStyle: 'medium', timeStyle: 'short' }),
                  })}
                </span>
              </>,
            ],
            [
              'system.host.dataDirectory',
              <span className="font-mono">{status.dataDirectory}</span>,
            ],
            ['system.host.python', status.pythonVersion],
            ['system.host.sqlite', status.sqliteVersion],
          ]
          return (
            <dl
              className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-4 gap-y-1 text-body-sm"
              data-testid="host-facts"
            >
              {facts.map(([label, value]) => (
                <Fragment key={label}>
                  <dt className="text-fg-secondary">{t(label)}</dt>
                  <dd className="m-0 min-w-0 break-words [overflow-wrap:anywhere]">{value}</dd>
                </Fragment>
              ))}
            </dl>
          )
        }}
      </ReadState>
    </Panel>
  )
}

const levelKey: Record<EntryLevel, MessageKey> = {
  error: 'system.level.error',
  info: 'system.level.info',
  warning: 'system.level.warning',
}

const levelFilterKey: Record<EntryLevel, MessageKey> = {
  error: 'system.log.filter.error',
  info: 'system.log.filter.info',
  warning: 'system.log.filter.warning',
}

const levelTone: Record<EntryLevel, StatusTone> = {
  error: 'critical',
  info: 'idle',
  warning: 'attention',
}

const ANY = '*'

function LogPanel({ onSearch, search }: SystemEventsPageProps) {
  const t = useTranslate()
  const query = useQuery(
    diagnosticEntriesQuery({
      component: search.component,
      level: search.level,
      page: search.page,
    }),
  )
  const components = query.data?.components ?? []
  const componentOptions: SelectOption<string>[] = [
    { id: ANY, label: t('system.log.filter.anyComponent') },
    ...components.map((component) => ({ id: component, label: component })),
  ]
  // A component from a link that has no entries now stays selectable, so the
  // URL and the control never disagree about what is shown.
  if (search.component !== undefined && !components.includes(search.component)) {
    componentOptions.push({ id: search.component, label: search.component })
  }
  return (
    <Panel
      description={t('system.events.description', { seconds: ENTRY_REFRESH_INTERVAL / 1000 })}
      title={t('system.log.title')}
    >
      <FilterBar
        view={
          <Button onPress={() => void query.refetch()} variant="secondary">
            {t('system.log.refresh')}
          </Button>
        }
      >
        <Select
          className="w-full sm:w-auto sm:min-w-48"
          isActive={search.level !== 'info'}
          label={t('system.log.filter.level')}
          onChange={(level) => onSearch({ level, page: 1 })}
          options={entryLevels.map((level) => ({ id: level, label: t(levelFilterKey[level]) }))}
          value={search.level}
        />
        <Select
          className="w-full sm:w-auto sm:min-w-48"
          isActive={search.component !== undefined}
          label={t('system.log.filter.component')}
          onChange={(component) =>
            onSearch({ component: component === ANY ? undefined : component, page: 1 })
          }
          options={componentOptions}
          value={search.component ?? ANY}
        />
      </FilterBar>
      <ReadState
        data={query.data}
        error={query.error}
        isPending={query.isPending}
        onRetry={() => void query.refetch()}
        pending="rows"
        subject={t('system.log.pending')}
      >
        {(page) => (
          <Entries
            filtered={search.level !== 'info' || search.component !== undefined}
            onPage={(next) => onSearch({ page: next })}
            page={page}
          />
        )}
      </ReadState>
    </Panel>
  )
}

function Entries({
  filtered,
  onPage,
  page,
}: Readonly<{ filtered: boolean; onPage: (page: number) => void; page: DiagnosticEntryPage }>) {
  const t = useTranslate()
  const { formatDateTime } = useI18n()
  if (page.items.length === 0)
    return (
      <EmptyState
        description={filtered ? undefined : t('system.log.empty.description')}
        title={filtered ? t('system.log.empty.filtered') : t('system.log.empty')}
      />
    )
  const columns: readonly Column<DiagnosticEntry>[] = [
    {
      cell: (entry) => (
        <time className="whitespace-nowrap tabular-nums" dateTime={entry.time}>
          {formatDateTime(new Date(entry.time), { dateStyle: 'short', timeStyle: 'medium' })}
        </time>
      ),
      header: t('system.log.column.time'),
      id: 'time',
      mobilePriority: 'primary',
    },
    {
      cell: (entry) => (
        <StatusLabel tone={levelTone[entry.level]}>{t(levelKey[entry.level])}</StatusLabel>
      ),
      header: t('system.log.column.level'),
      id: 'level',
      mobilePriority: 'primary',
    },
    {
      cell: (entry) => <span className="font-mono text-body-sm">{entry.component}</span>,
      header: t('system.log.column.component'),
      id: 'component',
      mobilePriority: 'detail',
    },
    {
      cell: (entry) => (
        <span className="break-words text-body-sm [overflow-wrap:anywhere]">{entry.message}</span>
      ),
      header: t('system.log.column.message'),
      id: 'message',
      mobilePriority: 'primary',
    },
  ]
  return (
    <>
      <p aria-live="polite" className="tabular-nums text-body-sm text-fg-muted">
        {t('system.log.total', { capacity: page.capacity, count: page.total })}
      </p>
      <DataTable
        caption={t('system.log.title')}
        columns={columns}
        data-testid="diagnostic-entries"
        rowKey={(entry) => String(entry.id)}
        rows={page.items}
      />
      <Pager onPage={onPage} page={page.page} pages={page.pages} />
    </>
  )
}

const logLevelKey: Record<LogLevel, MessageKey> = {
  debug: 'system.logFiles.level.debug',
  info: 'system.logFiles.level.info',
}

/** The saved log level and the rotating files it fills, each downloadable. */
function LogFilesPanel() {
  const t = useTranslate()
  const { formatDateTime, formatFileSize } = useI18n()
  const query = useQuery(logSettingsQuery())
  const update = useUpdateLogLevel()
  const failure = useFailureMessage()
  // Changing the level is settings.manage; every role reads and downloads.
  const canChange = usePermission('settings.manage')
  return (
    <Panel description={t('system.logFiles.description')} title={t('system.logFiles.title')}>
      <ReadState
        data={query.data}
        error={query.error}
        isPending={query.isPending}
        onRetry={() => void query.refetch()}
        pending="rows"
        subject={t('system.logFiles.pending')}
      >
        {(settings) => {
          const columns: readonly Column<LogFile>[] = [
            {
              cell: (file) => (
                <a
                  className="font-mono text-body-sm text-accent underline"
                  download={file.name}
                  href={logFileUrl(file.name)}
                >
                  {file.name}
                </a>
              ),
              header: t('system.logFiles.column.name'),
              id: 'name',
              mobilePriority: 'primary',
            },
            {
              cell: (file) => <span className="tabular-nums">{formatFileSize(file.size)}</span>,
              header: t('system.logFiles.column.size'),
              id: 'size',
              mobilePriority: 'primary',
            },
            {
              cell: (file) => (
                <time className="whitespace-nowrap tabular-nums" dateTime={file.modified}>
                  {formatDateTime(new Date(file.modified), {
                    dateStyle: 'short',
                    timeStyle: 'medium',
                  })}
                </time>
              ),
              header: t('system.logFiles.column.modified'),
              id: 'modified',
              mobilePriority: 'detail',
            },
          ]
          return (
            <div className="grid gap-3">
              {canChange ? (
                <Select
                  className="w-full sm:w-auto sm:min-w-48 sm:justify-self-start"
                  isPending={update.isPending}
                  label={t('system.logFiles.level')}
                  onChange={(level) => {
                    if (level !== settings.level) update.mutate(level)
                  }}
                  options={logLevels.map((level) => ({ id: level, label: t(logLevelKey[level]) }))}
                  value={update.isPending ? update.variables : settings.level}
                />
              ) : (
                <p className="text-body-sm">
                  {t('system.logFiles.level')}: {t(logLevelKey[settings.level])}
                </p>
              )}
              {update.isError ? (
                <p className="text-body-sm text-status-critical" role="alert">
                  {failure(update.error, t('system.logFiles.levelFailed'))}
                </p>
              ) : null}
              {settings.files.length === 0 ? (
                <EmptyState
                  description={t('system.logFiles.empty.description')}
                  title={t('system.logFiles.empty')}
                />
              ) : (
                <DataTable
                  caption={t('system.logFiles.title')}
                  columns={columns}
                  data-testid="log-files"
                  rowKey={(file) => file.name}
                  rows={settings.files}
                />
              )}
            </div>
          )
        }}
      </ReadState>
    </Panel>
  )
}
