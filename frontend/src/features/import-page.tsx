import { useQuery } from '@tanstack/react-query'
import { useEffect, useId, useMemo, useRef, useState } from 'react'

import type {
  ManualImportFileResponse,
  ManualImportPreviewResponse,
  ManualImportResultResponse,
  ManualImportScanResponse,
} from '../api/generated/types.gen'
import { usePreviewManualImport, useRunManualImport } from '../api/mutations'
import {
  libraryQuery,
  manualImportScanQuery,
  SEARCH_RESULT_LIMIT,
  targetQuery,
} from '../api/queries'
import { useI18n, useTranslate } from '../i18n/i18n-context'
import { useFailureMessage, usePermission } from '../shell/permissions'
import { RoleRefusal } from './role-refusal'
import type { MessageKey } from '../i18n/catalog'
import {
  Button,
  Checkbox,
  ComboBox,
  DataTable,
  Disclosure,
  EmptyState,
  ErrorState,
  Panel,
  StatusPill,
  TextField,
  type Column,
  type ComboBoxOption,
  type StatusTone,
} from '../ui'
import { FolderBrowser } from './folder-browser'
import { AddForImport } from './import-add'
import {
  candidateTitle,
  commonFolder,
  importGroups,
  type ImportGroup,
  type ImportNeed,
} from './import-groups'
import { useQualityName } from './quality-name'
import { ReadState } from './read-state'
import { WriteState } from './write-state'
import { itemName, itemSubject, titleWithYear } from './subject'

/** How long the target search waits after a keystroke before asking the host. */
const TARGET_DEBOUNCE_MS = 200

/** What one file will be imported as: the host's proposal or a person's correction. */
type Choice = {
  target: string
  title: string
  itemKeys: readonly string[]
  /** What the match names beside its title; empty when the title says it. */
  itemSummary: string
  preview: ManualImportPreviewResponse
}

const resultTone: Record<ManualImportResultResponse['status'], StatusTone> = {
  already_imported: 'idle',
  failed: 'critical',
  imported: 'ok',
}

const resultLabel: Record<ManualImportResultResponse['status'], MessageKey> = {
  already_imported: 'import.result.already',
  failed: 'import.result.failed',
  imported: 'import.result.imported',
}

function initialChoices(scan: ManualImportScanResponse): Record<string, Choice> {
  const choices: Record<string, Choice> = {}
  for (const file of scan.files) {
    const [candidate] = file.candidates
    if (file.proposal === null || candidate === undefined) continue
    choices[file.path] = {
      itemKeys: candidate.item_keys,
      itemSummary: candidate.item_summary,
      preview: file.proposal,
      target: candidate.target,
      title: candidateTitle(candidate),
    }
  }
  return choices
}

/**
 * Bring files that already exist on the server into the library (ADR-0047).
 *
 * Three steps a person walks in order: name a folder, review what the host
 * read each file as — correcting what it could not decide — and import the
 * files they chose. Every destination is shown before anything is written,
 * and the answer is one outcome per file, because "twelve imported, one
 * refused" is only useful if it says which one and why.
 *
 * The review is kept after an import rather than replaced by a fresh scan:
 * a file that failed keeps the correction a person made, so fixing the cause
 * and importing again is one action. Repeating an import is safe on the host.
 */
