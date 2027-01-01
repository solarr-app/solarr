import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useRef, useState } from 'react'

import { codedRefusal } from '../api/host-error'
import { useRemoveProvider, useSaveProvider, useTestProvider } from '../api/mutations'
import type { ProviderKind } from '../api/providers'
import { pluginsQuery, providerInstancesQuery, tagsQuery } from '../api/queries'
import type { PluginInstanceRow, PluginManifestRow } from '../api/reads'
import { useOfferedPlugins, useShownSchema } from './media-kinds'
import { ReadState } from './read-state'
import { comparableName } from './subject'
import { WriteState } from './write-state'
import { TagChoices, tagChoiceLabels } from './tag-choices'
import type { MessageKey } from '../i18n/catalog'
import { fieldLabel, provenanceLabel } from '../i18n/host-words'
import { useTranslate, type Translate } from '../i18n/i18n-context'
import { usePermission } from '../shell/permissions'
import {
  Button,
  Checkbox,
  type Column,
  ConfirmAction,
  DataTable,
  EmptyState,
  ModalDialog,
  ModalFooter,
  RowActions,
  SchemaForm,
  schemaProblems,
  type SchemaValue,
  type SchemaWidgetProps,
  seedSchemaValue,
  StatusLabel,
  StatusPill,
  type StatusTone,
  TextField,
  TextInput,
  useHeldRowFocus,
} from '../ui'
import { SettingsListSection } from './settings-layout'

/**
 * Each plugin kind, as its Settings section words it.
 *
 * The kinds are a closed set the client already carries (`providerKinds`), so
 * they are translated rather than shown as the host spells them, and named as
 * Sonarr and Radarr name the matching sections. The settings landing
 * page and sibling navigation read the same keys, so a section is called the
 * same thing wherever it is reached from. A plugin speaks for itself: its
 * name and its fields' words come from the host (ADR-0065), and the status the
 * host is holding an instance in stays the host's own word.
 */
const kindCopy: Readonly<
  Record<
    ProviderKind,
    {
      title: MessageKey
      description: MessageKey
      add: MessageKey
      empty: MessageKey
      taken: MessageKey
    }
  >
> = {
  'download-client': {
    add: 'providers.add.downloadClient',
    empty: 'providers.empty.downloadClient',
    description: 'providers.kind.downloadClient.description',
    taken: 'providers.name.taken.downloadClient',
    title: 'providers.kind.downloadClient',
  },
  indexer: {
    add: 'providers.add.indexer',
    empty: 'providers.empty.indexer',
    description: 'providers.kind.indexer.description',
    taken: 'providers.name.taken.indexer',
    title: 'providers.kind.indexer',
  },
  'media-server': {
    add: 'providers.add.mediaServer',
    empty: 'providers.empty.mediaServer',
    description: 'providers.kind.mediaServer.description',
    taken: 'providers.name.taken.mediaServer',
    title: 'providers.kind.mediaServer',
  },
  'metadata-provider': {
    add: 'providers.add.metadataProvider',
    empty: 'providers.empty.metadataProvider',
    description: 'providers.kind.metadataProvider.description',
    taken: 'providers.name.taken.metadataProvider',
    title: 'providers.kind.metadataProvider',
  },
  notifier: {
    add: 'providers.add.notifier',
    empty: 'providers.empty.notifier',
    description: 'providers.kind.notifier.description',
    taken: 'providers.name.taken.notifier',
    title: 'providers.kind.notifier',
  },
}

/**
 * How an instance's status reads as a tone. An unknown status is not an error
 * and not a success, so it draws as idle and still shows the host's own word.
 */
/** The host's status words; one it adds later is shown as the host says it. */
const statuses: Readonly<Record<string, { label: MessageKey; tone: StatusTone }>> = {
  available: { label: 'providers.status.available', tone: 'ok' },
  disabled: { label: 'providers.disabled', tone: 'idle' },
  unavailable: { label: 'providers.status.unavailable', tone: 'critical' },
}

