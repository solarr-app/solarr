import { useQuery } from '@tanstack/react-query'
import { useNavigate } from '@tanstack/react-router'
import { useState } from 'react'

import {
  useRemoveItemFile,
  useRemoveItemFiles,
  useRefreshTarget,
  useSetMonitoring,
  useStartSearchOperation,
  type MonitoringPreset,
} from '../api/mutations'
import { searchOperationsQuery } from '../api/queries'
import { useStartRemoval } from '../api/removals'
import type { FileRemovalResult, SearchOperation, TargetDetail } from '../api/reads'
import { useAcquisition } from './media-kinds'
import { ReleaseSearchDialog } from './release-candidates'
import { WriteState } from './write-state'
import { operationOverlaps, SearchOperationStatus } from './search-operation-status'
import { itemName, itemSubject } from './subject'
import { stateLabel, stateTone } from '../i18n/host-words'
import { useTranslate } from '../i18n/i18n-context'
import { librarySearchDefaults } from '../routing/state'
import { usePermission } from '../shell/permissions'
import {
  Button,
  Checkbox,
  ConfirmAction,
  Icon,
  ModalDialog,
  Select,
  SelectionToolbar,
  StatusPill,
  Toast,
  Tooltip,
} from '../ui'

/**
 * The writes a target's detail page can perform.
 *
 * Every one of them addresses the target by its opaque owner and key, so
 * nothing here knows or asks what media type it is acting on. Each has an
 * explicit pending state, surfaces the host's own error, and invalidates only
 * the reads it changed — the rules live in `api/mutations.ts`, and these
 * components are what makes them visible to a person.
 */

export type TargetMonitoringProps = {
  detail: TargetDetail
}

/**
 * A monitoring toggle whose name never changes.
 *
 * The name says what the control does ("Monitor S01E01") and `aria-pressed`
 * says whether it is in force, so the state is announced without the label
 * swapping to its opposite verb. A sighted reader reads the filled or empty
 * icon, the state in its tooltip, and beside it where there is room for words.
 */
function MonitoringButton({
  isPending,
  label,
  monitored,
  onChange,
  state,
}: Readonly<{
  isPending: boolean
  label: string
  monitored: boolean
  onChange: (next: boolean) => void
  /** What is in force now, as the tooltip says it. */
  state: string
}>) {
  return (
    <Tooltip label={state}>
      <Button
        aria-label={label}
        aria-pressed={monitored}
        isPending={isPending}
        onPress={() => onChange(!monitored)}
        shape="icon"
        variant="ghost"
      >
        <MonitoringIcon monitored={monitored} />
      </Button>
    </Tooltip>
  )
}

function MonitoringIcon({ monitored }: Readonly<{ monitored: boolean }>) {
  return (
    <Icon
      className={['size-5 shrink-0', monitored ? 'text-accent' : ''].join(' ').trimEnd()}
      filled={monitored}
      name="bookmark"
    />
  )
}

/**
 * The title's only item, when it has just one: then the title *is* that item,
 * so it has no list, no counts and nothing to choose between. Decided
 * on item count, never on media type.
 */
export function soleItem(detail: TargetDetail): TargetDetail['items'][number] | undefined {
  return detail.itemCount === 1 && detail.items.length === 1 ? detail.items[0] : undefined
}

/**
 * Whether the host wants files for this target at all.
 *
 * The control states a value rather than toggling one, which is why the write
 * behind it is safe to retry: pressing it twice on a flaky connection cannot
 * leave monitoring in the state nobody chose.
 */
function currentMonitoringPreset(
  detail: TargetDetail,
  applied: MonitoringPreset | undefined,
): MonitoringPreset | null {
  if (detail.items.length !== detail.itemCount) return null
  const future = detail.futureItems === null ? null : new Set(detail.futureItems)
  const matches = {
    all: detail.monitored && detail.items.every((item) => item.monitored !== false),
    none: !detail.monitored && detail.items.every((item) => item.monitored === false),
    missing:
      detail.monitored &&
      detail.items.every((item) => (item.monitored !== false) === (item.file === null)),
    future:
      future !== null &&
      detail.monitored &&
      detail.items.every((item) => (item.monitored !== false) === future.has(item.key)),
  }
  // Presets can mean the same flags (a caught-up series misses only its future
  // episodes), so the one just applied keeps its name while it still holds.
  // Missing is not offered while no item has a file: that state is All.
  const isOffered = applied !== 'missing' || detail.items.some((item) => item.file !== null)
  if (applied !== undefined && isOffered && matches[applied]) return applied
  return (['all', 'none', 'missing', 'future'] as const).find((preset) => matches[preset]) ?? null
}

