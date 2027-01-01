import { useQuery } from '@tanstack/react-query'
import { Fragment, useEffect, useId, useRef, useState, type ReactNode } from 'react'

import { HostError, hostMessage } from '../api/host-error'
import {
  useExportCustomFormats,
  useImportCustomFormats,
  useRemoveCustomFormat,
  useSaveCustomFormat,
  useTestFormats,
  useTranslateCustomFormats,
} from '../api/mutations'
import { mediaKindsQuery } from '../api/queries'
import type {
  CustomFormatRow,
  FormatTestResult,
  FormatVerdictRow,
  MediaKindRow,
  QualityProfileRow,
  SpecificationRow,
} from '../api/reads'
import type {
  ExportedFormatResponse,
  SpecificationLossResponse,
  TranslatedFormatResponse,
} from '../api/generated/types.gen'
import { isHiddenFormat, useOffKinds, useShownFormats, useShownProfiles } from './media-kinds'
import { ReadState } from './read-state'
import { comparableName } from './subject'
import { WriteState } from './write-state'
import type { MessageKey } from '../i18n/catalog'
import { domainFormatsTitle, languageLabel, mediaKindLabel } from '../i18n/host-words'
import { useI18n, useTranslate, type Translate } from '../i18n/i18n-context'
import { usePermission } from '../shell/permissions'
import {
  Badge,
  Button,
  Checkbox,
  ConfirmAction,
  DataTable,
  Disclosure,
  EmptyState,
  ModalDialog,
  ModalFooter,
  RowActions,
  Select,
  StatusLabel,
  TextField,
  useHeldRowFocus,
  type Column,
  type SelectOption,
} from '../ui'
import { SettingsListSection } from './settings-layout'

/**
 * The stored custom formats, and the one question a person asks about them.
 *
 * A format is a rule nobody can check by reading it: whether `1080p WEB-DL
 * x265` is claimed by "HD Bloat" depends on how the host parses the title and
 * on which specification of which kind fired. So the configuration surface and
 * the tester are one page — edit a rule, then ask the host what it now says
 * about a real release, without leaving for a queue and inferring the answer
 * from a score.
 *
 * The test writes nothing. That is stated in the page's own copy rather than
 * left for a reader to assume, because "try it and see" is only safe advice
 * when trying it cannot change the library.
 */
export function FormatsPage() {
  const t = useTranslate()
  const formats = useShownFormats()
  const hostKinds = useQuery(mediaKindsQuery()).data ?? []
  const knownKinds = videoDomainKinds(hostKinds)
  const enabledDomains = enabledDomainsOf(hostKinds)
  const isGrouped = formats.data !== undefined && enabledDomains.length > 1
  const [draft, setDraft] = useState<FormatDraft | null>(null)
  // What the last save stored, announced on the page rather than inside the
  // editor: the editor closes on success, and a confirmation that leaves with
  // the panel it lived in is one a reader never gets to read.
  const [saved, setSaved] = useState<string | null>(null)
  const [selected, setSelected] = useState<ReadonlySet<string>>(() => new Set())
  // Storing formats is settings.manage. Testing a release and exporting are
  // read-only computations every role may run (ADR-0054).
  const canManage = usePermission('settings.manage')
  const region = useRef<HTMLDivElement>(null)
  const held = useHeldRowFocus(region)

  const open = (next: FormatDraft) => {
    setSaved(null)
    setDraft(next)
  }

  const createAction = canManage ? (
    <Button onPress={() => open(blankDraft(knownKinds))} variant="primary">
      {t('formats.create')}
    </Button>
  ) : undefined
  const savedNotice =
    saved === null ? null : (
      <p className="text-body text-fg" data-testid="format-saved" role="status">
        {t('formats.saved', { name: saved })}
      </p>
    )
  const onSelect = (key: string, isSelected: boolean) =>
    setSelected(toggle(selected, key, isSelected))

  return (
    <div className="grid min-w-0 gap-6">
      <div className="contents" ref={region} {...held}>
        {isGrouped && formats.data !== undefined ? (
          <>
            <div className="flex min-w-0 flex-wrap items-baseline justify-between gap-x-3 gap-y-3">
              <p className="max-w-prose text-body-sm text-pretty text-fg-muted">
                {t('formats.description')}
              </p>
              {createAction ? (
                <div className="flex w-full min-w-0 flex-wrap items-center gap-2 sm:w-auto">
                  {createAction}
                </div>
              ) : null}
            </div>
            {(() => {
              const grouped = groupFormatsByDomain(formats.data, hostKinds, enabledDomains)
              return (
                <>
                  {enabledDomains.map((domain) => (
                    <SettingsListSection key={domain} title={domainFormatsTitle(t, domain)}>
                      <FormatList
                        canManage={canManage}
                        knownKinds={knownKinds}
                        offKinds={formats.off.owners}
                        onEdit={open}
                        onSelect={onSelect}
                        rows={grouped.byDomain.get(domain) ?? []}
                        selected={selected}
                        testId={`formats-list-${domain}`}
                      />
                    </SettingsListSection>
                  ))}
                  {grouped.shared.length === 0 ? null : (
                    <SettingsListSection title={t('formats.shared.title')}>
                      <FormatList
                        canManage={canManage}
                        knownKinds={knownKinds}
                        offKinds={formats.off.owners}
                        onEdit={open}
                        onSelect={onSelect}
                        rows={grouped.shared}
                        selected={selected}
                        testId="formats-list-shared"
                      />
                    </SettingsListSection>
                  )}
                </>
              )
            })()}
            {savedNotice}
          </>
        ) : (
          <SettingsListSection
            actions={createAction}
            description={t('formats.description')}
            title={t('formats.title')}
            titleHidden
          >
            <ReadState
              data={formats.data}
              error={formats.error}
              isPending={formats.isPending}
              onRetry={() => void formats.refetch()}
              subject={t('formats.pending')}
            >
              {(rows) => (
                <FormatList
                  canManage={canManage}
                  knownKinds={knownKinds}
                  offKinds={formats.off.owners}
                  onEdit={open}
                  onSelect={onSelect}
                  rows={rows}
                  selected={selected}
                />
              )}
            </ReadState>
            {savedNotice}
          </SettingsListSection>
        )}
      </div>
      {draft === null ? null : (
        <FormatEditor
          draft={draft}
          formats={formats.all ?? []}
          knownKinds={knownKinds}
          onChange={setDraft}
          onDone={() => setDraft(null)}
          onSaved={(name) => {
            setDraft(null)
            setSaved(name)
          }}
        />
      )}
      <FormatTransfer
        canImport={canManage}
        onSelectionChange={setSelected}
        rows={formats.data ?? []}
        stored={formats.all ?? []}
        selected={selected}
      />
      <ReleaseTester />
    </div>
  )
}

function FormatList({
  canManage,
  knownKinds,
  offKinds,
  onEdit,
  onSelect,
  rows,
  selected,
  testId = 'formats-list',
}: Readonly<{
  canManage: boolean
  knownKinds: readonly string[]
  offKinds: ReadonlySet<string>
  onEdit: (draft: FormatDraft) => void
  onSelect: (key: string, isSelected: boolean) => void
  rows: readonly CustomFormatRow[]
  selected: ReadonlySet<string>
  testId?: string
}>) {
  const t = useTranslate()
  if (rows.length === 0) {
    return <EmptyState description={t('formats.empty.description')} title={t('formats.empty')} />
  }
  return (
    <>
      <p aria-live="polite" className="tabular-nums text-body-sm text-fg-muted">
        {t('formats.count', { count: rows.length })}
      </p>
      <div className="grid gap-2" data-testid={testId}>
        {rows.map((row) => (
          <FormatEntry
            canManage={canManage}
            isSelected={selected.has(row.key)}
            key={row.key}
            knownKinds={knownKinds}
            offKinds={offKinds}
            onEdit={onEdit}
            onSelect={onSelect}
            row={row}
          />
        ))}
      </div>
    </>
  )
}

/**
 * One stored format, closed.
 *
 * The sections start collapsed. They did not: a format's name is not the
 * format, so opening every one looked like the helpful default — until a
 * forty-format TRaSH import turned the page into several hundred table rows
 * with no way back. What a reader needs on arrival is the roster; the tests
 * inside one rule are a question about that rule, asked one rule at a time.
 */
