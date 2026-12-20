import { Link } from '@tanstack/react-router'
import type { DOMAttributes, Ref } from 'react'

import { useInterfacePreferences } from '../api/preferences'
import { localIsoDate } from '../routing/search'
import {
  acquisitionSearchDefaults,
  librarySearchDefaults,
  wantedSearchDefaults,
} from '../routing/state'

/** DOM props and the ref pass through, so a tooltip can wrap the link as its trigger. */
type StartLinkProps = Omit<DOMAttributes<HTMLAnchorElement>, 'onClick'> & {
  className: string
  onClick: (() => void) | undefined
  ref?: Ref<HTMLAnchorElement>
}

/**
 * A link to the reader's start page: the Library unless they chose
 * another on Preferences. Linked directly rather than through `/`, which would
 * only redirect, and asking no question so each page opens as remembered.
 */
export function StartLink({ onClick, ...passed }: StartLinkProps) {
  // React Aria's handlers are typed for any element; the link is an anchor.
  const anchor = passed as object
  const start = useInterfacePreferences()?.startPage ?? 'library'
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
    case 'library':
      return <Link {...anchor} onClick={onClick} search={librarySearchDefaults} to="/library" />
  }
}