export function ImportPage() {
  const t = useTranslate()
  const canManage = usePermission('library.manage')
  const [address, setAddress] = useState('')
  const [folder, setFolder] = useState<string | null>(null)
  const [browsing, setBrowsing] = useState(false)
  // A new review each time a scan is asked for; adding a title reads the
  // folder again under the review it was asked from.
  const [review, setReview] = useState(0)
  const [again, setAgain] = useState(false)
  const scan = useQuery({ ...manualImportScanQuery(folder ?? ''), enabled: folder !== null })
  // Scanning a folder and importing from it are both library.manage (ADR-0054).
  if (!canManage) return <RoleRefusal title={t('import.title')} />

  return (
    <div className="grid gap-4">
      <Panel description={t('import.description')} title={t('import.title')}>
        <form
          className="grid gap-3"
          onSubmit={(event) => {
            event.preventDefault()
            const next = address.trim()
            if (!next) return
            setAgain(false)
            if (next !== folder) setFolder(next)
            else void scan.refetch().then(() => setReview((count) => count + 1))
          }}
        >
          <TextField
            action={<Button onPress={() => setBrowsing(true)}>{t('folderBrowser.browse')}</Button>}
            description={t('import.folder.hint')}
            label={t('import.folder')}
            onChange={setAddress}
            value={address}
          />
          <div>
            <Button
              isDisabled={address.trim().length === 0 || scan.isFetching}
              type="submit"
              variant="primary"
            >
              {t(scan.isFetching ? 'import.scanning' : 'import.scan')}
            </Button>
          </div>
        </form>
      </Panel>
      {browsing ? (
        <FolderBrowser
          description={t('import.browser.description')}
          initialPath={address.trim() || undefined}
          onClose={() => setBrowsing(false)}
          onSelect={(path) => {
            setBrowsing(false)
            setAddress(path)
            setFolder(path)
          }}
          requireWritable={false}
        />
      ) : null}
      {folder === null ? (
        <EmptyState description={t('import.start.description')} title={t('import.start.title')} />
      ) : (
        <ReadState
          data={scan.data}
          // A folder that could not be read again leaves what was settled.
          error={again && scan.data !== undefined ? null : scan.error}
          isPending={scan.isPending}
          onRetry={() => void scan.refetch()}
          subject={t('import.scan.subject')}
        >
          {(result) => (
            <Review
              key={`${folder}:${review}`}
              onRescan={() => {
                setAgain(true)
                return scan.refetch()
              }}
              rescanError={again ? scan.error : null}
              scan={result}
            />
          )}
        </ReadState>
      )}
    </div>
  )
}

/** How many of a group's files show before the rest are asked for. */
const GROUP_ROWS = 50

const needLabel: Record<ImportNeed, MessageKey> = {
  attention: 'import.need.attention',
  done: 'import.need.done',
  ready: 'import.need.ready',
}

/**
 * The files of one scan, in groups: what needs a person first, then what is
 * ready, then what is already there.
 *
 * A correction, a choice and a result are kept by path beside the scan rather
 * than copied out of it, so reading the folder again after adding a title
 * keeps everything a person had already settled.
 */
