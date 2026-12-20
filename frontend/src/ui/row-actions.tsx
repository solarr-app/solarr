import { createContext, useContext, type ReactNode } from 'react'

import { useDensity } from '../design/appearance-context'
import { useMediaQuery, wideDataQuery } from '../design/use-media-query'

import { Button } from './button'
import { Icon, type IconName } from './icon'
import { MenuButton, type MenuAction } from './menu'
import { Tooltip } from './tooltip'

/**
 * Set by a table's narrow card layout, where the primary action is an icon
 * only: a card shares its width with the row's facts.
 */
export const RowActionsInCard = createContext(false)

/** One action on a row; its label is the short verb a menu or tooltip shows. */
export type RowAction = MenuAction & { icon: IconName }

export type RowActionsProps = {
  /**
   * The row's one frequent, safe action, visible as an icon button. Its
   * `accessibleLabel` names the row ("Import Babylon 5 — S01E01"); the
   * tooltip repeats the verb.
   */
  primary?: (RowAction & { accessibleLabel: string }) | undefined
  /**
   * Secondary and destructive actions, behind the overflow (⋮) trigger. Its
   * `label` names the row ("More actions for …"); `tooltip` is the short form.
   */
  more?: { label: string; tooltip: string; actions: readonly RowAction[] } | undefined
  /**
   * A row with a single action keeps it as a labelled button here, and the
   * dialogs the overflow opens are rendered here too.
   */
  children?: ReactNode
}

/**
 * What one row can do, at the row's trailing edge.
 *
 * A row shows at most one action outright, as an icon with a tooltip; the
 * rest sit in an overflow menu whose items carry an icon and a label, so a
 * list no longer repeats a grid of text buttons down every row. A row with a
 * lone secondary action keeps it as a labelled button (an overflow of one
 * hides the only thing to do). The primary shows its verb beside the icon when there is
 * room for it — comfortable density on a screen of 80rem or more — and is the icon alone,
 * with the verb as its tooltip, in compact density, a narrow window or a
 * phone card. The group does not shrink below its controls
 * (`min-w-min`: a `min-w-0` group inside a grid cell let the table squeeze it
 * to nothing and draw it over its neighbour). A phone card has the width of
 * the screen, so the group may wrap there.
 */
export function RowActions({ children, more, primary }: RowActionsProps) {
  const inCard = useContext(RowActionsInCard)
  // Below 80rem dense tables already compete for width with the sidebar.
  const isNarrow = useMediaQuery(wideDataQuery)
  const labelled = useDensity() === 'comfortable' && !inCard && !isNarrow
  return (
    <div
      className={[
        'flex min-w-0 flex-wrap items-center gap-1 md:ms-auto md:min-w-min md:flex-nowrap md:justify-end md:[&_button]:whitespace-nowrap',
        // A phone card's icons start where its text does, not a button's padding in.
        inCard && (primary !== undefined || more !== undefined) ? 'max-md:-ms-2' : '',
      ]
        .join(' ')
        .trimEnd()}
    >
      {primary === undefined ? null : labelled ? (
        <Button
          aria-label={primary.accessibleLabel}
          isDisabled={primary.isDisabled ?? false}
          onPress={primary.onAction}
          variant="ghost"
        >
          <Icon className="size-5 shrink-0" name={primary.icon} />
          {primary.label}
        </Button>
      ) : (
        <Tooltip label={primary.label}>
          <Button
            aria-label={primary.accessibleLabel}
            isDisabled={primary.isDisabled ?? false}
            onPress={primary.onAction}
            shape="icon"
            variant="ghost"
          >
            <Icon className="size-5" name={primary.icon} />
          </Button>
        </Tooltip>
      )}
      {more === undefined || more.actions.length === 0 ? null : (
        <MenuButton
          actions={more.actions}
          label={more.label}
          tooltip={more.tooltip}
          trigger={<Icon className="size-5" filled name="more" />}
        />
      )}
      {children}
    </div>
  )
}