function FormatEntry({
  canManage,
  isSelected,
  knownKinds,
  offKinds,
  onEdit,
  onSelect,
  row,
}: Readonly<{
  canManage: boolean
  isSelected: boolean
  knownKinds: readonly string[]
  offKinds: ReadonlySet<string>
  onEdit: (draft: FormatDraft) => void
  onSelect: (key: string, isSelected: boolean) => void
  row: CustomFormatRow
}>) {
  const t = useTranslate()
  const { formatList } = useI18n()
  const shownScope = row.mediaKinds.filter((kind) => !offKinds.has(kind))
  return (
    <Disclosure
      actions={
        <>
          <Checkbox
            isSelected={isSelected}
            label={t('formats.export.select', { name: row.name })}
            labelHidden
            onChange={(next) => onSelect(row.key, next)}
          />
          {/* Only the exception is marked: "Enabled" on every format said
            nothing a reader needed. */}
          {row.enabled ? null : <Badge>{t('formats.disabled')}</Badge>}
          {/* Covering every known kind is the default, so only a narrower scope is marked.
            Hide the badge while the host's media kinds have not loaded so formats are not
            falsely marked as restricted. */}
          {knownKinds.length === 0 ||
          row.mediaKinds.length === 0 ||
          coversAllKinds(row.mediaKinds, knownKinds) ? null : (
            <Badge>
              {t('formats.mediaKinds.only', {
                kinds: formatList(shownScope.map((kind) => mediaKindLabel(t, kind))),
              })}
            </Badge>
          )}
          {canManage ? (
            <div className="contents" data-row-actions>
              <FormatActions
                onClone={() => onEdit(toClone(row, t('formats.clone.name', { name: row.name })))}
                onEdit={() => onEdit(toDraft(row))}
                row={row}
              />
            </div>
          ) : null}
        </>
      }
      data-row-key={row.key}
      data-testid={`format-${row.key}`}
      hint={t('formats.specifications.count', { count: row.specifications.length })}
      label={row.name}
      tone={row.enabled ? 'ok' : 'idle'}
    >
      {row.includeWhenRenaming ? (
        <p className="text-body-sm text-fg-muted">{t('formats.includeWhenRenaming')}</p>
      ) : null}
      {row.specifications.length === 0 ? (
        <EmptyState title={t('formats.specifications.empty')} />
      ) : (
        <DataTable
          caption={t('formats.specifications.caption', { name: row.name })}
          columns={specificationColumns(t)}
          data-testid={`format-specifications-${row.key}`}
          rowKey={(specification) => specificationId(specification)}
          rows={row.specifications}
        />
      )}
    </Disclosure>
  )
}

/**
 * A format's actions: editing stays visible; cloning and removing sit
 * in the overflow, and removal asks by name first.
 *
 * Nothing announces a removal's success: the write invalidates the list, so
 * the row this control lives in stops existing. A confirmation banner pointing
 * at a format that is no longer on the page would be the less honest answer.
 */
function FormatActions({
  onClone,
  onEdit,
  row,
}: Readonly<{ onClone: () => void; onEdit: () => void; row: CustomFormatRow }>) {
  const t = useTranslate()
  const removal = useRemoveCustomFormat()
  const [asking, setAsking] = useState(false)
  return (
    <RowActions
      more={{
        actions: [
          { icon: 'copy', id: 'clone', label: t('formats.clone'), onAction: onClone },
          {
            icon: 'remove',
            id: 'remove',
            isDisabled: removal.isPending,
            label: t('formats.remove'),
            onAction: () => setAsking(true),
            tone: 'critical',
          },
        ],
        label: t('row.more.label', { subject: row.name }),
        tooltip: t('row.more'),
      }}
      primary={{
        accessibleLabel: t('formats.edit.label', { name: row.name }),
        icon: 'edit',
        id: 'edit',
        label: t('formats.edit'),
        onAction: onEdit,
      }}
    >
      <ConfirmAction
        confirmLabel={t('formats.remove.confirm')}
        isOpen={asking}
        isPending={removal.isPending}
        onConfirm={() => removal.mutate(row.key)}
        onOpenChange={setAsking}
        question={t('formats.remove.question', { name: row.name })}
        tone="critical"
      />
      <WriteState
        error={removal.error}
        about={row.name}
        failedTitle={t('formats.remove.failed')}
        floating
        isPending={removal.isPending}
        onDismiss={() => removal.reset()}
        subject={t('formats.remove.subject')}
      />
    </RowActions>
  )
}

/** One specification row while it is being edited, with an identity of its own. */
type SpecificationDraft = {
  /** Stable across reorders and removals, so a row keeps the input it owns. */
  id: number
  kind: string
  label: string
  negate: boolean
  parameters: Readonly<Record<string, string>>
  required: boolean
}

type FormatDraft = {
  enabled: boolean
  /** Whether the host already stores this key: a PUT rather than a POST. */
  existing: boolean
  includeWhenRenaming: boolean
  key: string
  /** The media kinds it judges. */
  mediaKinds: readonly string[]
  name: string
  nextId: number
  /** The format this draft was copied from, when it was copied from one. */
  clonedFrom: string | null
  specifications: readonly SpecificationDraft[]
}

/**
 * Create or edit one format.
 *
 * Saving closes the panel, the way a profile edit does. It used to stay open
 * so a second specification could follow the first without finding the rule
 * again — but the editor sits above a list it has just changed, and leaving it
 * open left two versions of the same format on screen with only one of them
 * writable. The confirmation moves up to the page, where the list it describes
 * actually is.
 *
 * Only the name is asked for: the host derives the key a profile's score
 * table refers to, and keeps it when the format is renamed.
 */
function FormatEditor({
  draft,
  formats,
  knownKinds,
  onChange,
  onDone,
  onSaved,
}: Readonly<{
  draft: FormatDraft
  /** Every stored format, so a name already in use is refused at the field. */
  formats: readonly CustomFormatRow[]
  knownKinds: readonly string[]
  onChange: (draft: FormatDraft) => void
  onDone: () => void
  onSaved: (name: string) => void
}>) {
  const t = useTranslate()
  const save = useSaveCustomFormat()
  const ready = draft.name.trim().length > 0
  const [nameRefusal, setNameRefusal] = useState<string | null>(null)
  // A refused save moves focus to the name it refuses, so the reason is heard
  // where it is fixed rather than left on Save.
  const form = useRef<HTMLFormElement>(null)
  const [refused, setRefused] = useState(0)
  useEffect(() => {
    if (refused > 0) form.current?.querySelector<HTMLElement>('[aria-invalid="true"]')?.focus()
  }, [refused])

  return (
    <ModalDialog
      description={t('formats.editor.description')}
      isOpen
      onOpenChange={(open) => {
        if (!open) onDone()
      }}
      size="lg"
      title={editorTitle(t, draft)}
    >
      <form
        className="grid gap-3"
        data-testid="format-editor"
        ref={form}
        onSubmit={(event) => {
          event.preventDefault()
          // Fields stay focusable while a save is out; Enter again
          // must not send a second one.
          if (save.isPending || !ready) return
          const refusal = nameTaken(draft, formats)
            ? t('formats.name.taken', { name: draft.name.trim() })
            : null
          setNameRefusal(refusal)
          if (refusal !== null) {
            setRefused((count) => count + 1)
            return
          }
          save.mutate(toInput(draft, knownKinds), { onSuccess: (row) => onSaved(row.name) })
        }}
      >
        <div className="grid items-start gap-3 sm:grid-cols-2">
          <TextField
            className="min-w-0 sm:col-span-2"
            errorMessage={nameRefusal ?? undefined}
            isInvalid={nameRefusal !== null}
            isReadOnly={save.isPending}
            isRequired
            label={t('formats.name')}
            onChange={(name) => {
              onChange({ ...draft, name })
              setNameRefusal(null)
            }}
            validationBehavior="aria"
            value={draft.name}
          />
          <div className="flex flex-wrap items-center gap-3 sm:col-span-2">
            <Checkbox
              isDisabled={save.isPending}
              isSelected={draft.enabled}
              label={t('formats.enabled')}
              onChange={(enabled) => onChange({ ...draft, enabled })}
            />
            <Checkbox
              isDisabled={save.isPending}
              isSelected={draft.includeWhenRenaming}
              label={t('formats.includeWhenRenaming')}
              onChange={(includeWhenRenaming) => onChange({ ...draft, includeWhenRenaming })}
            />
          </div>
          <MediaKindsField
            isDisabled={save.isPending}
            onChange={(mediaKinds) => {
              onChange({ ...draft, mediaKinds })
              setNameRefusal(null)
            }}
            value={draft.mediaKinds}
          />
        </div>
        <div className="grid gap-2">
          <h3 className="text-title text-fg">{t('formats.specifications')}</h3>
          {draft.specifications.map((specification, index) => (
            <SpecificationFields
              isPending={save.isPending}
              key={specification.id}
              onChange={(next) =>
                onChange({
                  ...draft,
                  specifications: draft.specifications.map((entry) =>
                    entry.id === specification.id ? next : entry,
                  ),
                })
              }
              onRemove={() =>
                onChange({
                  ...draft,
                  specifications: draft.specifications.filter(
                    (entry) => entry.id !== specification.id,
                  ),
                })
              }
              position={index + 1}
              specification={specification}
            />
          ))}
          <div>
            <Button
              isDisabled={save.isPending}
              onPress={() =>
                onChange({
                  ...draft,
                  nextId: draft.nextId + 1,
                  specifications: [...draft.specifications, blankSpecification(draft.nextId)],
                })
              }
              variant="secondary"
            >
              {t('formats.specification.add')}
            </Button>
          </div>
        </div>
        <ModalFooter
          status={
            <WriteState
              error={save.error}
              failedTitle={t('formats.save.failed')}
              isPending={save.isPending}
              onDismiss={() => save.reset()}
              subject={t('formats.save.subject')}
            />
          }
        >
          <Button isDisabled={!ready} isPending={save.isPending} type="submit" variant="primary">
            {t(save.isPending ? 'formats.saving' : 'formats.save')}
          </Button>
          <Button onPress={onDone} variant="ghost">
            {t('formats.cancel')}
          </Button>
        </ModalFooter>
      </form>
    </ModalDialog>
  )
}

