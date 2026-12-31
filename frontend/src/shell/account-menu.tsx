import { useNavigate } from '@tanstack/react-router'
import { useState } from 'react'

import { useChangePassword, useSignOut } from '../api/accounts'
import { HostError } from '../api/host-error'
import type { SessionUser } from '../api/queries'
import { useTranslate } from '../i18n/i18n-context'
import {
  emptyNewPassword,
  isNewPasswordValid,
  NewPasswordFields,
  type NewPassword,
} from '../features/password-fields'
import { WriteState } from '../features/write-state'
import { forgetActivityTabs } from '../features/activity-nav'
import { Button, Icon, MenuButton, ModalDialog, ModalFooter, TextField, Toast } from '../ui'

/**
 * Who is signed in, and what a person does to their own account.
 *
 * The role is stated beside the name because it explains everything else on
 * the page: a viewer who wonders where the Search button went finds the
 * answer here. Preferences are here too, because they are every role's own
 * and Settings is not.
 */
export function AccountMenu({ user }: Readonly<{ user: SessionUser }>) {
  const t = useTranslate()
  const navigate = useNavigate()
  const signOut = useSignOut()
  const [changing, setChanging] = useState(false)
  const role = t(`role.${user.role}`)
  return (
    <>
      <MenuButton
        actions={[
          {
            id: 'preferences',
            label: t('account.preferences'),
            onAction: () => void navigate({ to: '/preferences' }),
          },
          ...(user.authSource === 'external'
            ? []
            : [
                {
                  id: 'password',
                  label: t('account.changePassword'),
                  onAction: () => setChanging(true),
                },
              ]),
          {
            id: 'sign-out',
            label: t('account.signOut'),
            onAction: () =>
              signOut.mutate(undefined, {
                onSuccess: () => {
                  // The next person at this browser starts from each tab's default.
                  forgetActivityTabs()
                  void navigate({ to: '/login' })
                },
              }),
          },
        ]}
        heading={
          <>
            <span className="min-w-0 break-words text-body font-medium text-fg">
              {t('account.signedInAs', { username: user.username })}
            </span>
            <span className="text-body-sm text-fg-muted">{role}</span>
          </>
        }
        label={t('account.menu', { role, username: user.username })}
        trigger={
          <>
            <Icon className="size-5 shrink-0" name="account" />
            <span className="hidden max-w-40 truncate sm:inline">{user.username}</span>
          </>
        }
      />
      {signOut.isError ? (
        <p className="w-full text-body-sm text-status-critical" role="alert">
          {t('account.signOutFailed', { message: signOut.error.message })}
        </p>
      ) : null}
      {user.authSource === 'external' ? null : (
        <ChangePasswordDialog isOpen={changing} onOpenChange={setChanging} />
      )}
    </>
  )
}

function ChangePasswordDialog({
  isOpen,
  onOpenChange,
}: Readonly<{ isOpen: boolean; onOpenChange: (open: boolean) => void }>) {
  const t = useTranslate()
  const change = useChangePassword()
  const [current, setCurrent] = useState('')
  const [next, setNext] = useState<NewPassword>(emptyNewPassword)
  const [submitted, setSubmitted] = useState(false)
  const [saved, setSaved] = useState(0)

  const reset = () => {
    setCurrent('')
    setNext(emptyNewPassword)
    setSubmitted(false)
    change.reset()
  }
  const close = () => {
    reset()
    onOpenChange(false)
  }
  // The host refuses a wrong current password with 422 and says so; that is
  // the one refusal here a person fixes by retyping a field, so it is said
  // against that field rather than as a failed save.
  const problem =
    change.error instanceof HostError &&
    change.error.status === 422 &&
    change.error.message === 'current password is incorrect'
      ? t('account.password.wrongCurrent')
      : null

  return (
    <>
      <ModalDialog
        description={t('account.password.description')}
        isOpen={isOpen}
        onOpenChange={(open) => {
          if (open) onOpenChange(true)
          else close()
        }}
        title={t('account.changePassword')}
      >
        <form
          className="grid gap-3"
          noValidate
          onSubmit={(event) => {
            event.preventDefault()
            // Fields stay focusable while a write is out; Enter
            // again must not send a second one.
            if (change.isPending) return
            setSubmitted(true)
            if (current.length === 0 || !isNewPasswordValid(next)) return
            change.mutate(
              { currentPassword: current, newPassword: next.password },
              {
                onSuccess: () => {
                  setSaved((count) => count + 1)
                  close()
                },
              },
            )
          }}
        >
          <TextField
            autoComplete="current-password"
            isInvalid={(submitted && current.length === 0) || problem !== null}
            isReadOnly={change.isPending}
            isRequired
            label={t('account.password.current')}
            name="current-password"
            onChange={(value) => {
              setCurrent(value)
              // A refusal is about what was typed; retyping clears it.
              if (change.isError) change.reset()
            }}
            type="password"
            validationBehavior="aria"
            value={current}
            {...(problem === null ? {} : { errorMessage: problem })}
          />
          <NewPasswordFields
            confirmLabel={t('account.password.confirm')}
            isPending={change.isPending}
            onChange={setNext}
            passwordLabel={t('account.password.new')}
            showProblems={submitted}
            value={next}
          />
          <ModalFooter
            status={
              problem === null ? (
                <WriteState
                  error={change.error}
                  failedTitle={t('account.password.failed')}
                  isPending={change.isPending}
                  onDismiss={() => change.reset()}
                  subject={t('account.password.subject')}
                />
              ) : null
            }
          >
            <Button isPending={change.isPending} type="submit" variant="primary">
              {change.isPending ? t('account.password.saving') : t('account.changePassword')}
            </Button>
            <Button onPress={close} variant="ghost">
              {t('action.cancel')}
            </Button>
          </ModalFooter>
        </form>
      </ModalDialog>
      {saved === 0 ? null : <Toast key={saved} message={t('account.password.saved')} />}
    </>
  )
}
