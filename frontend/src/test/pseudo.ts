import { setupI18n } from '@lingui/core'

import { messageKeys, type MessageKey } from '../i18n/catalog'
import { messages } from '../i18n/catalogs/en-XA/messages'
import { pseudoLocale } from '../i18n/locales'

const pseudoI18n = setupI18n({ locale: pseudoLocale, messages: { [pseudoLocale]: messages } })

/** Every message as `en-XA` renders it, for assertions; Lingui owns its contents. */
export const pseudoCatalog = Object.fromEntries(
  messageKeys.map((key) => [key, pseudoI18n.t(key)]),
) as Readonly<Record<MessageKey, string>>
