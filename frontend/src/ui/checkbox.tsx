import {
  Checkbox as AriaCheckbox,
  type CheckboxProps as AriaCheckboxProps,
} from 'react-aria-components'

import { Icon } from './icon'

export type CheckboxProps = Omit<AriaCheckboxProps, 'className' | 'children'> & {
  label: string
  /**
   * Whether the label is for assistive technology only.
   *
   * For a per-row selection box, where the visible column heading already says
   * what the boxes do and repeating "Select The Thing" beside every one of
   * fifty rows is noise on screen but exactly the name a screen reader needs.
   * The label is still rendered, still associated, and still read.
   */
  labelHidden?: boolean
  /**
   * `chip` draws the same checkbox as a pill, for toggle filters that sit in a
   * toolbar row: the whole pill is the target and its selected state reads at a
   * glance, while the role, name and checked state stay a checkbox's.
   */
  variant?: 'box' | 'chip'
  className?: string
}

const boxClass = [
  'flex size-4 shrink-0 items-center justify-center rounded-xs border border-border-control',
  'bg-surface-raised text-fg-on-accent transition-colors ease-standard duration-[var(--solarr-duration-fast)]',
  'group-data-hovered:border-fg-muted',
  'group-data-selected:border-accent group-data-selected:bg-accent',
].join(' ')

/**
 * The pointer target around the box, which is larger than the box.
 *
 * WCAG 2.5.8 asks for 24x24; the drawn box is 16 because a checkbox the size of
 * its own hit area reads as a button. A row-selection box carries no visible
 * label to click, so without this the target is the graphic -- and there are
 * often dozens of them on one page.
 */
const hitAreaClass = 'baseline-strut flex size-6 shrink-0 items-center justify-center'

const chipClass = [
  'group inline-flex min-h-control cursor-default items-center gap-1.5 rounded-full border px-3',
  'text-body-sm font-medium transition-colors ease-standard duration-[var(--solarr-duration-fast)]',
  'border-border-strong bg-surface-raised text-fg-secondary',
  'data-hovered:border-fg-muted data-hovered:text-fg',
  'data-selected:border-accent data-selected:bg-accent-surface data-selected:text-accent',
  'data-disabled:cursor-not-allowed data-disabled:opacity-55',
].join(' ')

/**
 * One independent yes-or-no choice.
 *
 * A checkbox rather than a toggle button: the state is announced as checked or
 * unchecked without the label having to change, which is what lets the same
 * label mean the same thing in both states. React Aria owns the label
 * association, so a feature page cannot render a box with no accessible name.
 */
export function Checkbox({
  className,
  label,
  labelHidden = false,
  variant = 'box',
  ...props
}: CheckboxProps) {
  if (variant === 'chip') {
    return (
      <AriaCheckbox {...props} className={[chipClass, className ?? ''].join(' ').trimEnd()}>
        <Icon className="-ms-0.5 hidden size-3.5 shrink-0 group-data-selected:block" name="check" />
        <span className="min-w-0">{label}</span>
      </AriaCheckbox>
    )
  }
  return (
    <AriaCheckbox
      {...props}
      className={[
        // Pulled out by the hit area's margin, so the drawn box starts where the
        // fields above and below it do.
        // A label that wraps keeps the box on its first line.
        'group -ms-1 flex min-h-6 cursor-default items-baseline gap-1 text-body text-fg',
        'data-disabled:cursor-not-allowed data-disabled:opacity-55',
        className ?? '',
      ]
        .join(' ')
        .trimEnd()}
    >
      <span aria-hidden="true" className={hitAreaClass} data-hit-area="">
        <span className={boxClass}>
          <Icon className="size-3 opacity-0 group-data-selected:opacity-100" name="check" />
        </span>
      </span>
      <span className={labelHidden ? 'sr-only' : 'min-w-0'}>{label}</span>
    </AriaCheckbox>
  )
}