function Review({
  onRescan,
  rescanError,
  scan,
}: Readonly<{
  onRescan: () => Promise<unknown>
  rescanError: Error | null
  scan: ManualImportScanResponse
}>) {
  const t = useTranslate()
  const { formatFileSize } = useI18n()
  const failure = useFailureMessage()
  const run = useRunManualImport()
  const [corrections, setCorrections] = useState<Readonly<Record<string, Choice>>>({})
  const choices = useMemo(() => ({ ...initialChoices(scan), ...corrections }), [corrections, scan])
  // Everything that can be imported is chosen until a person says otherwise.
  const [picks, setPicks] = useState<Readonly<Record<string, boolean>>>({})
  const [results, setResults] = useState<Readonly<Record<string, ManualImportResultResponse>>>({})
  const [folds, setFolds] = useState<Readonly<Record<string, boolean>>>({})
  const [adding, setAdding] = useState<ImportGroup | null>(null)
  const [added, setAdded] = useState<{ title: string; isReading: boolean } | null>(null)
  const heading = useRef<HTMLSpanElement>(null)
  const groups = useMemo(() => importGroups(t, scan.files), [scan.files, t])

  // The group whose title was just added goes once its files match, and the
  // button that had the focus with it.
  useEffect(() => {
    if (added !== null && document.activeElement === document.body) heading.current?.focus()
  }, [added, scan])

  if (scan.files.length === 0) {
    return (
      <div className="grid gap-3">
        <EmptyState description={t('import.empty.description')} title={t('import.empty.title')} />
        {scan.truncated ? <Truncated /> : null}
      </div>
    )
  }

  const importable = (path: string) =>
    choices[path]?.preview.status === 'ready' &&
    (results[path] === undefined || results[path].status === 'failed')
  const ready = scan.files.filter((file) => importable(file.path))
  const isChosen = (path: string) => importable(path) && (picks[path] ?? true)
  const chosen = ready.filter((file) => isChosen(file.path))
  const pick = (files: readonly ManualImportFileResponse[], on: boolean) =>
    setPicks((current) => ({
      ...current,
      ...Object.fromEntries(files.map((file) => [file.path, on])),
    }))

  const start = () =>
    run.mutate(
      {
        files: chosen.flatMap((file) => {
          const choice = choices[file.path]
          return choice === undefined
            ? []
            : [{ itemKeys: choice.itemKeys, path: file.path, target: choice.target }]
        }),
        folder: scan.folder,
      },
      {
        onSuccess: (outcome) =>
          setResults((current) => ({
            ...current,
            ...Object.fromEntries(outcome.results.map((result) => [result.path, result])),
          })),
      },
    )

  const groupView = (group: ImportGroup) => {
    const open = group.files.filter((file) => importable(file.path))
    const picked = open.filter((file) => isChosen(file.path))
    const statuses = group.files.map((file) => results[file.path]?.status)
    const failed = statuses.filter((status) => status === 'failed').length
    const imported = statuses.filter((status) => status === 'imported').length
    const folder = commonFolder(
      group.files.flatMap((file) => choices[file.path]?.preview.destination ?? []),
    )
    return (
      <Disclosure
        actions={
          <>
            {group.unmatched === null ? null : (
              <Button
                {...(group.unmatched.reading === null
                  ? {}
                  : { 'aria-label': t('import.add.label', { title: group.label }) })}
                isDisabled={run.isPending}
                onPress={() => setAdding(group)}
              >
                {t(group.unmatched.reading === null ? 'import.add.any' : 'import.add')}
              </Button>
            )}
            {open.length === 0 ? null : (
              <Checkbox
                isDisabled={run.isPending}
                isIndeterminate={picked.length > 0 && picked.length < open.length}
                isSelected={picked.length === open.length}
                label={t('import.selectGroup', { group: group.label })}
                labelHidden
                onChange={(on) => pick(open, on)}
              />
            )}
          </>
        }
        hint={[
          t('import.group.files', { count: group.files.length }),
          formatFileSize(group.files.reduce((sum, file) => sum + file.size, 0)),
          imported === 0 ? null : t('import.group.imported', { count: imported }),
          failed === 0 ? null : t('import.group.failed', { count: failed }),
        ]
          .filter((part) => part !== null)
          .join(' · ')}
        isExpanded={
          folds[group.id] ?? (group.need === 'attention' || failed > 0 || groups.length === 1)
        }
        key={group.id}
        label={group.label}
        onExpandedChange={(open) => setFolds((current) => ({ ...current, [group.id]: open }))}
        status={
          group.unmatched !== null ? (
            <p className="px-2 text-body-sm text-fg-secondary">{t('import.group.unmatched')}</p>
          ) : folder === null || group.need === 'done' ? null : (
            <p className="px-2 text-body-sm text-fg-muted">
              {t('import.group.to')}{' '}
              <span className="font-mono [overflow-wrap:anywhere]">{folder}</span>
            </p>
          )
        }
      >
        <GroupFiles
          choices={choices}
          folder={scan.folder}
          group={group}
          importable={importable}
          isChosen={isChosen}
          isDisabled={run.isPending}
          onChoose={(file, choice) => {
            setCorrections((current) => ({ ...current, [file.path]: choice }))
            pick([file], true)
          }}
          onPick={(file, on) => pick([file], on)}
          results={results}
          to={folder}
        />
      </Disclosure>
    )
  }

  return (
    <Panel
      description={t('import.review.description', { folder: scan.folder })}
      title={
        <span ref={heading} tabIndex={-1}>
          {t('import.review.title')}
        </span>
      }
    >
      <div className="grid gap-4">
        {scan.truncated ? <Truncated /> : null}
        <div className="flex flex-wrap items-center gap-3">
          <Checkbox
            isDisabled={ready.length === 0 || run.isPending}
            isIndeterminate={chosen.length > 0 && chosen.length < ready.length}
            isSelected={ready.length > 0 && chosen.length === ready.length}
            label={t('import.selectReady', { count: ready.length })}
            onChange={(on) => pick(ready, on)}
          />
          <Button
            isDisabled={chosen.length === 0}
            isPending={run.isPending}
            onPress={start}
            variant="primary"
          >
            {t(run.isPending ? 'import.running' : 'import.run', { count: chosen.length })}
          </Button>
        </div>
        <p className="text-body-sm text-fg empty:hidden" role="status">
          {added === null
            ? null
            : t(added.isReading ? 'import.add.reading' : 'import.add.done', { title: added.title })}
        </p>
        {rescanError === null ? null : (
          <ErrorState
            description={failure(rescanError, t('state.error.title'))}
            onRetry={() => void onRescan()}
          />
        )}
        <WriteState
          error={run.error}
          failedTitle={t('import.failed')}
          isPending={run.isPending}
          onDismiss={() => run.reset()}
          outcome={
            run.data === undefined ? null : (
              <p className="text-body">
                {t('import.outcome', {
                  already: run.data.already_imported,
                  failed: run.data.failed,
                  imported: run.data.imported,
                })}
              </p>
            )
          }
          subject={t('import.run.subject')}
        />
        {(['attention', 'ready', 'done'] as const).map((need) => {
          const listed = groups.filter((group) => group.need === need)
          if (listed.length === 0) return null
          return (
            <section aria-label={t(needLabel[need])} className="grid gap-2" key={need}>
              <p aria-hidden="true" className="text-label text-fg-secondary">
                {t(needLabel[need])}
              </p>
              {listed.map(groupView)}
            </section>
          )
        })}
      </div>
      {adding === null ? null : (
        <AddForImport
          onAdded={(title) => {
            setAdding(null)
            setAdded({ isReading: true, title })
            void onRescan().finally(() => setAdded({ isReading: false, title }))
          }}
          onClose={() => setAdding(null)}
          reading={adding.unmatched?.reading ?? null}
        />
      )}
    </Panel>
  )
}