type MonitoringChoice = MonitoringPreset | 'custom'

export function TargetMonitoring({ detail }: TargetMonitoringProps) {
  const t = useTranslate()
  const canManage = usePermission('library.manage')
  const monitoring = useSetMonitoring()
  const [pendingPreset, setPendingPreset] = useState<MonitoringPreset | null>(null)
  const action = monitoring.data?.action
  const current = currentMonitoringPreset(detail, action?.preset)
  const sole = soleItem(detail)
  const monitoredCount = detail.items.filter((item) => item.monitored !== false).length
  const customLabel =
    detail.items.length === detail.itemCount
      ? t('target.monitoring.customCount', {
          monitored: monitoredCount,
          total: detail.itemCount,
        })
      : t('target.monitoring.custom')
  if (!canManage && sole !== undefined) return null
  if (!canManage) {
    // A role that cannot change monitoring still reads what it is.
    return (
      <div className="grid min-w-0 gap-1.5">
        <p className="text-label text-fg-secondary">{t('target.monitoring.preset.label')}</p>
        <p className="text-body text-fg">
          {current === null ? customLabel : t(`target.monitoring.preset.${current}`)}
        </p>
      </div>
    )
  }
  const noFiles =
    detail.items.length === detail.itemCount && detail.items.every((item) => item.file === null)
  const presets: readonly MonitoringPreset[] = [
    'all',
    ...(noFiles ? [] : (['missing'] as const)),
    ...(detail.futureItems === null ? [] : (['future'] as const)),
    'none',
  ]
  const options: readonly { id: MonitoringChoice; label: string }[] = [
    ...(current === null ? [{ id: 'custom' as const, label: customLabel }] : []),
    ...presets.map((preset) => ({
      id: preset as MonitoringChoice,
      label: t(`target.monitoring.preset.${preset}`),
    })),
  ]
  const presetCounts: Readonly<Record<MonitoringPreset, number>> = {
    all: detail.itemCount,
    future: detail.futureItems?.length ?? 0,
    missing: detail.items.filter((item) => item.file === null).length,
    none: detail.itemCount,
  }
  return (
    <div className="grid min-w-0 gap-1.5 sm:max-w-80">
      {sole === undefined ? (
        <>
          <Select<MonitoringChoice>
            isPending={monitoring.isPending}
            label={t('target.monitoring.preset.label')}
            onChange={(next) => {
              if (next === 'custom') return
              setPendingPreset(next)
            }}
            options={options}
            value={current ?? 'custom'}
          />
          <ModalDialog
            isOpen={pendingPreset !== null}
            onOpenChange={(open) => {
              if (!open) setPendingPreset(null)
            }}
            title={t('target.monitoring.confirm.title')}
          >
            {pendingPreset === null ? null : (
              <div className="grid gap-4">
                <p className="text-body text-fg-secondary">
                  {t(`target.monitoring.confirm.${pendingPreset}`, {
                    count: presetCounts[pendingPreset],
                    title: detail.title,
                  })}
                </p>
                <div className="flex flex-wrap justify-end gap-2">
                  <Button onPress={() => setPendingPreset(null)} variant="secondary">
                    {t('action.cancel')}
                  </Button>
                  <Button
                    onPress={() => {
                      const chosen = pendingPreset
                      setPendingPreset(null)
                      monitoring.mutate({ key: detail.key, owner: detail.owner, preset: chosen })
                    }}
                    variant="primary"
                  >
                    {t('target.monitoring.confirm.apply')}
                  </Button>
                </div>
              </div>
            )}
          </ModalDialog>
        </>
      ) : (
        // A title that is its one item is watched or it is not.
        <>
          <p className="text-label text-fg-secondary">{t('target.monitoring.preset.label')}</p>
          <Button
            isPending={monitoring.isPending}
            isSelected={detail.monitored && sole.monitored !== false}
            onPress={() =>
              monitoring.mutate({
                key: detail.key,
                owner: detail.owner,
                preset: detail.monitored && sole.monitored !== false ? 'none' : 'all',
              })
            }
            variant="secondary"
          >
            {t('library.monitored')}
          </Button>
        </>
      )}
      <WriteState
        error={monitoring.error}
        failedTitle={t('target.monitoring.failed')}
        isPending={monitoring.isPending}
        onDismiss={() => monitoring.reset()}
        subject={t('target.monitoring.subject')}
      />
      {monitoring.isSuccess && action != null ? (
        <Toast key={monitoring.submittedAt} message={t('target.monitoring.saved')} />
      ) : null}
    </div>
  )
}

