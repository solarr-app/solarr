import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useId, useRef, useState } from 'react'

import type {
  FileOrganizationEntryResponse,
  FileOrganizationOperationResponse,
} from '../api/generated/types.gen'
import { HostError } from '../api/host-error'
import {
  useApplyFileOrganization,
  usePreviewFileOrganization,
  useRetryFileOrganization,
} from '../api/mutations'
import { fileOrganizationQuery, fileOrganizationsQuery } from '../api/queries'
import { useI18n, useTranslate } from '../i18n/i18n-context'
import type { MessageKey } from '../i18n/catalog'
import {
  Button,
  Checkbox,
  EmptyState,
  ModalDialog,
  Pager,
  PendingState,
  Select,
  StatusPill,
  type StatusTone,
} from '../ui'
import { ReadState } from './read-state'
import { useResponsivePaging } from './responsive-paging'
import { WriteState } from './write-state'

const activeStates = new Set<FileOrganizationOperationResponse['state']>(['queued', 'running'])

const entryTone: Record<FileOrganizationEntryResponse['status'], StatusTone> = {
  blocked: 'critical',
  failed: 'critical',
  moved: 'ok',
  ready: 'attention',
  unchanged: 'idle',
}

const entryLabel: Record<FileOrganizationEntryResponse['status'], MessageKey> = {
  blocked: 'organization.entry.blocked',
  failed: 'organization.entry.failed',
  moved: 'organization.entry.moved',
  ready: 'organization.entry.ready',
  unchanged: 'organization.entry.unchanged',
}

const operationTone: Record<FileOrganizationOperationResponse['state'], StatusTone> = {
  completed: 'ok',
  interrupted: 'critical',
  partial: 'attention',
  previewed: 'idle',
  queued: 'attention',
  running: 'attention',
}

const operationLabel: Record<FileOrganizationOperationResponse['state'], MessageKey> = {
  completed: 'organization.state.completed',
  interrupted: 'organization.state.interrupted',
  partial: 'organization.state.partial',
  previewed: 'organization.state.previewed',
  queued: 'organization.state.queued',
  running: 'organization.state.running',
}

type OrganizedTarget = { owner: string; itemKey: string }

export type TargetOrganizationProps = OrganizedTarget & {
  isOpen: boolean
  onOpenChange: (open: boolean) => void
}

type ApprovalAttempt = {
  operationId: string
  entryIds: readonly string[]
  state: 'submitting' | 'uncertain' | 'refused'
}

/** A latest operation in one of these states still needs to be seen after a reload. */
const unresolvedStates = new Set<FileOrganizationOperationResponse['state']>([
  'interrupted',
  'partial',
  'queued',
  'running',
])

/**
 * The review's writes and the choices around them, owned by the header action.
 *
 * They outlive the dialog on purpose: an approval sent just before the dialog
 * closes still settles into this state, so reopening shows the attempt as it
 * stands — locked while it is in flight, and with its exact retry after a
 * network failure — instead of a fresh preview that invites a second apply.
 */
function useOrganizationSession(owner: string, itemKey: string) {
  const preview = usePreviewFileOrganization()
  const apply = useApplyFileOrganization()
  const retry = useRetryFileOrganization()
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [approvalAttempt, setApprovalAttempt] = useState<ApprovalAttempt | null>(null)

  const createPreview = (onSettled?: () => void) =>
    preview.mutate(
      { key: itemKey, owner },
      {
        onSettled: () => onSettled?.(),
        onSuccess: (created) => {
          setApprovalAttempt(null)
          setSelectedId(created.id)
        },
      },
    )

  const applySelection = (operationId: string, entryIds: readonly string[]) => {
    setApprovalAttempt({ entryIds, operationId, state: 'submitting' })
    apply.mutate(
      { entryIds, key: itemKey, operationId, owner },
      {
        onError: (error) => {
          setApprovalAttempt({
            entryIds,
            operationId,
            state: // A newer preview elsewhere replaces this one, which is then gone.
              error instanceof HostError && [404, 409].includes(error.status)
                ? 'refused'
                : 'uncertain',
          })
        },
        onSuccess: () => setApprovalAttempt(null),
      },
    )
  }

  const retryOperation = (operationId: string) => retry.mutate({ key: itemKey, operationId, owner })

  return {
    apply,
    applySelection,
    approvalAttempt,
    createPreview,
    preview,
    retry,
    retryOperation,
    selectedId,
    setApprovalAttempt,
    setSelectedId,
  }
}

