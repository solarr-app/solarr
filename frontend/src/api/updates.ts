/**
 * The running version against the published releases (ADR-0087). The host asks
 * GitHub, never the browser, and only while this is read.
 */

import {
  queryOptions,
  useMutation,
  useQueryClient,
  type UseMutationResult,
} from '@tanstack/react-query'

import { hostBaseUrl } from './deployment'
import { getUpdates, updateUpdateCheck } from './generated/sdk.gen'
import type { ReleaseResponse, UpdateReportResponse } from './generated/types.gen'
import { installHostErrors } from './host-error'

export type Release = {
  version: string
  publishedAt: string | null
  url: string
  /** Markdown. */
  notes: string
}

export type UpdateReport = {
  currentVersion: string
  development: boolean
  status: UpdateReportResponse['status']
  latestVersion: string | null
  latestPublishedAt: string | null
  /** Every newer release, newest first; with none, the one this version is. */
  releases: readonly Release[]
  checkedAt: string | null
  failed: boolean
}

const updatesKey = ['diagnostics', 'updates'] as const

function options() {
  installHostErrors()
  return {
    baseUrl: hostBaseUrl(),
    credentials: 'same-origin' as const,
    throwOnError: true as const,
  }
}

function toRelease(release: ReleaseResponse): Release {
  return {
    notes: release.notes,
    publishedAt: release.published_at,
    url: release.url,
    version: release.version,
  }
}

function toReport(report: UpdateReportResponse): UpdateReport {
  return {
    checkedAt: report.checked_at,
    currentVersion: report.current_version,
    development: report.development,
    failed: report.failed,
    latestPublishedAt: report.latest_published_at,
    latestVersion: report.latest_version,
    releases: report.releases.map(toRelease),
    status: report.status,
  }
}

export const updatesQuery = () =>
  queryOptions({
    queryKey: updatesKey,
    queryFn: async (): Promise<UpdateReport> => toReport((await getUpdates(options())).data),
    // The host reuses GitHub's answer for hours; a page left open need not ask it often.
    staleTime: 10 * 60_000,
  })

/** Turn the check on or off; pending until the answer that follows is shown. */
export function useUpdateUpdateCheck(): UseMutationResult<void, Error, boolean> {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (enabled: boolean): Promise<void> => {
      await updateUpdateCheck({ ...options(), body: { enabled } })
    },
    onSuccess: (_, enabled) => {
      // Shown at once, so a re-read that fails cannot bring the old state back.
      queryClient.setQueryData<UpdateReport>(updatesKey, (report) =>
        report === undefined
          ? report
          : {
              ...report,
              checkedAt: null,
              failed: false,
              latestPublishedAt: null,
              latestVersion: null,
              releases: [],
              status: enabled ? 'unknown' : 'off',
            },
      )
      return queryClient.invalidateQueries({ queryKey: updatesKey })
    },
    retry: false,
  })
}
