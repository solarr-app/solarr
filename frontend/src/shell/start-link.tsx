import { useQuery } from '@tanstack/react-query'
import { Link } from '@tanstack/react-router'
import type { DOMAttributes, Ref } from 'react'

import { resolvedStartPage, sessionQuery } from '../api/queries'
import { localIsoDate } from '../routing/search'
import {
  acquisitionSearchDefaults,
  librarySearchDefaults,
  wantedSearchDefaults,
} from '../routing/state'
import { usePermission } from './permissions'

/** DOM props and the ref pass through, so a tooltip can wrap the link as its trigger. */
type StartLinkProps = Omit<DOMAttributes<HTMLAnchorElement>, 'onClick'> & {
  className: string
  onClick: (() => void) | undefined
  /**
   * Always land inside the operator shell (falling back to Library when the
   * reader's start page is Requests), so the Admin return link in RequestsShell
   * always leaves Requests.
   */
  operatorOnly?: boolean | undefined
  ref?: Ref<HTMLAnchorElement>
}

/**
 * A link to the reader's start page: the Library unless they chose
 * another on Preferences; a Requester's is their requests. Linked directly rather than through `/`, which would
 * only redirect, and asking no question so each page opens as remembered.
 */
export function StartLink({ onClick, operatorOnly = false, ...passed }: StartLinkProps) {
  // React Aria's handlers are typed for any element; the link is an anchor.
  const anchor = passed as object
  const session = useQuery(sessionQuery()).data
  if (usePermission('requests.own')) {
    return <Link {...anchor} onClick={onClick} to="/requests" />
  }
  const chosen = session === undefined ? 'library' : resolvedStartPage(session)
  const start = operatorOnly && chosen === 'discover' ? 'library' : chosen
  switch (start) {
    case 'wanted':
      return <Link {...anchor} onClick={onClick} search={wantedSearchDefaults} to="/wanted" />
    case 'calendar':
      return (
        <Link
          {...anchor}
          onClick={onClick}
          search={{ anchor: localIsoDate(new Date()), kind: undefined, monitored: undefined }}
          to="/calendar"
        />
      )
    case 'queue':
      return <Link {...anchor} onClick={onClick} search={acquisitionSearchDefaults} to="/queue" />
    case 'discover':
      return <Link {...anchor} onClick={onClick} to="/requests" />
    case 'library':
      return <Link {...anchor} onClick={onClick} search={librarySearchDefaults} to="/library" />
  }
}
