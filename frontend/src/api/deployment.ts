/** The URL prefix the browser bundle was built to live beneath. */
export function deploymentBasePath(base = __SOLARR_WEB_BASE_PATH__): string {
  const prefixed = base.startsWith('/') ? base : `/${base}`
  return prefixed === '/' ? '' : prefixed.replace(/\/+$/, '')
}

/** Same-origin API base, including the deployment prefix when one was built in. */
export function hostBaseUrl(base = __SOLARR_WEB_BASE_PATH__): string {
  const origin = globalThis.location?.origin ?? 'http://solarr.invalid'
  return `${origin}${deploymentBasePath(base)}`
}