/** Enough of a title to name it and write to it. */
export type TitleRef = Pick<TargetDetail, 'key' | 'owner' | 'title'>

/** Re-read the title's catalog from its metadata provider. */
export function useTitleRefresh(detail: TitleRef) {
  const refresh = useRefreshTarget()
  return {
    ...refresh,
    start: () => refresh.mutate({ key: detail.key, owner: detail.owner }),
  }
}

/**
 * What the refresh came to.
 *
 * The host answers once the lookup is done, so the pending state is the whole
 * wait. The outcome names how many items are new and, when the provider no
 * longer lists some, how many were kept rather than dropped.
 */
export function TargetRefreshResult({
  refresh,
}: Readonly<{ refresh: ReturnType<typeof useTitleRefresh> }>) {
  const t = useTranslate()
  const result = refresh.data
  return (
    <>
      <WriteState
        error={refresh.error}
        failedTitle={t('target.refresh.failed')}
        floating
        isPending={refresh.isPending}
        onDismiss={() => refresh.reset()}
        subject={t('target.refresh.subject')}
      />
      {refresh.isSuccess && result !== undefined ? (
        <Toast
          key={refresh.submittedAt}
          message={[
            t('target.refresh.done', { added: result.added, title: result.title }),
            result.retained > 0 ? t('target.refresh.retained', { count: result.retained }) : '',
          ]
            .join(' ')
            .trimEnd()}
        />
      ) : null}
    </>
  )
}

export type TargetRemovalProps = {
  detail: TitleRef
  /** Opened by the title's ⋯ menu, which gets the focus back. */
  isOpen: boolean
  onOpenChange: (open: boolean) => void
}

/**
 * Remove the target and everything the host keeps keyed on it.
 *
 * Once the host has started, the reader is taken back to the library rather
 * than left on a page whose subject is going. `RemovalNotices` says how it ends.
 */
export function TargetRemoval({ detail, isOpen, onOpenChange }: TargetRemovalProps) {
  const t = useTranslate()
  const navigate = useNavigate()
  const removal = useStartRemoval()
  const [deleteFiles, setDeleteFiles] = useState(false)
  return (
    <>
      <ConfirmAction
        confirmLabel={t('target.remove.confirm')}
        isOpen={isOpen}
        isPending={removal.isPending}
        onOpenChange={(open) => {
          // A choice made in one question never carries into the next.
          setDeleteFiles(false)
          onOpenChange(open)
        }}
        onConfirm={() => {
          removal.mutate(
            { deleteFiles, targets: [`${detail.owner}/${detail.key}`] },
            {
              onSuccess: () => void navigate({ search: librarySearchDefaults, to: '/library' }),
            },
          )
        }}
        question={t('target.remove.question', { title: detail.title })}
        tone="critical"
      >
        <div className="grid gap-2">
          <p className="text-body text-fg">{t('target.remove.consequence')}</p>
          <Checkbox
            isSelected={deleteFiles}
            label={t('target.remove.deleteFiles')}
            onChange={setDeleteFiles}
          />
          <p
            aria-hidden={!deleteFiles}
            className={['text-body-sm text-status-attention', deleteFiles ? '' : 'invisible']
              .join(' ')
              .trimEnd()}
          >
            {t('target.remove.deleteFiles.warning')}
          </p>
        </div>
      </ConfirmAction>
      <WriteState
        error={removal.error}
        failedTitle={t('target.remove.failed')}
        floating
        isPending={removal.isPending}
        onDismiss={() => removal.reset()}
        subject={t('target.remove.subject')}
      />
    </>
  )
}

export type ItemFileRemovalProps = {
  detail: TargetDetail
  item: string
  /** The item as its row names it, for the question and its trigger. */
  label: string
  onOutcome: (outcome: FileRemovalResult) => void
}

