import { StartClient } from '@tanstack/react-start/client'
import { StrictMode, startTransition } from 'react'
import { hydrateRoot } from 'react-dom/client'

import { loadCatalog } from './i18n/catalog-loader'
import { detectLocale } from './i18n/locales'

/**
 * TanStack Start's own client entry, plus the reader's catalog.
 *
 * The prerendered frame stays on screen until the catalog is here. Hydrating
 * first would draw the navigation in English and then change it. Not a
 * top-level `await`: the lazy pages import from this file's chunk.
 */
void loadCatalog(detectLocale(globalThis.location.search, globalThis.navigator.languages)).then(
  () => {
    startTransition(() => {
      hydrateRoot(
        document,
        <StrictMode>
          <StartClient />
        </StrictMode>,
      )
    })
  },
)
