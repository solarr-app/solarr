/**
 * Host diagnostics: health-check results and the bounded diagnostic log
 * (ADR-0049). Every value here is the host's own answer, already redacted; the
 * client never infers a status the host did not report.
 */

import {
  queryOptions,
  useMutation,
  useQueryClient,
  type UseMutationResult,
} from '@tanstack/react-query'

import { hostBaseUrl } from './deployment'
import { installHostErrors } from './host-error'
import {
  getHealthReport,
  getHostStatus,
  getLogSettings,
  listDiagnosticEntries,
  runHealthChecks,
  updateLogSettings,
} from './generated/sdk.gen'
import type {
  DiagnosticEntryPageResponse,
  HealthCheckResponse,
  HealthReportResponse,
  HostStatusResponse,
  LogSettingsResponse,
} from './generated/types.gen'
import type { PageEnvelope } from './reads'

export type HealthCategory = HealthCheckResponse['category']
export type HealthStatus = HealthCheckResponse['status']
export type EntryLevel = 'info' | 'warning' | 'error'

export const entryLevels: readonly EntryLevel[] = ['info', 'warning', 'error']

/** What the log files record; the Events list always holds Info and above. */
export type LogLevel = LogSettingsResponse['level']

export const logLevels: readonly LogLevel[] = ['info', 'debug']

export type LogFile = {
  name: string
  size: number
  modified: string
}

/** The saved level and the rotating files present, current file first. */
export type LogSettings = {
  level: LogLevel
  files: readonly LogFile[]
}

export type HealthCheck = {
  id: string
  category: HealthCategory
  component: string
  kind: string | null
  key: string | null
  status: HealthStatus
  stale: boolean
  message: string
  guidance: string | null
  checkedAt: string | null
  durationMs: number | null
}

export type HealthRun = {
  id: string
  state: string
  created: string
  started: string | null
  ended: string | null
  message: string
}

export type HealthReport = {
  checks: readonly HealthCheck[]
  run: HealthRun | null
  running: boolean
  checkedAt: string | null
  staleAfterSeconds: number
}

export type DiagnosticEntry = {
  id: number
  time: string
  level: EntryLevel
  component: string
  message: string
}

export type DiagnosticEntryPage = PageEnvelope<DiagnosticEntry> & {
  components: readonly string[]
  capacity: number
}

export type DiskLocation = {
  kind: 'data-directory' | 'root-folder'
  key: string | null
  path: string
}

/** One filesystem and every configured location on it; no figures when unreadable. */
export type DiskSpace = {
  locations: readonly DiskLocation[]
  freeBytes: number | null
  totalBytes: number | null
}

export type HostStatus = {
  version: string
  startedAt: string
  /** Counted on the host's clock at read time. */
  uptimeSeconds: number
  dataDirectory: string
  pythonVersion: string
  sqliteVersion: string
  disks: readonly DiskSpace[]
}

export type DiagnosticEntryFilters = {
  level: EntryLevel
  component?: string | undefined
  page: number
  pageSize?: number | undefined
}

/**
 * Whether a check needs a person. Stale and unknown are not healthy: an old or
 * missing observation is exactly what a person diagnosing a host has to see.
 */
export function needsAttention(check: HealthCheck): boolean {
  return (
    check.status === 'error' ||
    check.status === 'warning' ||
    check.status === 'unknown' ||
    check.stale
  )
}

function options() {
  installHostErrors()
  return {
    baseUrl: hostBaseUrl(),
    credentials: 'same-origin' as const,
    throwOnError: true as const,
  }
}

function toReport(report: HealthReportResponse): HealthReport {
  return {
    checkedAt: report.checked_at,
    checks: report.checks.map((check) => ({
      category: check.category,
      checkedAt: check.checked_at,
      component: check.component,
      durationMs: check.duration_ms,
      guidance: check.guidance,
      id: check.id,
      key: check.key,
      kind: check.kind,
      message: check.message,
      stale: check.stale,
      status: check.status,
    })),
    run: report.run,
    running: report.running,
    staleAfterSeconds: report.stale_after_seconds,
  }
}

function toEntryPage(page: DiagnosticEntryPageResponse): DiagnosticEntryPage {
  return {
    capacity: page.capacity,
    components: page.components,
    items: page.items,
    page: page.page,
    pageSize: page.page_size,
    pages: page.pages,
    total: page.total,
  }
}

