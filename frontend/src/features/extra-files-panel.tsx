import { useQuery } from '@tanstack/react-query'

import { extraFilesQuery, useUpdateExtraFiles, type ExtraFiles } from '../api/extra-files'
import { useTranslate } from '../i18n/i18n-context'
import { usePermission } from '../shell/permissions'
import { Button, Checkbox, TextField } from '../ui'
import { ReadState } from './read-state'
import { useSavedDraft } from './saved-draft'
import { Facts, Row } from './settings-form'
import { SettingsSplitSection } from './settings-layout'
import { WriteState } from './write-state'

/**
 * Subtitle files an import brings along (ADR-0069), on Media management as
 * upstream keeps *Import Extra Files* under Importing. Off by default, as
 * upstream: an import then places only the video.
 */
export function ExtraFilesPanel() {
  const t = useTranslate()
  const query = useQuery(extraFilesQuery())
  return (
    <SettingsSplitSection description={t('extraFiles.description')} title={t('extraFiles.title')}>
      <ReadState
        data={query.data}
        error={query.error}
        isPending={query.isPending}
        onRetry={() => void query.refetch()}
        subject={t('extraFiles.pending')}
      >
        {(settings) => <ExtraFilesForm settings={settings} />}
      </ReadState>
    </SettingsSplitSection>
  )
}

function ExtraFilesForm({ settings }: Readonly<{ settings: ExtraFiles }>) {
  const t = useTranslate()
  const save = useUpdateExtraFiles()
  const canManage = usePermission('settings.manage')
  const [importExtraFiles, setImportExtraFiles] = useSavedDraft(settings.importExtraFiles)
  const [extensions, setExtensions] = useSavedDraft(settings.extensions)
  const changed =
    importExtraFiles !== settings.importExtraFiles || extensions !== settings.extensions

  if (!canManage) {
    return (
      <Facts>
        <Row
          label={t('extraFiles.import')}
          value={settings.importExtraFiles ? t('settings.on') : t('settings.off')}
        />
        <Row label={t('extraFiles.extensions')} value={settings.extensions} />
      </Facts>
    )
  }

  return (
    <form
      className="grid max-w-md gap-4"
      onSubmit={(event) => {
        event.preventDefault()
        // The field stays focusable while a save is out; Enter again
        // must not send a second one.
        if (save.isPending || !changed) return
        save.mutate(
          { extensions, importExtraFiles },
          // The host trims and de-duplicates; show what it kept.
          { onSuccess: (saved) => setExtensions(saved.extensions) },
        )
      }}
    >
      <Checkbox
        isDisabled={save.isPending}
        isSelected={importExtraFiles}
        label={t('extraFiles.import')}
        onChange={setImportExtraFiles}
      />
      <TextField
        description={t('extraFiles.extensions.description')}
        isReadOnly={save.isPending}
        label={t('extraFiles.extensions')}
        onChange={setExtensions}
        value={extensions}
      />
      <WriteState
        error={save.error}
        failedTitle={t('extraFiles.save.failed')}
        errorInPlace
        floating
        isPending={save.isPending}
        onDismiss={() => save.reset()}
        outcome={save.isSuccess ? t('extraFiles.saved') : null}
        subject={t('extraFiles.save.subject')}
      />
      <div className="flex">
        <Button isDisabled={!changed} isPending={save.isPending} type="submit" variant="primary">
          {t('extraFiles.save')}
        </Button>
      </div>
    </form>
  )
}