/**
 * Which media kinds' releases the format judges.
 *
 * The kinds are the host's list, never this client's: a later media module is
 * one more box here. The last ticked box cannot be cleared, because a format
 * judging nothing is a removal. A host running one kind has nothing to choose,
 * so the field is not shown.
 */
function MediaKindsField({
  isDisabled,
  onChange,
  value,
}: Readonly<{
  isDisabled: boolean
  onChange: (mediaKinds: readonly string[]) => void
  value: readonly string[]
}>) {
  const t = useTranslate()
  const kinds = (useQuery(mediaKindsQuery()).data ?? []).map((kind) => kind.id)
  if (kinds.length < 2) return null
  const ticked = value.length === 0 ? kinds : kinds.filter((kind) => value.includes(kind))
  return (
    <fieldset className="grid gap-1.5 border-0 p-0 sm:col-span-2" data-testid="format-media-kinds">
      <legend className="mb-1.5 text-label text-fg-secondary">{t('formats.mediaKinds')}</legend>
      <div className="flex flex-wrap items-center gap-3">
        {kinds.map((kind) => {
          const isSelected = ticked.includes(kind)
          return (
            <Checkbox
              isDisabled={isDisabled || (isSelected && ticked.length === 1)}
              isSelected={isSelected}
              key={kind}
              label={mediaKindLabel(t, kind)}
              onChange={(next) => {
                const chosen = kinds.filter((entry) =>
                  entry === kind ? next : ticked.includes(entry),
                )
                // A kind with no box here keeps its place in the scope.
                onChange([...chosen, ...value.filter((entry) => !kinds.includes(entry))])
              }}
            />
          )
        })}
      </div>
      <p className="text-body-sm text-fg-muted">{t('formats.mediaKinds.hint')}</p>
    </fieldset>
  )
}

/**
 * One specification's fields.
 *
 * The parameters a kind takes are the kind's, so choosing a different kind
 * clears them: the host refuses a parameter the kind does not define, and
 * carrying `pattern` into a size test would only turn an edit into a rejection.
 * A kind this client has never seen keeps whatever parameters it arrived with,
 * which is what lets a host-side addition be re-saved rather than emptied.
 */
function SpecificationFields({
  isPending,
  onChange,
  onRemove,
  position,
  specification,
}: Readonly<{
  isPending: boolean
  onChange: (specification: SpecificationDraft) => void
  onRemove: () => void
  position: number
  specification: SpecificationDraft
}>) {
  const t = useTranslate()
  const names = parameterNames(specification.kind, specification.parameters)
  return (
    <fieldset className="grid gap-2 rounded-sm border-0 bg-surface-sunken p-panel">
      <legend className="text-label text-fg-secondary">
        {t('formats.specification.position', { position })}
      </legend>
      <div className="flex flex-wrap items-end gap-3">
        <Select
          className="min-w-48"
          isDisabled={isPending}
          label={t('formats.kind')}
          onChange={(kind) => onChange({ ...specification, kind, parameters: {} })}
          options={kindOptions(t, specification.kind)}
          value={specification.kind}
        />
        {names.map((name) =>
          flagParameters.has(name) ? (
            <Checkbox
              isDisabled={isPending}
              isSelected={specification.parameters[name] === 'true'}
              key={name}
              label={parameterLabel(t, name)}
              onChange={(selected) =>
                onChange({
                  ...specification,
                  parameters: { ...specification.parameters, [name]: String(selected) },
                })
              }
            />
          ) : (
            <TextField
              className="min-w-40"
              isReadOnly={isPending}
              key={name}
              label={parameterLabel(t, name)}
              onChange={(value) =>
                onChange({
                  ...specification,
                  parameters: { ...specification.parameters, [name]: value },
                })
              }
              value={specification.parameters[name] ?? ''}
            />
          ),
        )}
        <TextField
          className="min-w-40"
          isReadOnly={isPending}
          label={t('formats.label')}
          onChange={(label) => onChange({ ...specification, label })}
          value={specification.label}
        />
        <Checkbox
          isDisabled={isPending}
          isSelected={specification.negate}
          label={t('formats.negate')}
          onChange={(negate) => onChange({ ...specification, negate })}
        />
        <Checkbox
          isDisabled={isPending}
          isSelected={specification.required}
          label={t('formats.required')}
          onChange={(required) => onChange({ ...specification, required })}
        />
        <Button
          // The position is in the accessible name, so a screen-reader user
          // never hears a column of identical "Remove" buttons.
          aria-label={t('formats.specification.remove.label', { position })}
          isDisabled={isPending}
          onPress={onRemove}
          variant="ghost"
        >
          {t('formats.specification.remove')}
        </Button>
      </div>
    </fieldset>
  )
}

/**
 * One release, run through the stored formats.
 *
 * A mutation rather than a read: it is a question a person asks deliberately,
 * and nothing about it is cached or refetched because a panel came back into
 * view. Size is asked for separately because a size specification cannot be
 * answered from a title, and the profile is optional because "which formats
 * claim this" and "what would this score" are two different questions.
 */
function ReleaseTester() {
  const t = useTranslate()
  const profiles = useShownProfiles()
  const kinds = (useQuery(mediaKindsQuery()).data ?? []).map((kind) => kind.id)
  const test = useTestFormats()
  const [title, setTitle] = useState('')
  const [size, setSize] = useState('')
  const [profile, setProfile] = useState('')
  const [mediaKind, setMediaKind] = useState('')
  const result = test.data
  const ready = title.trim().length > 0

  return (
    <SettingsListSection
      description={t('formats.test.description')}
      title={t('formats.test.title')}
    >
      <form
        className="grid gap-3"
        data-testid="format-tester"
        onSubmit={(event) => {
          event.preventDefault()
          if (test.isPending || !ready) return
          test.mutate({
            mediaKind: mediaKind.length > 0 ? mediaKind : null,
            profile: profile.length > 0 ? profile : null,
            size: toBytes(size),
            title: title.trim(),
          })
        }}
      >
        <div className="grid items-start gap-3 sm:grid-cols-2 xl:grid-cols-3">
          <TextField
            className="min-w-0"
            description={t('formats.test.release.hint')}
            isReadOnly={test.isPending}
            label={t('formats.test.release')}
            onChange={setTitle}
            value={title}
          />
          <TextField
            className="min-w-0"
            description={t('formats.test.size.hint')}
            inputMode="numeric"
            isReadOnly={test.isPending}
            label={t('formats.test.size')}
            onChange={setSize}
            value={size}
          />
          <ReadState
            data={profiles.data}
            error={profiles.error}
            isPending={profiles.isPending}
            onRetry={() => void profiles.refetch()}
            subject={t('formats.test.profile.pending')}
          >
            {(rows) => (
              <Select
                className="min-w-0"
                isDisabled={test.isPending}
                label={t('formats.test.profile')}
                onChange={setProfile}
                options={profileOptions(t, rows)}
                value={profile}
              />
            )}
          </ReadState>
          {kinds.length < 2 ? null : (
            <Select
              className="min-w-0"
              description={t('formats.test.mediaKind.hint')}
              isDisabled={test.isPending}
              label={t('formats.test.mediaKind')}
              onChange={setMediaKind}
              options={mediaKindOptions(t, kinds, 'formats.test.mediaKind.every')}
              value={mediaKind}
            />
          )}
          <Button
            className="justify-self-start sm:col-span-2 xl:col-span-3"
            isDisabled={!ready}
            isPending={test.isPending}
            type="submit"
            variant="primary"
          >
            {t(test.isPending ? 'formats.testing' : 'formats.test.submit')}
          </Button>
        </div>
        <WriteState
          error={test.error}
          failedTitle={t('formats.test.failed')}
          isPending={test.isPending}
          onDismiss={() => test.reset()}
          outcome={result === undefined ? null : <TestOutcome result={result} />}
          subject={t('formats.test.subject')}
        />
      </form>
    </SettingsListSection>
  )
}

