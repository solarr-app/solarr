import { useQuery } from '@tanstack/react-query'

import { sceneNumberingQuery, useUpdateSceneNumbering } from '../api/scene-numbering'
import { useTranslate } from '../i18n/i18n-context'
import { usePermission } from '../shell/permissions'
import { Button, Checkbox } from '../ui'
import { ReadState } from './read-state'
import { useSavedDraft } from './saved-draft'
import { Facts, Row } from './settings-form'
import { SettingsSplitSection } from './settings-layout'
import { WriteState } from './write-state'

/**
 * Automatic scene numbering from TheXEM (ADR-0080), on Metadata
 * sources beside the TV metadata providers. On by default, as upstream.
 */
export function SceneNumberingPanel() {
  const t = useTranslate()
  const query = useQuery(sceneNumberingQuery())
  return (
    <SettingsSplitSection
      description={t('sceneNumbering.description')}
      title={t('sceneNumbering.title')}
    >
      <ReadState
        data={query.data}
        error={query.error}
        isPending={query.isPending}
        onRetry={() => void query.refetch()}
        subject={t('sceneNumbering.pending')}
      >
        {(enabled) => <SceneNumberingForm enabled={enabled} />}
      </ReadState>
    </SettingsSplitSection>
  )
}

function SceneNumberingForm({ enabled: saved }: Readonly<{ enabled: boolean }>) {
  const t = useTranslate()
  const save = useUpdateSceneNumbering()
  const canManage = usePermission('settings.manage')
  const [enabled, setEnabled] = useSavedDraft(saved)
  const changed = enabled !== saved

  if (!canManage) {
    return (
      <Facts>
        <Row
          label={t('sceneNumbering.enabled')}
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
        label={t('sceneNumbering.enabled')}
        onChange={setEnabled}
      />
      <WriteState
        error={save.error}
        failedTitle={t('sceneNumbering.save.failed')}
        errorInPlace
        floating
        isPending={save.isPending}
        onDismiss={() => save.reset()}
        outcome={save.isSuccess ? t('sceneNumbering.saved') : null}
        subject={t('sceneNumbering.save.subject')}
      />
      <div className="flex">
        <Button isDisabled={!changed} isPending={save.isPending} type="submit" variant="primary">
          {t('sceneNumbering.save')}
        </Button>
      </div>
    </form>
  )
}