function Truncated() {
  const t = useTranslate()
  return (
    <p className="text-body-sm text-fg-muted" role="status">
      {t('import.truncated')}
    </p>
  )
}

type GroupFilesProps = {
  choices: Readonly<Record<string, Choice>>
  folder: string
  group: ImportGroup
  importable: (path: string) => boolean
  isChosen: (path: string) => boolean
  isDisabled: boolean
  onChoose: (file: ManualImportFileResponse, choice: Choice) => void
  onPick: (file: ManualImportFileResponse, on: boolean) => void
  results: Readonly<Record<string, ManualImportResultResponse>>
  /** The folder every destination is in, which the group's line shows. */
  to: string | null
}

/** One line per file; its path, destination and match editor are a fold away. */
function GroupFiles({
  choices,
  folder,
  group,
  importable,
  isChosen,
  isDisabled,
  onChoose,
  onPick,
  results,
  to,
}: Readonly<GroupFilesProps>) {
  const t = useTranslate()
  const { formatFileSize } = useI18n()
  const qualityName = useQualityName()
  const [limit, setLimit] = useState(GROUP_ROWS)
  const qualityOf = (file: ManualImportFileResponse) => {
    const id = choices[file.path]?.preview.quality ?? null
    return id === null ? null : qualityName(id)
  }
  // A failure is never behind *Show more*.
  const shown = Math.max(
    limit,
    1 + group.files.findLastIndex((file) => results[file.path]?.status === 'failed'),
  )
  const more = group.files.length - shown
  return (
    <>
      <DataTable
        caption={group.label}
        columns={
          [
            {
              cell: (file) => (
                <Checkbox
                  isDisabled={!importable(file.path) || isDisabled}
                  isSelected={isChosen(file.path)}
                  label={t('import.select', { path: file.path })}
                  labelHidden
                  onChange={(on) => onPick(file, on)}
                />
              ),
              header: t('import.column.select'),
              id: 'selected',
              mobilePriority: 'primary',
              role: 'selection',
            },
            {
              cell: (file) => (
                <span className="font-mono text-body-sm [overflow-wrap:anywhere]">
                  {file.path.split('/').at(-1)}
                </span>
              ),
              header: t('import.column.file'),
              id: 'file',
              mobilePriority: 'primary',
            },
            {
              cell: (file) => (
                <FileMatch
                  choice={choices[file.path]}
                  file={file}
                  isMixed={group.isMixed}
                  result={results[file.path]}
                  to={group.need === 'done' ? undefined : to}
                />
              ),
              header: t('import.as'),
              id: 'as',
              mobilePriority: 'primary',
            },
            {
              cell: (file) => <span className="whitespace-nowrap">{qualityOf(file)}</span>,
              header: t('import.quality'),
              id: 'quality',
              mobilePriority: 'hidden',
            },
            {
              cell: (file) => formatFileSize(file.size),
              header: t('import.column.size'),
              id: 'size',
              mobilePriority: 'hidden',
              numeric: true,
            },
          ] satisfies readonly Column<ManualImportFileResponse>[]
        }
        data-testid="import-files"
        isRowSelected={(file) => isChosen(file.path)}
        rowDetail={{
          label: (file) => t('import.details.label', { path: file.path }),
          render: (file) => (
            <FileDetail
              choice={choices[file.path]}
              file={file}
              folder={folder}
              isDisabled={isDisabled}
              onChoose={(choice) => onChoose(file, choice)}
              quality={qualityOf(file)}
            />
          ),
          tooltip: t('import.details'),
        }}
        rowKey={(file) => file.path}
        rows={group.files.slice(0, shown)}
      />
      {more > 0 ? (
        <div>
          <Button onPress={() => setLimit(group.files.length)} variant="ghost">
            {t('import.group.more', { count: more })}
          </Button>
        </div>
      ) : null}
    </>
  )
}

