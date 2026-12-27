import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'

import { qualityProfilesQuery } from '../api/queries'
import type { LibraryRow } from '../api/reads'
import { useBulkEdit, useBulkRemoveTargets, type BulkEditInput } from '../api/mutations'
import { WriteState } from './write-state'
import { useTranslate } from '../i18n/i18n-context'
import {
  Button,
  Checkbox,
  ConfirmAction,
  ModalDialog,
  ModalFooter,
  Select,
  SelectionToolbar,
  type SelectOption,
} from '../ui'

/**
 * One editorial decision applied to the titles a person picked.
 *
 * The review step is the point: a bulk edit is the one place in this UI where a
 * mistaken click changes forty things, so the exact list that will change is
 * shown — by name, not as a count — before anything is sent. The host applies
 * what it can and reports each target's own outcome, so a stale row in the
 * selection is named afterwards instead of silently failing the whole edit.
 *
 * "Leave it alone" is a real choice for both edits, and the default one: an
 * unsaid field is not sent, which is what lets a person change monitoring
 * across a selection without also rewriting profiles they never looked at.
 */
export type BulkEditPanelProps = {
  selection: readonly LibraryRow[]
  onClear: () => void
  onRemoved: (targets: readonly string[]) => void
}

type Monitoring = 'unchanged' | 'on' | 'off'
/** `default` clears the assignment; the host reads that as "inherit". */
type ProfileChoice = 'unchanged' | 'default' | (string & {})

