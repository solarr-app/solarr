import { defineConfig } from 'vite-plus'

export default defineConfig({
  defaultPackage: './frontend',
  fmt: {
    ignorePatterns: [
      '**/*',
      '!frontend',
      '!frontend/**',
      'frontend/src/api/generated/**',
      'frontend/src/i18n/catalogs/**',
      'frontend/src/routeTree.gen.ts',
    ],
    semi: false,
    singleQuote: true,
  },
  lint: {
    ignorePatterns: [
      'frontend/src/api/generated/**',
      'frontend/src/i18n/catalogs/**',
      'frontend/src/routeTree.gen.ts',
      'src/solarr/web/**',
    ],
    options: {
      typeAware: true,
      typeCheck: true,
    },
  },
  test: {
    environment: 'jsdom',
    setupFiles: ['./frontend/vitest.setup.ts'],
  },
})