/** What a file will be imported as, and the one thing in the way of it. */
function FileMatch({
  choice,
  file,
  isMixed,
  result,
  to,
}: Readonly<{
  choice: Choice | undefined
  file: ManualImportFileResponse
  isMixed: boolean
  result: ManualImportResultResponse | undefined
  to: string | null | undefined
}>) {
  const t = useTranslate()
  const preview = choice?.preview
  // Below the folder the group names; a name alone in it says nothing new.
  const place =
    to === undefined || !preview?.destination
      ? ''
      : to === null
        ? preview.destination
        : preview.destination.slice(to.length + 1)
  if (choice === undefined) {
    return (
      <span className="text-body-sm text-fg-secondary">
        {t(file.match === 'ambiguous' ? 'import.as.ambiguous' : 'import.as.none')}
      </span>
    )
  }
  return (
    <span className="grid min-w-0 gap-0.5">
      <span className="break-words">
        {isMixed || choice.target !== file.candidates[0]?.target || choice.itemSummary === ''
          ? itemSubject(choice.title, choice.itemSummary)
          : choice.itemSummary}
      </span>
      {place.includes('/') ? (
        <span className="text-body-sm text-fg-muted">
          {t('import.group.to')} <span className="font-mono [overflow-wrap:anywhere]">{place}</span>
        </span>
      ) : null}
      {preview?.status === 'blocked' ? (
        <span className="text-body-sm text-status-critical [overflow-wrap:anywhere]">
          {preview.reason}
        </span>
      ) : preview?.warning ? (
        <span className="text-body-sm text-status-attention">{preview.warning}</span>
      ) : null}
      {result === undefined ? null : (
        <span className="flex flex-wrap items-center gap-2 text-body-sm">
          <StatusPill tone={resultTone[result.status]}>{t(resultLabel[result.status])}</StatusPill>
          {result.status === 'failed' ? (
            <span className="min-w-0 text-fg [overflow-wrap:anywhere]">{result.message}</span>
          ) : null}
        </span>
      )}
    </span>
  )
}