export type ProvidersPageProps = {
  /** Which kind is being configured. Owned by the route: one section per kind. */
  kind: ProviderKind
  /** Hide the section heading visually when the active tab already names this sole section. */
  titleHidden?: boolean
}

/**
 * What this host talks to: indexers, download clients, notifiers, media
 * servers and metadata sources, one kind per Settings section.
 *
 * One page for every kind, because they are the same object with a different
 * verb behind it — a configured instance of an installed plugin, which the host
 * either holds or reports a reason for. Another kind is an entry in
 * `api/providers.ts` and a section route rather than another copy of this
 * screen.
 *
 * Nothing here knows what any concrete plugin is configured with. The form is
 * drawn from the JSON Schema the host serves for it (ADR-0065), so a plugin
 * nobody has written yet is configurable the day it is installed.
 */
export function ProvidersPage({ kind, titleHidden = false }: ProvidersPageProps) {
  const t = useTranslate()
  const query = useQuery(providerInstancesQuery(kind))
  const tags = useQuery({ ...tagsQuery(), enabled: kind === 'indexer' })
  const [editing, setEditing] = useState<Editing | null>(null)
  const canManage = usePermission('settings.manage')

  // Switching kind changes what an open editor is editing, so a half-written
  // indexer must not survive into the notifier list.
  const [seenKind, setSeenKind] = useState(kind)
  if (kind !== seenKind) {
    setSeenKind(kind)
    setEditing(null)
  }
  // Removing an instance takes its row and the focused ⋮ with it.
  const region = useRef<HTMLDivElement>(null)
  const held = useHeldRowFocus(region)

  return (
    <div className="contents" ref={region} {...held}>
      <SettingsListSection
        actions={
          canManage ? (
            <Button onPress={() => setEditing({ instance: null })} variant="primary">
              {t(kindCopy[kind].add)}
            </Button>
          ) : undefined
        }
        description={t(kindCopy[kind].description)}
        title={t(kindCopy[kind].title)}
        titleHidden={titleHidden}
      >
        <ReadState
          data={query.data}
          error={query.error}
          isPending={query.isPending}
          onRetry={() => void query.refetch()}
          subject={t('providers.pending')}
        >
          {(rows) => (
            <Instances
              canManage={canManage}
              kind={kind}
              onEdit={(instance) => setEditing({ instance })}
              rows={rows}
              tags={tags.data ?? []}
            />
          )}
        </ReadState>
      </SettingsListSection>
      {editing === null ? null : (
        <ProviderEditor
          instance={editing.instance}
          // Remounted per subject: a form that opens on a different instance
          // starts from that instance's values rather than the last one's.
          key={`${kind}:${editing.instance?.key ?? ''}`}
          kind={kind}
          onDone={() => setEditing(null)}
        />
      )}
    </div>
  )
}

/** What the editor is on: an existing instance, or `null` for a new one. */
type Editing = {
  instance: PluginInstanceRow | null
}

function Instances({
  canManage,
  kind,
  onEdit,
  rows,
  tags,
}: Readonly<{
  canManage: boolean
  kind: ProviderKind
  onEdit: (instance: PluginInstanceRow) => void
  rows: readonly PluginInstanceRow[]
  tags: readonly import('../api/reads').TagRow[]
}>) {
  const t = useTranslate()
  if (rows.length === 0) {
    return (
      <EmptyState description={t('providers.empty.description')} title={t(kindCopy[kind].empty)} />
    )
  }
  return (
    <DataTable
      caption={t('providers.caption')}
      columns={instanceColumns(t, kind, onEdit, tags).filter(
        (column) => canManage || column.id !== 'actions',
      )}
      data-testid="provider-instances"
      rowKey={(row) => row.key}
      rows={rows}
    />
  )
}

