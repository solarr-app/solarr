import { useQuery } from '@tanstack/react-query'

import {
  mediaAnalysisQuery,
  useUpdateMediaAnalysis,
  type MediaAnalysis,
} from '../api/media-analysis'
import { useTranslate } from '../i18n/i18n-context'
import { usePermission } from '../shell/permissions'
import { Button, Checkbox } from '../ui'
import { ReadState } from './read-state'
import { useSavedDraft } from './saved-draft'
import { Facts, Row } from './settings-form'
import { SettingsSplitSection } from './settings-layout'
import { WriteState } from './write-state'

/**
 * Whether managed files are read with ffprobe (ADR-0070), on Media management
 * as upstream keeps *Analyse video files*. On by default, as upstream; the
 * panel also says which ffprobe the host found, since without one nothing is
 * read whatever the setting says.
 */
export function MediaAnalysisPanel() {
  const t = useTranslate()
  const query = useQuery(mediaAnalysisQuery())
  return (
    <SettingsSplitSection
      description={t('mediaAnalysis.description')}
      title={t('mediaAnalysis.title')}
    >
      <ReadState
        data={query.data}
        error={query.error}
        isPending={query.isPending}
        onRetry={() => void query.refetch()}
        subject={t('mediaAnalysis.pending')}
      >
        {(settings) => <MediaAnalysisForm settings={settings} />}
      </ReadState>
    </SettingsSplitSection>
  )
}

function MediaAnalysisForm({ settings }: Readonly<{ settings: MediaAnalysis }>) {
  const t = useTranslate()
  const save = useUpdateMediaAnalysis()
  const canManage = usePermission('settings.manage')
  const [enabled, setEnabled] = useSavedDraft(settings.enabled)
  const changed = enabled !== settings.enabled
  const found =
    settings.ffprobe === null
      ? t('mediaAnalysis.ffprobe.missing')
      : t('mediaAnalysis.ffprobe.found', { path: settings.ffprobe })

  if (!canManage) {
    return (
      <Facts>
        <Row
          label={t('mediaAnalysis.enabled')}
          value={settings.enabled ? t('settings.on') : t('settings.off')}
        />
        <Row label={t('mediaAnalysis.ffprobe')} value={found} />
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
        label={t('mediaAnalysis.enabled')}
        onChange={setEnabled}
      />
      <p className="text-sm text-fg-muted">{found}</p>
      <WriteState
        error={save.error}
        failedTitle={t('mediaAnalysis.save.failed')}
        errorInPlace
        floating
        isPending={save.isPending}
        onDismiss={() => save.reset()}
        outcome={save.isSuccess ? t('mediaAnalysis.saved') : null}
        subject={t('mediaAnalysis.save.subject')}
      />
      <div className="flex">
        <Button isDisabled={!changed} isPending={save.isPending} type="submit" variant="primary">
          {t('mediaAnalysis.save')}
        </Button>
      </div>
    </form>
  )
}