function FileDetail({
  choice,
  file,
  folder,
  isDisabled,
  onChoose,
  quality,
}: Readonly<{
  choice: Choice | undefined
  file: ManualImportFileResponse
  folder: string
  isDisabled: boolean
  onChoose: (choice: Choice) => void
  quality: string | null
}>) {
  const t = useTranslate()
  const { formatFileSize } = useI18n()
  // A file with no match has nothing to show but the way to give it one.
  const [editing, setEditing] = useState(choice === undefined)
  return (
    <div className="grid gap-3">
      <dl className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-3 gap-y-0.5 text-body-sm">
        <dt className="text-fg-muted">{t('import.column.file')}</dt>
        <dd className="min-w-0 font-mono [overflow-wrap:anywhere]">{file.path}</dd>
        {choice?.preview.destination ? (
          <>
            <dt className="text-fg-muted">{t('import.destination')}</dt>
            <dd className="min-w-0 font-mono [overflow-wrap:anywhere]">
              {choice.preview.destination}
            </dd>
          </>
        ) : null}
        <dt className="text-fg-muted">{t('import.column.size')}</dt>
        <dd className="min-w-0">
          {[formatFileSize(file.size), quality].filter((part) => part !== null).join(' · ')}
        </dd>
      </dl>
      {choice === undefined ? null : (
        <div>
          <Button
            aria-expanded={editing}
            aria-label={t(editing ? 'import.change.close.label' : 'import.change.label', {
              path: file.path,
            })}
            isDisabled={isDisabled}
            onPress={() => setEditing(!editing)}
          >
            {t(editing ? 'import.change.close' : 'import.change')}
          </Button>
        </div>
      )}
      {editing ? (
        <MatchEditor
          choice={choice}
          file={file}
          folder={folder}
          onChoose={(next) => {
            onChoose(next)
            if (next.preview.status !== 'blocked') setEditing(false)
          }}
        />
      ) : null}
    </div>
  )
}

/**
 * Correct one file's match: pick a library target, then the items the file is.
 *
 * The host's candidates come first because an ambiguous file is usually one
 * of them; any library title can be searched for when none is right. The
 * choice is previewed by the host before it replaces the row's, so a
 * correction the host would refuse says why here, not after an import.
 */