function toHostStatus(status: HostStatusResponse): HostStatus {
  return {
    dataDirectory: status.data_directory,
    disks: status.disks.map((disk) => ({
      freeBytes: disk.free_bytes,
      locations: disk.locations,
      totalBytes: disk.total_bytes,
    })),
    pythonVersion: status.python_version,
    sqliteVersion: status.sqlite_version,
    startedAt: status.started_at,
    uptimeSeconds: status.uptime_seconds,
    version: status.version,
  }
}

/** Disk space is read live, so it is refreshed while the page stays open. */
export const hostStatusQuery = () =>
  queryOptions({
    queryKey: ['diagnostics', 'status'] as const,
    queryFn: async (): Promise<HostStatus> => toHostStatus((await getHostStatus(options())).data),
    refetchInterval: 60_000,
    refetchIntervalInBackground: false,
    staleTime: 10_000,
  })

/** How often the Events page re-reads the log while it is open. */
export const ENTRY_REFRESH_INTERVAL = 15_000

const healthReportKey = ['diagnostics', 'health'] as const

/** Polled while a run is in flight, so its results replace "running" on their own. */
export const healthReportQuery = () =>
  queryOptions({
    queryKey: healthReportKey,
    queryFn: async (): Promise<HealthReport> => toReport((await getHealthReport(options())).data),
    refetchInterval: (query) => (query.state.data?.running === true ? 2_000 : 60_000),
    refetchIntervalInBackground: false,
    staleTime: 10_000,
  })

export const diagnosticEntriesQuery = (filters: DiagnosticEntryFilters) =>
  queryOptions({
    queryKey: ['diagnostics', 'entries', filters] as const,
    queryFn: async (): Promise<DiagnosticEntryPage> =>
      toEntryPage(
        (
          await listDiagnosticEntries({
            ...options(),
            query: {
              level: filters.level,
              page: filters.page,
              page_size: filters.pageSize ?? 50,
              ...(filters.component === undefined ? {} : { component: filters.component }),
            },
          })
        ).data,
      ),
    // Only the newest page: a later page would shift under its reader.
    refetchInterval: filters.page === 1 ? ENTRY_REFRESH_INTERVAL : false,
    refetchIntervalInBackground: false,
    staleTime: 5_000,
  })

/**
 * Start a health run. Never retried: the host joins a repeat to the active
 * run, but a person who pressed once should see one answer, not a retry loop.
 */
export function useRunHealthChecks(): UseMutationResult<HealthReport, Error, void> {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (): Promise<HealthReport> =>
      toReport((await runHealthChecks(options())).data),
    onSuccess: (report) => {
      queryClient.setQueryData(healthReportKey, report)
    },
    onSettled: () => {
      void queryClient.invalidateQueries({ queryKey: ['diagnostics', 'entries'] })
    },
    retry: false,
  })
}

const logSettingsKey = ['diagnostics', 'logging'] as const

function toLogSettings(settings: LogSettingsResponse): LogSettings {
  return { files: settings.files, level: settings.level }
}

/** Re-read while open: the current file grows and rotates under its reader. */
export const logSettingsQuery = () =>
  queryOptions({
    queryKey: logSettingsKey,
    queryFn: async (): Promise<LogSettings> =>
      toLogSettings((await getLogSettings(options())).data),
    refetchInterval: ENTRY_REFRESH_INTERVAL,
    refetchIntervalInBackground: false,
    staleTime: 5_000,
  })

/** Where a browser downloads one log file, with the session it already has. */
export function logFileUrl(name: string): string {
  return `${hostBaseUrl()}/api/v1/diagnostics/log-files/${encodeURIComponent(name)}`
}

/** Save the log level; the host applies it at once and keeps it across restarts. */
export function useUpdateLogLevel(): UseMutationResult<LogSettings, Error, LogLevel> {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (level: LogLevel): Promise<LogSettings> =>
      toLogSettings((await updateLogSettings({ ...options(), body: { level } })).data),
    onSuccess: (settings) => {
      queryClient.setQueryData(logSettingsKey, settings)
    },
    onSettled: () => {
      void queryClient.invalidateQueries({ queryKey: ['diagnostics', 'entries'] })
    },
    retry: false,
  })
}
