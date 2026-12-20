import { setupI18n } from '@lingui/core'

import { messages as sourceMessages } from './catalogs/en/messages'
import type { messageDescriptors } from './message-manifest'

export type MessageKey = keyof typeof messageDescriptors

const sourceI18n = setupI18n({ locale: 'en', messages: { en: sourceMessages } })

export const messageKeys = Object.keys(sourceMessages) as MessageKey[]

/** Compatibility projection for tests and non-provider fallback copy. */
export const english = Object.fromEntries(
  messageKeys.map((key) => [key, sourceI18n.t(key)]),
) as Readonly<Record<MessageKey, string>>