type OrganizationSession = ReturnType<typeof useOrganizationSession>

/**
 * The title's latest organization while it still needs someone.
 *
 * Organizing is in the title's ⋯ menu, which cannot show that the last one
 * stopped halfway; this button can, so trouble stays visible after a reload
 * without opening anything. With nothing unresolved it draws nothing.
 */
export function OrganizationState({
  itemKey,
  onOpen,
  owner,
}: Readonly<OrganizedTarget & { onOpen: () => void }>) {
  const t = useTranslate()
  const newest = useQuery(fileOrganizationsQuery(owner, itemKey)).data?.operations[0]
  if (newest === undefined || !unresolvedStates.has(newest.state)) return null
  const state = t(operationLabel[newest.state])
  return (
    <Button
      aria-label={t('organization.actionWithState', { state })}
      onPress={onOpen}
      variant="secondary"
    >
      {t('organization.title')}
      <StatusPill tone={operationTone[newest.state]}>{state}</StatusPill>
    </Button>
  )
}

/**
 * The organize review the title's menu opens.
 *
 * A dialog, as Sonarr's Preview Rename and Radarr's Rename are, so it only
 * costs page space while a person is using it.
 */
export function TargetOrganization({
  isOpen,
  itemKey,
  onOpenChange,
  owner,
}: TargetOrganizationProps) {
  const t = useTranslate()
  const queryClient = useQueryClient()
  const session = useOrganizationSession(owner, itemKey)
  const latest = useQuery({
    ...fileOrganizationsQuery(owner, itemKey),
    // The open review polls the operation itself; a closed one still has to
    // let a running organization settle on the page.
    refetchInterval: (query) => {
      const state = query.state.data?.operations[0]?.state
      return !isOpen && state !== undefined && activeStates.has(state) ? 2_000 : false
    },
    refetchIntervalInBackground: false,
  })
  const newest = latest.data?.operations[0]
  const previousNewest = useRef<{
    id: string
    state: FileOrganizationOperationResponse['state']
  } | null>(null)

  useEffect(() => {
    const previous = previousNewest.current
    previousNewest.current = newest === undefined ? null : { id: newest.id, state: newest.state }
    if (
      !isOpen &&
      newest !== undefined &&
      previous?.id === newest.id &&
      activeStates.has(previous.state) &&
      !activeStates.has(newest.state)
    ) {
      void queryClient.invalidateQueries({ queryKey: ['target', owner, itemKey] })
    }
  }, [isOpen, itemKey, newest, owner, queryClient])

  return (
    <ModalDialog
      description={t('organization.description')}
      isOpen={isOpen}
      onOpenChange={onOpenChange}
      size="lg"
      title={t('organization.title')}
    >
      <OrganizationWorkspace itemKey={itemKey} owner={owner} session={session} />
    </ModalDialog>
  )
}

