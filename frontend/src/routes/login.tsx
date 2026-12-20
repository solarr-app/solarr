import { createFileRoute, redirect, useNavigate } from '@tanstack/react-router'

import { isSignedIn, sessionQuery } from '../api/queries'
import { LoginPage } from '../features/login-page'
import { optionalText } from '../routing/search'

export type LoginSearch = {
  /** The path the gate interrupted, returned to on a successful connect. */
  redirect?: string | undefined
}

export const Route = createFileRoute('/login')({
  validateSearch: (search: Record<string, unknown>): LoginSearch => ({
    redirect: optionalText(search.redirect),
  }),
  // A reader who already holds a session has nothing to do here.
  beforeLoad: async ({ context, search }) => {
    let signedIn: boolean
    try {
      signedIn = isSignedIn(await context.queryClient.ensureQueryData(sessionQuery()))
    } catch {
      // Unanswered rather than refused: the page states that and offers a retry.
      return
    }
    if (signedIn) throw redirect({ href: safeRedirect(search.redirect) })
  },
  component: LoginRoute,
  staticData: { titleKey: 'page.login.title' },
})

/**
 * Only a same-document path is followed back.
 *
 * The target arrives in the URL, so an absolute or scheme-relative value would
 * turn the gate into an open redirect: a link to `/login?redirect=https://…`
 * would bounce a reader off this host the moment they authenticate.
 */
function safeRedirect(target: string | undefined): string {
  // The root opens the reader's start page.
  if (target === undefined) return '/'
  if (!target.startsWith('/') || target.startsWith('//')) return '/'
  return target
}

function LoginRoute() {
  const search = Route.useSearch()
  const navigate = useNavigate()
  return (
    <LoginPage
      onAuthenticated={() => {
        void navigate({ href: safeRedirect(search.redirect) })
      }}
    />
  )
}
