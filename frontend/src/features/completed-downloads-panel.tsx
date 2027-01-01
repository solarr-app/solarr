import { useQuery } from '@tanstack/react-query'

import {
  completedDownloadsQuery,
  useUpdateCompletedDownloads,
  type CompletedDownloads,
} from '../api/completed-downloads'
import { useTranslate } from '../i18n/i18n-context'
import { usePermission } from '../shell/permissions'
import { Button, Checkbox } from '../ui'
import { ReadState } from './read-state'
import { useSavedDraft } from './saved-draft'
import { Facts, Row } from './settings-form'
import { SettingsSplitSection } from './settings-layout'
import { WriteState } from './write-state'

/**
 * Completed download handling (ADR-0071), beside the download clients it
 * acts on, as upstream keeps *Remove Completed* on each download client. Off
 * by default: an imported download then stays in its client.
 */
export function CompletedDownloadsPanel() {
  const t = useTranslate()
  const query = useQuery(completedDownloadsQuery())
  return (
    <SettingsSplitSection
      description={t('completedDownloads.description')}
      title={t('completedDownloads.title')}
    >
      <ReadState
        data={query.data}
        error={query.error}
        isPending={query.isPending}
        onRetry={() => void query.refetch()}
        subject={t('completedDownloads.pending')}
      >
        {(settings) => <CompletedForm settings={settings} />}
      </ReadState>
    </SettingsSplitSection>
  )
}

function CompletedForm({ settings }: Readonly<{ settings: CompletedDownloads }>) {
  const t = useTranslate()
  const save = useUpdateCompletedDownloads()
  const canManage = usePermission('settings.manage')
  const [remove, setRemove] = useSavedDraft(settings.remove)
  const changed = remove !== settings.remove

  if (!canManage) {
    return (
      <Facts>
        <Row
          label={t('completedDownloads.remove')}
          value={settings.remove ? t('settings.on') : t('settings.off')}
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
        save.mutate({ remove })
      }}
    >
      <Checkbox
        isDisabled={save.isPending}
        isSelected={remove}
        label={t('completedDownloads.remove')}
        onChange={setRemove}
      />
      <WriteState
        error={save.error}
        failedTitle={t('completedDownloads.save.failed')}
        errorInPlace
        floating
        isPending={save.isPending}
        onDismiss={() => save.reset()}
        outcome={save.isSuccess ? t('completedDownloads.saved') : null}
        subject={t('completedDownloads.save.subject')}
      />
      <div className="flex">
        <Button isDisabled={!changed} isPending={save.isPending} type="submit" variant="primary">
          {t('completedDownloads.save')}
        </Button>
      </div>
    </form>
  )
}