export function BulkEditPanel({ onClear, onRemoved, selection }: BulkEditPanelProps) {
  const t = useTranslate()
  const profiles = useQuery(qualityProfilesQuery())
  const edit = useBulkEdit()
  const removal = useBulkRemoveTargets()
  const [monitoring, setMonitoring] = useState<Monitoring>('unchanged')
  const [profile, setProfile] = useState<ProfileChoice>('unchanged')
  const [reviewing, setReviewing] = useState(false)
  const [editing, setEditing] = useState(false)
  const [deleteFiles, setDeleteFiles] = useState(false)

  const change = input(selection, monitoring, profile)
  const states = change === null ? 0 : 1
  // The panel outlives the selection whenever it still has something to report.
  // An edit the host applied to everything clears what was selected, and going
  // away on that would destroy the per-target receipt at the moment it became
  // readable — leaving a wholly successful bulk edit saying nothing at all,
  // which is the silent apply the outcomes exist to prevent. So the selection
  // and the report are dismissed by separate controls, the way the queue's own
  // bulk panel does it.
  return (
    <>
      <SelectionToolbar active={selection.length > 0} label={t('library.selection.title')}>
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
            <p aria-live="polite" className="text-body font-semibold text-accent tabular-nums">
              {t('library.selection.count', { count: selection.length })}
            </p>
            {/* While a selection exists a click on a card or row toggles it,
                which is a mode change the reader has to be told about. */}
            <p className="text-body-sm text-fg-secondary">{t('library.selection.clickHint')}</p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <Button
              isDisabled={edit.isPending || removal.isPending}
              onPress={onClear}
              variant="secondary"
            >
              {t('library.selection.clear')}
            </Button>
            <Button
              isDisabled={edit.isPending || removal.isPending}
              onPress={() => {
                setMonitoring('unchanged')
                setProfile('unchanged')
                setReviewing(false)
                edit.reset()
                setEditing(true)
              }}
              variant="secondary"
            >
              {t('library.selection.title')}
            </Button>
            <ConfirmAction
              confirmLabel={t('library.selection.remove.confirm', { count: selection.length })}
              isPending={removal.isPending}
              label={t('library.selection.remove')}
              onOpenChange={(open) => {
                if (open) setDeleteFiles(false)
              }}
              onConfirm={() =>
                removal.mutate(
                  {
                    deleteFiles,
                    targets: selection.map((row) => ({ target: row.target, title: row.title })),
                  },
                  {
                    onSuccess: (result) =>
                      onRemoved(
                        result.outcomes
                          .filter((outcome) => outcome.removed)
                          .map((outcome) => outcome.target),
                      ),
                  },
                )
              }
              question={t('library.selection.remove.question', { count: selection.length })}
              tone="critical"
            >
              <div className="grid gap-3">
                <p className="text-body text-fg">{t('library.selection.remove.consequence')}</p>
                <ul className="grid list-none gap-0.5 p-0 text-body-sm text-fg-secondary">
                  {selection.map((row) => (
                    <li key={row.target}>{row.title}</li>
                  ))}
                </ul>
                <Checkbox
                  isSelected={deleteFiles}
                  label={t('library.selection.remove.deleteFiles')}
                  onChange={setDeleteFiles}
                />
                <p
                  aria-hidden={!deleteFiles}
                  className={['text-body-sm text-status-attention', deleteFiles ? '' : 'invisible']
                    .join(' ')
                    .trimEnd()}
                >
                  {t('library.selection.remove.warning')}
                </p>
              </div>
            </ConfirmAction>
          </div>
        </div>
      </SelectionToolbar>
      <ModalDialog
        isOpen={editing}
        onOpenChange={(open) => {
          if (!open && edit.isPending) return
          setEditing(open)
          if (!open) setReviewing(false)
        }}
        title={t('library.selection.title')}
      >
        {reviewing ? (
          <div className="grid gap-3">
            <p className="text-body text-fg">{t('library.selection.preview.title')}</p>
            <ul className="grid list-none gap-0.5 p-0 text-body-sm text-fg-secondary">
              {selection.map((row) => (
                <li key={row.target}>{row.title}</li>
              ))}
            </ul>
            <ModalFooter
              status={
                <WriteState
                  error={edit.error}
                  failedTitle={t('library.selection.failed')}
                  isPending={edit.isPending}
                  onDismiss={() => edit.reset()}
                  subject={t('library.selection.applying')}
                />
              }
            >
              <Button
                isDisabled={change === null}
                isPending={edit.isPending}
                onPress={() => {
                  if (change !== null) {
                    edit.mutate(change, {
                      onSuccess: (result) => {
                        setEditing(false)
                        setReviewing(false)
                        if (result.failed === 0) onClear()
                      },
                    })
                  }
                }}
                variant="primary"
              >
                {t('library.selection.apply', { count: selection.length })}
              </Button>
              <Button
                isDisabled={edit.isPending}
                onPress={() => setReviewing(false)}
                variant="ghost"
              >
                {t('library.selection.cancel')}
              </Button>
            </ModalFooter>
          </div>
        ) : (
          <div className="grid gap-3">
            <Select
              label={t('library.selection.monitoring')}
              onChange={setMonitoring}
              options={[
                { id: 'unchanged', label: t('library.selection.monitoring.unchanged') },
                { id: 'on', label: t('library.selection.monitoring.on') },
                { id: 'off', label: t('library.selection.monitoring.off') },
              ]}
              value={monitoring}
            />
            <Select
              label={t('library.selection.profile')}
              onChange={setProfile}
              options={profileOptions(
                t('library.selection.profile.unchanged'),
                t('library.selection.profile.default'),
                profiles.data ?? [],
              )}
              value={profile}
            />
            {states === 0 ? (
              <p className="text-body-sm text-fg-muted">{t('library.selection.preview.nothing')}</p>
            ) : null}
            <ModalFooter>
              <Button
                isDisabled={states === 0}
                onPress={() => setReviewing(true)}
                variant={states === 0 ? 'secondary' : 'primary'}
              >
                {t('library.selection.preview')}
              </Button>
              <Button onPress={() => setEditing(false)} variant="ghost">
                {t('action.cancel')}
              </Button>
            </ModalFooter>
          </div>
        )}
      </ModalDialog>
      <WriteState
        error={editing ? null : edit.error}
        failedTitle={t('library.selection.failed')}
        floating
        isPending={editing ? false : edit.isPending}
        needsReading={(edit.data?.failed ?? 0) > 0}
        onDismiss={() => edit.reset()}
        outcome={
          edit.data === undefined ? null : (
            <div className="grid gap-1">
              <p>
                {t('library.selection.applied', {
                  applied: edit.data.applied,
                  total: edit.data.applied + edit.data.failed,
                })}
              </p>
              {edit.data.outcomes
                .filter((outcome) => !outcome.applied)
                .map((outcome) => (
                  <p className="text-body-sm text-status-critical" key={outcome.target}>
                    {t('library.selection.outcome.failed', {
                      error: outcome.error ?? '',
                      title: outcome.title || t('queue.unknownTitle'),
                    })}
                  </p>
                ))}
            </div>
          )
        }
        subject={t('library.selection.applying')}
      />
      <WriteState
        error={removal.error}
        failedTitle={t('library.selection.remove.failed')}
        floating
        isPending={removal.isPending}
        needsReading={(removal.data?.failed ?? 0) > 0}
        onDismiss={() => removal.reset()}
        outcome={
          removal.data === undefined ? null : (
            <div className="grid gap-1">
              <p>
                {t('library.selection.remove.outcome', {
                  removed: removal.data.removed,
                  total: removal.data.removed + removal.data.failed,
                })}
              </p>
              {removal.data.outcomes
                .filter((outcome) => !outcome.removed)
                .map((outcome) => (
                  <div className="grid gap-0.5" key={outcome.target}>
                    <p className="text-body-sm text-status-critical">
                      {t('library.selection.outcome.failed', {
                        error: outcome.error ?? '',
                        title: outcome.title || t('queue.unknownTitle'),
                      })}
                    </p>
                    {outcome.files
                      .filter((file) => file.status === 'failed')
                      .map((file) => (
                        <p className="text-body-sm text-status-critical" key={file.item}>
                          {t('target.remove.file.failed', {
                            error: file.error ?? '',
                            path: file.path,
                          })}
                        </p>
                      ))}
                  </div>
                ))}
            </div>
          )
        }
        subject={t('library.selection.remove.subject')}
      />
    </>
  )
}

/**
 * The request the two choices describe, or `null` when they describe none.
 *
 * `profile` is omitted when it is unchanged and sent as null when the default
 * is chosen, because the host distinguishes "say nothing" from "clear the
 * assignment" by whether the field arrived at all.
 */
function input(
  selection: readonly LibraryRow[],
  monitoring: Monitoring,
  profile: ProfileChoice,
): BulkEditInput | null {
  if (monitoring === 'unchanged' && profile === 'unchanged') return null
  return {
    targets: selection.map((row) => ({ target: row.target, title: row.title })),
    ...(monitoring === 'unchanged' ? {} : { monitored: monitoring === 'on' }),
    ...(profile === 'unchanged' ? {} : { profile: profile === 'default' ? null : profile }),
  }
}

function profileOptions(
  unchanged: string,
  fallback: string,
  profiles: readonly { key: string; name: string }[],
): SelectOption<ProfileChoice>[] {
  return [
    { id: 'unchanged', label: unchanged },
    { id: 'default', label: fallback },
    ...profiles.map((profile) => ({ id: profile.key, label: profile.name })),
  ]
}