function MatchEditor({
  choice,
  file,
  folder,
  onChoose,
}: Readonly<{
  choice: Choice | undefined
  file: ManualImportFileResponse
  folder: string
  onChoose: (choice: Choice) => void
}>) {
  const t = useTranslate()
  const preview = usePreviewManualImport()
  const [target, setTarget] = useState<{ target: string; title: string } | null>(
    choice === undefined ? null : { target: choice.target, title: choice.title },
  )
  const [keys, setKeys] = useState<ReadonlySet<string>>(new Set(choice?.itemKeys ?? []))
  const [owner = '', key = ''] = (target?.target ?? '').split('/', 2)
  const detail = useQuery({ ...targetQuery(owner, key), enabled: target !== null })
  const itemsId = useId()

  const pick = (next: { target: string; title: string }, preset: readonly string[]) => {
    setTarget(next)
    setKeys(new Set(preset))
    preview.reset()
  }

  const apply = () => {
    if (target === null || detail.data === undefined) return
    const items = detail.data.items.filter((item) => keys.has(item.key))
    preview.mutate(
      {
        files: [
          { itemKeys: items.map((item) => item.key), path: file.path, target: target.target },
        ],
        folder,
      },
      {
        onSuccess: ([answer]) => {
          if (answer === undefined) return
          // A film's one item is its title, which the row already says.
          const named = items.map((item) => itemName(item)).join(', ')
          onChoose({
            itemKeys: items.map((item) => item.key),
            itemSummary: named === detail.data.title ? '' : named,
            preview: answer,
            target: target.target,
            title: target.title,
          })
        },
      },
    )
  }

  const refused = preview.data?.[0]?.status === 'blocked' ? preview.data[0] : undefined

  return (
    <div className="grid gap-3 rounded-sm bg-surface-sunken p-panel">
      {file.candidates.length > 0 ? (
        <div className="grid gap-2">
          <p className="text-label text-fg-secondary">{t('import.candidates')}</p>
          <div className="flex flex-wrap gap-2">
            {file.candidates.map((candidate) => (
              <Button
                isSelected={target?.target === candidate.target}
                key={candidate.target}
                onPress={() =>
                  pick(
                    { target: candidate.target, title: candidateTitle(candidate) },
                    candidate.item_keys,
                  )
                }
              >
                {candidate.item_summary === ''
                  ? t('import.candidate.title', { title: candidateTitle(candidate) })
                  : t('import.candidate', {
                      items: candidate.item_summary,
                      title: candidateTitle(candidate),
                    })}
              </Button>
            ))}
          </div>
        </div>
      ) : null}
      <TargetSearch onSelect={(next) => pick(next, [])} />
      {target === null ? null : (
        <div className="grid gap-2">
          <p className="text-label text-fg-secondary" id={itemsId}>
            {t('import.items', { title: target.title })}
          </p>
          <ReadState
            data={detail.data}
            error={detail.error}
            isPending={detail.isPending}
            onRetry={() => void detail.refetch()}
            subject={t('import.items.subject')}
          >
            {(loaded) => (
              <ul
                aria-labelledby={itemsId}
                className="grid max-h-64 list-none gap-1 overflow-y-auto p-0"
              >
                {loaded.items.map((item) => (
                  <li key={item.key}>
                    <Checkbox
                      isSelected={keys.has(item.key)}
                      label={itemName(item)}
                      onChange={(on) => {
                        const next = new Set(keys)
                        if (on) next.add(item.key)
                        else next.delete(item.key)
                        setKeys(next)
                        preview.reset()
                      }}
                    />
                  </li>
                ))}
              </ul>
            )}
          </ReadState>
        </div>
      )}
      <div>
        <Button
          isDisabled={target === null || keys.size === 0 || !detail.data}
          isPending={preview.isPending}
          onPress={apply}
          variant="primary"
        >
          {t(preview.isPending ? 'import.apply.pending' : 'import.apply')}
        </Button>
      </div>
      <WriteState
        error={preview.error}
        failedTitle={t('import.apply.failed')}
        isPending={preview.isPending}
        onDismiss={() => preview.reset()}
        outcome={
          refused === undefined ? null : (
            <p className="text-body text-status-critical">
              {t('import.apply.refused', { reason: refused.reason })}
            </p>
          )
        }
        subject={t('import.apply.subject')}
      />
    </div>
  )
}

function TargetSearch({
  onSelect,
}: Readonly<{ onSelect: (target: { target: string; title: string }) => void }>) {
  const t = useTranslate()
  const [text, setText] = useState('')
  const [term, setTerm] = useState('')
  useEffect(() => {
    const timer = setTimeout(() => setTerm(text.trim()), TARGET_DEBOUNCE_MS)
    return () => clearTimeout(timer)
  }, [text])
  const search = useQuery({
    ...libraryQuery({ pageSize: SEARCH_RESULT_LIMIT, query: term }),
    enabled: term.length > 0,
  })
  const rows = term.length === 0 ? [] : (search.data?.items ?? [])
  const options: readonly ComboBoxOption<string>[] = rows.map((row) => ({
    description: row.target,
    id: row.target,
    label: titleWithYear(row.title, row.year),
  }))
  const empty = () => {
    if (search.isError) return t('import.search.failed')
    if (term.length > 0 && search.isPending) return t('import.search.pending')
    return t('import.search.empty')
  }

  return (
    <ComboBox
      className="max-w-96"
      emptyLabel={empty()}
      inputValue={text}
      label={t('import.search')}
      onInputChange={setText}
      onSelect={(target) => {
        const option = options.find((candidate) => candidate.id === target)
        setText('')
        setTerm('')
        onSelect({ target, title: option?.label ?? target })
      }}
      options={options}
      placeholder={t('import.search.placeholder')}
    />
  )
}
