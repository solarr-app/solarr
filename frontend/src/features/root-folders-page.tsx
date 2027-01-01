import { useQuery } from '@tanstack/react-query'
import { useRef, useState } from 'react'

import { explainedRefusal } from '../api/host-error'
import { rootFoldersQuery } from '../api/queries'
import type { RootFolderRow } from '../api/reads'
import { useAddRootFolder, useRemoveRootFolder, useRenameRootFolder } from '../api/mutations'
import { FolderBrowser } from './folder-browser'
import { ReadState } from './read-state'
import { rootFolderLabel } from './subject'
import { WriteState } from './write-state'
import { useTranslate } from '../i18n/i18n-context'
import { usePermission } from '../shell/permissions'
import {
  Button,
  type Column,
  ConfirmAction,
  DataTable,
  EmptyState,
  ModalDialog,
  ModalFooter,
  RowActions,
  TextField,
  useHeldRowFocus,
} from '../ui'
import { SettingsListSection } from './settings-layout'

/**
 * Where library content is filed.
 *
 * The first thing a new host needs and the one piece of configuration an add
 * cannot proceed without, which is why the empty state says so rather than
 * showing an empty table. Removing a folder is deliberately described as
 * forgetting: the host drops the record and leaves every file and every target
 * exactly where it is.
 */
export function RootFoldersPage() {
  const t = useTranslate()
  const query = useQuery(rootFoldersQuery())
  const canManage = usePermission('settings.manage')
  // Forgetting a folder takes its row and the focused ⋮ with it.
  const region = useRef<HTMLDivElement>(null)
  const held = useHeldRowFocus(region)

  return (
    <div className="contents" ref={region} {...held}>
      <SettingsListSection
        description={t('rootFolders.description')}
        id="root-folders"
        title={t('rootFolders.title')}
      >
        {canManage ? <AddFolder /> : null}
        <ReadState
          data={query.data}
          error={query.error}
          isPending={query.isPending}
          onRetry={() => void query.refetch()}
          subject={t('rootFolders.pending')}
        >
          {(folders) => <Folders canManage={canManage} folders={folders} />}
        </ReadState>
      </SettingsListSection>
    </div>
  )
}

function AddFolder() {
  const t = useTranslate()
  const add = useAddRootFolder()
  const [path, setPath] = useState('')
  const [name, setName] = useState('')
  const [browsing, setBrowsing] = useState(false)
  const form = useRef<HTMLFormElement | null>(null)

  return (
    <>
      <form
        className="grid gap-3"
        ref={form}
        onSubmit={(event) => {
          event.preventDefault()
          // Add stays focusable while the host answers; Enter in a
          // field must not send a second one.
          if (add.isPending || path.trim() === '') return
          const label = name.trim()
          add.mutate(
            { path: path.trim(), ...(label === '' ? {} : { name: label }) },
            {
              onSuccess: () => {
                setPath('')
                setName('')
                // Add is disabled again once the path is cleared, which would
                // drop the focus of a keyboard user who pressed it; the next
                // folder starts at Path.
                form.current?.querySelector('input')?.focus()
              },
            },
          )
        }}
      >
        <div className="grid items-start gap-3 sm:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]">
          <TextField
            action={<Button onPress={() => setBrowsing(true)}>{t('folderBrowser.browse')}</Button>}
            description={t('rootFolders.path.hint')}
            isRequired
            label={t('rootFolders.path')}
            onChange={setPath}
            value={path}
          />
          <TextField
            // Add sits on the row it completes, after the last field it submits.
            action={
              <Button
                isDisabled={path.trim() === ''}
                isPending={add.isPending}
                type="submit"
                variant="primary"
              >
                {t('rootFolders.add.submit')}
              </Button>
            }
            description={t('rootFolders.name.hint')}
            label={t('rootFolders.name')}
            onChange={setName}
            value={name}
          />
        </div>
        <WriteState
          // The one conflict an add can meet is a folder already on the list.
          error={explainedRefusal(add.error, t('rootFolders.add.exists'))}
          failedTitle={t('rootFolders.add.failed')}
          errorInPlace
          floating
          isPending={add.isPending}
          onDismiss={() => add.reset()}
          outcome={
            add.data === undefined ? null : <p>{t('rootFolders.added', { path: add.data.path })}</p>
          }
          subject={t('rootFolders.adding')}
        />
      </form>
      {browsing ? (
        <FolderBrowser
          initialPath={path.trim() || undefined}
          onClose={() => setBrowsing(false)}
          onSelect={(selected) => {
            setPath(selected)
            setBrowsing(false)
          }}
        />
      ) : null}
    </>
  )
}

/** A folder's identity cell: its name with the path beside it, or the path alone. */
function FolderIdentity({ folder }: Readonly<{ folder: RootFolderRow }>) {
  return (
    <span className="flex min-w-0 flex-wrap items-baseline gap-x-2">
      {folder.name === null ? null : <span className="font-medium">{folder.name}</span>}
      <span
        className={[
          'min-w-0 break-words font-mono',
          folder.name === null ? '' : 'text-body-sm text-fg-secondary',
        ]
          .join(' ')
          .trimEnd()}
      >
        {folder.path}
      </span>
    </span>
  )
}

