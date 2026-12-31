import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, type ReactNode } from 'react'

import { forgetReads } from '../api/accounts'
import { hostMessage } from '../api/host-error'
import { isSignedIn, sessionQuery, type Session } from '../api/queries'
import { useTranslate } from '../i18n/i18n-context'
import { ErrorState } from '../ui'

export type SessionState =
  | { kind: 'accepted'; session: Session }
  | { kind: 'pending' }
  | { kind: 'refused' }
  | { kind: 'unreachable'; retry: () => void; message: string }

/**
 * What this host has said about the reader — refusal and silence kept apart.
 *
 * A refusal is answerable by signing in; silence is not answerable at all, and
 * treating the two as one state is how a network blip becomes a logout that
 * asks a person to re-enter a password to fix their own router.
 *
 * What the host last said wins over a read that failed: the query refetches on
 * window focus, so checking the error first meant one blip as a tab regained
 * focus replaced the whole application with the unreachable card for a reader
 * whose session is known good. An actual refusal still arrives as data (the
 * host says "not signed in" in its answer), so it stays authoritative and still
 * sends them to /login, which also asks a host with no account yet for its
 * first administrator. The card is for a reader with no usable session at all.
 */
export function useSessionState(): SessionState {
  const session = useQuery(sessionQuery())
  const t = useTranslate()
  const queryClient = useQueryClient()
  const refused = session.data !== undefined && !isSignedIn(session.data)
  // A refused session (signed out, revoked, expired) takes everything read
  // under it along: whoever signs in next starts from their own view. As an
  // effect it runs after the commit that navigated away, so no page is left
  // to read it all again.
  useEffect(() => {
    if (refused) forgetReads(queryClient)
  }, [queryClient, refused])
  if (session.data !== undefined) {
    return isSignedIn(session.data)
      ? { kind: 'accepted', session: session.data }
      : { kind: 'refused' }
  }
  if (session.error !== null) {
    return {
      kind: 'unreachable',
      message: hostMessage(session.error, t('session.unreachable')),
      retry: () => void session.refetch(),
    }
  }
  return { kind: 'pending' }
}

/** The unreachable-host state, as the shell renders it: the page stands. */
export function UnreachableHost({
  message,
  onRetry,
}: Readonly<{ message: string; onRetry: () => void }>): ReactNode {
  const t = useTranslate()
  return (
    <ErrorState description={message} onRetry={onRetry} title={t('session.unreachableTitle')} />
  )
}

/** Whether the host failed to answer when last asked about the session, which a dropped feed does. */
export function useHostSilent(): boolean {
  return useQuery(sessionQuery()).isError
}
