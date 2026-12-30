/**
 * Keeping what this tab has read apart from who is now signed in.
 *
 * One browser holds one session, so signing in as somebody else in one tab
 * changes whose answers every other tab gets. Reads made under another identity
 * are forgotten as soon as the session answers for the new one, and tabs tell
 * each other that there is a new answer to ask for.
 */

import { useQueryClient } from '@tanstack/react-query'
import { useRouter } from '@tanstack/react-router'
import { useEffect, useRef, useState } from 'react'

import { forgetReads } from './accounts'
import { isSignedIn, sessionIdentity, sessionKey, type Session } from './queries'

const channelName = 'solarr-session'

/** This tab's end of the channel while it listens; it does not hear itself. */
let listening: BroadcastChannel | null = null

function openChannel(): BroadcastChannel | null {
  return typeof BroadcastChannel === 'undefined' ? null : new BroadcastChannel(channelName)
}

/** Tell the other tabs that somebody signed in or out, never who. */
export function announceSignIn(): void {
  const channel = listening ?? openChannel()
  channel?.postMessage('changed')
  if (channel !== listening) channel?.close()
}

/**
 * Mounted once by the shell. Answers a number that grows each time the reads
 * were forgotten for another identity, so that whatever still shows them can be
 * mounted anew.
 */
export function useSessionSync(): number {
  const queryClient = useQueryClient()
  const router = useRouter()
  const known = useRef<string | null>(null)
  const knownRequestsEnabled = useRef<boolean | null>(null)
  const [generation, setGeneration] = useState(0)

  useEffect(() => {
    const compare = () => {
      const session = queryClient.getQueryData<Session>(sessionKey)
      // Signed out is no identity: what was read is dropped where the session
      // is found refused, and compared here with whoever signs in next.
      if (session === undefined || !isSignedIn(session)) return
      const identity = sessionIdentity(session)
      const previous = known.current
      const previousRequests = knownRequestsEnabled.current
      known.current = identity
      knownRequestsEnabled.current = session.requestsEnabled
      const identityChanged = previous !== null && previous !== identity
      const requestsToggled =
        previousRequests !== null && previousRequests !== session.requestsEnabled
      if (!identityChanged && !requestsToggled) return
      if (identityChanged) {
        // A removed query takes no late answer: one still in flight under the old
        // account lands nowhere.
        forgetReads(queryClient)
        setGeneration((count) => count + 1)
      }
      // The page may now be closed, or newly open. The sign-in page sends its
      // reader on by itself.
      if (router.latestLocation.pathname !== '/login') {
        router.clearCache()
        void router.invalidate()
      }
    }
    compare()
    // The cache calls its listeners as the answer is stored, before React
    // draws anything from it.
    return queryClient.getQueryCache().subscribe((event) => {
      if (event.query.queryKey[0] === sessionKey[0]) compare()
    })
  }, [queryClient, router])

  useEffect(() => {
    const channel = openChannel()
    if (channel === null) return
    listening = channel
    channel.onmessage = () => void queryClient.invalidateQueries({ queryKey: sessionKey })
    return () => {
      if (listening === channel) listening = null
      channel.close()
    }
  }, [queryClient])

  return generation
}