/**
 * The host's answer, in the order a person reads it.
 *
 * How the title parsed comes first: a format that did not claim a release
 * usually did not because the parse disagreed with what the reader assumed,
 * and a verdict list alone would never say so. The total is stated separately
 * from the per-format scores, and says plainly when no profile scored at all
 * rather than showing a zero that would read as a scored result.
 */
function TestOutcome({ result }: Readonly<{ result: FormatTestResult }>) {
  const t = useTranslate()
  const { formatNumber } = useI18n()
  const { hiddenKeys } = useShownFormats()
  const verdicts = result.formats.filter((format) => !hiddenKeys.has(format.key))
  return (
    <div className="grid gap-3" data-testid="format-test">
      <div className="grid gap-1">
        <h3 className="text-title text-fg">{t('formats.test.parsed')}</h3>
        <dl className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-3 gap-y-0.5 text-body-sm">
          {releaseFacts(t, result, formatNumber).map(([label, value]) => (
            <Fragment key={label}>
              <dt className="text-fg-muted">{label}</dt>
              <dd className="min-w-0 break-all text-fg">{value}</dd>
            </Fragment>
          ))}
        </dl>
      </div>
      <p className="text-body text-fg">
        {result.score === null
          ? t('formats.test.score.none')
          : t('formats.test.score', { score: result.score })}
      </p>
      {verdicts.length === 0 ? (
        <EmptyState title={t('formats.test.empty')} />
      ) : (
        <DataTable
          caption={t('formats.test.caption', { title: result.title })}
          columns={verdictColumns(t, formatNumber)}
          data-testid="format-verdicts"
          rowKey={(row) => row.key}
          rows={verdicts}
        />
      )}
    </div>
  )
}

/** The parsed facts a specification can test, paired with the reader's words. */
function releaseFacts(
  t: Translate,
  { assumedLanguage, release }: FormatTestResult,
  formatNumber: (value: number, options?: Intl.NumberFormatOptions) => string,
): readonly (readonly [string, string])[] {
  return [
    [t('formats.release.title'), release.title],
    [
      t('formats.release.year'),
      release.year === null ? t('common.none') : formatNumber(release.year, { useGrouping: false }),
    ],
    [t('formats.release.source'), release.source],
    [t('formats.release.resolution'), formatNumber(release.resolution, { useGrouping: false })],
    [t('formats.release.modifier'), release.modifier],
    [
      t('formats.release.languages'),
      assumedLanguage !== null
        ? t('formats.release.languages.assumed', {
            language: languageLabel(assumedLanguage.language),
            title: assumedLanguage.title,
          })
        : release.languages.length === 0
          ? t('common.none')
          : release.languages.map(languageLabel).join(', '),
    ],
    [
      t('formats.release.subtitleLanguages'),
      release.subtitleLanguages.length === 0
        ? t('common.none')
        : release.subtitleLanguages.map(languageLabel).join(', '),
    ],
    [t('formats.release.group'), release.releaseGroup ?? t('common.none')],
    [t('formats.release.edition'), release.edition ?? t('common.none')],
  ]
}

function specificationColumns(t: Translate): readonly Column<SpecificationRow>[] {
  return [
    {
      cell: (row) => kindLabel(t, row.kind),
      header: t('formats.column.kind'),
      id: 'kind',
      mobilePriority: 'primary',
    },
    {
      cell: (row) => <Parameters kind={row.kind} parameters={row.parameters} />,
      header: t('formats.column.parameters'),
      id: 'parameters',
    },
    {
      cell: (row) => <Flags negate={row.negate} required={row.required} />,
      header: t('formats.column.flags'),
      id: 'flags',
    },
    {
      cell: (row) => (row.label.length === 0 ? t('common.none') : row.label),
      header: t('formats.column.label'),
      id: 'label',
    },
  ]
}

function verdictColumns(
  t: Translate,
  formatNumber: (value: number, options?: Intl.NumberFormatOptions) => string,
): readonly Column<FormatVerdictRow>[] {
  return [
    {
      cell: (row) => (
        // The name only: the key is the host's identifier, and the
        // list above already names each format the same way.
        <span className="min-w-0 break-all">{row.name}</span>
      ),
      header: t('formats.column.format'),
      id: 'format',
      mobilePriority: 'primary',
    },
    {
      cell: (row) => (
        <span className="flex flex-wrap items-center gap-2">
          <StatusLabel tone={row.matched ? 'ok' : 'idle'}>
            {t(row.matched ? 'formats.test.matched' : 'formats.test.unmatched')}
          </StatusLabel>
          {row.enabled ? null : <Badge>{t('formats.disabled')}</Badge>}
        </span>
      ),
      header: t('formats.column.verdict'),
      id: 'verdict',
      mobilePriority: 'primary',
    },
    {
      cell: (row) => (row.score === null ? t('formats.test.noScore') : formatNumber(row.score)),
      header: t('formats.column.score'),
      id: 'score',
      numeric: true,
    },
    {
      cell: (row) => (
        <ul className="grid list-none gap-1 p-0">
          {row.specifications.map((specification) => (
            <li
              className="flex flex-wrap items-baseline gap-2"
              key={specificationId(specification)}
            >
              <StatusLabel tone={specification.matched ? 'ok' : 'idle'}>
                {t(specification.matched ? 'formats.test.matched' : 'formats.test.unmatched')}
              </StatusLabel>
              <span>{kindLabel(t, specification.kind)}</span>
              <Parameters kind={specification.kind} parameters={specification.parameters} />
            </li>
          ))}
        </ul>
      ),
      header: t('formats.column.specifications'),
      id: 'specifications',
    },
  ]
}

/** A specification's values, named in the reader's words and shown as stored. */
function Parameters({
  kind,
  parameters,
}: Readonly<{ kind: string; parameters: Readonly<Record<string, string>> }>) {
  const t = useTranslate()
  const names = parameterNames(kind, parameters)
  if (names.length === 0) return <span className="text-fg-muted">{t('common.none')}</span>
  return (
    <span className="grid gap-0.5">
      {names.map((name) => (
        <span key={name}>
          <span className="text-body-sm text-fg-muted">{parameterLabel(t, name)}</span>{' '}
          <span className="font-mono">{parameters[name] ?? ''}</span>
        </span>
      ))}
    </span>
  )
}

/** Negation and requirement, stated only when they are set. */
function Flags({ negate, required }: Readonly<{ negate: boolean; required: boolean }>): ReactNode {
  const t = useTranslate()
  if (!negate && !required) return <span className="text-fg-muted">{t('common.none')}</span>
  return (
    <span className="flex flex-wrap gap-1">
      {negate ? <Badge tone="attention">{t('formats.negate')}</Badge> : null}
      {required ? <Badge tone="active">{t('formats.required')}</Badge> : null}
    </span>
  )
}

