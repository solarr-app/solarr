/**
 * Native writes, as the pages perform them.
 *
 * Every mutation here states the same four things, because a write the reader
 * cannot see the outcome of is worse than no write at all: an explicit pending
 * state (the caller reads `isPending`), a useful error (the host's own message
 * survives to the UI), retry safety where the host provides it, and cache
 * invalidation scoped to the reads the write actually changed — never a blanket
 * clear, which would refetch six pages to reflect one row.
 */

import { useMutation, useQueryClient, type UseMutationResult } from '@tanstack/react-query'

import { usersKey, type RequestAllowanceWrite } from './accounts'
import { hostBaseUrl } from './deployment'
import { codedRefusal, installHostErrors, retryTransient } from './host-error'
import { changeQueryKeys } from './live'
import { libraryResolveKey, requestsEnabledKey, sessionKey } from './queries'

import { recordSubmittedSearch } from './submitted-searches'
import { providerOperations, type ProviderKind } from './providers'
import {
  searchOperationActive,
  toAddedTarget,
  toBlockResult,
  toBlocklistRow,
  toBulkEditResult,
  toCleanupScan,
  toCustomFormat,
  toFormatTest,
  toInstanceTest,
  toMediaKind,
  toOwnRequest,
  toPluginInstance,
  toQualityProfile,
  toQueueRow,
  toRemovedAcquisition,
  toRequestDefaults,
  toRootFolder,
  toSearchOperation,
  toTargetDetail,
  toQualitySize,
  toTag,
  type AddedTarget,
  type SearchAnswer,
  type BlockResult,
  type BlocklistRow,
  type BulkEditResult,
  type CleanupScan,
  type CustomFormatRow,
  type FormatTestResult,
  type InstanceTestResult,
  type MediaKindRow,
  type MetadataCandidate,
  type OwnRequest,
  type PluginInstanceRow,
  type QualityProfileRow,
  type QueueRow,
  type ReleaseCandidateRow,
  type RemovedAcquisition,
  type RequestableTitle,
  type RequestDefaultsRow,
  type RootFolderRow,
  type FileRemovalResult,
  type SearchOperation,
  type TargetDetail,
  type QualitySizeRow,
  type TagRow,
  type WantedRow,
  type WantedTitle,
} from './reads'
import {
  applyFileOrganization,
  addCustomFormat,
  addLibraryTarget,
  addQualityProfile,
  addRootFolder,
  updateMediaKind,
  assignQualityProfile,
  blockReleases,
  bulkEditTargets,
  exportCustomFormats,
  grabRelease,
  importAcquisition,
  removeAcquisition,
  removeCustomFormat,
  removeItemFile,
  removeQualityProfile,
  resetQualitySize,
  resetQualitySizes,
  resolveName,
  resolvePath,
  previewManualImport,
  previewFileOrganization,
  refreshTarget,
  removeRequest,
  requestTitle,
  runManualImport,
  retryAcquisition,
  retryFileOrganization,
  setTargetAvailability,
  setTargetNumbering,
  setTargetMonitoring,
  setCleanupExclusion,
  startCleanupScan,
  startAcquisition,
  startSearchOperation,
  cancelSearchOperation,
  importCustomFormats,
  testCustomFormats,
  translateCustomFormats,
  unblockReleases,
  updateCustomFormat,
  updateQualityProfile,
  updateRequestDefaultAllowances,
  updateRequestDefaults,
  updateRequestsEnabled,
  createTag,
  updateQualitySizes,
  removeTag,
  updateTag,
  updateTargetTags,
} from './generated/sdk.gen'
import { client } from './generated/client.gen'
import type {
  FileOrganizationOperationResponse,
  ExportedFormatResponse,
  ManualImportPreviewResponse,
  ImportedFormatResponse,
  ManualImportRunResponse,
  MonitoringResponse,
  RemoveRootFolderErrors,
  RemoveRootFolderResponses,
  RenameRootFolderErrors,
  RenameRootFolderResponses,
  ResolutionResponse,
  TranslatedFormatResponse,
} from './generated/types.gen'
import { searchOperationsQuery, wantedItemsQuery, type WantedScope } from './queries'

function writing() {
  installHostErrors()
  return {
    baseUrl: hostBaseUrl(),
    credentials: 'same-origin' as const,
    throwOnError: true as const,
  }
}

export type FileOrganizationTarget = { owner: string; key: string }

/** Create a durable, read-only organization preview for one target. */
export function usePreviewFileOrganization(): UseMutationResult<
  FileOrganizationOperationResponse,
  Error,
  FileOrganizationTarget
> {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (target): Promise<FileOrganizationOperationResponse> =>
      (await previewFileOrganization({ ...writing(), body: { target } })).data,
    onSuccess: (operation, target) => {
      queryClient.setQueryData(['file-organization', operation.id], operation)
      void queryClient.invalidateQueries({
        queryKey: ['file-organizations', target.owner, target.key],
      })
    },
    retry: false,
  })
}

export type ApplyFileOrganizationInput = FileOrganizationTarget & {
  operationId: string
  entryIds: readonly string[]
}

/** Freeze and apply exactly the entries the reader approved in the preview. */
export function useApplyFileOrganization(): UseMutationResult<
  FileOrganizationOperationResponse,
  Error,
  ApplyFileOrganizationInput
> {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (input): Promise<FileOrganizationOperationResponse> =>
      (
        await applyFileOrganization({
          ...writing(),
          body: { entry_ids: [...input.entryIds] },
          path: { organization_id: input.operationId },
        })
      ).data,
    onSuccess: (operation, input) => {
      queryClient.setQueryData(['file-organization', operation.id], operation)
      void queryClient.invalidateQueries({
        queryKey: ['file-organizations', input.owner, input.key],
      })
      void queryClient.invalidateQueries({ queryKey: ['target', input.owner, input.key] })
    },
    retry: false,
  })
}

export type RetryFileOrganizationInput = FileOrganizationTarget & { operationId: string }

/** Retry the same frozen approved entries; the host owns what remains unresolved. */
export function useRetryFileOrganization(): UseMutationResult<
  FileOrganizationOperationResponse,
  Error,
  RetryFileOrganizationInput
> {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (input): Promise<FileOrganizationOperationResponse> =>
      (
        await retryFileOrganization({
          ...writing(),
          path: { organization_id: input.operationId },
        })
      ).data,
    onSuccess: (operation, input) => {
      queryClient.setQueryData(['file-organization', operation.id], operation)
      void queryClient.invalidateQueries({
        queryKey: ['file-organizations', input.owner, input.key],
      })
      void queryClient.invalidateQueries({ queryKey: ['target', input.owner, input.key] })
    },
    retry: false,
  })
}

export type StartCleanupScanInput = { instanceKey: string; ageDays: number }

/** Start a new durable activity snapshot; an identical active request joins on the host. */
export function useStartCleanupScan(): UseMutationResult<
  CleanupScan,
  Error,
  StartCleanupScanInput
> {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (input): Promise<CleanupScan> =>
      toCleanupScan(
        (
          await startCleanupScan({
            ...writing(),
            body: { age_days: input.ageDays, instance_key: input.instanceKey },
          })
        ).data,
      ),
    onSuccess: (scan) => {
      queryClient.setQueryData(['cleanup-scan', scan.id], scan)
      queryClient.setQueryData<readonly CleanupScan[]>(['cleanup-scans'], (current = []) =>
        [scan, ...current.filter((candidate) => candidate.id !== scan.id)].slice(0, 20),
      )
    },
    onError: () => {
      // The host may have accepted the scan before the response was lost.
      // Re-read durable receipts rather than treating transport failure as
      // proof that no newer scan exists.
      void queryClient.invalidateQueries({ queryKey: ['cleanup-scans'] })
    },
    // A transport failure leaves start outcome unknown; only an explicit new Scan tries again.
    retry: false,
  })
}

export type CleanupExclusionInput = {
  target: { owner: string; key: string }
  excluded: boolean
}

export type CleanupExclusion = CleanupExclusionInput

/** Persist one review exclusion across scans and connector instances. */
export function useSetCleanupExclusion(): UseMutationResult<
  CleanupExclusion,
  Error,
  CleanupExclusionInput
