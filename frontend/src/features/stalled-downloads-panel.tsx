import { useQuery } from '@tanstack/react-query'

import {
  STALLED_TIMEOUT_MINUTES,
  stalledDownloadsQuery,
  useUpdateStalledDownloads,
  type StalledDownloads,
} from '../api/stalled-downloads'
import { useTranslate } from '../i18n/i18n-context'
import { usePermission } from '../shell/permissions'
import { Button, Checkbox, TextField } from '../ui'
import { ReadState } from './read-state'
import { useSavedDraft } from './saved-draft'
import { Facts, parsedWithin, rangeError, Row } from './settings-form'
import { SettingsSplitSection } from './settings-layout'
import { WriteState } from './write-state'

/**
 * Stalled download handling (ADR-0064), beside the download clients it
 * watches, as upstream keeps download handling on its Download Clients page.
 * Off by default: a stall is then only marked in Downloads.
 */
export function StalledDownloadsPanel() {
  const t = useTranslate()
  const query = useQuery(stalledDownloadsQuery())
  return (
    <SettingsSplitSection
      description={t('stalledDownloads.description')}
      title={t('stalledDownloads.title')}
    >
      <ReadState
        data={query.data}
        error={query.error}
        isPending={query.isPending}
        onRetry={() => void query.refetch()}
        subject={t('stalledDownloads.pending')}
      >
        {(settings) => <StalledForm settings={settings} />}
      </ReadState>
    </SettingsSplitSection>
  )
}

function StalledForm({ settings }: Readonly<{ settings: StalledDownloads }>) {
  const t = useTranslate()
  const save = useUpdateStalledDownloads()
  const canManage = usePermission('settings.manage')
  const [enabled, setEnabled] = useSavedDraft(settings.enabled)
  const [timeoutText, setTimeoutText] = useSavedDraft(String(settings.timeoutMinutes))
  const timeoutMinutes = parsedWithin(timeoutText, STALLED_TIMEOUT_MINUTES)
  const changed = enabled !== settings.enabled || timeoutMinutes !== settings.timeoutMinutes
  const timeoutError =
    timeoutMinutes === undefined ? rangeError(t, STALLED_TIMEOUT_MINUTES) : undefined

  if (!canManage) {
    return (
      <Facts>
        <Row
          label={t('stalledDownloads.enabled')}
          value={settings.enabled ? t('settings.on') : t('settings.off')}
        />
        <Row
          label={t('stalledDownloads.timeout')}
          value={t('stalledDownloads.timeoutValue', {
            minutes: String(settings.timeoutMinutes),
          })}
        />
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
        if (save.isPending || !changed || timeoutMinutes === undefined) return
        save.mutate({ enabled, timeoutMinutes })
      }}
    >
      <Checkbox
        isDisabled={save.isPending}
        isSelected={enabled}
        label={t('stalledDownloads.enabled')}
        onChange={setEnabled}
      />
      <TextField
        description={t('stalledDownloads.timeout.description')}
        errorMessage={timeoutError}
        inputMode="numeric"
        isInvalid={timeoutError !== undefined}
        isReadOnly={save.isPending}
        label={t('stalledDownloads.timeout')}
        onChange={setTimeoutText}
        value={timeoutText}
      />
      <WriteState
        error={save.error}
        failedTitle={t('stalledDownloads.save.failed')}
        errorInPlace
        floating
        isPending={save.isPending}
        onDismiss={() => save.reset()}
        outcome={save.isSuccess ? t('stalledDownloads.saved') : null}
        subject={t('stalledDownloads.save.subject')}
      />
      <div className="flex">
        <Button
          isDisabled={!changed || timeoutError !== undefined}
          isPending={save.isPending}
          type="submit"
          variant="primary"
        >
          {t('stalledDownloads.save')}
        </Button>
      </div>
    </form>
  )
}