/** Remove one item's file record, so the upgrade loop wants it again. */
export function ItemFileRemoval({ detail, item, label, onOutcome }: ItemFileRemovalProps) {
  const t = useTranslate()
  const canManage = usePermission('library.manage')
  const removal = useRemoveItemFile()
  const [deleteFile, setDeleteFile] = useState(false)
  if (!canManage) return null
  return (
    <div className="grid gap-2">
      <ConfirmAction
        confirmLabel={t('target.file.remove.confirm')}
        isPending={removal.isPending}
        label={t('target.file.remove')}
        onOpenChange={(open) => {
          if (open) setDeleteFile(false)
        }}
        onConfirm={() =>
          removal.mutate(
            { deleteFile, item, key: detail.key, owner: detail.owner },
            { onSuccess: onOutcome },
          )
        }
        question={t('target.file.remove.question', { item: label })}
        tone="critical"
        triggerLabel={t('target.file.remove.label', { item: label })}
      >
        <div className="grid gap-2">
          <p className="text-body text-fg">{t('target.file.remove.consequence')}</p>
          <Checkbox
            isSelected={deleteFile}
            label={t('target.file.remove.deleteFile')}
            onChange={setDeleteFile}
          />
        </div>
      </ConfirmAction>
      <WriteState
        error={removal.error}
        failedTitle={t('target.file.remove.failed', { item: label })}
        floating
        isPending={removal.isPending}
        onDismiss={() => removal.reset()}
        subject={t('target.file.remove.subject')}
      />
    </div>
  )
}

export type AcquisitionActionsProps = {
  detail: TargetDetail
  items: readonly string[]
  onClear: () => void
  /** Searches the page reports beside what they are for, so not here too. */
  isReportedElsewhere?: (operation: SearchOperation) => boolean
}

/**
 * What can be done to the chosen items: search, manual search, monitoring and
 * file removal.
 *
 * The automatic search asks the host to decide and grab; the manual one asks
 * only what the host would have considered, and is therefore safe to run while
 * reading a failure. Automatic work is a durable host operation, so its state
 * survives navigation and reload; manual release selection remains separate.
 *
 * They sit in a selection toolbar that follows the reader down the list. Above the list alone, ticking an episode
 * forty rows down changed nothing anyone could see.
 */
export function AcquisitionActions({
  detail,
  isReportedElsewhere = () => false,
  items,
  onClear,
}: AcquisitionActionsProps) {
  const t = useTranslate()
  const canManage = usePermission('library.manage')
  const search = useStartSearchOperation()
  const acquires = useAcquisition()(detail.owner)
  // Held here rather than in the toolbar: a write's outcome must outlive the
  // selection it was made from, and must not reappear for the next one.
  const monitoring = useSetMonitoring()
  const removal = useRemoveItemFiles()
  const operations = useQuery(searchOperationsQuery([detail.target]))
  // What the open manual search is for. Its own copy, so a list re-read behind
  // the dialog cannot start the search over.
  const [manual, setManual] = useState<readonly string[]>([])
  const [isPicking, setPicking] = useState(false)
  const chosen = items.length > 0
  const blocked = (operations.data ?? []).some((operation) =>
    operationOverlaps(operation, detail.target, items),
  )
  const statusUnavailable = !operations.isFetchedAfterMount || operations.isError
  // A fragment, not a wrapper: the toolbar sticks only within its parent, so
  // it has to share one with the item list it follows.
  return (
    <>
      <SearchOperationStatus
        error={operations.error}
        isPending={!operations.isFetchedAfterMount}
        onRetry={() => void operations.refetch()}
        operations={(operations.data ?? []).filter((one) => !isReportedElsewhere(one))}
      />
      {/* Searching, by either route, is a write a role may not hold (ADR-0054). */}
      {canManage ? (
        <>
          <SelectionToolbar active={chosen} label={t('target.items.selection')}>
            <div className="flex flex-wrap items-center gap-2">
              <p aria-live="polite" className="tabular-nums text-body-sm text-fg-muted">
                {t('target.items.selected', { count: items.length })}
              </p>
              <Button isDisabled={removal.isPending} onPress={onClear} variant="ghost">
                {t('target.items.clear')}
              </Button>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              {acquires ? (
                <>
                  <Button
                    isDisabled={!chosen || statusUnavailable || blocked}
                    isPending={search.isPending}
                    onPress={() =>
                      search.mutate({ items: [...items], key: detail.key, owner: detail.owner })
                    }
                    variant="primary"
                  >
                    {t('target.search')}
                  </Button>
                  <Button
                    isDisabled={!chosen}
                    onPress={() => {
                      setManual(items)
                      setPicking(true)
                    }}
                    variant="secondary"
                  >
                    {t('target.manualSearch')}
                  </Button>
                </>
              ) : null}
              <ItemsMonitoring detail={detail} items={items} monitoring={monitoring} />
              <ItemsFileRemoval detail={detail} items={items} removal={removal} />
            </div>
            {acquires ? (
              <p className="text-body-sm text-fg-secondary">{t('search.selection.scope')}</p>
            ) : null}
          </SelectionToolbar>
          <WriteState
            error={search.error}
            failedTitle={t('target.search.failed')}
            floating
            isPending={search.isPending}
            onDismiss={() => search.reset()}
            subject={t('target.search.subject')}
          />
          <WriteState
            error={monitoring.error}
            failedTitle={t('target.monitoring.failed')}
            floating
            isPending={monitoring.isPending}
            onDismiss={() => monitoring.reset()}
            subject={t('target.monitoring.subject')}
          />
          <FilesRemovalState detail={detail} removal={removal} />
          <ReleaseSearchDialog
            detail={detail}
            isOpen={isPicking}
            items={manual}
            onOpenChange={setPicking}
            subject={itemSubject(
              detail.title,
              manual.length === 1
                ? detail.items.find((item) => item.key === manual[0])?.label
                : t('library.itemCount', { count: manual.length }),
            )}
          />
        </>
      ) : null}
    </>
  )
}

