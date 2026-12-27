import { availableParallelism } from 'node:os'

import { defineConfig, lazyPlugins } from 'vite-plus'

import { compressAssets } from './compress-assets'

const webBasePath = process.env.SOLARR_WEB_BASE_PATH ?? '/'

export default defineConfig({
  base: webBasePath,
  // TanStack Start builds the prerender server and browser client in separate
  // Vite environments. Vite's built-in BASE_URL is `/` in the server pass and
  // that value can be folded into shared modules before the client pass sees
  // `base`. Keep the deployment prefix as our own build constant so both
  // passes compile the same value.
  define: {
    __SOLARR_WEB_BASE_PATH__: JSON.stringify(webBasePath),
  },
  build: {
    emptyOutDir: true,
    outDir: '../src/solarr/web',
  },
  fmt: {
    ignorePatterns: ['src/api/generated/**', 'src/i18n/catalogs/**', 'src/routeTree.gen.ts'],
    semi: false,
    singleQuote: true,
  },
  lint: {
    ignorePatterns: ['src/api/generated/**', 'src/i18n/catalogs/**', 'src/routeTree.gen.ts'],
    options: {
      typeAware: true,
      typeCheck: true,
    },
  },
  // Cached task wrappers over the built-ins (https://viteplus.dev/guide/cache).
  // `vp run check|test|build` replays the last successful run when nothing it
  // read has changed; the bare `vp check|test|build` always executes. Vite+ 1.9+
  // isolates cached tasks' environment by default, so callers share the cache
  // without stripping their shell environment.
  run: {
    tasks: {
      build: {
        command: 'vp build',
        cache: {
          // Vite+ hands a cached task only the variables named here, so the
          // deployment prefix must be both passed through and fingerprinted.
          env: ['SOLARR_WEB_BASE_PATH'],
          input: [{ auto: true }, { pattern: '!src/solarr/web/**', base: 'workspace' }],
          output: [{ pattern: 'src/solarr/web/**', base: 'workspace' }],
        },
      },
      check: {
        command: 'vp check',
      },
      test: {
        command: 'vp test run',
      },
    },
  },
  plugins:
    lazyPlugins(async () => {
      const [{ tanstackStart }, { default: viteReact }, { default: tailwindcss }] =
        await Promise.all([
          import('@tanstack/react-start/plugin/vite'),
          import('@vitejs/plugin-react'),
          import('@tailwindcss/vite'),
        ])
      return [
        tailwindcss(),
        tanstackStart({
          spa: {
            enabled: true,
            prerender: {
              crawlLinks: false,
              outputPath: '/index.html',
            },
          },
        }),
        // React Compiler, on the library page alone. There it cuts the time to select a
        // title in a long list by about a quarter for 1% more JavaScript. Compiling
        // everything adds 31% and makes nothing else measurably faster.
        viteReact({ compiler: { sources: ['src/features/library-page'] } }),
        compressAssets(),
      ]
    }) ?? [],
  server: {
    port: 3000,
    proxy: {
      '/api': 'http://127.0.0.1:8989',
    },
  },
  // TanStack prerender fetches this server during builds. In containers,
  // localhost can bind ::1 while Node fetch connects to 127.0.0.1.
  preview: {
    host: '127.0.0.1',
  },
  // The prerender server is bundled (ADR-0030), but only for a build. Inlining
  // every dependency into the dev SSR environment feeds CommonJS packages —
  // react, use-sync-external-store — to an ESM-only module runner, which fails
  // with "module is not defined" before the first render.
  ssr: {
    noExternal: process.argv.includes('build') ? true : [],
  },
  test: {
    environment: 'jsdom',
    // Threads, not forked processes: the default fork pool intermittently
    // fails to terminate a worker on this suite and drops that file's tests
    // from the run while still exiting 0 — a gate that silently covers less
    // than it says. Threads are also what the jsdom environment costs least in.
    pool: 'threads',
    // Node 24.19's compile cache intermittently crashes Vitest 5 workers in
    // V8 GC. Disable it in worker environments, retaining normal build caching.
    env: { NODE_DISABLE_COMPILE_CACHE: '1' },
    // Four workers once crashed natively on this host. Re-measured 2026-10-17
    // (16 cores): 4, 6 and 8 workers each ran all 559 tests clean, 11 runs in
    // all. 6 cuts wall time from ~60s to ~26s; 8 adds little beyond that.
    // Never more than the machine has cores: a hosted CI runner has two to four.
    maxWorkers: Math.min(6, availableParallelism()),
    setupFiles: ['./vitest.setup.ts'],
    // Interaction-heavy React Aria pages can cross Vitest's 5 s default when
    // every jsdom file runs under the pre-push hook's concurrent system load.
    // The hosted CI runner is several times slower than a workstation: tests that
    // take a second or two locally reach 8-10s there.
    testTimeout: 30_000,
  },
})
