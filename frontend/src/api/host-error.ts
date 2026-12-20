import { client } from './generated/client.gen'

/**
 * The host's own words, as something the UI can show and reason about.
 *
 * The generated client throws whatever the response body parsed to — for this
 * host, `{"detail": "..."}` — rather than an `Error`. A view layer that checks
 * `instanceof Error` therefore silently discards every diagnostic the host
 * sent and renders its generic fallback instead, which is the opposite of what
 * this surface exists to do. One error interceptor normalizes the shape once,
 * for reads and writes alike, so no call site can forget to.
 *
 * The status is kept because it is what separates "try again" from "this
 * request was wrong": retrying a 422 twice re-sends a rejection the host will
 * keep making, and only delays showing a person why.
 */
export class HostError extends Error {
  readonly status: number
  /** Seconds the host asked a throttled caller to wait (`Retry-After`), if it said. */
  readonly retryAfter: number | null
  /**
   * A refusal the host stated as fields rather than only a sentence —
   * `{"code": …}` plus whatever it named or counted — or `null` when it sent
   * only words.
   */
  readonly detail: Readonly<Record<string, unknown>> | null

  constructor(
    message: string,
    status: number,
    retryAfter: number | null = null,
    detail: Readonly<Record<string, unknown>> | null = null,
  ) {
    super(message)
    this.name = 'HostError'
    this.status = status
    this.retryAfter = retryAfter
    this.detail = detail
  }
}

/**
 * The fields of a refusal the host coded `code`, or `null` for any other
 * failure. A caller that knows the rule reads what the host named or counted
 * and says it in its own words, where those words belong.
 */
export function codedRefusal(
  error: Error | null,
  code: string,
): Readonly<Record<string, unknown>> | null {
  return error instanceof HostError && error.detail?.['code'] === code ? error.detail : null
}

/**
 * Whether the host refused because the signed-in role lacks a permission.
 *
 * Not every 403 is that: an unreadable folder and a cross-origin write are
 * refused with 403 as well, and telling a person their role is the problem
 * there would send them to an administrator who cannot help. The host words a
 * permission refusal "this requires …" (ADR-0054), and only that is read as one.
 */
export function isPermissionRefusal(error: unknown): boolean {
  return (
    error instanceof HostError && error.status === 403 && error.message.startsWith('this requires')
  )
}

/**
 * A refusal said in the caller's words.
 *
 * Where a write can break only one rule, the host's own wording names that
 * rule in its own (untranslated) terms, not what to do about it. The caller
 * knows the rule, so a refusal with that status is replaced by its sentence;
 * any other failure is passed through.
 */
export function explainedRefusal(error: Error | null, message: string, status = 409): Error | null {
  return error instanceof HostError && error.status === status ? new Error(message) : error
}

function retryAfterSeconds(response: Response | undefined): number | null {
  const header = response?.headers.get('Retry-After')
  if (header === null || header === undefined) return null
  const seconds = Number(header)
  return Number.isFinite(seconds) && seconds >= 0 ? seconds : null
}

type Record_ = Readonly<Record<string, unknown>>

function record(value: unknown): Record_ {
  return typeof value === 'object' && value !== null ? (value as Record_) : {}
}

/**
 * The message a host answer carries, or the caller's own words when it carries
 * none.
 *
 * FastAPI states a refusal as a `detail` string, and a validation failure as a
 * list of `{loc, msg, type}` objects. Both are the host explaining itself, so
 * both are read; anything else becomes an empty message and the caller shows
 * its own words rather than inventing the host's.
 */
export function hostMessage(value: unknown, fallback = ''): string {
  return read(value) || fallback
}

function read(value: unknown): string {
  if (value instanceof Error) return value.message
  if (typeof value === 'string') return value
  const source = record(value)
  const detail = source.detail ?? source.message
  if (typeof detail === 'string') return detail
  // A coded refusal still carries the host's sentence, for a caller that has no
  // words of its own for it.
  if (!Array.isArray(detail)) {
    const coded = record(detail).message
    return typeof coded === 'string' ? coded : ''
  }
  return detail
    .map((entry) => {
      const item = record(entry)
      return typeof item.msg === 'string' ? item.msg : ''
    })
    .filter((message) => message.length > 0)
    .join('; ')
}

/** A `detail` the host sent as an object with a `code`, as the fields it is. */
function codedDetail(value: unknown): Readonly<Record<string, unknown>> | null {
  const detail = record(record(value).detail)
  return typeof detail.code === 'string' ? detail : null
}

/** Whether repeating a request could plausibly answer differently. */
function isTransient(error: unknown): boolean {
  if (!(error instanceof HostError)) return true
  return error.status >= 500 || error.status === 0
}

/**
 * Retry an idempotent operation, but only where retrying is an answer.
 *
 * Idempotence is what makes repeating safe; it does not make repeating useful.
 * A refused request is refused again.
 */
export function retryTransient(failureCount: number, error: Error): boolean {
  return failureCount < 2 && isTransient(error)
}

let installed = false

/**
 * Register the normalizer on the client every generated operation uses.
 *
 * Called from the request-option builders rather than at import time, so the
 * registration is an explicit step of making a request instead of a side
 * effect of loading a module. It is idempotent, because it happens per call.
 */
export function installHostErrors(): void {
  if (installed) return
  installed = true
  // A network failure produces no response at all, and carries status 0: there
  // was no answer to disbelieve, so repeating the request is worth doing.
  client.interceptors.error.use((error: unknown, response: Response | undefined): unknown => {
    if (error instanceof Error) return error
    return new HostError(
      hostMessage(error),
      response?.status ?? 0,
      retryAfterSeconds(response),
      codedDetail(error),
    )
  })
}