> {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (input): Promise<CleanupExclusion> => {
      const response = (
        await setCleanupExclusion({
          ...writing(),
          body: { excluded: input.excluded, target: input.target },
        })
      ).data
      return { excluded: response.excluded, target: response.target }
    },
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: ['cleanup-candidates'] }),
    retry: false,
  })
}

export type AddTargetInput = {
  candidate: MetadataCandidate
  /** The chosen root folder's path, which is how the host addresses it. */
  rootFolder: string
  profile: string
  monitored: boolean
  /** Which items to watch, one of the kind's own choices; omitted takes every one. */
  monitor?: string
  /** A movie's release stage; omitted takes the host's default (ADR-0060). */
  minimumAvailability?: string
  /** How a series is numbered; omitted takes what its metadata suggests (ADR-0098). */
  numbering?: string
}

/**
 * Add one discovered title.
 *
 * Retried on failure, which only a genuinely idempotent host operation allows:
 * the target's identity is derived from the identifier being added, so the
 * second attempt either creates it or reports the target already there. A
 * timed-out first attempt therefore cannot produce a duplicate library entry.
 *
 * Invalidation is the same narrow set every target write uses: the combined
 * library and the new target's own detail read. The calendar window a reader
 * is looking at, the queue and history are all untouched by an add.
 */
export function useAddTarget(): UseMutationResult<AddedTarget, Error, AddTargetInput> {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (input: AddTargetInput): Promise<AddedTarget> => {
      const result = await addLibraryTarget({
        ...writing(),
        body: {
          id: input.candidate.id,
          kind: input.candidate.kind,
          monitored: input.monitored,
          namespace: input.candidate.namespace,
          profile: input.profile,
          root_folder: input.rootFolder,
          ...(input.monitor === undefined ? {} : { monitor: input.monitor }),
          ...(input.minimumAvailability === undefined
            ? {}
            : { minimum_availability: input.minimumAvailability }),
          ...(input.numbering === undefined ? {} : { numbering: input.numbering }),
        },
      })
      return toAddedTarget(result.data)
    },
    onSuccess: (added, { candidate }) => {
      // Marked in the answers on hand: asking again would go to the provider.
      queryClient.setQueriesData<SearchAnswer>({ queryKey: ['metadata-search'] }, (answer) =>
        answer === undefined
          ? answer
          : {
              ...answer,
              candidates: answer.candidates.map((one) =>
                one.namespace === candidate.namespace &&
                one.id === candidate.id &&
                one.kind === candidate.kind
                  ? { ...one, held: { key: added.key, owner: added.owner } }
                  : one,
              ),
            },
      )
      invalidateTarget(queryClient, added)
      void queryClient.invalidateQueries({ queryKey: libraryResolveKey })
    },
    retry: retryTransient,
  })
}

/**
 * One target's identity, as every write below addresses it.
 *
 * `owner/key` travels as its two halves because that is what the generated
 * path operations take; the joined form is only ever a query parameter.
 */
export type TargetRef = {
  owner: string
  key: string
}

/**
 * The reads one target's write disturbs, and only those.
 *
 * A write to a target changes that target's detail page and the combined
 * library row it appears in. It does not change the calendar window a reader
 * is looking at unless monitoring moved, and it never changes another target — so a blanket clear here would refetch five pages to
 * reflect one row.
 */
function invalidateTarget(queryClient: ReturnType<typeof useQueryClient>, target: TargetRef): void {
  void queryClient.invalidateQueries({ queryKey: ['target', target.owner, target.key] })
  void queryClient.invalidateQueries({ queryKey: ['library'] })
}

/** The reads an acquisition's own lifecycle changes. */
function invalidateAcquisition(
  queryClient: ReturnType<typeof useQueryClient>,
  target: TargetRef,
): void {
  void queryClient.invalidateQueries({ queryKey: ['queue'] })
  void queryClient.invalidateQueries({ queryKey: ['history'] })
  void queryClient.invalidateQueries({ queryKey: ['target', target.owner, target.key] })
}

/**
 * The target an acquisition addressed, as the host states it.
 *
 * Both halves come from their own fields, so nothing here reconstructs an
 * identity by splitting the joined form on a separator an owner or key could
 * itself contain.
 */
function targetOf(row: QueueRow): TargetRef {
  return { key: row.key, owner: row.owner }
}

export type MonitoringInput = TargetRef & {
  /** Omitted says nothing about the target's own flag. */
  monitored?: boolean
  /** Omitted says nothing about any item. */
  items?: Readonly<Record<string, boolean>>
  /** Apply one host-owned preset to the complete current catalog. */
  preset?: MonitoringPreset
}

export type MonitoringPreset = 'all' | 'missing' | 'future' | 'none'

export type MonitoringAction = {
  preset: MonitoringPreset
  targetMonitored: boolean
  itemCount: number
  monitoredItemCount: number
  missingItemCount: number
}

export type MonitoringResult = {
  detail: TargetDetail
  action: MonitoringAction | null
}

function monitoringResult(response: MonitoringResponse): MonitoringResult {
  const action = response.monitoring
  return {
    action:
      action == null
        ? null
        : {
            itemCount: action.item_count,
            missingItemCount: action.missing_item_count,
            monitoredItemCount: action.monitored_item_count,
            preset: action.preset,
            targetMonitored: action.target_monitored,
          },
    detail: toTargetDetail(response),
  }
}

/**
 * Edit what the host monitors for a target and its items.
 *
 * Retried, because the host's write states values rather than toggling them:
 * the same request twice is the same state, so a first attempt whose response
 * was lost cannot flip monitoring back on by being repeated.
 *
 * The calendar is invalidated as well as the target, because a calendar row
 * carries its own monitored flag and is the one other read this write changes.
 */
export function useSetMonitoring(): UseMutationResult<MonitoringResult, Error, MonitoringInput> {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (input: MonitoringInput): Promise<MonitoringResult> => {
      const result = await setTargetMonitoring({
        ...writing(),
        body: {
          ...(input.monitored === undefined ? {} : { monitored: input.monitored }),
          ...(input.items === undefined ? {} : { items: { ...input.items } }),
          ...(input.preset === undefined ? {} : { preset: input.preset }),
        },
        path: { key: input.key, owner: input.owner },
      })
      return monitoringResult(result.data)
    },
    onSuccess: (result) => {
      invalidateTarget(queryClient, result.detail)
      void queryClient.invalidateQueries({ queryKey: ['calendar'] })
    },
    retry: retryTransient,
  })
}

export type AvailabilityInput = TargetRef & {
  /** One of the target's own stages. */
  minimum: string
}

/**
 * Set the release stage automatic acquisition waits for (ADR-0060).
 *
 * Retried, for the reason `useSetMonitoring` is: the write states a value, so
 * a repeated request leaves the same stage.
 */
export function useSetAvailability(): UseMutationResult<TargetDetail, Error, AvailabilityInput> {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (input: AvailabilityInput): Promise<TargetDetail> => {
      const result = await setTargetAvailability({
        ...writing(),
        body: { minimum: input.minimum },
        path: { key: input.key, owner: input.owner },
      })
      return toTargetDetail(result.data)
    },
    onSuccess: (detail) => invalidateTarget(queryClient, detail),
    retry: retryTransient,
  })
}

export type NumberingInput = TargetRef & {
  /** One of the target's own choices. */
  numbering: string
}

/** Set how a title's items are numbered (ADR-0098); retried as `useSetAvailability` is. */
export function useSetNumbering(): UseMutationResult<TargetDetail, Error, NumberingInput> {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (input: NumberingInput): Promise<TargetDetail> => {
      const result = await setTargetNumbering({
        ...writing(),
        body: { numbering: input.numbering },
        path: { key: input.key, owner: input.owner },
      })
      return toTargetDetail(result.data)
    },
    onSuccess: (detail) => invalidateTarget(queryClient, detail),
    retry: retryTransient,
  })
}

export type ProfileAssignmentInput = TargetRef & {
  /**
   * The profile key this target should select releases with, or null to drop
   * its own assignment so it inherits the default again.
   *
   * Always sent, never omitted: the host requires the field precisely so that a
   * body saying nothing is refused rather than answered with a no-op that reads
   * like a successful edit.
   */
  profile: string | null
}

/** Both halves of the answer: what was assigned, and what is now in force. */
export type ProfileAssignment = {
  target: string
  assigned: string | null
  effective: QualityProfileRow
}

