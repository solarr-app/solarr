import { defineConfig } from '@lingui/conf'
import { formatter } from '@lingui/format-po'

export default defineConfig({
  catalogs: [
    {
      include: ['<rootDir>/src'],
      path: '<rootDir>/src/i18n/catalogs/{locale}/messages',
    },
  ],
  compileNamespace: 'es',
  // Origins without line numbers: a new message changes only its own entries.
  format: formatter({ lineNumbers: false }),
  fallbackLocales: { default: 'en' },
  locales: ['en', 'en-XA'],
  pseudoLocale: {
    append: '⟧',
    extend: 0.35,
    locale: 'en-XA',
    prepend: '⟦',
  },
  sourceLocale: 'en',
})
