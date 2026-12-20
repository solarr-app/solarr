import {
  densityPreferences,
  themePreferences,
  type Density,
  type ThemePreference,
} from '../design/appearance'
import { useAppearance } from '../design/appearance-context'
import type { MessageKey } from '../i18n/catalog'
import { useTranslate } from '../i18n/i18n-context'
import { RadioGroup, Select } from '../ui'

const themeLabelKey: Record<ThemePreference, MessageKey> = {
  dark: 'appearance.theme.dark',
  'high-contrast': 'appearance.theme.high-contrast',
  light: 'appearance.theme.light',
  system: 'appearance.theme.system',
}

const densityLabelKey: Record<Density, MessageKey> = {
  comfortable: 'appearance.density.comfortable',
  compact: 'appearance.density.compact',
}

/**
 * Theme and density in one place. "Match system" is the default, so the portal
 * follows the operating system until the operator overrides it, and the
 * override is remembered on this browser.
 */
export function AppearanceControls() {
  const t = useTranslate()
  const { appearance, setDensity, setTheme } = useAppearance()
  return (
    <div className="grid gap-3">
      <Select
        label={t('appearance.theme')}
        onChange={setTheme}
        options={themePreferences.map((theme) => ({ id: theme, label: t(themeLabelKey[theme]) }))}
        value={appearance.theme}
      />
      <RadioGroup
        label={t('appearance.density')}
        onChange={setDensity}
        options={densityPreferences.map((density) => ({
          label: t(densityLabelKey[density]),
          value: density,
        }))}
        value={appearance.density}
      />
    </div>
  )
}
