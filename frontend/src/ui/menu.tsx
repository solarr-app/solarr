import type { ReactNode } from 'react'
import {
  Button as AriaButton,
  Header,
  Menu as AriaMenu,
  MenuItem,
  MenuSection,
  MenuTrigger,
  Popover,
  Text,
} from 'react-aria-components'

import { Icon, type IconName } from './icon'
import { Tooltip } from './tooltip'

export type MenuAction = {
  id: string
  label: string
  onAction: () => void
  /** Shown before the label; a row's overflow gives every action one. */
  icon?: IconName | undefined
  isDisabled?: boolean | undefined
  /** A short second line, such as why a disabled action cannot run now. */
  description?: string | undefined
  /** A destructive action reads in the critical tone. */
  tone?: 'critical' | undefined
}

export type MenuButtonProps = {
  /** The trigger's accessible name; it must contain any visible trigger text. */
  label: string
  /** What the trigger shows. */
  trigger: ReactNode
  /** A non-interactive heading at the top of the menu, read as the group's name. */
  heading?: ReactNode
  actions: readonly MenuAction[]
  /** Shown on hover and focus for a trigger that shows only an icon. */
  tooltip?: string | undefined
}

const triggerClass = [
  'inline-flex min-h-control min-w-9 items-center justify-center gap-1.5 rounded-sm border border-transparent px-2',
  'baseline-strut [--strut-gap:--spacing(1.5)]',
  'text-body font-medium text-fg-secondary outline-hidden',
  'transition-colors ease-standard duration-[var(--solarr-duration-fast)]',
  'data-hovered:bg-surface-sunken data-hovered:text-fg data-pressed:bg-surface-sunken',
  'data-focus-visible:outline-2 data-focus-visible:outline-offset-2 data-focus-visible:outline-accent',
].join(' ')

const itemClass = [
  'flex min-h-control cursor-default items-center gap-2 rounded-xs px-2.5 py-1.5 text-body outline-hidden',
  'data-focused:bg-surface-selected data-disabled:cursor-not-allowed data-disabled:opacity-55',
].join(' ')

/**
 * A button that opens a short list of actions.
 *
 * React Aria owns the menu semantics: arrow keys move between actions, typing
 * jumps to one, Escape and an outside press close it and return focus to the
 * trigger. Actions run on choosing them; anything that needs more input opens
 * its own dialog from there.
 */
export function MenuButton({ actions, heading, label, tooltip, trigger }: MenuButtonProps) {
  const button = (
    <AriaButton aria-label={label} className={triggerClass}>
      {trigger}
    </AriaButton>
  )
  return (
    <MenuTrigger>
      {tooltip === undefined ? button : <Tooltip label={tooltip}>{button}</Tooltip>}
      <Popover
        className="max-w-[calc(100vw-1.5rem)] min-w-56 rounded-md border border-border bg-surface-overlay p-1 shadow-overlay"
        placement="bottom end"
      >
        <AriaMenu
          aria-label={label}
          className="grid gap-0.5 outline-hidden"
          disabledKeys={actions.filter((action) => action.isDisabled).map((action) => action.id)}
          onAction={(key) => actions.find((action) => action.id === String(key))?.onAction()}
        >
          <MenuSection className="grid gap-0.5">
            {heading === undefined ? null : (
              <Header className="grid gap-0.5 border-b border-border px-2.5 pt-1.5 pb-2">
                {heading}
              </Header>
            )}
            {actions.map((action) => (
              <MenuItem
                className={[
                  itemClass,
                  action.tone === 'critical' ? 'text-status-critical' : 'text-fg',
                ].join(' ')}
                id={action.id}
                key={action.id}
                textValue={action.label}
              >
                {action.icon === undefined ? null : (
                  <Icon className="size-4 shrink-0" name={action.icon} />
                )}
                {action.description === undefined ? (
                  action.label
                ) : (
                  <span className="grid">
                    <Text slot="label">{action.label}</Text>
                    <Text className="text-body-sm text-fg-muted" slot="description">
                      {action.description}
                    </Text>
                  </span>
                )}
              </MenuItem>
            ))}
          </MenuSection>
        </AriaMenu>
      </Popover>
    </MenuTrigger>
  )
}
