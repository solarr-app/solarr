import { useQuery } from '@tanstack/react-query'
import { useRef, useState } from 'react'

import { codedRefusal, explainedRefusal } from '../api/host-error'
import { useRemoveTag, useSaveTag } from '../api/mutations'
import { tagsQuery } from '../api/queries'
import type { TagRow } from '../api/reads'
import { useTranslate, type Translate } from '../i18n/i18n-context'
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
import { ReadState } from './read-state'
import { SettingsListSection } from './settings-layout'
import { WriteState } from './write-state'

export function TagsPage() {
  const t = useTranslate()
  const query = useQuery(tagsQuery())
  const [editing, setEditing] = useState<TagRow | null | undefined>(undefined)
  const canManage = usePermission('settings.manage')
  // Deleting a tag takes its row and the focused ⋮ with it.
  const region = useRef<HTMLDivElement>(null)
  const held = useHeldRowFocus(region)

  return (
    <div className="contents" ref={region} {...held}>
      <SettingsListSection
        actions={
          canManage ? (
            <Button onPress={() => setEditing(null)} variant="primary">
              {t('tags.add')}
            </Button>
          ) : undefined
        }
        description={t('tags.description')}
        title={t('tags.title')}
        titleHidden
      >
        <ReadState
          data={query.data}
          error={query.error}
          isPending={query.isPending}
          onRetry={() => void query.refetch()}
          subject={t('tags.pending')}
        >
          {(tags) =>
            tags.length === 0 ? (
              <EmptyState description={t('tags.empty.description')} title={t('tags.empty')} />
            ) : (
              <DataTable
                caption={t('tags.caption')}
                columns={columns(t, setEditing, tagNames(t, tags)).filter(
                  (column) => canManage || column.id !== 'actions',
                )}
                data-testid="tags"
                rowKey={(tag) => String(tag.id)}
                rows={tags}
              />
            )
          }
        </ReadState>
        {editing === undefined ? null : (
          <TagEditor
            key={editing?.id ?? 'new'}
            name={editing === null ? '' : tagNames(t, query.data ?? [])(editing)}
            onDone={() => setEditing(undefined)}
            tag={editing}
          />
        )}
      </SettingsListSection>
    </div>
  )
}

/**
 * How controls name a tag: by its label, which the host keeps unique.
 * Should two loaded tags still share one, the number the page already holds
 * tells them apart.
 */
function tagNames(t: Translate, tags: readonly TagRow[]): (tag: TagRow) => string {
  const counts = new Map<string, number>()
  for (const tag of tags) {
    const folded = tag.label.toLocaleLowerCase()
    counts.set(folded, (counts.get(folded) ?? 0) + 1)
  }
  return (tag) =>
    (counts.get(tag.label.toLocaleLowerCase()) ?? 0) > 1
      ? t('tags.duplicate', { label: tag.label, number: tag.id })
      : tag.label
}

function columns(
  t: Translate,
  edit: (tag: TagRow) => void,
  nameOf: (tag: TagRow) => string,
): readonly Column<TagRow>[] {
  return [
    {
      cell: (tag) => <span>{nameOf(tag)}</span>,
      header: t('tags.column.label'),
      id: 'label',
      mobilePriority: 'primary',
    },
    {
      cell: (tag) => <TagActions name={nameOf(tag)} onEdit={() => edit(tag)} tag={tag} />,
      header: t('tags.column.actions'),
      id: 'actions',
      mobilePriority: 'primary',
      role: 'actions',
    },
  ]
}