/**
 * Assign one target's quality profile, or clear it back to the default.
 *
 * Retried, for the reason `useSetMonitoring` is: the write states a value
 * rather than toggling one, so the same request twice leaves the same
 * assignment and a lost response cannot undo itself by being repeated.
 *
 * The host answers with the effective profile as well as the assigned one, so
 * a caller that just cleared an assignment learns which default it inherited
 * without asking a second time.
 */
export function useSaveQualityProfileAssignment(): UseMutationResult<
  ProfileAssignment,
  Error,
  ProfileAssignmentInput
> {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (input: ProfileAssignmentInput): Promise<ProfileAssignment> => {
      const result = await assignQualityProfile({
        ...writing(),
        body: { profile: input.profile, target: `${input.owner}/${input.key}` },
      })
      return {
        assigned: result.data.assigned,
        effective: toQualityProfile(result.data.effective),
        target: result.data.target,
      }
    },
    // The library row carries the profile a target selects with, so it moves
    // with the assignment; `invalidateTarget` covers that.
    onSuccess: (_assignment, input) => invalidateTarget(queryClient, input),
    retry: retryTransient,
  })
}

export type AcquisitionInput = TargetRef & {
  items: readonly string[]
}

function sameSearchScope(operation: SearchOperation, input: AcquisitionInput): boolean {
  const requested = [...new Set(input.items)].sort()
  return (
    operation.target === `${input.owner}/${input.key}` &&
    operation.category === '' &&
    operation.items.length === requested.length &&
    operation.items.every((item, index) => item === requested[index])
  )
}

function searchProgress(operation: SearchOperation): number {
  if (operation.state === 'queued') return 0
  return searchOperationActive(operation) ? 1 : 2
}

/**
 * The further of two accounts of one search.
 *
 * A start's answer can arrive after a read that already saw the search run or
 * finish, so it never takes a cached row back.
 */
function furtherSearch(
  cached: SearchOperation | undefined,
  answered: SearchOperation,
): SearchOperation {
  if (cached === undefined) return answered
  if (searchProgress(answered) <= searchProgress(cached)) return cached
  return { ...answered, cancelRequested: answered.cancelRequested || cached.cancelRequested }
}

function rememberSearchOperation(
  queryClient: ReturnType<typeof useQueryClient>,
  operation: SearchOperation,
): void {
  // Before the cache: a view with nothing cached yet still has to know.
  recordSubmittedSearch(queryClient, operation.id)
  for (const [queryKey, current] of queryClient.getQueriesData<readonly SearchOperation[]>({
    queryKey: ['search-operations'],
  })) {
    const scope = queryKey[1]
    if (!Array.isArray(scope) || !scope.includes(operation.target) || current === undefined)
      continue
    queryClient.setQueryData<readonly SearchOperation[]>(
      queryKey,
      [
        furtherSearch(
          current.find((candidate) => candidate.id === operation.id),
          operation,
        ),
        ...current.filter((candidate) => candidate.id !== operation.id),
      ].sort((left, right) => right.created.localeCompare(left.created)),
    )
  }
}

async function submitDurableSearch(
  queryClient: ReturnType<typeof useQueryClient>,
  input: AcquisitionInput,
): Promise<SearchOperation> {
  const target = `${input.owner}/${input.key}`
  const before = new Set(
    queryClient
      .getQueriesData<readonly SearchOperation[]>({ queryKey: ['search-operations'] })
      .flatMap(([, operations]) => operations ?? [])
      .map((operation) => operation.id),
  )
  try {
    return toSearchOperation(
      (
        await startSearchOperation({
          ...writing(),
          body: { items: [...input.items], target },
        })
      ).data,
    )
  } catch (error) {
    try {
      const recovery = searchOperationsQuery([target])
      await queryClient.invalidateQueries({ queryKey: recovery.queryKey, refetchType: 'none' })
      const recovered = await queryClient.fetchQuery(recovery)
      const operation = recovered.find(
        (candidate) =>
          sameSearchScope(candidate, input) &&
          (candidate.state === 'queued' ||
            candidate.state === 'running' ||
            !before.has(candidate.id)),
      )
      if (operation !== undefined) return operation
    } catch {
      // Preserve the submission error. The status read has its own visible state.
    }
    throw error
  }
}

/** Submit durable automatic work and recover a lost response from target status. */
export function useStartSearchOperation(): UseMutationResult<
  SearchOperation,
  Error,
  AcquisitionInput
> {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (input): Promise<SearchOperation> => submitDurableSearch(queryClient, input),
    onSuccess: (operation, input) => {
      rememberSearchOperation(queryClient, operation)
      invalidateAcquisition(queryClient, input)
    },
    // Every read of searches, not this title's alone: Wanted reads many titles
    // in one, under a key of its own.
    onSettled: () => {
      void queryClient.invalidateQueries({ queryKey: ['search-operations'] })
    },
    retry: false,
  })
}

/** The parts of one title to search, each as a search of its own. */
export type SearchPartsInput = {
  key: string
  owner: string
  parts: readonly (readonly string[])[]
}

/**
 * One search per part, in order, as Sonarr's series search runs its seasons.
 *
 * A search settles on one release (ADR-0044), so one over every season would
 * download for one of them. A refused start stops the rest; the ones already
 * started keep running and say so in the title's own search status.
 */
export function useStartSearchOperations(): UseMutationResult<
  readonly SearchOperation[],
  Error,
  SearchPartsInput
> {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async ({ key, owner, parts }) => {
      const started: SearchOperation[] = []
      for (const items of parts) {
        const operation = await submitDurableSearch(queryClient, { items: [...items], key, owner })
        rememberSearchOperation(queryClient, operation)
        started.push(operation)
      }
      return started
    },
    onSettled: (_operations, _error, { key, owner }) => {
      invalidateAcquisition(queryClient, { key, owner })
      void queryClient.invalidateQueries({ queryKey: ['search-operations'] })
      void queryClient.invalidateQueries({ queryKey: libraryResolveKey })
    },
    retry: false,
  })
}

export function useCancelSearchOperation(): UseMutationResult<SearchOperation, Error, string> {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (operationId): Promise<SearchOperation> =>
      toSearchOperation(
        (
          await cancelSearchOperation({
            ...writing(),
            path: { operation_id: operationId },
          })
        ).data,
      ),
    onSettled: () => {
      void queryClient.invalidateQueries({ queryKey: ['search-operations'] })
    },
    retry: retryTransient,
  })
}

/**
 * The automatic search: ask the host to decide and grab for these items.
 *
 * Never retried. This starts a transfer, and a second attempt whose first
 * response was merely lost would start a second one — the host has no request
 * identity to recognise the repeat by, so the safe behaviour is to report the
 * failure and let a person look at the queue.
 */
export function useStartAcquisition(): UseMutationResult<QueueRow, Error, AcquisitionInput> {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (input: AcquisitionInput): Promise<QueueRow> => {
      const result = await startAcquisition({
        ...writing(),
        body: { items: [...input.items], target: `${input.owner}/${input.key}` },
      })
      return toQueueRow(result.data)
    },
    onSuccess: (_row, input) => {
      invalidateAcquisition(queryClient, input)
      void queryClient.invalidateQueries({ queryKey: ['release-candidates'] })
    },
    retry: false,
  })
}

export type GrabInput = AcquisitionInput & {
  candidate: ReleaseCandidateRow
}

/** Grab one release a person chose. Not retried, for the same reason. */
export function useGrabRelease(): UseMutationResult<QueueRow, Error, GrabInput> {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (input: GrabInput): Promise<QueueRow> => {
      const result = await grabRelease({
        ...writing(),
        body: { candidate: input.candidate.id },
      })
      return toQueueRow(result.data)
    },
    onSuccess: (_row, input) => {
      invalidateAcquisition(queryClient, input)
      void queryClient.invalidateQueries({ queryKey: ['release-candidates'] })
    },
    retry: false,
  })
}

/**
 * Import a completed transfer.
 *
 * Retried, because the host's import is idempotent: an acquisition already
 * imported answers with the same record rather than importing twice, which is
 * what makes a lost response safe to repeat.
 */