/** Preview, approve and resume the host's durable organization of one target. */
function OrganizationWorkspace({
  itemKey,
  owner,
  session,
}: Readonly<OrganizedTarget & { session: OrganizationSession }>) {
  const t = useTranslate()
  const { formatDateTime } = useI18n()
  const queryClient = useQueryClient()
  const latest = useQuery(fileOrganizationsQuery(owner, itemKey))
  const { approvalAttempt, createPreview, preview, selectedId, setApprovalAttempt, setSelectedId } =
    session
  const recent = latest.data?.operations ?? []
  const newest = recent[0]
  // Opening is asking what would move, so the answer is made as it opens, as Sonarr's
  // Preview Rename does. Not over work that still needs a
  // person: a stopped run, or an approval whose answer was lost.
  const [opening, setOpening] = useState<'reading' | 'previewing' | 'open'>('reading')
  useEffect(() => {
    if (opening !== 'reading' || latest.isFetching) return
    if (
      // Only on a list just read: an old one may not know of a run in progress.
      latest.data === undefined ||
      latest.isError ||
      approvalAttempt !== null ||
      preview.isPending ||
      (newest !== undefined && unresolvedStates.has(newest.state))
    ) {
      setOpening('open')
      return
    }
    setOpening('previewing')
    createPreview(() => setOpening('open'))
  }, [
    approvalAttempt,
    createPreview,
    latest.data,
    latest.isError,
    latest.isFetching,
    newest,
    opening,
    preview,
  ])
  const operationId = selectedId ?? newest?.id ?? null
  const operation = useQuery({
    ...fileOrganizationQuery(operationId ?? ''),
    enabled: operationId !== null,
  })
  const summary = recent.find((candidate) => candidate.id === operationId)
  const current = operation.data ?? summary
  const previewGone = operation.error instanceof HostError && operation.error.status === 404
  // What was done, and what is being looked at: never an earlier look.
  const done = recent.filter(
    (candidate) => candidate.state !== 'previewed' || candidate.id === current?.id,
  )
  const selectableOperations =
    current === undefined
      ? done
      : done.some((candidate) => candidate.id === current.id)
        ? done.map((candidate) => (candidate.id === current.id ? current : candidate))
        : [current, ...done]
  const hasActiveOperation = selectableOperations.some((candidate) =>
    activeStates.has(candidate.state),
  )
  const previousOperation = useRef<{
    id: string
    state: FileOrganizationOperationResponse['state']
  } | null>(null)

  useEffect(() => {
    const previous = previousOperation.current
    previousOperation.current =
      current === undefined ? null : { id: current.id, state: current.state }
    if (
      current !== undefined &&
      previous?.id === current.id &&
      activeStates.has(previous.state) &&
      !activeStates.has(current.state)
    ) {
      void queryClient.invalidateQueries({ queryKey: ['target', owner, itemKey] })
      void queryClient.invalidateQueries({ queryKey: ['file-organizations', owner, itemKey] })
    }
  }, [current, itemKey, owner, queryClient])

  useEffect(() => {
    if (
      current !== undefined &&
      current.selected_entry_ids.length > 0 &&
      approvalAttempt?.operationId === current.id
    ) {
      setApprovalAttempt(null)
    }
  }, [approvalAttempt?.operationId, current])

  if (opening !== 'open') return <PendingState subject={t('organization.previewSubject')} />
  return (
    <div className="grid gap-4">
      <div className="flex flex-wrap items-center gap-2">
        <Button
          isDisabled={
            preview.isPending ||
            hasActiveOperation ||
            (approvalAttempt !== null && approvalAttempt.state !== 'refused')
          }
          onPress={() => createPreview()}
          variant="secondary"
        >
          {t(operationId === null ? 'organization.preview' : 'organization.previewAgain')}
        </Button>
      </div>
      {operationId === null || selectableOperations.length < 2 ? null : (
        <Select
          className="w-full sm:max-w-md"
          isDisabled={approvalAttempt !== null}
          label={t('organization.operationPicker')}
          onChange={setSelectedId}
          options={selectableOperations.map((candidate) => ({
            id: candidate.id,
            label: t('organization.operationOption', {
              date: formatDateTime(new Date(candidate.created)),
              state: t(operationLabel[candidate.state]),
            }),
          }))}
          value={operationId}
        />
      )}
      <WriteState
        error={preview.error}
        failedTitle={t('organization.previewFailed')}
        isPending={preview.isPending}
        onDismiss={() => preview.reset()}
        subject={t('organization.previewSubject')}
      />
      {operationId === null ? (
        <ReadState
          data={latest.data}
          error={latest.error}
          isPending={latest.isPending}
          onRetry={() => void latest.refetch()}
          subject={t('organization.recentSubject')}
        >
          {() => (
            <EmptyState
              description={t('organization.empty.description')}
              title={t('organization.empty.title')}
            />
          )}
        </ReadState>
      ) : (
        <ReadState
          // A preview the host no longer has cannot be applied, so it is not kept.
          data={previewGone ? undefined : current}
          error={operation.error}
          isPending={operation.isPending}
          // A preview made elsewhere replaces this one; asking for it again
          // would never find it.
          onRetry={() => {
            if (previewGone) createPreview()
            else void operation.refetch()
          }}
          pending="rows"
          subject={t('organization.operationSubject')}
        >
          {(loaded) => (
            <OrganizationReview
              approvalAttempt={approvalAttempt?.operationId === loaded.id ? approvalAttempt : null}
              key={loaded.id}
              operation={loaded}
              session={session}
            />
          )}
        </ReadState>
      )}
    </div>
  )
}