function instanceColumns(
  t: Translate,
  kind: ProviderKind,
  onEdit: (instance: PluginInstanceRow) => void,
  tags: readonly import('../api/reads').TagRow[],
): readonly Column<PluginInstanceRow>[] {
  const labels = tagChoiceLabels(tags)
  const statusLabel = (status: string) => {
    const known = statuses[status]
    return known === undefined ? status : t(known.label)
  }
  return [
    {
      cell: (row) => {
        const source = provenanceLabel(t, row.provenance)
        return (
          <span className="grid min-w-0 gap-1">
            <span className="wrap-anywhere">{row.name}</span>
            {source === null ? null : <span className="text-body-sm text-fg-muted">{source}</span>}
          </span>
        )
      },
      header: t('providers.column.name'),
      id: 'name',
      mobilePriority: 'primary',
    },
    ...(kind === 'indexer'
      ? [
          {
            cell: (row: PluginInstanceRow) =>
              row.tagIds.length === 0
                ? t('providers.tags.unrestricted')
                : // Until the tags load (or if they cannot), say how many
                  // rather than show the host's ids.
                  row.tagIds.every((id) => labels.has(id))
                  ? row.tagIds.map((id) => labels.get(id)).join(', ')
                  : t('providers.tags.count', { count: row.tagIds.length }),
            header: t('providers.tags.title'),
            id: 'tags',
          },
        ]
      : []),
    {
      // The plugin as it names itself, sent with the instance so naming it
      // costs no fetch; one that names nothing is called by its id in words.
      cell: (row) => pluginLabel({ displayName: row.pluginDisplayName, pluginId: row.pluginId }),
      header: t('providers.column.plugin'),
      id: 'plugin',
    },
    {
      // One status, not an Enabled column beside it: a disabled instance's
      // status is that it is disabled. The host's reason is shown only when
      // something is wrong; "adapter available" under "available" said it twice.
      cell: (row) =>
        !row.enabled ? (
          <StatusLabel tone="idle">{t('providers.disabled')}</StatusLabel>
        ) : (
          <span className="grid gap-1">
            <StatusLabel tone={statuses[row.status]?.tone ?? 'idle'}>
              {statusLabel(row.status)}
            </StatusLabel>
            {row.status === 'available' || row.message === '' ? null : (
              <span className="text-body-sm text-fg-muted">{row.message}</span>
            )}
          </span>
        ),
      header: t('providers.column.status'),
      id: 'status',
      mobilePriority: 'primary',
    },
    {
      cell: (row) => <ProviderActions instance={row} kind={kind} onEdit={() => onEdit(row)} />,
      header: t('providers.column.actions'),
      id: 'actions',
      mobilePriority: 'primary',
      role: 'actions',
    },
  ]
}

/** Edit one configured instance, or forget it after a confirmation naming it. */
function ProviderActions({
  instance,
  kind,
  onEdit,
}: Readonly<{ instance: PluginInstanceRow; kind: ProviderKind; onEdit: () => void }>) {
  const t = useTranslate()
  const removal = useRemoveProvider()
  const [asking, setAsking] = useState(false)
  // Editing is the visible action; removing sits in the overflow. The
  // accessible names carry the instance, so a screen-reader user moving down
  // the column never hears six identical "Edit"s.
  return (
    <div className="grid gap-2">
      <RowActions
        more={{
          actions: [
            {
              icon: 'remove',
              id: 'remove',
              isDisabled: removal.isPending,
              label: t('providers.remove'),
              onAction: () => setAsking(true),
              tone: 'critical',
            },
          ],
          label: t('row.more.label', { subject: instanceSubject(t, instance) }),
          tooltip: t('row.more'),
        }}
        primary={{
          accessibleLabel: t('providers.edit.label', { name: instanceSubject(t, instance) }),
          icon: 'edit',
          id: 'edit',
          label: t('providers.edit'),
          onAction: onEdit,
        }}
      />
      <ConfirmAction
        confirmLabel={t('providers.remove.confirm')}
        isOpen={asking}
        isPending={removal.isPending}
        onConfirm={() => removal.mutate({ key: instance.key, kind })}
        onOpenChange={setAsking}
        question={t('providers.remove.question', { name: instanceSubject(t, instance) })}
        tone="critical"
      />
      <WriteState
        error={removal.error}
        about={instanceSubject(t, instance)}
        failedTitle={t('providers.remove.failed')}
        floating
        isPending={removal.isPending}
        onDismiss={() => removal.reset()}
        subject={t('providers.remove.subject')}
      />
    </div>
  )
}