export function useImportAcquisition(): UseMutationResult<QueueRow, Error, string> {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (acquisition: string): Promise<QueueRow> => {
      const result = await importAcquisition({
        ...writing(),
        path: { acquisition_id: acquisition },
      })
      return toQueueRow(result.data)
    },
    onSuccess: (row) => {
      invalidateAcquisition(queryClient, targetOf(row))
      // An import is the one queue action that changes what is on disk, so the
      // library's file counts move with it — and with it, what an open manual
      // search considers an upgrade.
      void queryClient.invalidateQueries({ queryKey: ['library'] })
      void queryClient.invalidateQueries({ queryKey: ['release-candidates'] })
    },
    retry: retryTransient,
  })
}

/** Search and grab again, as a new queue entry. Starts a transfer: not retried. */
export function useRetryAcquisition(): UseMutationResult<QueueRow, Error, string> {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (acquisition: string): Promise<QueueRow> => {
      const result = await retryAcquisition({
        ...writing(),
        path: { acquisition_id: acquisition },
      })
      return toQueueRow(result.data)
    },
    onSuccess: (row) => invalidateAcquisition(queryClient, targetOf(row)),
    retry: false,
  })
}

export type RemoveAcquisitionInput = {
  acquisition: string
  deleteData: boolean
}

/**
 * Clear one queue entry.
 *
 * Not retried: the entry is gone after the first success, so a repeat would
 * report a missing acquisition and turn a completed removal into a visible
 * failure.
 */
export function useRemoveAcquisition(): UseMutationResult<
  RemovedAcquisition,
  Error,
  RemoveAcquisitionInput
> {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (input: RemoveAcquisitionInput): Promise<RemovedAcquisition> => {
      const result = await removeAcquisition({
        ...writing(),
        path: { acquisition_id: input.acquisition },
        query: { delete_data: input.deleteData },
      })
      return toRemovedAcquisition(result.data)
    },
    onSuccess: (removed) => invalidateAcquisition(queryClient, targetOf(removed.acquisition)),
    retry: false,
  })
}

export type BlockReleasesInput = {
  /** Each acquisition and the release name its outcome is reported under. */
  acquisitions: readonly { id: string; label: string }[]
  reason?: string
  /** Clear each queue entry and cancel its transfer. */
  remove: boolean
  /** Only with `remove`: also delete the downloaded data. */
  deleteData: boolean
  /** Search again for exactly the blocked entry's items. */
  search: boolean
}

/**
 * Block the releases of the chosen acquisitions (ADR-0046).
 *
 * One request for the whole selection: the host blocks, removes and searches
 * per acquisition and reports every outcome, so partial failures are named
 * rather than inferred. Not retried: blocking is idempotent, but a repeated
 * removal or search is not.
 */
export function useBlockReleases(): UseMutationResult<BlockResult, Error, BlockReleasesInput> {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (input: BlockReleasesInput): Promise<BlockResult> => {
      const result = await blockReleases({
        ...writing(),
        body: {
          acquisitions: input.acquisitions.map((subject) => subject.id),
          delete_data: input.deleteData,
          reason: input.reason ?? '',
          remove: input.remove,
          search: input.search,
        },
      })
      const labels = new Map(input.acquisitions.map((subject) => [subject.id, subject.label]))
      // Empty for an id nobody sent: the renderer names it neutrally.
      return toBlockResult(result.data, (id) => labels.get(id) ?? '')
    },
    onSuccess: (result) => {
      void queryClient.invalidateQueries({ queryKey: ['blocklist'] })
      void queryClient.invalidateQueries({ queryKey: ['release-candidates'] })
      void queryClient.invalidateQueries({ queryKey: ['search-operations'] })
      // Also when nothing was blocked: an acquisition removed since the page
      // loaded fails as unknown, and the refreshed queue and history rows then
      // stop offering to block it.
      void queryClient.invalidateQueries({ queryKey: ['queue'] })
      void queryClient.invalidateQueries({ queryKey: ['history'] })
      const targets = new Map<string, TargetRef>()
      for (const outcome of result.outcomes) {
        if (outcome.entry !== null) {
          targets.set(outcome.entry.target, { key: outcome.entry.key, owner: outcome.entry.owner })
        }
      }
      for (const target of targets.values()) invalidateAcquisition(queryClient, target)
    },
    retry: false,
  })
}

export type UnblockResult = {
  removed: readonly BlocklistRow[]
  /** Requested ids no entry answered to: already unblocked elsewhere. */
  missing: readonly string[]
}

/**
 * Forget blocklist entries, so the next search may choose their releases.
 *
 * Retried: unblocking an entry that is already gone is reported as missing,
 * not as a failure, so a repeat after a lost answer changes nothing.
 */
export function useUnblockReleases(): UseMutationResult<UnblockResult, Error, readonly string[]> {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (ids: readonly string[]): Promise<UnblockResult> => {
      const result = await unblockReleases({ ...writing(), body: { ids: [...ids] } })
      return { missing: result.data.missing, removed: result.data.removed.map(toBlocklistRow) }
    },
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['blocklist'] })
      void queryClient.invalidateQueries({ queryKey: ['release-candidates'] })
    },
    retry: retryTransient,
  })
}

export type ItemFileInput = TargetRef & {
  item: string
  deleteFile?: boolean
}

export type ItemFilesInput = TargetRef & {
  items: readonly string[]
  deleteFile?: boolean
}

/**
 * Remove the files recorded for several of one target's items.
 *
 * The host removes one item's file per request, so the selection is walked one
 * request at a time and every item answers for itself: a request that failed
 * outright is reported as that item's failure, not as the whole batch's, and
 * the items after it are still attempted.
 */
export function useRemoveItemFiles(): UseMutationResult<
  readonly FileRemovalResult[],
  Error,
  ItemFilesInput
> {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (input: ItemFilesInput): Promise<readonly FileRemovalResult[]> => {
      const outcomes: FileRemovalResult[] = []
      for (const item of input.items) {
        try {
          const result = await removeItemFile({
            ...writing(),
            path: { item, key: input.key, owner: input.owner },
            query: { delete_file: input.deleteFile ?? false },
          })
          outcomes.push({
            error: result.data.error ?? null,
            item: result.data.item,
            path: result.data.path,
            recordRemoved: result.data.record_removed,
            status: result.data.status,
          })
        } catch (error) {
          outcomes.push({
            error: error instanceof Error ? error.message : String(error),
            item,
            path: '',
            recordRemoved: false,
            status: 'failed',
          })
        }
      }
      return outcomes
    },
    onSettled: (_outcomes, _error, input) => {
      invalidateTarget(queryClient, input)
      void queryClient.invalidateQueries({ queryKey: ['release-candidates'] })
    },
    retry: false,
  })
}

/** Remove one item's file record, optionally deleting the managed file first. */
export function useRemoveItemFile(): UseMutationResult<FileRemovalResult, Error, ItemFileInput> {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (input: ItemFileInput): Promise<FileRemovalResult> => {
      const result = await removeItemFile({
        ...writing(),
        path: { item: input.item, key: input.key, owner: input.owner },
        query: { delete_file: input.deleteFile ?? false },
      })
      return {
        error: result.data.error ?? null,
        item: result.data.item,
        path: result.data.path,
        recordRemoved: result.data.record_removed,
        status: result.data.status,
      }
    },
    onSuccess: (_removed, input) => {
      invalidateTarget(queryClient, input)
      // A manual search judges every release against the file already present,
      // so forgetting that file changes every verdict an open panel is showing.
      void queryClient.invalidateQueries({ queryKey: ['release-candidates'] })
    },
    retry: false,
  })
}

/** What a catalog refresh found: new items, and items kept the provider no longer lists. */
export type TargetRefreshResult = { added: number; retained: number; title: string }

/**
 * Re-read one target's catalog from its metadata provider.
 *
 * Not retried: the host performs a provider lookup, and a refused refresh
 * (no external id, no provider) would be refused again. The host also
 * publishes a change-feed invalidation; this invalidates the same reads
 * directly so the result shows without waiting for the feed.
 */
export function useRefreshTarget(): UseMutationResult<TargetRefreshResult, Error, TargetRef> {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (input: TargetRef): Promise<TargetRefreshResult> => {
      const result = await refreshTarget({
        ...writing(),
        path: { key: input.key, owner: input.owner },
      })
      return {
        added: result.data.added,
        retained: result.data.retained,
        title: result.data.title,
      }
    },
    onSuccess: (_result, input) => {
      invalidateTarget(queryClient, input)
      void queryClient.invalidateQueries({ queryKey: ['wanted'] })
      void queryClient.invalidateQueries({ queryKey: ['calendar'] })
    },
    retry: false,
  })
}

