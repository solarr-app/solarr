import { useQuery } from '@tanstack/react-query'

import {
  SEASON_PACK_THRESHOLD,
  seasonPacksQuery,
  useUpdateSeasonPacks,
  type SeasonPacks,
} from '../api/season-packs'
import { useTranslate } from '../i18n/i18n-context'
import { usePermission } from '../shell/permissions'
import { Button, RadioGroup, TextField } from '../ui'
import { ReadState } from './read-state'
import { useSavedDraft } from './saved-draft'
import { Facts, parsedWithin, rangeError, Row } from './settings-form'
import { SettingsSplitSection } from './settings-layout'
import { WriteState } from './write-state'

/** The season length the percentage is explained with. */
const EXAMPLE_EPISODES = 10

const modes: readonly SeasonPacks['upgrade'][] = ['all', 'threshold', 'any']

/**
 * When a season pack is grabbed although some episodes are already good enough
 * (ADR-0085), on Media management as upstream keeps *Season Pack Upgrades*.
 */
export function SeasonPacksPanel() {
  const t = useTranslate()
  const query = useQuery(seasonPacksQuery())
  return (
    <SettingsSplitSection description={t('seasonPacks.description')} title={t('seasonPacks.title')}>
      <ReadState
        data={query.data}
        error={query.error}
        isPending={query.isPending}
        onRetry={() => void query.refetch()}
        subject={t('seasonPacks.pending')}
      >
        {(settings) => <SeasonPacksForm settings={settings} />}
      </ReadState>
    </SettingsSplitSection>
  )
}

function SeasonPacksForm({ settings }: Readonly<{ settings: SeasonPacks }>) {
  const t = useTranslate()
  const save = useUpdateSeasonPacks()
  const canManage = usePermission('settings.manage')
  const [upgrade, setUpgrade] = useSavedDraft(settings.upgrade)
  const [thresholdText, setThresholdText] = useSavedDraft(String(settings.threshold))
  // Only a share asks for a percentage; the others keep the saved one.
  const threshold =
    upgrade === 'threshold'
      ? parsedWithin(thresholdText, SEASON_PACK_THRESHOLD)
      : settings.threshold
  const changed = upgrade !== settings.upgrade || threshold !== settings.threshold
  const thresholdError = threshold === undefined ? rangeError(t, SEASON_PACK_THRESHOLD) : undefined

  // Rounded up, as the host compares it: 71% of ten episodes takes eight.
  const needed =
    threshold === undefined ? undefined : Math.ceil((threshold * EXAMPLE_EPISODES) / 100)

  if (!canManage) {
    return (
      <Facts>
        <Row
          label={t('seasonPacks.upgrade')}
          value={t(`seasonPacks.upgrade.${settings.upgrade}`)}
        />
        {settings.upgrade === 'threshold' ? (
          <Row
            label={t('seasonPacks.threshold')}
            value={t('seasonPacks.threshold.value', { percent: String(settings.threshold) })}
          />
        ) : null}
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
        if (save.isPending || !changed || threshold === undefined) return
        save.mutate({ threshold, upgrade })
      }}
    >
      <div className="grid gap-1.5">
        <RadioGroup
          isPending={save.isPending}
          label={t('seasonPacks.upgrade')}
          onChange={setUpgrade}
          options={modes.map((mode) => ({ label: t(`seasonPacks.upgrade.${mode}`), value: mode }))}
          value={upgrade}
        />
        <p aria-live="polite" className="text-body-sm text-fg-muted">
          {t(`seasonPacks.upgrade.${upgrade}.description`)}
        </p>
      </div>
      {upgrade === 'threshold' ? (
        <TextField
          description={
            needed === undefined
              ? undefined
              : t('seasonPacks.threshold.description', {
                  needed: String(needed),
                  spare: String(EXAMPLE_EPISODES - needed),
                })
          }
          errorMessage={thresholdError}
          inputMode="numeric"
          isInvalid={thresholdError !== undefined}
          isReadOnly={save.isPending}
          label={t('seasonPacks.threshold')}
          onChange={setThresholdText}
          value={thresholdText}
        />
      ) : null}
      <WriteState
        error={save.error}
        failedTitle={t('seasonPacks.save.failed')}
        errorInPlace
        floating
        isPending={save.isPending}
        onDismiss={() => save.reset()}
        outcome={save.isSuccess ? t('seasonPacks.saved') : null}
        subject={t('seasonPacks.save.subject')}
      />
      <div className="flex">
        <Button
          isDisabled={!changed || thresholdError !== undefined}
          isPending={save.isPending}
          type="submit"
          variant="primary"
        >
          {t('seasonPacks.save')}
        </Button>
      </div>
    </form>
  )
}
