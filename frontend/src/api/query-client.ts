import { MutationCache, QueryCache, QueryClient } from '@tanstack/react-query'

import { codedRefusal, HostError } from './host-error'
import { sessionKey } from './queries'

/**
 * The application's query client.
 *
 * A session can end while a page is open: an administrator removes the
 * account, resets its password or changes its role, or it simply expires.
 * The next read or write the host refuses with 401 is the first sign of it,
 * so any such refusal sends the session to be read again. The root gate then
 * sees the signed-out answer and takes the reader to the sign-in page, rather
 * than leaving every panel to report its own failure.
 *
 * Likewise, when requests are switched off while a Requester's tab is open,
 * the next refused poll (`requests_off`) refreshes the session so the tab
 * follows straight away.
 */
export function createQueryClient(): QueryClient {
  const client: QueryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
    mutationCache: new MutationCache({ onError: (error) => noticeRefusal(client, error) }),
    queryCache: new QueryCache({
      onError: (error, query) => {
        // The session read answers a refusal as a signed-out body, so a 401
        // there is not a revocation to notice; reading it again would loop.
        if (query.queryKey[0] !== sessionKey[0]) noticeRefusal(client, error)
      },
    }),
  })
  return client
}

function noticeRefusal(client: QueryClient, error: unknown): void {
  if (
    error instanceof HostError &&
    (error.status === 401 || codedRefusal(error, 'requests_off') !== null)
  ) {
    void client.invalidateQueries({ queryKey: sessionKey })
  }
}
