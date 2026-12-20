/**
 * The Solarr mark: a half sun rising over a horizon that doubles as the bottom
 * edge of a screen. Construction rules live in DESIGN.md under Brand.
 *
 * Two drawings of the same mark, each on its own pixel grid. The full mark is
 * for 24px and up (the 36px sidebar and rail); its round rays blur into the
 * disc below about 20px, so the compact mark redraws them as square dots on a
 * 16px grid where every edge lands on a whole pixel. The favicon is the compact
 * drawing, and a test keeps `public/favicon.svg` on these exact shapes.
 */

export const markGeometry = {
  full: {
    viewBox: '0 0 24 24',
    disc: 'M5 16A7 7 0 0 1 19 16Z',
    horizon: { x: 1, y: 18, width: 22, height: 2, rx: 1 },
    rays: ['M12 6.75V4.25', 'M18.54 9.46L20.31 7.69', 'M5.46 9.46L3.69 7.69'],
  },
  compact: {
    viewBox: '0 0 16 16',
    disc: 'M3 11A5 5 0 0 1 13 11Z',
    horizon: { x: 1, y: 12, width: 14, height: 2, rx: 0 },
    rays: ['M7 2h2v2H7Z', 'M2 4h2v2H2Z', 'M12 4h2v2h-2Z'],
  },
} as const

export type MarkVariant = keyof typeof markGeometry

export type SolarrMarkProps = {
  /** Sizes the mark; it is square, so set one size utility such as `size-9`. */
  className?: string
  /** `compact` below 24px, where the full mark's rays stop reading as rays. */
  variant?: MarkVariant
  /**
   * The accessible name when the mark stands alone. Omit it beside the
   * visible product name, where a second "Solarr" would only be read twice.
   */
  label?: string | undefined
}

/**
 * The disc and rays take the accent, the horizon the ink, both as theme
 * tokens, so the mark follows light, dark and high contrast without variants.
 * Forced colours draw the whole mark in the system text colour; the gap
 * between disc and horizon keeps the two shapes apart.
 */
export function SolarrMark({ className, label, variant = 'full' }: Readonly<SolarrMarkProps>) {
  const shape = markGeometry[variant]
  const naming =
    label === undefined
      ? ({ 'aria-hidden': true } as const)
      : ({ 'aria-label': label, role: 'img' } as const)
  return (
    <svg
      className={['shrink-0', className].filter(Boolean).join(' ')}
      data-mark={variant}
      focusable="false"
      viewBox={shape.viewBox}
      xmlns="http://www.w3.org/2000/svg"
      {...naming}
    >
      <g className="fill-accent stroke-accent forced-colors:fill-[CanvasText] forced-colors:stroke-[CanvasText]">
        <path d={shape.disc} stroke="none" />
        {shape.rays.map((ray) =>
          variant === 'full' ? (
            <path d={ray} fill="none" key={ray} strokeLinecap="round" strokeWidth={2} />
          ) : (
            <path d={ray} key={ray} stroke="none" />
          ),
        )}
      </g>
      <rect className="fill-fg forced-colors:fill-[CanvasText]" {...shape.horizon} />
    </svg>
  )
}