function TagEditor({
  name,
  onDone,
  tag,
}: Readonly<{ name: string; onDone: () => void; tag: TagRow | null }>) {
  const t = useTranslate()
  const save = useSaveTag()
  const [label, setLabel] = useState(tag?.label ?? '')
  return (
    <ModalDialog
      description={tag === null ? undefined : t('tags.editor.description')}
      isOpen
      onOpenChange={(open) => {
        if (!open) onDone()
      }}
      title={tag === null ? t('tags.editor.new') : t('tags.editor.existing', { label: name })}
    >
      <form
        className="grid gap-4"
        onSubmit={(event) => {
          event.preventDefault()
          // The field stays focusable while a save is out; Enter
          // again must not send a second one.
          if (save.isPending || label.trim() === '') return
          save.mutate(
            { ...(tag === null ? {} : { id: tag.id }), label },
            { onSuccess: () => onDone() },
          )
        }}
      >
        <TextField
          isReadOnly={save.isPending}
          label={t('tags.label')}
          onChange={setLabel}
          value={label}
        />
        <ModalFooter
          status={
            <WriteState
              // The one conflict a save can meet is a label another tag holds.
              error={explainedRefusal(save.error, t('tags.save.taken'))}
              failedTitle={t('tags.save.failed')}
              isPending={save.isPending}
              onDismiss={() => save.reset()}
              subject={t('tags.save.subject')}
            />
          }
        >
          <Button
            isDisabled={label.trim() === ''}
            isPending={save.isPending}
            type="submit"
            variant="primary"
          >
            {t('tags.save')}
          </Button>
          <Button isDisabled={save.isPending} onPress={onDone} variant="ghost">
            {t('action.cancel')}
          </Button>
        </ModalFooter>
      </form>
    </ModalDialog>
  )
}

/**
 * A tag row's actions: renaming is the everyday change and stays
 * visible; deleting sits in the overflow and still asks by name.
 */
function TagActions({
  name,
  onEdit,
  tag,
}: Readonly<{ name: string; onEdit: () => void; tag: TagRow }>) {
  const t = useTranslate()
  const remove = useRemoveTag()
  const [asking, setAsking] = useState(false)
  return (
    <div className="grid gap-2">
      <RowActions
        more={{
          actions: [
            {
              icon: 'remove',
              id: 'remove',
              isDisabled: remove.isPending,
              label: t('tags.remove'),
              onAction: () => setAsking(true),
              tone: 'critical',
            },
          ],
          label: t('row.more.label', { subject: name }),
          tooltip: t('row.more'),
        }}
        primary={{
          accessibleLabel: t('tags.edit.label', { label: name }),
          icon: 'edit',
          id: 'edit',
          label: t('tags.edit'),
          onAction: onEdit,
        }}
      />
      <ConfirmAction
        confirmLabel={t('tags.remove.confirm')}
        isOpen={asking}
        isPending={remove.isPending}
        onConfirm={() => remove.mutate(tag.id)}
        onOpenChange={setAsking}
        question={t('tags.remove.question', { label: name })}
        tone="critical"
      />
      <WriteState
        // The host refuses a tag still in use, counting what uses it; the page
        // says those counts and what to do.
        error={referencedRefusal(t, remove.error)}
        about={name}
        failedTitle={t('tags.remove.failed')}
        floating
        isPending={remove.isPending}
        onDismiss={() => remove.reset()}
        subject={t('tags.remove.subject')}
      />
    </div>
  )
}

/**
 * A tag-in-use refusal said with the host's counts, naming only what holds
 * the tag; any other failure passes through in the host's words. Counts that
 * are missing, not numbers, or both zero say nothing usable, so the host's own
 * sentence stands (or, without one, the generic failure).
 */
function referencedRefusal(t: Translate, error: Error | null): Error | null {
  const detail = codedRefusal(error, 'tag_referenced')
  if (detail === null) return error
  const titles = detail['titles']
  const indexers = detail['indexers']
  if (!isCount(titles) || !isCount(indexers) || titles + indexers === 0) return error
  if (indexers === 0) return new Error(t('tags.remove.referenced.titles', { titles }))
  if (titles === 0) return new Error(t('tags.remove.referenced.indexers', { indexers }))
  return new Error(t('tags.remove.referenced', { indexers, titles }))
}

function isCount(value: unknown): value is number {
  return typeof value === 'number' && Number.isFinite(value) && value >= 0
}