/**
 * The specification kinds the host defines, in the order its own enum lists
 * them. This is the one host vocabulary the client carries: a specification's
 * kind is what decides which parameters exist, so a form cannot be built
 * without knowing it. Everything else a specification names — a source, a
 * language, a modifier — stays the host's word, typed as the host spells it.
 */
const specificationKinds = [
  'release-title',
  'release-group',
  'edition',
  'language',
  'source',
  'resolution',
  'quality-modifier',
  'size',
  'subtitle-language',
] as const

const kindKeys: Readonly<Record<string, MessageKey>> = {
  edition: 'formats.kind.edition',
  language: 'formats.kind.language',
  'quality-modifier': 'formats.kind.quality-modifier',
  'release-group': 'formats.kind.release-group',
  'release-title': 'formats.kind.release-title',
  resolution: 'formats.kind.resolution',
  size: 'formats.kind.size',
  source: 'formats.kind.source',
  'subtitle-language': 'formats.kind.subtitle-language',
}

const kindParameters: Readonly<Record<string, readonly string[]>> = {
  edition: ['pattern'],
  language: ['language'],
  'quality-modifier': ['modifier'],
  'release-group': ['pattern'],
  'release-title': ['pattern'],
  resolution: ['resolution'],
  size: ['minimum', 'maximum'],
  source: ['source'],
  'subtitle-language': ['language', 'others_only'],
}

const parameterKeys: Readonly<Record<string, MessageKey>> = {
  language: 'formats.parameter.language',
  maximum: 'formats.parameter.maximum',
  minimum: 'formats.parameter.minimum',
  modifier: 'formats.parameter.modifier',
  others_only: 'formats.parameter.others_only',
  pattern: 'formats.parameter.pattern',
  resolution: 'formats.parameter.resolution',
  source: 'formats.parameter.source',
}

/** Parameters the host reads as `true`/`false`, edited as a checkbox. */
const flagParameters: ReadonlySet<string> = new Set(['others_only'])

function kindLabel(t: Translate, kind: string): string {
  const key = kindKeys[kind]
  return key === undefined ? kind : t(key)
}

function parameterLabel(t: Translate, name: string): string {
  const key = parameterKeys[name]
  return key === undefined ? name : t(key)
}

/**
 * Which parameters a specification shows.
 *
 * A kind the client knows fixes its own list, so an empty value is still a
 * field rather than a missing one. A kind it does not know falls back to
 * whatever the host sent, which keeps an unfamiliar specification both
 * readable and re-savable.
 */
function parameterNames(
  kind: string,
  parameters: Readonly<Record<string, string>>,
): readonly string[] {
  return kindParameters[kind] ?? Object.keys(parameters).sort()
}

function kindOptions(t: Translate, chosen: string): SelectOption<string>[] {
  const known = specificationKinds.map((kind) => ({ id: kind, label: kindLabel(t, kind) }))
  // A kind this client has never heard of is still the one selected, and is
  // offered as the host spells it rather than silently rewritten on save.
  if (chosen.length > 0 && kindKeys[chosen] === undefined) {
    return [{ id: chosen, label: chosen }, ...known]
  }
  return known
}

function profileOptions(
  t: Translate,
  profiles: readonly QualityProfileRow[],
): SelectOption<string>[] {
  return [
    { id: '', label: t('formats.test.profile.none') },
    ...profiles.map((profile) => ({ id: profile.key, label: profile.name })),
  ]
}

/** Stable within one format: the host rejects two identical specifications. */
function specificationId(specification: SpecificationRow): string {
  const names = Object.keys(specification.parameters).sort()
  const values = names.map((name) => `${name}=${specification.parameters[name] ?? ''}`)
  return [specification.kind, specification.label, ...values].join('|')
}

/** Every kind first, under its own words, then the host's kinds. */
function mediaKindOptions(
  t: Translate,
  kinds: readonly string[],
  every: MessageKey,
): SelectOption<string>[] {
  return [
    { id: '', label: t(every) },
    ...kinds.map((kind) => ({ id: kind, label: mediaKindLabel(t, kind) })),
  ]
}

function blankDraft(knownKinds: readonly string[] = []): FormatDraft {
  return {
    clonedFrom: null,
    enabled: true,
    existing: false,
    includeWhenRenaming: false,
    key: '',
    mediaKinds: [...knownKinds],
    name: '',
    nextId: 0,
    specifications: [],
  }
}

/** What the editor is called, which is the one thing a clone changes about it. */
function editorTitle(t: Translate, draft: FormatDraft): string {
  if (draft.existing) return t('formats.editor.existing', { name: draft.name })
  if (draft.clonedFrom !== null) return t('formats.editor.clone', { name: draft.clonedFrom })
  return t('formats.editor.new')
}

/**
 * A copy of one format, ready to be written as a second one.
 *
 * The key is blank so the host derives a fresh one from the copy's name, and
 * nothing at all is written to the format this was copied from — the clone is
 * a new draft, not an edit.
 */
function toClone(row: CustomFormatRow, name: string): FormatDraft {
  return { ...toDraft(row), clonedFrom: row.name, existing: false, key: '', name }
}

/** A selection with one key added or taken out, never mutated in place. */
function toggle(selected: ReadonlySet<string>, key: string, isSelected: boolean): Set<string> {
  const next = new Set(selected)
  if (isSelected) next.add(key)
  else next.delete(key)
  return next
}

function blankSpecification(id: number): SpecificationDraft {
  return { id, kind: 'release-title', label: '', negate: false, parameters: {}, required: false }
}

/**
 * Whether another format judging a common kind already goes by the draft's name.
 *
 * Two formats of one name are two score rows in every profile that nobody can
 * tell apart, so the host refuses the second; this says so at the field before
 * the round trip. Case and padding do not make a name different. Formats that
 * never judge the same kind may share a name, since no release meets both. A format that
   already shares its name (an import of both
 * applications can leave that) keeps it through an edit that does not widen
 * its kinds, so editing one is never blocked by a clash it did not cause.
 */
function nameTaken(draft: FormatDraft, formats: readonly CustomFormatRow[]): boolean {
  const wanted = comparableName(draft.name)
  const own = draft.existing ? formats.find((row) => row.key === draft.key) : undefined
  const widened =
    own !== undefined && !draft.mediaKinds.every((kind) => own.mediaKinds.includes(kind))
  if (own !== undefined && !widened && comparableName(own.name) === wanted) return false
  return formats.some(
    (row) =>
      row.key !== own?.key &&
      overlaps(row.mediaKinds, draft.mediaKinds) &&
      comparableName(row.name) === wanted,
  )
}

/**
 * Media kinds in the video quality domain, which form the default scope for
 * custom formats and suppress the restriction badge on legacy video formats.
 * Falls back to the full list when a response carries no video-domain entry.
 */
function videoDomainKinds(kinds: readonly MediaKindRow[]): readonly string[] {
  const video = kinds.filter((kind) => kind.qualityDomain === 'video')
  return (video.length > 0 ? video : kinds).map((kind) => kind.id)
}

/** Enabled quality domains in the order the host lists their media kinds. */
function enabledDomainsOf(kinds: readonly MediaKindRow[]): readonly string[] {
  return [...new Set(kinds.map((kind) => kind.qualityDomain))]
}

/**
 * Partition formats by the enabled quality domains their media kinds touch.
 * Formats matching a single enabled domain land in that domain's bucket; global
 * formats (`mediaKinds.length === 0`), multi-domain formats, and formats with
 * no recognized enabled kind land in `shared`.
 */
function groupFormatsByDomain(
  rows: readonly CustomFormatRow[],
  kinds: readonly MediaKindRow[],
  domains: readonly string[],
): { byDomain: Map<string, CustomFormatRow[]>; shared: CustomFormatRow[] } {
  const domainByKind = new Map(kinds.map((kind) => [kind.id, kind.qualityDomain]))
  const byDomain = new Map<string, CustomFormatRow[]>(domains.map((domain) => [domain, []]))
  const shared: CustomFormatRow[] = []

  for (const row of rows) {
    const matched = new Set<string>()
    for (const kind of row.mediaKinds) {
      const domain = domainByKind.get(kind)
      if (domain !== undefined) matched.add(domain)
    }
    if (matched.size === 1) {
      const [domain] = matched
      if (domain !== undefined) {
        const bucket = byDomain.get(domain)
        if (bucket !== undefined) {
          bucket.push(row)
          continue
        }
      }
    }
    shared.push(row)
  }

  return { byDomain, shared }
}

