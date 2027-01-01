import { useQuery } from '@tanstack/react-query'

import { unmonitorDeletedQuery, useUpdateUnmonitorDeleted } from '../api/unmonitor-deleted'
import { useTranslate } from '../i18n/i18n-context'
import { usePermission } from '../shell/permissions'
import { Button, Checkbox } from '../ui'
import { ReadState } from './read-state'
import { useSavedDraft } from './saved-draft'
import { Facts, Row } from './settings-form'
import { SettingsSplitSection } from './settings-layout'
import { WriteState } from './write-state'

/**
 * Unmonitor deleted items (ADR-0078), on Media management as upstream keeps
 * *Unmonitor Deleted Episodes* and *Unmonitor Deleted Movies* under File
 * Management. Off by default, as upstream.
 */
export function UnmonitorDeletedPanel() {
  const t = useTranslate()
  const query = useQuery(unmonitorDeletedQuery())
  return (
    <SettingsSplitSection
      description={t('unmonitorDeleted.description')}
      title={t('unmonitorDeleted.title')}
    >
      <ReadState
        data={query.data}
        error={query.error}
        isPending={query.isPending}
        onRetry={() => void query.refetch()}
        subject={t('unmonitorDeleted.pending')}
      >
        {(enabled) => <UnmonitorDeletedForm enabled={enabled} />}
      </ReadState>
    </SettingsSplitSection>
  )
}

function UnmonitorDeletedForm({ enabled: saved }: Readonly<{ enabled: boolean }>) {
  const t = useTranslate()
  const save = useUpdateUnmonitorDeleted()
  const canManage = usePermission('settings.manage')
  const [enabled, setEnabled] = useSavedDraft(saved)
  const changed = enabled !== saved

  if (!canManage) {
    return (
      <Facts>
        <Row
          label={t('unmonitorDeleted.enabled')}
          value={saved ? t('settings.on') : t('settings.off')}
        />
      </Facts>
    )
  }

  return (
    <form
      className="grid max-w-md gap-4"
      onSubmit={(event) => {
        event.preventDefault()
        if (save.isPending || !changed) return
        save.mutate(enabled)
      }}
    >
      <Checkbox
        isDisabled={save.isPending}
        isSelected={enabled}
        label={t('unmonitorDeleted.enabled')}
        onChange={setEnabled}
      />
      <WriteState
        error={save.error}
        failedTitle={t('unmonitorDeleted.save.failed')}
        errorInPlace
        floating
        isPending={save.isPending}
        onDismiss={() => save.reset()}
        outcome={save.isSuccess ? t('unmonitorDeleted.saved') : null}
        subject={t('unmonitorDeleted.save.subject')}
      />
      <div className="flex">
        <Button isDisabled={!changed} isPending={save.isPending} type="submit" variant="primary">
          {t('unmonitorDeleted.save')}
        </Button>
      </div>
    </form>
  )
}