function OrganizationReview({
  approvalAttempt,
  operation,
  session,
}: Readonly<{
  approvalAttempt: ApprovalAttempt | null
  operation: FileOrganizationOperationResponse
  session: OrganizationSession
}>) {
  const t = useTranslate()
  const { formatDateTime } = useI18n()
  const { apply, retry } = session
  // The writes are shared by every operation in the picker; only this one's
  // pending state and failure belong on this review.
  const applyPending = apply.isPending && apply.variables.operationId === operation.id
  const applyError = apply.variables?.operationId === operation.id ? apply.error : null
  const retryPending = retry.isPending && retry.variables.operationId === operation.id
  const retryError = retry.variables?.operationId === operation.id ? retry.error : null
  const [page, setPage] = useState(1)
  const paging = useResponsivePaging(page, setPage)
  const [selected, setSelected] = useState<ReadonlySet<string>>(new Set())
  const heading = useRef<HTMLHeadingElement>(null)
  const previousId = useRef<string | null>(null)
  const listId = useId()

  useEffect(() => {
    if (previousId.current === operation.id) return
    previousId.current = operation.id
    const initial =
      operation.selected_entry_ids.length > 0
        ? operation.selected_entry_ids
        : approvalAttempt !== null
          ? approvalAttempt.entryIds
          : operation.entries.filter((entry) => entry.status === 'ready').map((entry) => entry.id)
    setSelected(new Set(initial))
    setPage(1)
    heading.current?.focus()
  }, [operation])

  const ready = operation.entries.filter((entry) => entry.status === 'ready')
  const selectedReady = ready.filter((entry) => selected.has(entry.id))
  const frozen = operation.selected_entry_ids.length > 0
  const active = activeStates.has(operation.state)
  const approvalLocked = approvalAttempt !== null && !frozen
  const unresolved = operation.entries.filter(
    (entry) =>
      operation.selected_entry_ids.includes(entry.id) &&
      entry.status !== 'moved' &&
      entry.status !== 'unchanged',
  )
  // A file that already has its name needs nothing, and is only counted.
  const listed = operation.entries.filter((entry) => entry.status !== 'unchanged')
  const folder = commonFolder(listed)
  const pages = Math.max(1, Math.ceil(listed.length / paging.pageSize))
  const bounded = Math.min(paging.page, pages)
  const visible = listed.slice((bounded - 1) * paging.pageSize, bounded * paging.pageSize)

  const applySelection = (entryIds: readonly string[]) =>
    session.applySelection(operation.id, entryIds)
  const retryOperation = () => session.retryOperation(operation.id)

  return (
    <section aria-labelledby={listId} className="grid gap-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="grid gap-1">
          <h3 className="text-heading-sm text-fg" id={listId} ref={heading} tabIndex={-1}>
            {t(operation.state === 'previewed' ? 'organization.review' : 'organization.review.run')}
          </h3>
          <p className="text-body-sm text-fg-muted">
            {t('organization.created', { date: formatDateTime(new Date(operation.created)) })}
          </p>
        </div>
        {operation.state === 'previewed' ? null : (
          <StatusPill tone={operationTone[operation.state]}>
            {t(operationLabel[operation.state])}
          </StatusPill>
        )}
      </div>

      {operation.entries.length === 0 ? (
        <EmptyState
          description={t('organization.noFiles.description')}
          title={t('organization.noFiles.title')}
        />
      ) : listed.length === 0 && operation.state === 'previewed' ? (
        <EmptyState
          description={t('organization.nothing.description', { count: operation.entries.length })}
          title={t('organization.nothing.title')}
        />
      ) : (
        <>
          <div className="grid gap-3 sm:flex sm:flex-wrap sm:items-center">
            {ready.length === 0 ? null : (
              <Checkbox
                isDisabled={frozen || active || applyPending || approvalLocked}
                isIndeterminate={selectedReady.length > 0 && selectedReady.length < ready.length}
                isSelected={selectedReady.length === ready.length}
                label={t('organization.selectReady', { count: ready.length })}
                onChange={(on) => setSelected(new Set(on ? ready.map((entry) => entry.id) : []))}
              />
            )}
            {!frozen && ready.length > 0 ? (
              <Button
                className="w-full sm:w-auto"
                isDisabled={selectedReady.length === 0 || approvalLocked}
                isPending={applyPending}
                onPress={() => applySelection(selectedReady.map((entry) => entry.id))}
                variant="primary"
              >
                {t('organization.apply', { count: selectedReady.length })}
              </Button>
            ) : unresolved.length > 0 && !active ? (
              <Button
                className="w-full sm:w-auto"
                isPending={retryPending}
                onPress={retryOperation}
                variant="primary"
              >
                {t('organization.retry', { count: unresolved.length })}
              </Button>
            ) : null}
            <p aria-live="polite" className="tabular-nums text-body-sm text-fg-muted">
              {t('organization.count', {
                count: operation.entries.length,
                unchanged: operation.entries.length - listed.length,
              })}
            </p>
          </div>

          <WriteState
            error={applyError ?? retryError}
            failedTitle={t(applyError ? 'organization.applyFailed' : 'organization.retryFailed')}
            isPending={applyPending || retryPending || active}
            onDismiss={() => {
              apply.reset()
              retry.reset()
            }}
            outcome={
              operation.state === 'completed' || operation.state === 'partial' ? (
                <p className="text-body-sm">
                  {t('organization.outcome', {
                    failed: operation.entries.filter((entry) => entry.status === 'failed').length,
                    moved: operation.entries.filter((entry) => entry.status === 'moved').length,
                    unchanged: operation.entries.filter((entry) => entry.status === 'unchanged')
                      .length,
                  })}
                </p>
              ) : null
            }
            subject={t(active ? 'organization.runningSubject' : 'organization.writeSubject')}
          />

          {approvalAttempt?.state === 'uncertain' ? (
            <Button
              className="w-full sm:w-fit"
              onPress={() => applySelection(approvalAttempt.entryIds)}
              variant="secondary"
            >
              {t('organization.retrySelection', { count: approvalAttempt.entryIds.length })}
            </Button>
          ) : null}

          {folder === '' ? null : (
            <p className="break-all font-mono text-body-sm text-fg-muted">
              {t('organization.folder', { path: folder })}
            </p>
          )}
          <ul aria-labelledby={listId} className="grid list-none gap-0 p-0">
            {visible.map((entry) => (
              <OrganizationEntry
                entry={entry}
                folder={folder}
                isDisabled={frozen || active || applyPending || approvalLocked}
                isPreview={operation.state === 'previewed'}
                isSelected={selected.has(entry.id)}
                key={entry.id}
                onToggle={(on) => {
                  setSelected((current) => {
                    const next = new Set(current)
                    if (on) next.add(entry.id)
                    else next.delete(entry.id)
                    return next
                  })
                }}
              />
            ))}
          </ul>
          <Pager onPage={setPage} page={bounded} pages={pages} />
        </>
      )}
    </section>
  )
}