/** Whether a scope covers every media kind the host runs. */
function coversAllKinds(mediaKinds: readonly string[], knownKinds: readonly string[]): boolean {
  return knownKinds.length > 0 && knownKinds.every((kind) => mediaKinds.includes(kind))
}

/**
 * Whether a stored format judges a kind outside a chosen, narrower scope.
 * Covering every known kind is no narrower than anything, so it never is.
 */
function judgesBeyond(
  row: CustomFormatRow | undefined,
  chosen: readonly string[],
  knownKinds: readonly string[],
): boolean {
  if (row === undefined || chosen.length === 0 || coversAllKinds(chosen, knownKinds)) return false
  return row.mediaKinds.some((kind) => !chosen.includes(kind))
}

/** Whether two scopes share a kind. */
function overlaps(left: readonly string[], right: readonly string[]): boolean {
  return left.some((kind) => right.includes(kind))
}

function toDraft(row: CustomFormatRow): FormatDraft {
  return {
    clonedFrom: null,
    enabled: row.enabled,
    existing: true,
    includeWhenRenaming: row.includeWhenRenaming,
    key: row.key,
    mediaKinds: row.mediaKinds,
    name: row.name,
    nextId: row.specifications.length,
    specifications: row.specifications.map((specification, index) => ({
      id: index,
      kind: specification.kind,
      label: specification.label,
      negate: specification.negate,
      parameters: { ...specification.parameters },
      required: specification.required,
    })),
  }
}

function toInput(draft: FormatDraft, knownKinds: readonly string[] = []) {
  return {
    enabled: draft.enabled,
    existing: draft.existing,
    includeWhenRenaming: draft.includeWhenRenaming,
    key: draft.key.trim(),
    mediaKinds: draft.mediaKinds.length > 0 ? draft.mediaKinds : knownKinds,
    name: draft.name,
    specifications: draft.specifications.map((specification) => ({
      kind: specification.kind,
      label: specification.label,
      negate: specification.negate,
      parameters: { ...specification.parameters },
      required: specification.required,
    })),
  }
}

/**
 * Bytes, or nothing. A blank field is the absent size the host expects, not a
 * zero — zero is a real size, and a size specification would refuse it.
 */
function toBytes(value: string): number | null {
  const trimmed = value.trim()
  if (trimmed.length === 0) return null
  const parsed = Number(trimmed)
  return Number.isFinite(parsed) ? parsed : null
}

// ---------------------------------------------------------------- transfer

/**
 * Which application's numbering a document speaks.
 *
 * Not cosmetic, and never defaulted on the wire: Sonarr and Radarr number
 * their source enum differently, so a `SourceSpecification` whose value is `6`
 * is television in one and Blu-ray in the other. The host refuses to guess it
 * (`FormatImportBody.surface`), and this control is where the answer comes
 * from.
 */
type UpstreamSurface = 'radarr' | 'sonarr'

const surfaces = ['radarr', 'sonarr'] as const

const surfaceKeys: Readonly<Record<UpstreamSurface, MessageKey>> = {
  radarr: 'formats.transfer.surface.radarr',
  sonarr: 'formats.transfer.surface.sonarr',
}

/**
 * A name the file manager will accept, and the one string here that is not
 * translated: it is a file on a disk, not copy on a page.
 */
const exportFilename = 'solarr-custom-formats.json'

/** What became of one document: the key it took, or why it took none. */
type ImportOutcome = {
  key: string
  name: string
  losses: readonly SpecificationLossResponse[]
  /** The host's own words, where the host is what refused the write. */
  reason: string
  /** Empty where something was stored. Otherwise one of the host's tokens. */
  refusal: '' | 'already-stored' | 'nameless' | 'nothing-expressible' | 'refused'
  replaced: boolean
}

/**
 * Custom formats, in and out, as the JSON the rest of the ecosystem speaks.
 *
 * None of the translating happens here. It used to: this file carried
 * upstream's language ids, the per-surface source table, the modifier ids and
 * the gibibyte conversion, mirroring `compat/specifications.py` function for
 * function. Two implementations of one mapping that must agree forever is the
 * situation PLAN §Phase 3 exists to prevent, and the fact that the mirror had
 * to be exact was the tell. The native surface grew
 * `POST /custom-formats/translate` — which reports what it cannot express
 * instead of refusing the batch, the behaviour ADR-0022 Decision 1 requires —
 * and this page now asks it.
 *
 * The two directions share a panel because they share a surface choice:
 * exporting under Sonarr's numbering and re-importing under Radarr's would
 * silently change what every source condition means.
 */
function FormatTransfer({
  canImport,
  onSelectionChange,
  rows,
  selected,
  stored,
}: Readonly<{
  /** Importing stores formats; exporting only reads them. */
  canImport: boolean
  onSelectionChange: (selected: ReadonlySet<string>) => void
  rows: readonly CustomFormatRow[]
  /** Hidden ones too: an import can meet them. */
  stored: readonly CustomFormatRow[]
  selected: ReadonlySet<string>
}>) {
  const t = useTranslate()
  const [surface, setSurface] = useState<UpstreamSurface>('radarr')

  return (
    <SettingsListSection
      description={t('formats.transfer.description')}
      title={t('formats.transfer.title')}
    >
      <Select
        className="max-w-md"
        description={t('formats.transfer.surface.hint')}
        label={t('formats.transfer.surface')}
        onChange={setSurface}
        options={surfaces.map((entry) => ({ id: entry, label: t(surfaceKeys[entry]) }))}
        value={surface}
      />
      {canImport ? <FormatImport rows={stored} surface={surface} /> : null}
      <FormatExport
        onSelectionChange={onSelectionChange}
        rows={rows}
        selected={selected}
        surface={surface}
      />
    </SettingsListSection>
  )
}

/**
 * Read a document, and say exactly what happened to every condition in it.
 *
 * Two host calls, in this order and for a reason. The translation is asked
 * first and writes nothing; each format is then stored from *that answer* —
 * the specifications it came back with are already in the shape the ordinary
 * per-format write takes. Re-posting the document to an import route would
 * mean trusting it to translate the same way twice, and a report describing a
 * translation other than the one that was stored is worse than no report.
 *
 * A format that lost a condition is stored disabled. The host decides that
 * now (`TranslatedFormatResponse.enabled`) rather than this page inferring it,
 * which is the right place for a rule ADR-0022 Decision 1 states about
 * importing generally.
 */
