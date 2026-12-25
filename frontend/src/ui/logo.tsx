/**
 * The Solarr mark: a sun rising behind the spines on a shelf. Spines rather than
 * any one medium's shape, because the library is not only films and series.
 * Construction rules live in DESIGN.md under Brand.
 *
 * One drawing serves every size: apart from the sun's curve, every edge lies on
 * the 16px grid. The favicon is a static copy, and a test keeps
 * `public/favicon.svg` on these exact shapes.
 */

export const markGeometry = {
  viewBox: '0 0 16 16',
  // A disc of radius 6 on (8, 7), cut one unit clear of every spine. The cut is
  // in the path, not a mask, so the gap shows whatever surface is behind it.
  sun: 'M2.084 8A6 6 0 1 1 13.196 10H13V7H9V9H7V6H3V8Z',
  spines: ['M1 9h2v6H1Z', 'M4 7h2v8H4Z', 'M7 10h2v5H7Z', 'M10 8h2v7h-2Z', 'M13 11h2v4h-2Z'],
} as const

export type SolarrMarkProps = {
  /** Sizes the mark; it is square, so set one size utility such as `size-9`. */
  className?: string
  /**
   * The accessible name when the mark stands alone. Omit it beside the
   * visible product name, where a second "Solarr" would only be read twice.
   */
  label?: string | undefined
}

/**
 * The sun takes the accent, the spines the ink, both as theme tokens, so the
 * mark follows light, dark and high contrast without variants. Forced colours
 * draw the whole mark in the system text colour; the gap between sun and
 * spines keeps the shapes apart.
 */
export function SolarrMark({ className, label }: Readonly<SolarrMarkProps>) {
  const naming =
    label === undefined
      ? ({ 'aria-hidden': true } as const)
      : ({ 'aria-label': label, role: 'img' } as const)
  return (
    <svg
      className={['shrink-0', className].filter(Boolean).join(' ')}
      data-mark=""
      focusable="false"
      viewBox={markGeometry.viewBox}
      xmlns="http://www.w3.org/2000/svg"
      {...naming}
    >
      <path className="fill-accent forced-colors:fill-[CanvasText]" d={markGeometry.sun} />
      <g className="fill-fg forced-colors:fill-[CanvasText]">
        {markGeometry.spines.map((spine) => (
          <path d={spine} key={spine} />
        ))}
      </g>
    </svg>
  )
}