type ItemsActionProps = Readonly<{ detail: TargetDetail; items: readonly string[] }>

/** Monitor or unmonitor every chosen item in one write. */
function ItemsMonitoring({
  detail,
  items,
  monitoring,
}: ItemsActionProps & Readonly<{ monitoring: ReturnType<typeof useSetMonitoring> }>) {
  const t = useTranslate()
  const set = (monitored: boolean) =>
    monitoring.mutate({
      items: Object.fromEntries(items.map((item) => [item, monitored])),
      key: detail.key,
      owner: detail.owner,
    })
  return (
    <>
      <Button isPending={monitoring.isPending} onPress={() => set(true)} variant="secondary">
        {t('target.items.monitor')}
      </Button>
      <Button isPending={monitoring.isPending} onPress={() => set(false)} variant="secondary">
        {t('target.items.unmonitor')}
      </Button>
    </>
  )
}

/**
 * Remove the files recorded for the chosen items that have one.
 *
 * Chosen items without a file are left out of the question and the count: the
 * reader is asked about exactly the files that will go, by name.
 */
function ItemsFileRemoval({
  detail,
  items,
  removal,
}: ItemsActionProps & Readonly<{ removal: ReturnType<typeof useRemoveItemFiles> }>) {
  const t = useTranslate()
  const [deleteFile, setDeleteFile] = useState(false)
  const chosen = new Set(items)
  const withFiles = detail.items.filter((item) => chosen.has(item.key) && item.file !== null)
  return (
    <ConfirmAction
      confirmLabel={t('target.items.files.remove.confirm', { count: withFiles.length })}
      isDisabled={withFiles.length === 0}
      isPending={removal.isPending}
      label={t('target.items.files.remove')}
      onOpenChange={(open) => {
        if (open) setDeleteFile(false)
      }}
      onConfirm={() =>
        removal.mutate({
          deleteFile,
          items: withFiles.map((item) => item.key),
          key: detail.key,
          owner: detail.owner,
        })
      }
      question={t('target.items.files.remove.question', { count: withFiles.length })}
      tone="critical"
    >
      <div className="grid gap-3">
        <p className="text-body text-fg">{t('target.items.files.remove.consequence')}</p>
        <ul className="grid max-h-48 list-none gap-0.5 overflow-y-auto p-0 text-body-sm text-fg-secondary">
          {withFiles.map((item) => (
            <li key={item.key}>{itemName(item)}</li>
          ))}
        </ul>
        <Checkbox
          isSelected={deleteFile}
          label={t('target.items.files.remove.deleteFiles')}
          onChange={setDeleteFile}
        />
      </div>
    </ConfirmAction>
  )
}