/** A selected title: the host's `owner/key` and the title results name it by. */
export type TitledTarget = { target: string; title: string }

/**
 * The selection's title for an answered target. An answer for a
 * target nobody sent has no title here: empty, for the renderer to name
 * neutrally, never the key.
 */
function titles(targets: readonly TitledTarget[]): (target: string) => string {
  const named = new Map(targets.map((entry) => [entry.target, entry.title]))
  return (target) => named.get(target) ?? ''
}

/**
 * Configuration writes.
 *
 * Two things separate these from the target writes above. Their reads are
 * small, whole lists rather than pages, so a write invalidates the one list it
 * changed and nothing else. And they are not idempotent in the way monitoring
 * is: creating a root folder twice is a conflict the host reports, so none of
 * them is retried — a repeat would turn a successful write whose response was
 * lost into an error a person would act on.
 */

export type RootFolderInput = {
  path: string
  /** Absent when the folder goes unnamed; the path alone then identifies it. */
  name?: string
}

export function useAddRootFolder(): UseMutationResult<RootFolderRow, Error, RootFolderInput> {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (input: RootFolderInput): Promise<RootFolderRow> =>
      toRootFolder((await addRootFolder({ ...writing(), body: input })).data),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['root-folders'] })
      void queryClient.invalidateQueries({ queryKey: sessionKey })
    },
    retry: false,
  })
}

/**
 * A root folder's address. The generated client encodes a path parameter
 * whole, turning each `/` into `%2F`, which a front proxy may refuse before
 * the host sees it (Apache does by default). Each segment is encoded on its
 * own and the separators stay raw; the host restores a leading `/` a proxy
 * merged away.
 */
export function rootFolderUrl(path: string): string {
  return `/api/v1/root-folders/${path.split('/').map(encodeURIComponent).join('/')}`
}

export type RootFolderNameInput = {
  path: string
  /** Null clears the label. */
  name: string | null
}

/** Relabel a folder; its path, and everything stored under it, stay put. */
export function useRenameRootFolder(): UseMutationResult<
  RootFolderRow,
  Error,
  RootFolderNameInput
> {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async ({ name, path }: RootFolderNameInput): Promise<RootFolderRow> =>
      toRootFolder(
        (
          await client.put<RenameRootFolderResponses, RenameRootFolderErrors, true>({
            ...writing(),
            body: { name },
            headers: { 'Content-Type': 'application/json' },
            url: rootFolderUrl(path),
          })
        ).data,
      ),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: ['root-folders'] }),
    retry: false,
  })
}

/**
 * Forget where content sits. The content itself is untouched — the host keeps
 * every target under a removed folder, it just stops naming a root for them.
 */
export function useRemoveRootFolder(): UseMutationResult<string, Error, string> {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (path: string): Promise<string> => {
      await client.delete<RemoveRootFolderResponses, RemoveRootFolderErrors, true>({
        ...writing(),
        url: rootFolderUrl(path),
      })
      return path
    },
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['root-folders'] })
      // A target's stored path is read against the folder list on its detail
      // page, so the rows that named this root now describe an unknown one.
      void queryClient.invalidateQueries({ queryKey: ['target'] })
      void queryClient.invalidateQueries({ queryKey: sessionKey })
    },
    retry: false,
  })
}

export type QualityProfileInput = {
  /** Empty on a create: the host derives the key from the name. */
  key: string
  name: string
  /** The quality domain its definitions come from. */
  domain: string
  groups: readonly (readonly string[])[]
  language: string | null
  formatScores: Readonly<Record<string, number>>
  minFormatScore: number
  cutoff: string | null
  cutoffFormatScore: number
  upgradeAllowed: boolean
  minUpgradeFormatScore: number
  /** Whether this key already exists. A create and an edit are different calls. */
  existing: boolean
}

function profileBody(input: QualityProfileInput) {
  return {
    cutoff: input.cutoff,
    cutoff_format_score: input.cutoffFormatScore,
    domain: input.domain,
    format_scores: { ...input.formatScores },
    groups: input.groups.map((group) => [...group]),
    key: input.key === '' ? null : input.key,
    language: input.language,
    min_format_score: input.minFormatScore,
    min_upgrade_format_score: input.minUpgradeFormatScore,
    name: input.name,
    upgrade_allowed: input.upgradeAllowed,
  }
}

/**
 * Create or replace one profile.
 *
 * Which of the two it is comes from the caller rather than from a failed
 * create: the form already knows whether it opened on an existing profile, and
 * discovering it by provoking a conflict would write an error into the host's
 * log for every ordinary edit.
 */
export function useSaveQualityProfile(): UseMutationResult<
  QualityProfileRow,
  Error,
  QualityProfileInput
> {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (input: QualityProfileInput): Promise<QualityProfileRow> => {
      const body = profileBody(input)
      const result = input.existing
        ? await updateQualityProfile({ ...writing(), body, path: { key: input.key } })
        : await addQualityProfile({ ...writing(), body })
      return toQualityProfile(result.data)
    },
    onSuccess: () => invalidateProfiles(queryClient),
    retry: false,
  })
}

/** A profile no target is assigned to. The host refuses one that is in use. */
export function useRemoveQualityProfile(): UseMutationResult<string, Error, string> {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (key: string): Promise<string> => {
      await removeQualityProfile({ ...writing(), path: { key } })
      return key
    },
    onSuccess: () => invalidateProfiles(queryClient),
    retry: false,
  })
}

/**
 * The reads a profile edit changes: the list itself, and every target, whose
 * effective profile is resolved from it.
 */
function invalidateProfiles(queryClient: ReturnType<typeof useQueryClient>): void {
  void queryClient.invalidateQueries({ queryKey: ['quality-profiles'] })
  void queryClient.invalidateQueries({ queryKey: ['target'] })
  void queryClient.invalidateQueries({ queryKey: sessionKey })
}

export type CustomFormatInput = {
  /** Empty on a create: the host derives the key from the name. */
  key: string
  name: string
  enabled: boolean
  includeWhenRenaming: boolean
  /** Media kinds whose releases the format judges; empty defaults on create or keeps current kinds on update. */
  mediaKinds: readonly string[]
  specifications: readonly {
    kind: string
    parameters: Readonly<Record<string, string>>
    negate: boolean
    required: boolean
    label: string
  }[]
  existing: boolean
}

export function useSaveCustomFormat(): UseMutationResult<
  CustomFormatRow,
  Error,
  CustomFormatInput
> {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (input: CustomFormatInput): Promise<CustomFormatRow> => {
      const body = {
        enabled: input.enabled,
        include_when_renaming: input.includeWhenRenaming,
        key: input.key === '' ? null : input.key,
        media_kinds: [...input.mediaKinds],
        name: input.name,
        specifications: input.specifications.map((entry) => ({
          kind: entry.kind,
          label: entry.label,
          negate: entry.negate,
          parameters: { ...entry.parameters },
          required: entry.required,
        })),
      }
      const result = input.existing
        ? await updateCustomFormat({ ...writing(), body, path: { key: input.key } })
        : await addCustomFormat({ ...writing(), body })
      return toCustomFormat(result.data)
    },
    onSuccess: () => invalidateFormats(queryClient),
    retry: false,
  })
}

export function useRemoveCustomFormat(): UseMutationResult<string, Error, string> {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (key: string): Promise<string> => {
      await removeCustomFormat({ ...writing(), path: { key } })
      return key
    },
    onSuccess: () => invalidateFormats(queryClient),
    retry: false,
  })
}

/** A format edit changes what every profile scores, so both lists are stale. */
function invalidateFormats(queryClient: ReturnType<typeof useQueryClient>): void {
  void queryClient.invalidateQueries({ queryKey: ['custom-formats'] })
  void queryClient.invalidateQueries({ queryKey: ['quality-profiles'] })
}

export type FormatTestInput = {
  title: string
  /** Bytes, for the size specifications a title cannot carry. */
  size: number | null
  profile: string | null
  /** Explain only the formats judging this media kind; every format when null. */
  mediaKind: string | null
}

