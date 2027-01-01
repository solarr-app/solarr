import { useQuery, useQueryClient } from '@tanstack/react-query'
import { type RefObject, useEffect, useRef, useState } from 'react'

import { codedRefusal } from '../../api/host-error'
import { useRequestTitle } from '../../api/mutations'
import {
  libraryResolveBatchKey,
  libraryResolveBatchQuery,
  libraryResolveQuery,
} from '../../api/queries'
import type {
  LibraryResolve,
  OperatorTarget,
  OwnRequest,
  RemainingRequests,
  RequestableTitle,
  UnavailableReason,
} from '../../api/reads'
import { startRequestJob, updateRequestJob } from '../../api/request-jobs'
import { type Translate, useTranslate } from '../../i18n/i18n-context'
import { usePermission } from '../../shell/permissions'
import { ErrorState } from '../../ui'
import {
  isCompleteHolding,
  kindNotAllowedMessage,
  notSetUpMessage,
  parseOperatorTarget,
  refusalMessage,
} from './request-status'

export type RequestOverridesInput = {
  rootFolder?: string | undefined
  profile?: string | undefined
  minimumAvailability?: string | undefined
  numbering?: string | undefined
}

export type OperatorResolutionState = {
  isResolutionPending: boolean
  isResolutionRefreshing: boolean
  libraryTarget: { owner: string; key: string } | null
  operatorTarget: OperatorTarget | null
  resolution: LibraryResolve | undefined
  resolutionError: Error | null
  retryResolution: () => void
}

/**
 * Shared cached resolution for one Discover title (`library.read` only).
 * Both `useTitleRequest` and `QuickInspect` read the exact same query keys so
 * zero extra requests fire and Requesters never touch `/api/v1/library/resolve`.
 */
export function useOperatorResolution(
  kind: string,
  namespace: string,
  value: string,
  enabled: boolean,
): OperatorResolutionState {
  const resolveQuery = useQuery({
    ...libraryResolveQuery(kind, namespace, value),
    enabled,
  })
  const resolution = enabled ? resolveQuery.data : undefined
  const resolvedTarget = resolution?.target ?? null
  const isRemoving = resolution?.unavailableReason === 'removing'
  const statusQuery = useQuery({
    ...libraryResolveBatchQuery([{ kind, namespace, value }]),
    enabled: enabled && resolvedTarget !== null && !isRemoving,
  })
  const operatorTarget: OperatorTarget | null =
    resolvedTarget === null
      ? null
      : isRemoving
        ? {
            files: 0,
            items: 0,
            kind,
            namespace,
            soFar: false,
            status: 'removing',
            target: resolvedTarget,
            value,
          }
        : (statusQuery.data?.find((entry) => entry.target === resolvedTarget) ?? null)
  const libraryTarget = isRemoving ? null : parseOperatorTarget(resolvedTarget)

  return {
    isResolutionPending: enabled && resolveQuery.isPending,
    isResolutionRefreshing: enabled && resolveQuery.isFetching && !resolveQuery.isPending,
    libraryTarget,
    operatorTarget,
    resolution,
    resolutionError: enabled ? resolveQuery.error : null,
    retryResolution: () => {
      void resolveQuery.refetch()
    },
  }
}

export type TitleRequest = {
  /** The reader's own requests for the title that still stand. */
  activeRequests: readonly OwnRequest[]
  /** What was just asked for, or that it had already arrived. */
  announcement: string | null
  /** Why nothing of this title can be requested, or null. */
  blocked: string | null
  /** Whether season checkboxes may be chosen right now. */
  canChooseSeasons: boolean
  /** Whether the reader can configure default add destinations in Settings. */
  canConfigure: boolean
  /** Whether the reader can read library resolution (`library.read`). */
  canReadLibrary: boolean
  /** Whether this reader may remove recorded requests for this title. */
  canRemove: boolean
  /** Whether this reader may submit new requests or adds for this title's media type. */
  canSubmit: boolean
  /** Whether this title is completely available (reconciled with operator target). */
  isComplete: boolean
  /** Whether the signed-in reader is an operator (`library.manage` or `requests.view`). */
  isOperator: boolean
  /** Whether `/api/v1/library/resolve` is pending its initial load. */
  isResolutionPending: boolean
  /** Whether `/api/v1/library/resolve` is refetching in the background with cached data. */
  isResolutionRefreshing: boolean
  /** Held library target link params when resolved and not removing, or null. */
  libraryTarget: { owner: string; key: string } | null
  /** Whether an unheld operator add must open `AddRequestModal`. */
  needsAddModal: boolean
  /** Whether an unheld operator add requires host default add destinations first. */
  needsDefaults: boolean
  /** Reconciled live status for a held library target, or null. */
  operatorTarget: OperatorTarget | null
  /** Individual part keys refused by the host for a held series. */
  refusedParts: ReadonlySet<string>
  /** Why the last request was refused, where that is a failure. */
  refusal: string | null
  /** Full resolution payload when available. */
  resolution: LibraryResolve | undefined
  /** Transient/network error from `/api/v1/library/resolve`, if any. */
  resolutionError: Error | null
  /** Non-destructive reason when `resolution.addable === false`, if any. */
  unavailableReason: UnavailableReason | null
  clearAnnouncement: () => void
  isPending: boolean
  kindRemaining: RemainingRequests | undefined
  /** How many are left this week; null without a limit. */
  left: number | null
  resetError: () => void
  retryResolution: () => void
  statusRef: RefObject<HTMLDivElement | null>
  /** Asks for the named parts, or for the whole title with none. */
  submit: (
    parts: readonly string[],
    onRequested?: () => void,
    overrides?: RequestOverridesInput,
  ) => void
}