/** The folder every listed path is under, with its slash; said once above them. */
function commonFolder(entries: readonly FileOrganizationEntryResponse[]): string {
  const paths = entries.flatMap((entry) =>
    entry.destination === null ? [entry.source] : [entry.source, entry.destination],
  )
  const [first = '', ...rest] = paths
  let folder = first.slice(0, first.lastIndexOf('/') + 1)
  for (const path of rest) {
    while (!path.startsWith(folder))
      folder = folder.slice(0, folder.lastIndexOf('/', folder.length - 2) + 1)
  }
  return folder
}

function OrganizationEntry({
  entry,
  folder,
  isDisabled,
  isPreview,
  isSelected,
  onToggle,
}: Readonly<{
  entry: FileOrganizationEntryResponse
  folder: string
  isDisabled: boolean
  isPreview: boolean
  isSelected: boolean
  onToggle: (selected: boolean) => void
}>) {
  const t = useTranslate()
  const selectable = entry.status === 'ready'
  return (
    <li className="flex min-w-0 items-baseline gap-3 border-b border-border py-row last:border-b-0">
      <Checkbox
        isDisabled={!selectable || isDisabled}
        isSelected={selectable && isSelected}
        label={t('organization.select', { path: entry.source })}
        labelHidden
        onChange={onToggle}
      />
      <div className="grid min-w-0 flex-1 gap-1">
        <div className="flex min-w-0 flex-wrap items-center gap-2">
          <p className="text-body-sm text-fg-muted">{entry.item_labels.join(', ')}</p>
          {/* Before anything runs, ready is what the box says. */}
          {selectable && isPreview ? null : (
            <StatusPill tone={entryTone[entry.status]}>{t(entryLabel[entry.status])}</StatusPill>
          )}
        </div>
        <dl className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-3 text-body-sm">
          <dt className="text-fg-muted">{t('organization.source')}</dt>
          <dd className="min-w-0 break-all font-mono text-fg-secondary">
            {entry.source.slice(folder.length)}
          </dd>
          <dt className="text-fg-muted">{t('organization.destination')}</dt>
          <dd className="min-w-0 break-all font-mono text-fg">
            {entry.destination?.slice(folder.length) ?? t('organization.destination.none')}
          </dd>
        </dl>
        {entry.message.length === 0 ? null : (
          <p
            className={[
              'break-words text-body-sm',
              entry.status === 'blocked' || entry.status === 'failed'
                ? 'text-status-critical'
                : 'text-fg',
            ].join(' ')}
          >
            {entry.message}
          </p>
        )}
      </div>
    </li>
  )
}