/**
 * One instance's configuration, drawn from the plugin's JSON Schema.
 *
 * There is no field list for any concrete plugin anywhere in this client:
 * `SchemaForm` reads the schema the host serves (ADR-0065) and picks each
 * control from the property's shape. What only this page knows is the stored
 * secret, so that is the one control it supplies.
 *
 * A new instance starts by choosing which plugin it is, as Sonarr and Radarr
 * start by choosing an implementation; a kind with one plugin skips the
 * choice. The name starts as the plugin's, so the common case of one Newznab
 * indexer needs no naming at all.
 *
 * A stored secret is never echoed back: the host answers `********` for every
 * field its schema marks `writeOnly`. So a secret control starts empty even
 * when editing, and its value is sent only when a person typed one — every
 * other field is sent unchanged. That is what makes "rename this indexer" an
 * edit that does not require retyping an API key nobody can read, and what
 * stops the mask itself from being written back over the real secret.
 */
function ProviderEditor({
  instance,
  kind,
  onDone,
}: Readonly<{ instance: PluginInstanceRow | null; kind: ProviderKind; onDone: () => void }>) {
  const t = useTranslate()
  const plugins = useQuery(pluginsQuery(kind))
  const offered = useOfferedPlugins(plugins.data)
  // A configured instance is edited whatever its plugin serves.
  const manifests = instance === null ? offered : plugins.data
  const [pluginId, setPluginId] = useState<string | null>(instance?.pluginId ?? null)
  // The plugin last chosen, so returning to the choice lands on it.
  const [previous, setPrevious] = useState<string | null>(null)
  // A kind with a single plugin has nothing to choose between.
  const chosenId = pluginId ?? (manifests?.length === 1 ? (manifests[0]?.pluginId ?? null) : null)
  const manifest = manifests?.find((entry) => entry.pluginId === chosenId)

  return (
    <ModalDialog
      // A new instance's title already names its plugin; an existing one is
      // titled by its own name, so the plugin is said beneath it.
      description={
        instance === null || manifest === undefined
          ? undefined
          : t('providers.editor.plugin', { plugin: pluginLabel(manifest) })
      }
      isOpen
      onOpenChange={(open) => {
        if (!open) onDone()
      }}
      title={
        instance !== null
          ? t('providers.editor.existing', { name: instanceSubject(t, instance) })
          : manifest === undefined
            ? t(kindCopy[kind].add)
            : t('providers.editor.new', { plugin: pluginLabel(manifest) })
      }
    >
      <ReadState
        data={manifests}
        error={plugins.error}
        // The offer also waits for the host's kinds.
        isPending={manifests === undefined && plugins.error === null}
        onRetry={() => void plugins.refetch()}
        subject={t('providers.plugins.pending')}
      >
        {(installed) => {
          if (instance !== null && manifest === undefined) {
            // Its plugin was uninstalled: there is no schema to edit against,
            // and choosing another plugin would not make it this instance.
            return (
              <div className="grid gap-3">
                <EmptyState
                  description={t('providers.plugin.missing.description', {
                    plugin: pluginLabel({
                      displayName: instance.pluginDisplayName,
                      pluginId: instance.pluginId,
                    }),
                  })}
                  title={t('providers.plugin.missing')}
                />
                <ModalFooter>
                  <Button onPress={onDone} variant="ghost">
                    {t('providers.cancel')}
                  </Button>
                </ModalFooter>
              </div>
            )
          }
          if (installed.length === 0) {
            return (
              <EmptyState
                description={t('providers.plugins.empty.description')}
                title={t('providers.plugins.empty')}
              />
            )
          }
          if (manifest === undefined) {
            return (
              <PluginPicker
                focused={previous}
                manifests={installed}
                onCancel={onDone}
                onChoose={setPluginId}
              />
            )
          }
          return (
            <ProviderForm
              instance={instance}
              // A different plugin declares different fields, so what was
              // typed for the previous one is not an answer to any of them.
              key={manifest.pluginId}
              kind={kind}
              manifest={manifest}
              onBack={
                instance === null && installed.length > 1
                  ? () => {
                      setPrevious(manifest.pluginId)
                      setPluginId(null)
                    }
                  : undefined
              }
              onDone={onDone}
            />
          )
        }}
      </ReadState>
    </ModalDialog>
  )
}

