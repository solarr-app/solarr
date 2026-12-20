import axe from 'axe-core'

/**
 * Phase 3 treats serious and critical axe findings as failures on every covered
 * surface. Colour contrast is checked in the token definitions rather than here:
 * jsdom applies no stylesheet, so axe cannot see a rendered colour.
 */
export async function expectNoAccessibilityViolations(container: Element): Promise<void> {
  const results = await axe.run(container, {
    // label-content-name-mismatch (WCAG 2.5.3) is experimental, so off by
    // default: an accessible name must contain the control's visible text.
    rules: {
      'color-contrast': { enabled: false },
      'label-content-name-mismatch': { enabled: true },
    },
  })
  const blocking = results.violations.filter(
    (violation) => violation.impact === 'serious' || violation.impact === 'critical',
  )
  if (blocking.length > 0) {
    const report = blocking
      .map((violation) => `${violation.id} (${String(violation.impact)}): ${violation.help}`)
      .join('\n')
    throw new Error(`accessibility violations found:\n${report}`)
  }
}