function Folders({
  canManage,
  folders,
}: Readonly<{ canManage: boolean; folders: readonly RootFolderRow[] }>) {
  const t = useTranslate()
  const remove = useRemoveRootFolder()
  const [renaming, setRenaming] = useState<RootFolderRow | null>(null)
  return (
    <>
      {folders.length === 0 ? (
        <EmptyState
          description={t('rootFolders.empty.description')}
          title={t('rootFolders.empty')}
        />
      ) : (
        <DataTable
          caption={t('rootFolders.caption')}
          columns={(
            [
              {
                cell: (row: RootFolderRow) => <FolderIdentity folder={row} />,
                header: t('rootFolders.column.folder'),
                id: 'folder',
                mobilePriority: 'primary',
              },
              {
                cell: (row: RootFolderRow) => (
                  <FolderActions
                    folder={row}
                    onRename={() => setRenaming(row)}
                    onRemove={() => remove.mutate(row.path)}
                    removing={remove.isPending && remove.variables === row.path}
                  />
                ),
                header: t('rootFolders.column.actions'),
                id: 'actions',
                mobilePriority: 'primary',
                role: 'actions',
              },
            ] satisfies readonly Column<RootFolderRow>[]
          ).filter((column) => canManage || column.id !== 'actions')}
          rowKey={(row) => row.path}
          rows={folders}
        />
      )}
      <WriteState
        error={remove.error}
        about={remove.variables}
        failedTitle={t('rootFolders.remove.failed')}
        floating
        isPending={remove.isPending}
        onDismiss={() => remove.reset()}
        outcome={
          remove.data === undefined ? null : (
            <p>{t('rootFolders.removed', { path: remove.data })}</p>
          )
        }
        subject={t('rootFolders.remove.subject')}
      />
      {renaming === null ? null : (
        <RenameFolder folder={renaming} key={renaming.path} onDone={() => setRenaming(null)} />
      )}
    </>
  )
}

/**
 * A folder row's actions: renaming is the everyday change and stays
 * visible; forgetting sits in the overflow and still asks by name.
 */
function FolderActions({
  folder,
  onRemove,
  onRename,
  removing,
}: Readonly<{
  folder: RootFolderRow
  onRemove: () => void
  onRename: () => void
  removing: boolean
}>) {
  const t = useTranslate()
  const [asking, setAsking] = useState(false)
  const subject = rootFolderLabel(t, folder)
  return (
    <RowActions
      more={{
        actions: [
          {
            icon: 'remove',
            id: 'remove',
            isDisabled: removing,
            label: t('rootFolders.remove'),
            onAction: () => setAsking(true),
            tone: 'critical',
          },
        ],
        label: t('row.more.label', { subject }),
        tooltip: t('row.more'),
      }}
      primary={{
        accessibleLabel: t('rootFolders.rename.label', { folder: subject }),
        icon: 'edit',
        id: 'rename',
        label: t('rootFolders.rename'),
        onAction: onRename,
      }}
    >
      <ConfirmAction
        confirmLabel={t('rootFolders.remove.confirm')}
        isOpen={asking}
        isPending={removing}
        onConfirm={onRemove}
        onOpenChange={setAsking}
        question={t('rootFolders.remove.question', { folder: subject })}
        tone="critical"
      />
    </RowActions>
  )
}

/** Relabel one folder. The path is shown, not editable: it is the folder. */
function RenameFolder({ folder, onDone }: Readonly<{ folder: RootFolderRow; onDone: () => void }>) {
  const t = useTranslate()
  const rename = useRenameRootFolder()
  const [name, setName] = useState(folder.name ?? '')
  return (
    <ModalDialog
      description={t('rootFolders.rename.description')}
      isOpen
      onOpenChange={(open) => {
        if (!open) onDone()
      }}
      title={t('rootFolders.rename.label', { folder: rootFolderLabel(t, folder) })}
    >
      <form
        className="grid gap-4"
        onSubmit={(event) => {
          event.preventDefault()
          // The field stays focusable while a rename is out; Enter
          // again must not send a second one.
          if (rename.isPending) return
          const label = name.trim()
          rename.mutate(
            { name: label === '' ? null : label, path: folder.path },
            { onSuccess: () => onDone() },
          )
        }}
      >
        <TextField isReadOnly label={t('rootFolders.path')} value={folder.path} />
        <TextField
          description={t('rootFolders.name.hint')}
          isReadOnly={rename.isPending}
          label={t('rootFolders.name')}
          onChange={setName}
          value={name}
        />
        <ModalFooter
          status={
            <WriteState
              error={rename.error}
              failedTitle={t('rootFolders.rename.failed')}
              isPending={rename.isPending}
              onDismiss={() => rename.reset()}
              subject={t('rootFolders.rename.subject')}
            />
          }
        >
          <Button isPending={rename.isPending} type="submit" variant="primary">
            {t('rootFolders.rename.save')}
          </Button>
          <Button isDisabled={rename.isPending} onPress={onDone} variant="ghost">
            {t('action.cancel')}
          </Button>
        </ModalFooter>
      </form>
    </ModalDialog>
  )
}
