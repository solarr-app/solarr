import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState, type ReactNode } from 'react'

import { forgetReads, useCreateUser } from '../api/accounts'
import { HostError, hostMessage } from '../api/host-error'
import { createSession, isSignedIn, sessionKey, sessionQuery, type Session } from '../api/queries'
import { announceSignIn } from '../api/session-sync'
import type { MessageKey } from '../i18n/catalog'
import { useTranslate, type Translate } from '../i18n/i18n-context'
import { UnreachableHost } from '../shell/session-gate'
import { Button, Panel, PendingState, TextField } from '../ui'
import {
  emptyNewPassword,
  isNewPasswordValid,
  NewPasswordFields,
  type NewPassword,
} from './password-fields'

export type LoginPageProps = {
  /** Where the reader was headed before the gate sent them here. */
  onAuthenticated: () => void
}

/**
 * The only surface a reader without a session can reach.
 *
 * Every other route reads the host before it renders, so a signed-out visit
 * has nothing to show. The root gate sends those visits here, and the host's
 * own answer about the session decides which step this is: a host with no
 * account yet asks for its first administrator, behind the one-time setup
 * code from its log (ADR-0066), and otherwise it is a username and password.
 */
export function LoginPage({ onAuthenticated }: Readonly<LoginPageProps>) {
  const t = useTranslate()
  const session = useQuery(sessionQuery())
  // Said above whichever step the host's answer leads to, so a step that ends
  // by sending the reader back a step can still say why.
  const [notice, setNotice] = useState<string | null>(null)
  const data = session.data
  if (data === undefined) {
    if (session.error !== null) {
      return (
        <UnreachableHost
          message={hostMessage(session.error, t('session.unreachable'))}
          onRetry={() => void session.refetch()}
        />
      )
    }
    return <PendingState subject={t('page.login.title')} />
  }
  const step = stepOf(data)
  const noticeLine =
    notice === null ? null : (
      <p className="text-body-sm text-status-attention" role="status">
        {notice}
      </p>
    )
  if (step === 'administrator') {
    return (
      <CreateAdministrator
        notice={noticeLine}
        onAuthenticated={onAuthenticated}
        onNotice={setNotice}
      />
    )
  }
  return <PasswordSignIn notice={noticeLine} onAuthenticated={onAuthenticated} />
}

type Step = 'administrator' | 'password'

function stepOf(session: Session): Step {
  return session.setupRequired ? 'administrator' : 'password'
}

/**
 * The sentence for a sign-in the host did not accept.
 *
 * Three different answers with three different remedies: wrong credentials
 * are retyped, a throttle is waited out (for as long as the host said), and an
 * unreachable host is nothing the reader typed at all.
 */
function signInFailure(t: Translate, error: unknown, invalid: MessageKey): string {
  if (!(error instanceof HostError) || error.status === 0) return t('login.unreachable')
  if (error.status === 401) return t(invalid)
  if (error.status === 429) {
    return error.retryAfter === null
      ? t('login.throttledLater')
      : t('login.throttled', { minutes: Math.max(1, Math.ceil(error.retryAfter / 60)) })
  }
  return hostMessage(error, t('state.error.title'))
}

function Failure({ children }: Readonly<{ children: ReactNode }>) {
  return (
    <p className="text-body-sm text-status-critical" role="alert">
      {children}
    </p>
  )
}

function PasswordSignIn({
  notice,
  onAuthenticated,
}: Readonly<{ notice: ReactNode; onAuthenticated: () => void }>) {
  const t = useTranslate()
  const queryClient = useQueryClient()
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const signIn = useMutation({
    mutationFn: createSession,
    onSuccess: (session) => {
      // Someone else's reads may still be cached here; never show them.
      const previous = queryClient.getQueryData<Session>(sessionKey)?.user?.id ?? null
      if ((session.user?.id ?? null) !== previous) forgetReads(queryClient)
      queryClient.setQueryData(sessionKey, session)
      setPassword('')
      if (isSignedIn(session)) {
        announceSignIn()
        onAuthenticated()
      }
    },
  })

  return (
    <Panel description={t('login.intro')} title={t('login.title')}>
      <form
        className="grid max-w-sm gap-3"
        onSubmit={(event) => {
          event.preventDefault()
          // The submit stays focusable while the host answers.
          if (signIn.isPending) return
          signIn.mutate({ password, username })
        }}
      >
        {notice}
        <TextField
          autoComplete="username"
          isRequired
          label={t('login.username')}
          name="username"
          onChange={setUsername}
          value={username}
        />
        <TextField
          autoComplete="current-password"
          isRequired
          label={t('login.password')}
          name="password"
          onChange={setPassword}
          type="password"
          value={password}
        />
        <div>
          <Button
            isDisabled={username.trim().length === 0 || password.length === 0}
            isPending={signIn.isPending}
            type="submit"
            variant="primary"
          >
            {signIn.isPending ? t('login.submitting') : t('login.submit')}
          </Button>
        </div>
        {signIn.isError ? (
          <Failure>{signInFailure(t, signIn.error, 'login.invalidCredentials')}</Failure>
        ) : null}
      </form>
    </Panel>
  )
}