/** What the last bulk file removal did, kept apart from the selection. */
function FilesRemovalState({
  detail,
  removal,
}: Readonly<{ detail: TargetDetail; removal: ReturnType<typeof useRemoveItemFiles> }>) {
  const t = useTranslate()
  const labels = new Map(detail.items.map((item) => [item.key, item.label]))
  const outcomes = removal.data ?? []
  const failed = outcomes.filter((outcome) => outcome.status === 'failed')
  const removed = outcomes.length - failed.length
  return (
    <WriteState
      error={removal.error}
      failedTitle={t('target.items.files.remove.failed')}
      floating
      needsReading={failed.length > 0}
      isPending={removal.isPending}
      onDismiss={() => removal.reset()}
      outcome={
        outcomes.length === 0 ? null : (
          <div className="grid gap-1">
            <p className="text-body-sm text-fg">
              {t('target.items.files.removed', { count: removed })}
            </p>
            {failed.map((outcome) => (
              <p className="text-body-sm text-status-critical" key={outcome.item}>
                {t('target.items.files.failedItem', {
                  error: outcome.error ?? '',
                  item: labels.get(outcome.item) ?? outcome.item,
                })}
              </p>
            ))}
          </div>
        )
      }
      subject={t('target.file.remove.subject')}
    />
  )
}

export type ItemMonitoringProps = {
  detail: TargetDetail
  item: string
  label: string
  monitored: boolean
}

/**
 * Whether the host wants a file for one item of this target.
 *
 * A refused per-item edit is announced next to the control that made it, rather
 * than only reverting the box on the next read: a checkbox that silently snaps
 * back is indistinguishable from one nobody pressed.
 */
export function ItemMonitoring({ detail, item, label, monitored }: ItemMonitoringProps) {
  const t = useTranslate()
  const canManage = usePermission('library.manage')
  const monitoring = useSetMonitoring()
  if (!canManage) {
    return (
      <span className="inline-flex size-9 items-center justify-center">
        <MonitoringIcon monitored={monitored} />
        <span className="sr-only">
          {t(monitored ? 'library.monitored' : 'library.notMonitored')}
        </span>
      </span>
    )
  }
  return (
    <div className="grid gap-1">
      <MonitoringButton
        isPending={monitoring.isPending}
        label={t('target.item.monitoring.label', { item: label })}
        monitored={monitored}
        onChange={(next) =>
          monitoring.mutate({ items: { [item]: next }, key: detail.key, owner: detail.owner })
        }
        state={t(monitored ? 'library.monitored' : 'library.notMonitored')}
      />
      {/* The button itself reads as pending; a second line would move the row. */}
      {monitoring.error === null ? null : (
        <WriteState
          error={monitoring.error}
          failedTitle={t('target.item.monitoring.failed', { item: label })}
          floating
          isPending={false}
          onDismiss={() => monitoring.reset()}
          subject={t('target.monitoring.subject')}
        />
      )}
    </div>
  )
}

export type GroupMonitoringProps = {
  detail: TargetDetail
  /** The section's heading, as the reader already sees it above the control. */
  group: string
  items: readonly string[]
  /** How many of them are monitored; all of them is the pressed state. */
  monitored: number
}

/**
 * Whether the host wants files for a whole section of this target.
 *
 * One write, not one per item: "stop watching this season except the finale"
 * is a single editorial act, and the host records any number of item flags in
 * one critical section (ADR-0035 Decision 6). A burst of requests would let a
 * reader see half of it, and would make the section's own state — which is
 * derived from every item in it — flicker through values nobody chose.
 *
 * The control states a value rather than toggling one, so it is safe to retry.
 */