/**
 * Ask the host what the stored formats say about one release.
 *
 * A mutation rather than a query, because it is a question a person asks
 * deliberately: nothing here is cached, refetched on focus, or run because a
 * panel opened. It stores nothing either, so it is safely retried.
 */
export function useTestFormats(): UseMutationResult<FormatTestResult, Error, FormatTestInput> {
  return useMutation({
    mutationFn: async (input: FormatTestInput): Promise<FormatTestResult> =>
      toFormatTest(
        (
          await testCustomFormats({
            ...writing(),
            body: {
              media_kind: input.mediaKind,
              profile: input.profile,
              size: input.size,
              title: input.title,
            },
          })
        ).data,
      ),
    retry: retryTransient,
  })
}

export type FormatTransferInput = {
  /** Which application's numbering the documents speak. Never defaulted. */
  surface: string
}

export type FormatTranslateInput = FormatTransferInput & {
  documents: readonly Readonly<Record<string, unknown>>[]
  replace: boolean
  /** The kinds the formats will judge; empty defaults to movie and tv. */
  mediaKinds: readonly string[]
}

/**
 * What upstream documents would become here, decided without writing anything.
 *
 * The translation is the host's, and only the host's. It used to be the
 * browser's as well — the language table, the per-surface source ids, the
 * gibibyte conversion — which is two implementations of one mapping that have
 * to agree forever, and precisely what PLAN §Phase 3 forbids. The compat write
 * could not be used because it refuses a whole document at the first condition
 * it cannot express; the answer was for the native surface to grow a route
 * that reports instead of raising, not for the client to keep a second copy.
 *
 * Nothing is stored, so this is safely retried. The answer carries each
 * format's specifications in the shape the ordinary per-format write accepts,
 * which is what lets a caller store exactly what it previewed rather than
 * re-sending the document and trusting it to translate the same way twice.
 */
export function useTranslateCustomFormats(): UseMutationResult<
  readonly TranslatedFormatResponse[],
  Error,
  FormatTranslateInput
> {
  return useMutation({
    mutationFn: async (input: FormatTranslateInput): Promise<readonly TranslatedFormatResponse[]> =>
      (
        await translateCustomFormats({
          ...writing(),
          body: {
            documents: input.documents.map((document) => ({ ...document })),
            media_kinds: [...input.mediaKinds],
            replace: input.replace,
            surface: input.surface,
          },
        })
      ).data.formats,
    retry: retryTransient,
  })
}

/**
 * Translate and store documents in one host call, the host reporting on each.
 *
 * The page otherwise stores what a translation previewed through the
 * per-format routes. This is for the one write those routes cannot make: a
 * replace scoped to fewer media kinds than the stored format judges, which the
 * host answers by forking that format for the chosen kinds.
 */
export function useImportCustomFormats(): UseMutationResult<
  readonly ImportedFormatResponse[],
  Error,
  FormatTranslateInput
> {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (input: FormatTranslateInput): Promise<readonly ImportedFormatResponse[]> =>
      (
        await importCustomFormats({
          ...writing(),
          body: {
            documents: input.documents.map((document) => ({ ...document })),
            media_kinds: [...input.mediaKinds],
            replace: input.replace,
            surface: input.surface,
          },
        })
      ).data.formats,
    onSuccess: () => invalidateFormats(queryClient),
    retry: false,
  })
}

export type FormatExportInput = FormatTransferInput & {
  /** The formats to write out; empty asks for every stored one. */
  keys: readonly string[]
}

/**
 * Stored formats written back out as upstream documents.
 *
 * The inverse of the translation and, for the same reason, the host's: a
 * client that built the document itself would be the second implementation
 * again, in the direction where the mistake is quieter — an export nobody
 * validates until another application reads it.
 *
 * The response shape is the host's own, unmapped, on the precedent
 * `useResolve` sets: one page reads this, and a second vocabulary for the same
 * fields would only be somewhere for the two to disagree.
 */
export function useExportCustomFormats(): UseMutationResult<
  readonly ExportedFormatResponse[],
  Error,
  FormatExportInput
> {
  return useMutation({
    mutationFn: async (input: FormatExportInput): Promise<readonly ExportedFormatResponse[]> =>
      (
        await exportCustomFormats({
          ...writing(),
          body: { keys: [...input.keys], surface: input.surface },
        })
      ).data.formats,
    retry: retryTransient,
  })
}

export type ResolveMode = 'name' | 'path'

export type ResolveInput = {
  /** The release title, or the path, exactly as the reader pasted it. */
  input: string
  mode: ResolveMode
  /** The `owner/key` targets the question is narrowed to; empty asks them all. */
  targets: readonly string[]
}

/**
 * How this host reads one title, and what that reading claims.
 *
 * A mutation rather than a query even though it changes nothing on the host,
 * for the same reason the format tester is one: it is a question a person asks
 * on purpose, and an answer that refetched itself because a panel scrolled back
 * into view would rewrite what the reader was studying. The two host routes
 * differ only in how the input is tokenised, so the mode picks the operation
 * rather than duplicating the hook.
 *
 * The host's own response shape is returned unmapped. The projection layer in
 * `reads.ts` earns its keep where several surfaces share a row; one page reads
 * this, and a second vocabulary for the same fields would only be a place for
 * the two to disagree.
 */
export function useResolve(): UseMutationResult<ResolutionResponse, Error, ResolveInput> {
  return useMutation({
    mutationFn: async (input: ResolveInput): Promise<ResolutionResponse> => {
      const operation = input.mode === 'path' ? resolvePath : resolveName
      const result = await operation({
        ...writing(),
        body: { input: input.input, targets: [...input.targets] },
      })
      return result.data
    },
    retry: retryTransient,
  })
}

export type ProviderInput = {
  notificationEvents?: readonly string[] | null
  tagIds?: readonly number[]
  kind: ProviderKind
  /** The stored instance's key; `null` adds one, keyed by the host from `name`. */
  key: string | null
  name: string
  pluginId: string
  configSchemaVersion: number
  configuration: Readonly<Record<string, string>>
  enabled: boolean
  retainSecretFields: readonly string[]
}

export function useSaveProvider(): UseMutationResult<PluginInstanceRow, Error, ProviderInput> {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (input: ProviderInput): Promise<PluginInstanceRow> => {
      const operations = providerOperations(input.kind)
      const body = {
        ...(input.kind === 'notifier'
          ? {
              notification_events:
                input.notificationEvents == null ? null : [...input.notificationEvents],
            }
          : {}),
        config_schema_version: input.configSchemaVersion,
        configuration: { ...input.configuration },
        enabled: input.enabled,
        name: input.name,
        plugin_id: input.pluginId,
        ...(input.kind === 'indexer' && input.tagIds !== undefined
          ? { tag_ids: [...input.tagIds] }
          : {}),
      }
      const result =
        input.key !== null
          ? await operations.update({
              ...writing(),
              body: {
                ...body,
                key: input.key,
                retain_secret_fields: [...input.retainSecretFields],
              },
              path: { key: input.key },
            })
          : await operations.add({ ...writing(), body })
      return toPluginInstance(result.data)
    },
    onSuccess: (_instance, input) => invalidateProviders(queryClient, input.kind),
    retry: false,
  })
}

export type SaveQualitySizeInput = {
  kind: string
  definition: string
  minimum: number
  maximum: number | null
  /** Always stated: null prefers the largest. */
  preferred: number | null
}

/**
 * Store the held limits in one write; the host validates every entry before
 * storing any and answers the whole table as it now stands.
 */
export function useSaveQualitySizes(): UseMutationResult<
  readonly QualitySizeRow[],
  Error,
  readonly SaveQualitySizeInput[]
> {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (input) =>
      (await updateQualitySizes({ ...writing(), body: [...input] })).data.map(toQualitySize),
    onSuccess: (rows) => queryClient.setQueryData(['quality-sizes'], rows),
    retry: false,
  })
}

export type ResetQualitySizeInput = { kind: string; definition: string }

/** Forget one stored limit, so it reads the captured upstream default again. */
export function useResetQualitySize(): UseMutationResult<
  readonly QualitySizeRow[],
  Error,
  ResetQualitySizeInput