/** The installed plugins of one kind, each picked by its own name. */
function PluginPicker({
  focused,
  manifests,
  onCancel,
  onChoose,
}: Readonly<{
  /** The plugin to return focus to, after going back from its form. */
  focused: string | null
  manifests: readonly PluginManifestRow[]
  onCancel: () => void
  onChoose: (pluginId: string) => void
}>) {
  const t = useTranslate()
  return (
    <div className="grid gap-3">
      <p className="text-body text-fg-secondary">{t('providers.picker.prompt')}</p>
      <ul aria-label={t('providers.picker.label')} className="grid gap-2 sm:grid-cols-2">
        {manifests.map((manifest) => (
          <li key={manifest.pluginId}>
            <Button
              autoFocus={manifest.pluginId === focused}
              className="w-full justify-start"
              onPress={() => onChoose(manifest.pluginId)}
            >
              {pluginLabel(manifest)}
            </Button>
          </li>
        ))}
      </ul>
      <ModalFooter>
        <Button onPress={onCancel} variant="ghost">
          {t('providers.cancel')}
        </Button>
      </ModalFooter>
    </div>
  )
}

const MASK = '********'

function ProviderForm({
  instance,
  kind,
  manifest,
  onBack,
  onDone,
}: Readonly<{
  instance: PluginInstanceRow | null
  kind: ProviderKind
  manifest: PluginManifestRow
  onBack: (() => void) | undefined
  onDone: () => void
}>) {
  const t = useTranslate()
  const save = useSaveProvider()
  const test = useTestProvider()
  const queryClient = useQueryClient()
  const schema = manifest.configurationSchema
  const shownSchema = useShownSchema(schema)
  const stored = instance?.configuration ?? {}
  // The page has already read this kind's instances, so this is the cache.
  const siblings = useQuery(providerInstancesQuery(kind)).data ?? []
  const [name, setName] = useState(
    () => instance?.name ?? freeName(pluginLabel(manifest), siblings),
  )
  const [enabled, setEnabled] = useState(instance?.enabled ?? true)
  const [notificationEvents, setNotificationEvents] = useState<readonly string[] | null>(
    instance?.notificationEvents ?? null,
  )
  const [tagIds, setTagIds] = useState<readonly number[]>(instance?.tagIds ?? [])
  const tags = useQuery({ ...tagsQuery(), enabled: kind === 'indexer' })
  // The mask is not a value: a stored secret starts blank and is kept. Only
  // fields the schema declares secret are kept that way — another field
  // holding the mask's characters is an ordinary value.
  const secrets = secretFields(schema)
  const [values, setValues] = useState<SchemaValue>(() =>
    seedSchemaValue(
      schema,
      Object.fromEntries(
        Object.entries(stored).filter(([field, value]) => !(secrets.has(field) && value === MASK)),
      ),
      instance === null,
    ),
  )
  const [retained, setRetained] = useState<ReadonlySet<string>>(
    () =>
      new Set(
        Object.entries(stored)
          .filter(([field, value]) => secrets.has(field) && value === MASK)
          .map(([field]) => field),
      ),
  )
  const [showErrors, setShowErrors] = useState(false)
  // Each refused attempt moves focus to the first field it names.
  const form = useRef<HTMLFormElement>(null)
  const [attempts, setAttempts] = useState(0)
  useEffect(() => {
    if (attempts > 0) form.current?.querySelector<HTMLElement>('[aria-invalid="true"]')?.focus()
  }, [attempts])

  const tested = test.data
  const nameMissing = name.trim().length === 0
  const taken = !nameMissing && nameTaken(name, instance, siblings)
  // A clash only the host could see (an instance added since this list was
  // read) is the name field's problem too, for as long as the name is the one
  // it refused; the general error area is for what the field cannot say.
  const clashRefused = codedRefusal(save.error, 'name_taken') !== null
  const nameRefused = clashRefused && save.variables?.name === name.trim()
  const problems = schemaProblems(t, shownSchema, values, retained)
  /** Whether the values may be sent; if not, the form says why. */
  const ready = () => {
    if (problems.size === 0) return true
    setShowErrors(true)
    setAttempts((count) => count + 1)
    return false
  }
  const retain = (field: string, keep: boolean) => {
    setRetained((current) => {
      const next = new Set(current)
      if (keep) next.add(field)
      else next.delete(field)
      return next
    })
    if (keep) {
      setValues((current) => {
        const next = { ...current }
        delete next[field]
        return next
      })
    }
  }
  const secretField = (props: SchemaWidgetProps) => (
    <SecretField
      {...props}
      isStored={stored[props.name] === MASK}
      isRetained={retained.has(props.name)}
      onChange={(value) => {
        props.onChange(value)
        // Emptying the box again goes back to the stored secret rather than
        // quietly clearing it.
        if (value !== undefined || stored[props.name] !== MASK) retain(props.name, false)
        else retain(props.name, true)
      }}
      onRetain={(keep) => retain(props.name, keep)}
    />
  )

  return (
    <form
      className="grid gap-3"
      ref={form}
      onSubmit={(event) => {
        event.preventDefault()
        // Fields stay focusable while a save is out; Enter again
        // must not send a second one.
        if (save.isPending || nameMissing) return
        // A name the field already calls taken, by its list or by the host's
        // refusal of this very name, is not sent again; focus goes back to it.
        if (taken || nameRefused) {
          setAttempts((count) => count + 1)
          return
        }
        if (!ready()) return
        save.mutate(
          {
            configSchemaVersion: manifest.configSchemaVersion,
            configuration: configurationOf(values),
            enabled,
            notificationEvents,
            ...(kind === 'indexer' ? { tagIds } : {}),
            key: instance?.key ?? null,
            kind,
            name: name.trim(),
            pluginId: manifest.pluginId,
            retainSecretFields: [...retained],
          },
          {
            // A refused name moves focus to the field that now says why, and
            // the list is read again so the field knows the clash for good —
            // a recased resend would otherwise pass it and be refused again.
            onError: (error) => {
              if (codedRefusal(error, 'name_taken') === null) return
              setAttempts((count) => count + 1)
              void queryClient.invalidateQueries({
                queryKey: providerInstancesQuery(kind).queryKey,
              })
            },
            onSuccess: () => onDone(),
          },
        )
      }}
    >
      <TextField
        // Arriving from the choice of plugin, focus lands in the form.
        autoFocus={onBack !== undefined}
        errorMessage={
          nameMissing
            ? t('providers.name.required')
            : taken || nameRefused
              ? t(kindCopy[kind].taken, { name: name.trim() })
              : undefined
        }
        isInvalid={nameMissing || taken || nameRefused}
        isReadOnly={save.isPending}
        label={t('providers.name')}
        onChange={setName}
        value={name}
      />
      <SchemaForm
        isPending={save.isPending}
        labelFor={(field) => fieldLabel(t, field)}
        onChange={setValues}
        satisfied={retained}
        schema={shownSchema}
        showErrors={showErrors}
        value={values}
        widgets={{ writeOnly: secretField }}
      />
      {kind === 'notifier' ? (
        <fieldset className="grid gap-2">
          <legend className="mb-1 text-label text-fg-secondary">
            {t('providers.events.title')}
          </legend>
          <p className="text-body-sm text-fg-muted">{t('providers.events.hint')}</p>
          <Checkbox
            isDisabled={save.isPending}
            isSelected={notificationEvents === null}
            label={t('providers.events.all')}
            onChange={(all) => setNotificationEvents(all ? null : ['download.imported'])}
          />
          <Checkbox
            isDisabled={save.isPending || notificationEvents === null}
            isSelected={
              notificationEvents === null || notificationEvents.includes('download.imported')
            }
            label={t('providers.events.imported')}
            onChange={(selected) => setNotificationEvents(selected ? ['download.imported'] : [])}
          />
        </fieldset>
      ) : null}
      {kind === 'indexer' ? (
        <fieldset className="grid gap-2">
          <legend className="mb-1 text-label text-fg-secondary">{t('providers.tags.title')}</legend>
          <p className="text-body-sm text-fg-muted">{t('providers.tags.hint')}</p>
          <ReadState
            data={tags.data}
            error={tags.error}
            isPending={tags.isPending}
            onRetry={() => void tags.refetch()}
            subject={t('tags.pending')}
          >
            {(known) =>
              known.length === 0 ? (
                <p className="text-body-sm text-fg-muted">{t('providers.tags.none')}</p>
              ) : (
                <TagChoices
                  disabled={save.isPending}
                  onChange={setTagIds}
                  selected={tagIds}
                  tags={known}
                />
              )
            }
          </ReadState>
        </fieldset>
      ) : null}
      <Checkbox
        isDisabled={save.isPending}
        isSelected={enabled}
        label={t('providers.instanceEnabled')}
        onChange={setEnabled}
      />
      <ModalFooter
        status={
          <>
            <WriteState
              error={test.error}
              failedTitle={t('providers.test.failed')}
              isPending={test.isPending}
              onDismiss={() => test.reset()}
              outcome={
                tested === undefined ? null : (
                  <p className="flex flex-wrap items-center gap-2 text-body text-fg">
                    <StatusPill tone={tested.ok ? 'ok' : 'critical'}>
                      {t(tested.ok ? 'providers.test.ok' : 'providers.test.notOk')}
                    </StatusPill>
                    <span>{tested.message}</span>
                  </p>
                )
              }
              subject={t('providers.test.subject')}
            />
            <WriteState
              error={clashRefused ? null : save.error}
              failedTitle={t('providers.save.failed')}
              isPending={save.isPending}
              onDismiss={() => save.reset()}
              subject={t('providers.save.subject')}
            />
          </>
        }
      >
        <Button isDisabled={nameMissing} isPending={save.isPending} type="submit" variant="primary">
          {t(save.isPending ? 'providers.saving' : 'providers.save')}
        </Button>
        <Button
          isPending={test.isPending}
          onPress={() => {
            if (!ready()) return
            test.mutate({
              configSchemaVersion: manifest.configSchemaVersion,
              configuration: configurationOf(values),
              kind,
              instanceKey: instance?.key ?? null,
              pluginId: manifest.pluginId,
              retainSecretFields: [...retained],
            })
          }}
          variant="secondary"
        >
          {t('providers.test')}
        </Button>
        {onBack === undefined ? null : (
          <Button isDisabled={save.isPending} onPress={onBack} variant="ghost">
            {t('providers.back')}
          </Button>
        )}
        <Button onPress={onDone} variant="ghost">
          {t('providers.cancel')}
        </Button>
      </ModalFooter>
    </form>
  )
}