export function GroupMonitoring({ detail, group, items, monitored }: GroupMonitoringProps) {
  const t = useTranslate()
  const canManage = usePermission('library.manage')
  const monitoring = useSetMonitoring()
  // Each item row still states its own monitoring to a role that cannot change it.
  if (!canManage) return null
  const state =
    monitored === items.length
      ? t('target.group.monitoring.all')
      : monitored === 0
        ? t('library.notMonitored')
        : t('target.group.monitoring.some', { items: items.length, monitored })
  return (
    <div className="grid gap-1">
      <span className="inline-flex items-center">
        <MonitoringButton
          isPending={monitoring.isPending}
          label={t('target.group.monitoring.label', { group })}
          monitored={monitored === items.length}
          onChange={(next) =>
            monitoring.mutate({
              items: Object.fromEntries(items.map((item) => [item, next])),
              key: detail.key,
              owner: detail.owner,
            })
          }
          state={state}
        />
        <span className="text-body-sm text-fg-secondary">{state}</span>
      </span>
      <WriteState
        error={monitoring.error}
        failedTitle={t('target.group.monitoring.failed', { group })}
        floating
        isPending={monitoring.isPending}
        onDismiss={() => monitoring.reset()}
        subject={t('target.monitoring.subject')}
      />
    </div>
  )
}

export type GroupSearchProps = {
  detail: Pick<TargetDetail, 'key' | 'owner' | 'target'>
  /** The section's heading, as the reader already sees it above the control. */
  group: string
  /** The section's monitored items: the only ones a section search asks for. */
  items: readonly string[]
  /** What the button says where the items are not all the section's monitored ones. */
  text?: string
}

/**
 * An automatic search for a whole section's monitored items, in one press.
 *
 * Sonarr's season search asks for the season's monitored episodes only, so an
 * episode a person stopped watching is not fetched back by searching its
 * season. The host turns several items of one section into one section query
 * (ADR-0061); this is the same search the page's Search button starts, without
 * the choosing step. Its progress is the page's own operation status.
 */
export function GroupSearch({ detail, group, items, text }: GroupSearchProps) {
  const t = useTranslate()
  const canManage = usePermission('library.manage')
  const search = useStartSearchOperation()
  const operations = useQuery(searchOperationsQuery([detail.target]))
  const acquires = useAcquisition()
  if (!canManage || !acquires(detail.owner)) return null
  const blocked = (operations.data ?? []).some((operation) =>
    operationOverlaps(operation, detail.target, items),
  )
  const statusUnavailable = !operations.isFetchedAfterMount || operations.isError
  return (
    <div className="grid gap-1">
      <Button
        aria-label={t('target.group.search.label', { group })}
        isDisabled={items.length === 0 || statusUnavailable || blocked}
        isPending={search.isPending}
        onPress={() => search.mutate({ items: [...items], key: detail.key, owner: detail.owner })}
        shape="text"
        variant="ghost"
      >
        <Icon className="size-5 shrink-0" name="search" />
        {/* A phone's section header keeps its three controls on one line. */}
        <span className={text === undefined ? 'max-sm:sr-only' : undefined}>
          {text ?? t('target.group.search.short')}
        </span>
      </Button>
      <WriteState
        error={search.error}
        failedTitle={t('target.group.search.failed', { group })}
        floating
        isPending={search.isPending}
        onDismiss={() => search.reset()}
        subject={t('target.search.subject')}
      />
    </div>
  )
}

export type ItemSearchProps = {
  detail: TargetDetail
  /** While its item is being searched, or what is running is not known yet. */
  isDisabled: boolean
  item: string
  label: string
}

/** The same automatic search for one item, from its own row. */
export function ItemSearch({ detail, isDisabled, item, label }: ItemSearchProps) {
  const t = useTranslate()
  const search = useStartSearchOperation()
  const acquires = useAcquisition()
  if (!acquires(detail.owner)) return null
  return (
    <div className="grid gap-1">
      <Tooltip label={t('target.search')}>
        <Button
          aria-label={t('target.item.search.label', { item: label })}
          isDisabled={isDisabled}
          isPending={search.isPending}
          onPress={() => search.mutate({ items: [item], key: detail.key, owner: detail.owner })}
          shape="icon"
          variant="ghost"
        >
          <Icon className="size-5 shrink-0" name="search" />
        </Button>
      </Tooltip>
      {search.error === null ? null : (
        <WriteState
          error={search.error}
          failedTitle={t('target.group.search.failed', { group: label })}
          floating
          isPending={false}
          onDismiss={() => search.reset()}
          subject={t('target.search.subject')}
        />
      )}
    </div>
  )
}

export type QueueStatusProps = {
  state: string
}

/** One acquisition state, as a target's item row shows it. */
export function QueueStatus({ state }: QueueStatusProps) {
  const t = useTranslate()
  return <StatusPill tone={stateTone(state)}>{stateLabel(t, state)}</StatusPill>
}