function FormatImport({
  rows,
  surface,
}: Readonly<{ rows: readonly CustomFormatRow[]; surface: UpstreamSurface }>) {
  const t = useTranslate()
  const hostKinds = useQuery(mediaKindsQuery()).data ?? []
  const kinds = hostKinds.map((kind) => kind.id)
  const defaultKinds = videoDomainKinds(hostKinds)
  const off = useOffKinds()
  const translate = useTranslateCustomFormats()
  const importOne = useImportCustomFormats()
  const save = useSaveCustomFormat()
  const documentId = useId()
  const fileId = useId()
  const [text, setText] = useState('')
  const [replace, setReplace] = useState(false)
  const [mediaKind, setMediaKind] = useState('')
  const [isImporting, setIsImporting] = useState(false)
  const [failure, setFailure] = useState<Error | null>(null)
  const [report, setReport] = useState<readonly ImportOutcome[] | null>(null)
  const ready = text.trim().length > 0
  // A guide written for one application is usually imported for its kind, so
  // the same names can stand beside the other's; the default scope covers the
  // video kinds so newly registered non-video modules are not pulled in silently.
  const mediaKinds = mediaKind.length > 0 ? [mediaKind] : [...defaultKinds]

  const run = async () => {
    setFailure(null)
    setReport(null)
    let parsed: unknown
    try {
      parsed = JSON.parse(text) as unknown
    } catch (error) {
      const detail = error instanceof Error ? error.message : ''
      setFailure(new Error(t('formats.import.malformed', { detail })))
      return
    }
    // The shape of the paste is this page's to check — it is about the text in
    // the field, not about the vocabulary in it. Everything past this point is
    // the host's judgement.
    const documents = documentsOf(parsed)
    if (documents === null) {
      setFailure(new Error(t('formats.import.shape')))
      return
    }
    if (documents.length === 0) {
      setFailure(new Error(t('formats.import.empty')))
      return
    }
    setIsImporting(true)
    try {
      const translated = await translate.mutateAsync({ documents, mediaKinds, replace, surface })
      const outcomes: ImportOutcome[] = []
      // One answer per document, in the order they were sent.
      for (const [index, format] of translated.entries()) {
        const outcome = await store(format, documents[index])
        outcomes.push(outcome)
      }
      setReport(outcomes)
    } catch (error) {
      setFailure(
        error instanceof Error ? error : new Error(hostMessage(error, t('state.error.title'))),
      )
    } finally {
      setIsImporting(false)
    }
  }

  /**
   * One previewed format, stored — and the collision question asked again.
   *
   * The conditions are the preview's, because they are a pure translation of
   * the document and cannot have changed. `conflict` describes the library
   * when previewed, including earlier documents in the same batch. Another
   * writer can add or remove a format while the reader inspects that preview,
   * so a key can become occupied or free before this write reaches the host.
   * The preview flag therefore never decides the outcome. It picks
   * which verb to try first, and a stale hint costs one round trip rather than
   * a wrong answer; the host's own refusal is what the reader is told.
   */
  const store = async (
    format: TranslatedFormatResponse,
    document: Readonly<Record<string, unknown>> | undefined,
  ): Promise<ImportOutcome> => {
    const base = { key: format.key, losses: format.losses, name: format.name, replaced: false }
    if (format.name.length === 0) {
      return { ...base, reason: '', refusal: 'nameless' }
    }
    if (format.specifications.length === 0) {
      return { ...base, reason: '', refusal: 'nothing-expressible' }
    }
    const landed = rows.find((row) => row.key === format.key)
    // Never overwritten from here: nobody can see what would be lost.
    if (landed !== undefined && isHiddenFormat(landed, off.owners)) {
      return { ...base, reason: '', refusal: 'already-stored' }
    }
    if (
      replace &&
      format.conflict &&
      document !== undefined &&
      judgesBeyond(landed, mediaKinds, [...kinds, ...off.owners])
    ) {
      // Rewriting it would change what the other kinds judge too. Only the
      // host can give the chosen kinds their own copy in one write.
      try {
        const [answer] = await importOne.mutateAsync({
          documents: [document],
          mediaKinds,
          replace,
          surface,
        })
        return answer?.stored === true
          ? { ...base, key: answer.key, reason: '', refusal: '', replaced: true }
          : { ...base, reason: '', refusal: 'refused' }
      } catch (error) {
        return { ...base, reason: hostMessage(error, t('state.error.title')), refusal: 'refused' }
      }
    }
    const write = async (existing: boolean) => {
      await save.mutateAsync({
        enabled: format.enabled,
        existing,
        includeWhenRenaming: format.include_when_renaming,
        key: format.key,
        // A replaced format keeps the kinds it judged, as the host's own
        // import does; only a new one takes the chosen scope.
        mediaKinds: existing
          ? (rows.find((row) => row.key === format.key)?.mediaKinds ?? mediaKinds)
          : mediaKinds,
        name: format.name,
        specifications: format.specifications,
      })
    }
    // Overwriting has to be asked for: nothing in a document tells a
    // re-imported guide apart from a name two applications happen to share.
    // Without it there is one attempt, and the host saying the key is taken is
    // the authoritative answer rather than an unexpected error.
    let existing = replace && format.conflict
    try {
      await write(existing)
    } catch (error) {
      if (replace && mistakenVerb(error, existing)) {
        // The library disagreed with the preview about whether this key is
        // there. It is the library that is right.
        existing = !existing
        try {
          await write(existing)
        } catch (retried) {
          return {
            ...base,
            reason: hostMessage(retried, t('state.error.title')),
            refusal: 'refused',
          }
        }
        return { ...base, reason: '', refusal: '', replaced: existing }
      }
      if (!replace && conflicted(error)) {
        return { ...base, reason: '', refusal: 'already-stored' }
      }
      return { ...base, reason: hostMessage(error, t('state.error.title')), refusal: 'refused' }
    }
    return { ...base, reason: '', refusal: '', replaced: existing }
  }

  return (
    <form
      className="grid gap-3"
      data-testid="format-import"
      onSubmit={(event) => {
        event.preventDefault()
        if (!ready || isImporting) return
        void run()
      }}
    >
      <h3 className="text-title text-fg">{t('formats.import.title')}</h3>
      <div className="grid gap-1.5">
        <label className="text-label text-fg-secondary" htmlFor={documentId}>
          {t('formats.import.document')}
        </label>
        <textarea
          className="min-h-32 w-full rounded-sm border border-border bg-surface-raised px-2.5 py-2 font-mono text-body-sm text-fg"
          disabled={isImporting}
          id={documentId}
          onChange={(event) => setText(event.target.value)}
          spellCheck={false}
          value={text}
        />
        <p className="text-body-sm text-fg-muted">{t('formats.import.document.hint')}</p>
      </div>
      <div className="grid gap-1.5">
        {/* A plain file input: the document it reads only fills the field
            above, so the text on screen stays the single thing imported and a
            reader can correct it before anything is written. */}
        <label className="text-label text-fg-secondary" htmlFor={fileId}>
          {t('formats.import.file')}
        </label>
        <input
          accept="application/json,.json"
          className="w-fit max-w-full text-body-sm text-fg-muted file:me-3 file:h-control file:rounded-sm file:border file:border-solid file:border-border-strong file:bg-surface-raised file:px-3 file:text-body file:font-medium file:text-fg file:shadow-raised hover:file:bg-surface-sunken"
          disabled={isImporting}
          id={fileId}
          onChange={(event) => {
            const file = event.target.files?.[0]
            if (file !== undefined) void file.text().then(setText)
          }}
          type="file"
        />
      </div>
      {kinds.length < 2 ? null : (
        <Select
          className="max-w-md"
          description={t('formats.import.mediaKind.hint')}
          isDisabled={isImporting}
          label={t('formats.import.mediaKind')}
          onChange={setMediaKind}
          options={mediaKindOptions(t, kinds, 'formats.import.mediaKind.every')}
          value={mediaKind}
        />
      )}
      <Checkbox
        isDisabled={isImporting}
        isSelected={replace}
        label={t('formats.import.replace')}
        onChange={setReplace}
      />
      <div>
        <Button isDisabled={!ready || isImporting} type="submit" variant="primary">
          {t(isImporting ? 'formats.importing' : 'formats.import.submit')}
        </Button>
      </div>
      <WriteState
        error={failure}
        failedTitle={t('formats.import.failed')}
        isPending={isImporting}
        onDismiss={() => setFailure(null)}
        outcome={report === null ? null : <ImportReport outcomes={report} surface={surface} />}
        subject={t('formats.import.subject')}
      />
    </form>
  )
}

/** What the import did, format by format, and what it could not do. */
function ImportReport({
  outcomes,
  surface,
}: Readonly<{ outcomes: readonly ImportOutcome[]; surface: UpstreamSurface }>) {
  const t = useTranslate()
  const stored = outcomes.filter((outcome) => outcome.refusal === '').length
  return (
    <div className="grid gap-2" data-testid="format-import-report">
      <h4 className="text-title text-fg">{t('formats.import.report')}</h4>
      <p className="text-body text-fg">
        {t('formats.import.summary', { skipped: outcomes.length - stored, stored })}
      </p>
      <ul className="grid list-none gap-2 p-0">
        {outcomes.map((outcome, index) => (
          <li className="grid gap-1" key={`${outcome.refusal}-${outcome.key}-${index}`}>
            <span className="text-body text-fg">{outcomeLine(t, outcome)}</span>
            <LossList losses={outcome.losses} surface={surface} />
            {outcome.refusal === '' && outcome.losses.length > 0 ? (
              <span className="text-body-sm text-fg-muted">{t('formats.import.disabled')}</span>
            ) : null}
          </li>
        ))}
      </ul>
    </div>
  )
}

/** Every condition a translation could not carry, named and classified. */
function LossList({
  losses,
  surface,
}: Readonly<{ losses: readonly SpecificationLossResponse[]; surface: UpstreamSurface }>) {
  const t = useTranslate()
  if (losses.length === 0) return null
  return (
    <>
      <span className="text-label text-fg-secondary">{t('formats.import.notes')}</span>
      <ul className="grid list-none gap-0.5 p-0">
        {losses.map((loss, position) => (
          <li
            className="flex flex-wrap items-baseline gap-2"
            key={`${loss.reason}-${loss.implementation}-${position}`}
          >
            <Badge tone="attention">{t('formats.disabled')}</Badge>
            <span className="min-w-0 break-all text-body-sm text-fg">
              {lossLine(t, loss, surface)}
            </span>
          </li>
        ))}
      </ul>
    </>
  )
}