/**
 * A `writeOnly` field. A stored one starts blank with "Use saved value"
 * ticked; typing replaces it, and unticking clears it.
 */
function SecretField({
  isRetained,
  isStored,
  onRetain,
  ...props
}: SchemaWidgetProps & {
  isRetained: boolean
  isStored: boolean
  onRetain: (keep: boolean) => void
}) {
  const t = useTranslate()
  const secret = t(isStored ? 'providers.field.secret.stored' : 'providers.field.secret')
  return (
    <div className="grid gap-2">
      <TextInput
        {...props}
        description={props.description === undefined ? secret : `${props.description} ${secret}`}
        type="password"
      />
      {isStored ? (
        <Checkbox
          isDisabled={props.isPending}
          isSelected={isRetained}
          label={t('providers.field.secret.retain')}
          onChange={onRetain}
        />
      ) : null}
    </div>
  )
}

/** The fields a schema marks `writeOnly`: the ones the host answers masked. */
function secretFields(schema: SchemaValue): ReadonlySet<string> {
  const declared = schema['properties']
  if (typeof declared !== 'object' || declared === null) return new Set()
  return new Set(
    Object.entries(declared)
      .filter(
        ([, property]) =>
          typeof property === 'object' &&
          property !== null &&
          (property as SchemaValue)['writeOnly'] === true,
      )
      .map(([field]) => field),
  )
}

