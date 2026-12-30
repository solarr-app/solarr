import { Label, Radio, RadioGroup as AriaRadioGroup } from 'react-aria-components'

export type RadioOption<TValue extends string> = {
  value: TValue
  label: string
}

export type RadioGroupProps<TValue extends string> = {
  label: string
  /**
   * Keep the group name for assistive technology only, for a segmented
   * control whose options already say what it chooses (List / Table / Posters)
   * and which sits in a toolbar where a visible caption would misalign it.
   */
  labelHidden?: boolean
  value: TValue
  options: readonly RadioOption<TValue>[]
  onChange: (value: TValue) => void
  isDisabled?: boolean
  /**
   * A write this choice started is out. The group is read-only: the focused
   * option keeps focus, and arrows still move focus between options but do
   * not change the choice, where a disabled group would drop focus to the
   * page.
   */
  isPending?: boolean
  /**
   * `pills` draws each option as a capsule of its own, for the choices of what
   * a page lists, which wrap where they do not fit.
   */
  variant?: 'segmented' | 'pills'
  className?: string
}

const radioClass = [
  'flex min-h-[calc(var(--height-control)-0.5rem)] cursor-default items-center justify-center',
  'rounded-xs px-3 text-body-sm font-medium text-fg-muted transition-colors ease-standard',
  'duration-[var(--solarr-duration-fast)]',
  'data-hovered:text-fg',
  'data-selected:bg-surface-raised data-selected:text-fg data-selected:shadow-raised',
  'data-selected:ring-1 data-selected:ring-border-control',
  // High contrast has one surface colour, so there the choice is filled.
  '[[data-theme=high-contrast]_&]:data-selected:bg-accent [[data-theme=high-contrast]_&]:data-selected:text-fg-on-accent',
  'data-disabled:opacity-55',
  // Read-only while a write is out, it is not faded: a muted option at 75%
  // falls below text contrast; the control that started the write
  // says the wait.
  'data-readonly:cursor-progress',
].join(' ')

const pillClass = [
  'flex min-h-control cursor-default items-center justify-center rounded-full border px-3.5',
  'border-border-strong bg-surface-raised text-body-sm font-medium text-fg-secondary',
  'transition-colors ease-standard duration-[var(--solarr-duration-fast)]',
  'data-hovered:border-fg-muted data-hovered:text-fg',
  'data-selected:border-accent data-selected:bg-accent-surface data-selected:text-accent',
  'data-disabled:opacity-55 data-readonly:cursor-progress',
].join(' ')

const optionsClass = {
  pills: 'flex flex-wrap items-center gap-2',
  segmented:
    'flex min-h-control w-fit max-w-full flex-wrap items-center gap-0.5 rounded-sm bg-surface-sunken p-1 ring-1 ring-border ring-inset',
} as const

/**
 * A segmented control for short, mutually exclusive choices. It is a radio
 * group rather than a row of buttons so arrow keys move between options and the
 * group name is announced once.
 */
export function RadioGroup<TValue extends string>({
  className,
  isDisabled,
  isPending = false,
  label,
  labelHidden = false,
  onChange,
  options,
  value,
  variant = 'segmented',
}: RadioGroupProps<TValue>) {
  return (
    <AriaRadioGroup
      className={['grid content-start gap-1.5', className ?? ''].join(' ').trimEnd()}
      isDisabled={isDisabled ?? false}
      isReadOnly={isPending}
      onChange={(next: string) => onChange(next as TValue)}
      value={value}
    >
      <Label className={labelHidden ? 'sr-only' : 'text-label text-fg-secondary'}>{label}</Label>
      <div className={optionsClass[variant]}>
        {options.map((option) => (
          <Radio
            className={variant === 'pills' ? pillClass : radioClass}
            key={option.value}
            value={option.value}
          >
            {option.label}
          </Radio>
        ))}
      </div>
    </AriaRadioGroup>
  )
}