/** Asking for or adding one title, wherever it is offered: eligibility, status, and outcome. */
export function useTitleRequest(
  title: RequestableTitle,
  remaining: readonly RemainingRequests[] | undefined,
): TitleRequest {
  const t = useTranslate()
  const isRequester = usePermission('requests.own')
  const canManageLibrary = usePermission('library.manage')
  const canViewRequests = usePermission('requests.view')
  const canReadLibrary = usePermission('library.read')
  const canConfigure = usePermission('settings.manage')
  const isOperator = canManageLibrary || canViewRequests
  const canRemove = isRequester || isOperator
  const queryClient = useQueryClient()
  const requestMutation = useRequestTitle()
  const [requested, setRequested] = useState<string | null>(null)
  const statusRef = useRef<HTMLDivElement>(null)

  const resolvedState = useOperatorResolution(
    title.kind,
    title.namespace,
    title.value,
    canReadLibrary,
  )
  const {
    isResolutionPending,
    isResolutionRefreshing,
    libraryTarget,
    operatorTarget,
    resolution,
    resolutionError,
    retryResolution,
  } = resolvedState

  // Warm cold-cache batch overlays once when a URL identifier resolves to a bridged native id.
  const invalidatedBridgeRef = useRef<string | null>(null)
  useEffect(() => {
    const native = resolution?.native
    if (!canReadLibrary || native === null || native === undefined) return
    if (native.namespace === title.namespace && native.value === title.value) return
    const bridgeKey = `${title.kind}:${title.namespace}:${title.value}->${native.namespace}:${native.value}`
    if (invalidatedBridgeRef.current === bridgeKey) return
    invalidatedBridgeRef.current = bridgeKey
    void queryClient.invalidateQueries({ queryKey: libraryResolveBatchKey })
  }, [canReadLibrary, queryClient, resolution?.native, title.kind, title.namespace, title.value])

  const kindRemaining = remaining?.find((entry) => entry.kind === title.kind)
  const anyAllowed = remaining !== undefined && remaining.length > 0
  const kindAllowed = remaining === undefined || kindRemaining !== undefined
  const isSetUp = kindRemaining?.setUp ?? true
  const resolvedTarget = resolution?.target ?? null
  const isComplete =
    resolution?.unavailableReason === 'removing' || resolution?.unavailableReason === 'ambiguous'
      ? false
      : operatorTarget !== null
        ? operatorTarget.status === 'available' && !operatorTarget.soFar
        : isCompleteHolding(title.holding)

  const unavailableReason: UnavailableReason | null =
    isOperator && !isComplete && resolution !== undefined && !resolution.addable
      ? (resolution.unavailableReason ?? 'refused')
      : null
  const isResolutionBlocked =
    isOperator && (isResolutionPending || resolutionError !== null || unavailableReason !== null)
  const needsDefaults =
    isOperator && !isResolutionBlocked && !isComplete && resolvedTarget === null && !isSetUp
  const needsAddModal =
    isOperator &&
    !isResolutionBlocked &&
    !isComplete &&
    resolvedTarget === null &&
    isSetUp &&
    canManageLibrary
  const refusedParts: ReadonlySet<string> = new Set(
    isOperator ? (resolution?.refusedParts ?? []) : [],
  )

  // Why nothing of this title can be requested; operators handle States 1-2 directly.
  const blocked = !canRemove
    ? null
    : isOperator
      ? isResolutionBlocked || needsDefaults
        ? null
        : !kindAllowed
          ? anyAllowed
            ? kindNotAllowedMessage(t, title.kind)
            : t('requests.noneAllowed')
          : null
      : !kindAllowed
        ? anyAllowed
          ? kindNotAllowedMessage(t, title.kind)
          : t('requests.noneAllowed')
        : !isSetUp
          ? notSetUpMessage(t, title.kind)
          : null

  const canChooseSeasons =
    canRemove &&
    !isComplete &&
    !isResolutionBlocked &&
    !needsDefaults &&
    (kindRemaining?.canRequest ?? false) &&
    (isOperator ? resolution?.addable === true : true) &&
    blocked === null
  const canSubmit = canChooseSeasons && !(isOperator && isResolutionRefreshing)

  const { error } = requestMutation
  // Asked from a page gone stale: good news, so it is told as such.
  const arrived = error !== null && codedRefusal(error, 'already_available') !== null
  // Keep keyboard focus off <body> when controls are replaced by status.
  const focusStatus = () => requestAnimationFrame(() => statusRef.current?.focus())

  return {
    activeRequests: title.requests.filter((row) => row.status !== 'removed'),
    announcement:
      requested ??
      (arrived
        ? t(
            (requestMutation.variables?.parts.length ?? 0) > 1
              ? 'requests.refusal.alreadyAvailableSeveral'
              : 'requests.refusal.alreadyAvailable',
          )
        : null),
    blocked,
    canChooseSeasons,
    canConfigure,
    canReadLibrary,
    canRemove,
    canSubmit,
    clearAnnouncement: () => setRequested(null),
    isComplete,
    isOperator,
    isPending: requestMutation.isPending,
    isResolutionPending,
    isResolutionRefreshing,
    kindRemaining,
    left: kindRemaining?.left ?? null,
    libraryTarget,
    needsAddModal,
    needsDefaults,
    operatorTarget,
    refusal: error === null || arrived ? null : refusalMessage(t, title.kind, error),
    refusedParts,
    resetError: () => requestMutation.reset(),
    resolution,
    resolutionError,
    retryResolution,
    statusRef,
    submit: (parts, onRequested, overrides) => {
      if (isOperator && (isResolutionBlocked || isResolutionRefreshing)) return
      setRequested(null)
      const jobId = startRequestJob(queryClient, {
        partsCount: parts.length,
        title: title.title,
      })
      requestMutation.mutate(
        {
          kind: title.kind,
          namespace: title.namespace,
          parts,
          value: title.value,
          ...(overrides?.rootFolder === undefined ? {} : { rootFolder: overrides.rootFolder }),
          ...(overrides?.profile === undefined ? {} : { profile: overrides.profile }),
          ...(overrides?.minimumAvailability === undefined
            ? {}
            : { minimumAvailability: overrides.minimumAvailability }),
          ...(overrides?.numbering === undefined ? {} : { numbering: overrides.numbering }),
        },
        {
          onSuccess: () => {
            updateRequestJob(queryClient, jobId, { phase: 'requested' })
            onRequested?.()
            setRequested(
              parts.length === 0
                ? t(
                    isOperator ? 'requests.operator.added.whole' : 'requests.title.requested.whole',
                    { title: title.title },
                  )
                : t(
                    isOperator
                      ? 'requests.operator.added.seasons'
                      : 'requests.title.requested.seasons',
                    {
                      count: parts.length,
                      title: title.title,
                    },
                  ),
            )
            focusStatus()
          },
          onError: (failure) => {
            if (codedRefusal(failure, 'already_available') !== null) {
              updateRequestJob(queryClient, jobId, { phase: 'available' })
              focusStatus()
            } else {
              updateRequestJob(queryClient, jobId, {
                error: refusalMessage(t, title.kind, failure),
                phase: 'failed',
              })
            }
          },
        },
      )
    },
    unavailableReason,
  }
}

/** What became of a request: announced, and explained where it was refused. */
export function TitleRequestOutcome({ request }: Readonly<{ request: TitleRequest }>) {
  const t = useTranslate()
  return (
    <>
      <div className="outline-none" ref={request.statusRef} role="status" tabIndex={-1}>
        {request.announcement === null ? null : (
          <p className="text-body font-medium text-status-ok">{request.announcement}</p>
        )}
      </div>
      {request.refusal === null ? null : (
        <ErrorState description={request.refusal} title={t('requests.refusal.title')} />
      )}
    </>
  )
}

/** The button that asks for a whole title, by what the title is. */
export function wholeRequestLabel(t: Translate, kind: string): string {
  if (kind === 'movie') return t('requests.title.request.movie')
  if (kind === 'audiobook') return t('requests.title.request.audiobook')
  return t('requests.title.request.other')
}

/** The button label for adding (operator) or requesting (requester) a whole title. */
export function wholeActionLabel(t: Translate, kind: string, isOperator: boolean): string {
  if (!isOperator) return wholeRequestLabel(t, kind)
  if (kind === 'movie') return t('requests.operator.add.movie')
  if (kind === 'audiobook') return t('requests.operator.add.audiobook')
  return t('requests.operator.add.other')
}