/**
 * What a person calls a plugin: the name it gives itself, or — for a plugin
 * that gives none — the last part of its id in words, so
 * `org.example.newznab` still reads "Newznab" rather than as a package path.
 */
/** An instance as a label names it: with its syncing surface, so same-named copies differ. */
function instanceSubject(t: Translate, instance: PluginInstanceRow): string {
  const source = provenanceLabel(t, instance.provenance)
  return source === null
    ? instance.name
    : t('providers.subject.synced', { name: instance.name, source })
}

function pluginLabel(manifest: Pick<PluginManifestRow, 'displayName' | 'pluginId'>) {
  if (manifest.displayName !== null) return manifest.displayName
  const last = manifest.pluginId.split('.').at(-1) ?? manifest.pluginId
  return last.length === 0 ? manifest.pluginId : last.charAt(0).toUpperCase() + last.slice(1)
}

/**
 * A new instance's starting name: the plugin's, or the first "Newznab 2",
 * "Newznab 3"… no instance of this kind holds, so a second Newznab
 * still needs no naming and is not refused for the name it was given.
 */
function freeName(label: string, siblings: readonly PluginInstanceRow[]): string {
  const held = new Set(siblings.map((row) => comparableName(row.name)))
  if (!held.has(comparableName(label))) return label
  let suffix = 2
  while (held.has(comparableName(`${label} ${suffix}`))) suffix += 1
  return `${label} ${suffix}`
}