/**
 * The first visit to a host with no account: whoever holds the setup code
 * from the host's log names its administrator and is signed in as it. The
 * host closes this step the moment any account exists, so a later visitor is
 * sent on to sign in.
 */
function CreateAdministrator({
  notice,
  onAuthenticated,
  onNotice,
}: Readonly<{
  notice: ReactNode
  onAuthenticated: () => void
  onNotice: (notice: string | null) => void
}>) {
  const t = useTranslate()
  const queryClient = useQueryClient()
  const create = useCreateUser()
  const [setupCode, setSetupCode] = useState('')
  const [username, setUsername] = useState('')
  const [secret, setSecret] = useState<NewPassword>(emptyNewPassword)
  const [submitted, setSubmitted] = useState(false)
  const [codeRefused, setCodeRefused] = useState(false)
  const codeMissing = submitted && setupCode.trim().length === 0
  const codeProblem = codeMissing
    ? t('login.setupCode.missing')
    : codeRefused
      ? t('login.setupCode.wrong')
      : undefined

  // A refusal means either someone else's first account ended setup, which
  // moves this page on to signing in and says why, or the code was wrong.
  const readRefusal = async () => {
    const session = await queryClient.fetchQuery({ ...sessionQuery(), staleTime: 0 })
    if (!session.setupRequired) onNotice(t('login.setupClosed'))
    else setCodeRefused(true)
  }

  return (
    <Panel description={t('login.admin.intro')} title={t('login.admin.title')}>
      <form
        className="grid max-w-sm gap-3"
        noValidate
        onSubmit={(event) => {
          event.preventDefault()
          // Fields stay focusable while a write is out; Enter again
          // must not send a second one.
          if (create.isPending) return
          setSubmitted(true)
          setCodeRefused(false)
          if (
            setupCode.trim().length === 0 ||
            username.trim().length === 0 ||
            !isNewPasswordValid(secret)
          ) {
            return
          }
          onNotice(null)
          create.mutate(
            {
              password: secret.password,
              role: 'admin',
              setupCode: setupCode.trim(),
              username: username.trim(),
            },
            {
              onError: (error) => {
                if (error instanceof HostError && (error.status === 401 || error.status === 403)) {
                  void readRefusal().catch(() => undefined)
                }
              },
              onSuccess: async () => {
                // The host signed this browser in as the new admin; read the
                // session back rather than assume what it became.
                const session = await queryClient.fetchQuery({ ...sessionQuery(), staleTime: 0 })
                if (isSignedIn(session)) {
                  announceSignIn()
                  onAuthenticated()
                }
              },
            },
          )
        }}
      >
        {notice}
        <TextField
          autoComplete="off"
          description={t('login.setupCode.help')}
          errorMessage={codeProblem}
          isInvalid={codeProblem !== undefined}
          isReadOnly={create.isPending}
          isRequired
          label={t('login.setupCode')}
          name="setup-code"
          onChange={(value) => {
            setSetupCode(value)
            setCodeRefused(false)
          }}
          spellCheck="false"
          validationBehavior="aria"
          value={setupCode}
        />
        <TextField
          autoComplete="username"
          isInvalid={submitted && username.trim().length === 0}
          isReadOnly={create.isPending}
          isRequired
          label={t('login.username')}
          name="username"
          onChange={setUsername}
          validationBehavior="aria"
          value={username}
        />
        <NewPasswordFields
          confirmLabel={t('login.confirmPassword')}
          isPending={create.isPending}
          onChange={setSecret}
          passwordLabel={t('login.password')}
          showProblems={submitted}
          value={secret}
        />
        <div>
          <Button isPending={create.isPending} type="submit" variant="primary">
            {create.isPending ? t('login.admin.submitting') : t('login.admin.submit')}
          </Button>
        </div>
        {/* A 403 is said where it belongs: on the code, or by the sign-in step. */}
        {create.isError && !(create.error instanceof HostError && create.error.status === 403) ? (
          <Failure>{signInFailure(t, create.error, 'login.setupClosed')}</Failure>
        ) : null}
      </form>
    </Panel>
  )
}