> {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (input) =>
      (
        await resetQualitySize({
          ...writing(),
          path: { definition: input.definition, kind: input.kind },
        })
      ).data.map(toQualitySize),
    onSuccess: (rows) => queryClient.setQueryData(['quality-sizes'], rows),
    retry: false,
  })
}

/** Forget every stored limit of every kind in one write (ADR-0048). */
export function useResetQualitySizes(): UseMutationResult<readonly QualitySizeRow[], Error, void> {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async () => (await resetQualitySizes({ ...writing() })).data.map(toQualitySize),
    onSuccess: (rows) => queryClient.setQueryData(['quality-sizes'], rows),
    retry: false,
  })
}

export type SaveTagInput = { id?: number; label: string }

export function useSaveTag(): UseMutationResult<TagRow, Error, SaveTagInput> {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (input) =>
      toTag(
        (
          await (input.id === undefined
            ? createTag({ ...writing(), body: { label: input.label } })
            : updateTag({ ...writing(), body: { label: input.label }, path: { tag_id: input.id } }))
        ).data,
      ),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: ['tags'] }),
    retry: false,
  })
}

export function useRemoveTag(): UseMutationResult<number, Error, number> {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (id) => {
      await removeTag({ ...writing(), path: { tag_id: id } })
      return id
    },
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: ['tags'] }),
    retry: false,
  })
}

export type TargetTagsInput = TargetRef & { tagIds: readonly number[] }

export function useSaveTargetTags(): UseMutationResult<readonly number[], Error, TargetTagsInput> {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (input) =>
      (
        await updateTargetTags({
          ...writing(),
          body: { tag_ids: [...input.tagIds] },
          path: { key: input.key, owner: input.owner },
        })
      ).data.tag_ids,
    onSuccess: (_ids, input) => invalidateTarget(queryClient, input),
    retry: false,
  })
}

export type ProviderRef = {
  kind: ProviderKind
  key: string
}

export function useRemoveProvider(): UseMutationResult<ProviderRef, Error, ProviderRef> {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (input: ProviderRef): Promise<ProviderRef> => {
      await providerOperations(input.kind).remove({ ...writing(), path: { key: input.key } })
      return input
    },
    onSuccess: (input) => invalidateProviders(queryClient, input.kind),
    retry: false,
  })
}

export type ProviderTestInput = {
  kind: ProviderKind
  pluginId: string
  configSchemaVersion: number
  configuration: Readonly<Record<string, string>>
  instanceKey: string | null
  retainSecretFields: readonly string[]
}

/**
 * Try a candidate configuration before storing it.
 *
 * The host builds the adapter, probes it and throws it away, so this is asked
 * of a form's current values rather than of a stored instance — which is what
 * makes it useful while a person is still typing them.
 */
export function useTestProvider(): UseMutationResult<InstanceTestResult, Error, ProviderTestInput> {
  return useMutation({
    mutationFn: async (input: ProviderTestInput): Promise<InstanceTestResult> =>
      toInstanceTest(
        (
          await providerOperations(input.kind).test({
            ...writing(),
            body: {
              config_schema_version: input.configSchemaVersion,
              configuration: { ...input.configuration },
              instance_key: input.instanceKey,
              plugin_id: input.pluginId,
              retain_secret_fields: [...input.retainSecretFields],
            },
          })
        ).data,
      ),
    retry: false,
  })
}

function invalidateProviders(
  queryClient: ReturnType<typeof useQueryClient>,
  kind: ProviderKind,
): void {
  void queryClient.invalidateQueries({ queryKey: ['providers', kind] })
  // Another set of sources, or another credential, may answer a search differently.
  if (kind === 'metadata-provider')
    void queryClient.invalidateQueries({ queryKey: ['metadata-search'] })
  void queryClient.invalidateQueries({ queryKey: sessionKey })
}

export type BulkEditInput = {
  targets: readonly TitledTarget[]
  /** Omitted says nothing about monitoring. */
  monitored?: boolean
  /**
   * Omitted leaves every assignment alone; `null` clears them so the targets
   * inherit the default profile again. The host distinguishes the two by
   * whether the field was sent, so this mutation must too.
   */
  profile?: string | null
  /** Omitted leaves how each title is numbered alone (ADR-0098). */
  numbering?: string
}

/**
 * One editorial decision applied to a selection.
 *
 * Not retried: the host applies what it can and reports each target's outcome,
 * so a failure here is an answer to read rather than a request to repeat.
 */
export function useBulkEdit(): UseMutationResult<BulkEditResult, Error, BulkEditInput> {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (input: BulkEditInput): Promise<BulkEditResult> =>
      toBulkEditResult(
        (
          await bulkEditTargets({
            ...writing(),
            body: {
              targets: input.targets.map((entry) => entry.target),
              ...(input.monitored === undefined ? {} : { monitored: input.monitored }),
              ...('profile' in input ? { profile: input.profile ?? null } : {}),
              ...(input.numbering === undefined ? {} : { numbering: input.numbering }),
            },
          })
        ).data,
        titles(input.targets),
      ),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['library'] })
      void queryClient.invalidateQueries({ queryKey: ['calendar'] })
      void queryClient.invalidateQueries({ queryKey: ['target'] })
    },
    retry: false,
  })
}

/** The reads a run that may have started transfers changes, across targets. */
function invalidateSweep(queryClient: ReturnType<typeof useQueryClient>): void {
  void queryClient.invalidateQueries({ queryKey: ['wanted'] })
  void queryClient.invalidateQueries({ queryKey: ['queue'] })
  void queryClient.invalidateQueries({ queryKey: ['history'] })
  void queryClient.invalidateQueries({ queryKey: ['target'] })
}

export type WantedSearchInput = {
  scope: WantedScope
  titles: readonly WantedTitle[]
}

/** What became of one title: the searches started for it, and why it stopped short. */
export type WantedTitleOutcome = {
  target: string
  title: string
  /** Zero without an error where everything it wants is being searched already. */
  started: number
  error: unknown
}

/**
 * Search for everything some titles want, one search per section.
 *
 * A search settles on one release (ADR-0044), so a series is asked for season
 * by season as its own page asks, and only for the items this list names. One
 * request at a time: a hundred at once would be a hundred indexer sweeps
 * against one host. A refusal ends that title and the next is still asked; every
 * title's answer is reported, so nothing throws.
 *
 * A lost submission response is recovered from target status. No POST is
 * repeated: the host operation is the authority after the first attempt.
 */
export function useSearchWanted(
  /** How a title's items divide into searches, leaving out what is running. */
  partsOf: (
    items: readonly WantedRow[],
    operations: readonly SearchOperation[],
  ) => readonly (readonly string[])[],
): UseMutationResult<readonly WantedTitleOutcome[], Error, WantedSearchInput> {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async ({ scope, titles }): Promise<readonly WantedTitleOutcome[]> => {
      const outcomes: WantedTitleOutcome[] = []
      for (const { key, only, owner, target, title } of titles) {
        let started = 0
        try {
          const items =
            only === null
              ? await queryClient.fetchQuery({ ...wantedItemsQuery(target, scope), staleTime: 0 })
              : [only]
          const running = await queryClient.fetchQuery(searchOperationsQuery([target]))
          for (const part of partsOf(items, running)) {
            const operation = await submitDurableSearch(queryClient, {
              items: [...part],
              key,
              owner,
            })
            rememberSearchOperation(queryClient, operation)
            started += 1
          }
          outcomes.push({ error: null, started, target, title })
        } catch (error) {
          outcomes.push({ error, started, target, title })
        }
      }
      return outcomes
    },
    onSuccess: () => {
      invalidateSweep(queryClient)
      void queryClient.invalidateQueries({ queryKey: ['search-operations'] })
    },
    retry: false,
  })
}

/** One reviewed file, in the host's terms: a path below the folder and its items. */
export type ManualImportFile = {
  path: string
  target: string
  itemKeys: readonly string[]
  /** Every file of an item of several, ``path`` among them, in import order. */
  paths?: readonly string[] | undefined
}

export type ManualImportInput = {
  folder: string
  files: readonly ManualImportFile[]
}

function manualImportBody(input: ManualImportInput) {
  return {
    folder: input.folder,
    files: input.files.map((file) => ({
      item_keys: [...file.itemKeys],
      path: file.path,
      ...(file.paths === undefined ? {} : { paths: [...file.paths] }),
      target: file.target,
    })),
  }
}