/**
 * Why one format was not stored.
 *
 * A different question from why one condition was lost, and rendered as a
 * different sentence: a format can be stored and still have lost something,
 * and a format can be refused with nothing lost at all.
 */
function outcomeLine(t: Translate, outcome: ImportOutcome): string {
  switch (outcome.refusal) {
    case '':
      return outcome.replaced
        ? t('formats.import.replaced', { name: outcome.name, slug: outcome.key })
        : t('formats.import.created', { name: outcome.name, slug: outcome.key })
    case 'already-stored':
      return t('formats.import.conflict', { name: outcome.name, slug: outcome.key })
    case 'nameless':
      return t('formats.import.nameless')
    case 'nothing-expressible':
      return t('formats.import.skipped', { name: outcome.name })
    case 'refused':
      return t('formats.import.refused', { detail: outcome.reason, name: outcome.name })
  }
}

/**
 * One lost condition, in the reader's language.
 *
 * The host classifies with a token and never a sentence, so the five cases it
 * distinguishes each get their own wording here — they lead to different
 * advice, and "has no counterpart at all" is not something a reader can act on
 * the way "carries a value outside a table" might be. An unrecognised token is
 * a host that has grown a sixth case; it is reported as itself rather than
 * dropped, because a condition silently missing from this list is the exact
 * failure the list exists to prevent.
 */
function lossLine(t: Translate, loss: SpecificationLossResponse, surface: UpstreamSurface): string {
  const implementation = loss.implementation
  if (implementation.length === 0) return t('formats.transfer.loss.unnamed')
  switch (loss.reason) {
    case 'invalid-value':
      return t('formats.transfer.loss.invalid', { implementation })
    case 'native-only':
      return t('formats.transfer.loss.native-only', {
        implementation,
        surface: t(surfaceKeys[surface]),
      })
    case 'unknown-implementation':
      return t('formats.transfer.loss.unknown', { implementation })
    case 'unmappable-value':
      return t('formats.transfer.loss.unmappable', { implementation })
    case 'unnumbered-value':
      return t('formats.transfer.loss.unnumbered', {
        implementation,
        surface: t(surfaceKeys[surface]),
      })
    default:
      return t('formats.transfer.loss.unrecognised', { implementation, reason: loss.reason })
  }
}

/**
 * The selected formats, as the document the rest of the ecosystem reads.
 *
 * Built by the host, on request. It was built here, synchronously, while the
 * selection changed — which was pleasant and was the second implementation of
 * the mapping. A round trip is not free, so building it is now something a
 * person asks for.
 *
 * Offered twice over once built: as a file to save, and as text on the page. A
 * download is the convenient path and not always an available one — a browser
 * with downloads disabled, a kiosk, a remote session — and a document nobody
 * can copy is a document nobody can move.
 */
function FormatExport({
  onSelectionChange,
  rows,
  selected,
  surface,
}: Readonly<{
  onSelectionChange: (selected: ReadonlySet<string>) => void
  rows: readonly CustomFormatRow[]
  selected: ReadonlySet<string>
  surface: UpstreamSurface
}>) {
  const t = useTranslate()
  const headingId = useId()
  const documentId = useId()
  const build = useExportCustomFormats()
  const chosen = rows.filter((row) => selected.has(row.key))
  const built = build.data
  const document = built === undefined ? '' : serialise(built)

  return (
    <section aria-labelledby={headingId} className="grid gap-3" data-testid="format-export">
      <h3 className="text-title text-fg" id={headingId}>
        {t('formats.export.title')}
      </h3>
      <p className="text-body-sm text-fg-muted">{t('formats.export.hint')}</p>
      <div className="flex flex-wrap items-center gap-3">
        <Button
          isDisabled={rows.length === 0}
          onPress={() => {
            build.reset()
            onSelectionChange(new Set(rows.map((row) => row.key)))
          }}
        >
          {t('formats.export.all')}
        </Button>
        <Button
          isDisabled={chosen.length === 0}
          onPress={() => {
            build.reset()
            onSelectionChange(new Set())
          }}
        >
          {t('formats.export.clear')}
        </Button>
        <p aria-live="polite" className="text-body-sm text-fg-muted">
          {t('formats.export.selected', { count: chosen.length })}
        </p>
      </div>
      {chosen.length === 0 ? (
        <EmptyState title={t('formats.export.empty')} />
      ) : (
        <>
          <div>
            <Button
              isPending={build.isPending}
              onPress={() => build.mutate({ keys: chosen.map((row) => row.key), surface })}
              variant="primary"
            >
              {t(build.isPending ? 'formats.exporting' : 'formats.export.build')}
            </Button>
          </div>
          <WriteState
            error={build.error}
            failedTitle={t('formats.export.failed')}
            isPending={build.isPending}
            onDismiss={() => build.reset()}
            subject={t('formats.export.subject')}
          />
          {built === undefined ? null : (
            <>
              <div>
                <a
                  className="inline-flex h-control items-center justify-center rounded-sm border border-border bg-surface-raised px-3 text-body font-medium text-fg"
                  download={exportFilename}
                  href={`data:application/json;charset=utf-8,${encodeURIComponent(document)}`}
                >
                  {t('formats.export.download')}
                </a>
              </div>
              <div className="grid gap-1.5">
                <span className="text-label text-fg-secondary" id={documentId}>
                  {t('formats.export.document')}
                </span>
                {/* Focusable and scrollable, so the document is reachable and
                    selectable without a pointer. A named group rather than a
                    bare `pre`: a generic element may not carry a name, and a
                    focusable scroll container with no name is one a reader
                    lands in blind. */}
                <pre
                  aria-labelledby={documentId}
                  className="max-h-64 overflow-auto rounded-sm bg-surface-sunken p-panel font-mono text-body-sm text-fg"
                  data-testid="format-export-document"
                  role="group"
                  tabIndex={0}
                >
                  {document}
                </pre>
              </div>
              {built.every((format) => format.losses.length === 0) ? null : (
                <div className="grid gap-1" data-testid="format-export-losses">
                  <span className="text-label text-fg-secondary">
                    {t('formats.export.omitted')}
                  </span>
                  <ul className="grid list-none gap-1 p-0">
                    {built.flatMap((format) =>
                      format.losses.map((loss, position) => (
                        <li
                          className="grid gap-0.5"
                          key={`${format.key}-${loss.reason}-${position}`}
                        >
                          <span className="text-body-sm text-fg-muted">{format.name}</span>
                          <span className="text-body-sm text-fg">{lossLine(t, loss, surface)}</span>
                        </li>
                      )),
                    )}
                  </ul>
                </div>
              )}
            </>
          )}
        </>
      )}
    </section>
  )
}

/** The host saying a format is already stored under this key. */
function conflicted(error: unknown): boolean {
  return error instanceof HostError && error.status === 409
}

/**
 * Whether the write used the wrong verb for what is actually stored.
 *
 * A create refused as a conflict means the key is taken after all; a replace
 * refused as missing means it is not there. Both are the library correcting a
 * preview that was true when it was taken, and both are worth one more
 * attempt. Anything else is a real refusal and is reported as one.
 */
function mistakenVerb(error: unknown, existing: boolean): boolean {
  if (!(error instanceof HostError)) return false
  return existing ? error.status === 404 : error.status === 409
}

/** The documents the host wrote, as the file the ecosystem reads. */
function serialise(formats: readonly ExportedFormatResponse[]): string {
  return `${JSON.stringify(
    formats.map((format) => format.document),
    null,
    2,
  )}\n`
}

/** The objects a pasted document holds, or `null` if it is not one. */
function documentsOf(parsed: unknown): readonly Readonly<Record<string, unknown>>[] | null {
  if (Array.isArray(parsed)) {
    const entries = parsed.map(asObject)
    return entries.every((entry) => entry !== null) ? entries : null
  }
  const single = asObject(parsed)
  return single === null ? null : [single]
}

function asObject(value: unknown): Readonly<Record<string, unknown>> | null {
  if (typeof value !== 'object' || value === null || Array.isArray(value)) return null
  return value as Readonly<Record<string, unknown>>
}