/**
 * Whether another instance of this kind already goes by `name`.
 *
 * Two of one name are rows, menus and remove questions nobody can tell apart,
 * so the host refuses the second; this says so at the field first. Case and
 * padding do not make a name different. An instance that already shares its
 * name keeps it through an edit, so editing one is never blocked by a clash
 * it did not cause.
 */
function nameTaken(
  name: string,
  instance: PluginInstanceRow | null,
  siblings: readonly PluginInstanceRow[],
): boolean {
  const wanted = comparableName(name)
  if (instance !== null && comparableName(instance.name) === wanted) return false
  return siblings.some((row) => row.key !== instance?.key && comparableName(row.name) === wanted)
}

/**
 * The configuration a write sends: every field that has a value. A blank
 * field is left out rather than sent empty — the host refuses a blank value,
 * and leaving it out is what keeps the plugin's own default — and a kept
 * secret is left out too, named in `retainSecretFields` instead. Values are
 * text because the host stores configuration as text (ADR-0065).
 */
function configurationOf(values: SchemaValue): Readonly<Record<string, string>> {
  const entries: [string, string][] = []
  for (const [field, value] of Object.entries(values)) {
    const text =
      typeof value === 'string'
        ? value
        : typeof value === 'number' || typeof value === 'boolean'
          ? String(value)
          : null
    if (text === null || text.trim().length === 0) continue
    entries.push([field, text])
  }
  return Object.fromEntries(entries)
}