/** Validate a corrected match and name its destination; the host writes nothing. */
export function usePreviewManualImport(): UseMutationResult<
  ManualImportPreviewResponse[],
  Error,
  ManualImportInput
> {
  return useMutation({
    mutationFn: async (input: ManualImportInput): Promise<ManualImportPreviewResponse[]> =>
      (await previewManualImport({ ...writing(), body: manualImportBody(input) })).data,
    retry: retryTransient,
  })
}

/**
 * Import reviewed files, one outcome per file.
 *
 * Not retried automatically: a repeated request is safe on the host (ADR-0047),
 * but whether to repeat a partly failed import is the reader's decision after
 * seeing which files failed and why.
 */
export function useRunManualImport(): UseMutationResult<
  ManualImportRunResponse,
  Error,
  ManualImportInput
> {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (input: ManualImportInput): Promise<ManualImportRunResponse> =>
      (await runManualImport({ ...writing(), body: manualImportBody(input) })).data,
    // The review is not refetched: it keeps each file's correction and result
    // so a failed file can be fixed and imported again in place.
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['library'] })
      void queryClient.invalidateQueries({ queryKey: ['target'] })
      void queryClient.invalidateQueries({ queryKey: ['wanted'] })
    },
    retry: false,
  })
}

export type MediaKindSwitch = { owner: string; enabled: boolean }

/**
 * Switch an optional media kind on or off.
 *
 * What depends on kinds is asked again here rather than left to the change
 * feed, which may be down: the same reads its notice would name.
 */
export function useSwitchMediaKind(): UseMutationResult<MediaKindRow, Error, MediaKindSwitch> {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async ({ enabled, owner }: MediaKindSwitch): Promise<MediaKindRow> =>
      toMediaKind(
        (await updateMediaKind({ ...writing(), body: { enabled }, path: { owner } })).data,
      ),
    onSuccess: (saved) => {
      queryClient.setQueryData<readonly MediaKindRow[]>(['media-kinds'], (kinds) =>
        kinds?.map((kind) => (kind.id === saved.id ? saved : kind)),
      )
      const notice = { key: null, owner: null, scope: 'media-kinds', seq: 0 }
      for (const queryKey of changeQueryKeys(notice))
        void queryClient.invalidateQueries({ queryKey })
      void queryClient.invalidateQueries({ queryKey: sessionKey })
    },
    retry: false,
  })
}

/**
 * Switch requests on or off for this host.
 *
 * Invalidates the same keys the change-feed notice names, so the current tab
 * updates immediately even when the feed is down.
 */
export function useSwitchRequests(): UseMutationResult<boolean, Error, boolean> {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (enabled: boolean): Promise<boolean> =>
      (await updateRequestsEnabled({ ...writing(), body: { enabled } })).data.enabled,
    onSuccess: (saved) => {
      queryClient.setQueryData<boolean>(requestsEnabledKey, saved)
      const notice = { key: null, owner: null, scope: 'requests', seq: 0 }
      for (const queryKey of changeQueryKeys(notice))
        void queryClient.invalidateQueries({ queryKey })
    },
    retry: false,
  })
}

export type TitleRequestInput = {
  kind: string
  namespace: string
  value: string
  parts: readonly string[]
  rootFolder?: string | undefined
  profile?: string | undefined
  minimumAvailability?: string | undefined
  numbering?: string | undefined
}

/**
 * Ask for a movie, audiobook or one or more TV seasons as a Requester, or add
 * with optional destination/option overrides as an operator.
 *
 * On `already_available` (a stale page), the title read is invalidated so the
 * page refreshes to show what is already there.
 */
export function useRequestTitle(): UseMutationResult<
  readonly OwnRequest[],
  Error,
  TitleRequestInput
> {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (input: TitleRequestInput): Promise<readonly OwnRequest[]> =>
      (
        await requestTitle({
          ...writing(),
          body: {
            kind: input.kind,
            namespace: input.namespace,
            parts: [...input.parts],
            value: input.value,
            ...(input.rootFolder === undefined ? {} : { root_folder: input.rootFolder }),
            ...(input.profile === undefined ? {} : { profile: input.profile }),
            ...(input.minimumAvailability === undefined
              ? {}
              : { minimum_availability: input.minimumAvailability }),
            ...(input.numbering === undefined ? {} : { numbering: input.numbering }),
          },
        })
      ).data.map(toOwnRequest),
    onError: (error) => {
      if (codedRefusal(error, 'already_available') !== null) {
        void queryClient.invalidateQueries({ queryKey: ['requests'] })
        void queryClient.invalidateQueries({ queryKey: libraryResolveKey })
      }
    },
    onSuccess: (created, input) => {
      // Patch the title and list caches immediately from the POST response so
      // the button flips to "Searching" without waiting for a refetch round-trip.
      queryClient.setQueryData<RequestableTitle>(
        ['requests', 'title', input.kind, input.namespace, input.value],
        (current) => {
          if (current === undefined) return current
          const byId = new Map(current.requests.map((row) => [row.id, row]))
          for (const row of created) byId.set(row.id, row)
          return { ...current, requests: [...byId.values()] }
        },
      )
      queryClient.setQueryData<readonly OwnRequest[]>(['requests', 'mine'], (current) => {
        if (current === undefined) return current
        const byId = new Map(current.map((row) => [row.id, row]))
        for (const row of created) byId.set(row.id, row)
        return [...byId.values()]
      })
      void queryClient.invalidateQueries({ queryKey: ['requests'] })
      void queryClient.invalidateQueries({ queryKey: libraryResolveKey })
    },
    retry: false,
  })
}

/**
 * Soft-delete one active request (own for a Requester, any for an Admin).
 * Library monitoring and weekly limits remain unchanged.
 */
export function useRemoveRequest(): UseMutationResult<void, Error, number> {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (requestId: number): Promise<void> => {
      await removeRequest({
        ...writing(),
        path: { request_id: requestId },
      })
    },
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['requests'] })
      void queryClient.invalidateQueries({ queryKey: libraryResolveKey })
    },
    retry: false,
  })
}

export type RequestDefaultsInput = {
  kind: string
  /** Set for the pair of one variant of the media type. */
  variant?: string | undefined
  rootFolderKey: string | null
  profileKey: string | null
}

/** A save of request defaults that failed, and the pair it failed on. */
export type RequestDefaultsError = Error & { failed: RequestDefaultsInput }

/**
 * Save the root folder and quality profile of each changed pair, one after the
 * other. The first failure ends it; `onSaved` has heard of the pairs before it.
 */
export function useUpdateRequestDefaults(
  onSaved: (input: RequestDefaultsInput) => void,
): UseMutationResult<void, RequestDefaultsError, readonly RequestDefaultsInput[]> {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (inputs: readonly RequestDefaultsInput[]): Promise<void> => {
      for (const input of inputs) {
        try {
          const answer = await updateRequestDefaults({
            ...writing(),
            body: {
              kind: input.kind,
              profile_key: input.profileKey,
              root_folder_key: input.rootFolderKey,
              ...(input.variant === undefined ? {} : { variant: input.variant }),
            },
          })
          queryClient.setQueryData(['requests', 'defaults'], answer.data.map(toRequestDefaults))
        } catch (error) {
          // The same error object, so that a refused session is still noticed.
          throw Object.assign(error as Error, { failed: input })
        }
        onSaved(input)
      }
    },
    retry: false,
  })
}

/** Atomically update host-wide default request allowances inherited by Requesters. */
export function useUpdateRequestDefaultAllowances(): UseMutationResult<
  readonly RequestDefaultsRow[],
  Error,
  readonly RequestAllowanceWrite[]
> {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (allowances): Promise<readonly RequestDefaultsRow[]> =>
      (
        await updateRequestDefaultAllowances({
          ...writing(),
          body: {
            allowances: allowances.map((entry) => ({
              allowed: entry.allowed,
              kind: entry.kind,
              weekly_limit: entry.weeklyLimit,
            })),
          },
        })
      ).data.map(toRequestDefaults),
    onSuccess: (updated) => {
      queryClient.setQueryData(['requests', 'defaults'], updated)
      void queryClient.invalidateQueries({ queryKey: usersKey })
    },
    retry: false,
  })
}
