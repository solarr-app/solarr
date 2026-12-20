import type { Key, ReactNode } from 'react'
import {
  Button,
  FieldError,
  Label,
  ListBox,
  ListBoxItem,
  Popover,
  Select as AriaSelect,
  SelectValue,
  Text,
} from 'react-aria-components'

import { Icon } from './icon'

export type SelectOption<TValue extends string> = {
  /** Doubles as the React Aria collection key and the preference value. */
  id: TValue
  label: string
}

export type SelectProps<TValue extends string> = {
  label: string
  /**
   * Keep the name for assistive technology only, for a select inside a table
   * row whose column header already says what it chooses.
   */
  labelHidden?: boolean
  /** Said under the trigger and wired to it as its description. */
  description?: ReactNode
  /** A problem with the choice, said under the trigger; marks it invalid. */
  errorMessage?: ReactNode
  value: TValue
  options: readonly SelectOption<TValue>[]
  onChange: (value: TValue) => void
  isDisabled?: boolean
  /**
   * A write this choice started is out. The trigger keeps focus and refuses
   * to open or change (React Aria pending), where a disabled one would drop
   * focus to the page.
   */
  isPending?: boolean
  /**
   * The value narrows what the page shows. A filter away from its "any" value
   * is drawn in the accent, so a reader scanning the toolbar sees which
   * questions are in force without reading every control.
   */
  isActive?: boolean
  className?: string
}

const triggerClass = [
  'group flex min-h-control w-full min-w-0 cursor-pointer items-center justify-between gap-2 rounded-sm py-0.5',
  'border bg-surface px-3 text-body text-fg shadow-raised',
  'transition-colors ease-standard duration-[var(--solarr-duration-fast)]',
  'data-hovered:border-border-control data-disabled:opacity-55',
  'data-pending:cursor-progress data-pending:opacity-75',
  'data-pressed:bg-surface-sunken',
].join(' ')

const itemClass = [
  'group flex cursor-default items-center justify-between gap-3 rounded-xs px-2.5 py-1.5',
  'text-body text-fg outline-hidden',
  'data-focused:bg-surface-selected data-selected:font-medium data-selected:text-accent',
].join(' ')

/**
 * A listbox-backed select. The popover, typeahead, focus return and touch
 * behaviour are React Aria's; the option identity stays a string union so
 * callers cannot pass a value the preference model does not accept.
 */
export function Select<TValue extends string>({
  className,
  description,
  errorMessage,
  isActive = false,
  isDisabled,
  isPending = false,
  label,
  labelHidden = false,
  onChange,
  options,
  value,
}: SelectProps<TValue>) {
  return (
    <AriaSelect
      className={['grid content-start gap-1.5', className ?? ''].join(' ').trimEnd()}
      isDisabled={isDisabled ?? false}
      isInvalid={errorMessage !== undefined}
      validationBehavior="aria"
      onSelectionChange={(key: Key | null) => {
        if (key !== null) onChange(String(key) as TValue)
      }}
      selectedKey={value}
    >
      <Label className={labelHidden ? 'sr-only' : 'text-label text-fg-secondary'}>{label}</Label>
      <Button
        className={[
          triggerClass,
          isActive ? 'border-accent/45 bg-accent-surface' : 'border-border-strong',
        ].join(' ')}
        isPending={isPending}
      >
        <SelectValue className="min-w-0 flex-1 truncate text-start" />
        <Icon
          className={[
            'size-4 shrink-0 transition-transform ease-standard duration-[var(--solarr-duration-fast)]',
            isActive ? 'text-accent' : 'text-fg-muted',
          ].join(' ')}
          name="chevron-down"
        />
      </Button>
      {description === undefined ? null : (
        <Text className="text-body-sm text-fg-muted" slot="description">
          {description}
        </Text>
      )}
      {errorMessage === undefined ? null : (
        <FieldError className="text-body-sm text-status-critical">{errorMessage}</FieldError>
      )}
      <Popover className="max-w-[calc(100vw-1.5rem)] min-w-(--trigger-width) rounded-md border border-border-strong bg-surface-overlay p-1 shadow-overlay">
        <ListBox className="grid max-h-80 gap-0.5 overflow-y-auto outline-hidden" items={options}>
          {(option: SelectOption<TValue>) => (
            <ListBoxItem className={itemClass} id={option.id} textValue={option.label}>
              {option.label}
              <Icon className="hidden size-4 shrink-0 group-data-selected:block" name="check" />
            </ListBoxItem>
          )}
        </ListBox>
      </Popover>
    </AriaSelect>
  )
}
