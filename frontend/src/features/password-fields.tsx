import type { MessageKey } from '../i18n/catalog'
import { useTranslate } from '../i18n/i18n-context'
import { TextField } from '../ui'

/** The host's own bounds (ADR-0054); checked here only to answer before a round trip. */
export const PASSWORD_MIN_LENGTH = 8
export const PASSWORD_MAX_LENGTH = 1024

export type NewPassword = { password: string; confirm: string }

export const emptyNewPassword: NewPassword = { confirm: '', password: '' }

function codePoints(value: string): number {
  let count = 0
  for (const _ of value) count += 1
  return count
}

/** What is wrong with a chosen password, said before the host has to. */
export function newPasswordProblems(value: NewPassword): {
  password: MessageKey | null
  confirm: MessageKey | null
} {
  return {
    confirm: value.confirm === value.password ? null : 'login.passwordMismatch',
    // Counted in code points, as the host's Python len() counts them; .length
    // counts UTF-16 units and would pass an emoji password the host refuses.
    password: codePoints(value.password) < PASSWORD_MIN_LENGTH ? 'login.passwordTooShort' : null,
  }
}

export function isNewPasswordValid(value: NewPassword): boolean {
  const problems = newPasswordProblems(value)
  return problems.password === null && problems.confirm === null
}

export type NewPasswordFieldsProps = {
  value: NewPassword
  onChange: (value: NewPassword) => void
  /** Problems are shown once the form was submitted, not while someone is still typing. */
  showProblems: boolean
  passwordLabel: string
  confirmLabel: string
  /**
   * A write is out: read-only, not disabled, so the field Enter was pressed
   * in keeps focus.
   */
  isPending?: boolean
}

/**
 * A new password, typed twice.
 *
 * Typed twice because nobody can see it: one slip in a password that is only
 * ever typed once locks its owner out of the account they just made.
 */
export function NewPasswordFields({
  confirmLabel,
  isPending = false,
  onChange,
  passwordLabel,
  showProblems,
  value,
}: NewPasswordFieldsProps) {
  const t = useTranslate()
  const problems = newPasswordProblems(value)
  return (
    <>
      <TextField
        autoComplete="new-password"
        description={t('login.passwordHint')}
        isInvalid={showProblems && problems.password !== null}
        isReadOnly={isPending}
        isRequired
        label={passwordLabel}
        maxLength={PASSWORD_MAX_LENGTH}
        name="new-password"
        onChange={(password) => onChange({ ...value, password })}
        type="password"
        validationBehavior="aria"
        value={value.password}
        {...(problems.password === null ? {} : { errorMessage: t(problems.password) })}
      />
      <TextField
        autoComplete="new-password"
        isInvalid={showProblems && problems.confirm !== null}
        isReadOnly={isPending}
        isRequired
        label={confirmLabel}
        maxLength={PASSWORD_MAX_LENGTH}
        name="confirm-password"
        onChange={(confirm) => onChange({ ...value, confirm })}
        type="password"
        validationBehavior="aria"
        value={value.confirm}
        {...(problems.confirm === null ? {} : { errorMessage: t(problems.confirm) })}
      />
    </>
  )
}
