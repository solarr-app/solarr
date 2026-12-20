import { describe, expect, it } from 'vite-plus/test'

import { deploymentBasePath, hostBaseUrl } from './deployment'

describe('deployment URL', () => {
  it('keeps root deployments unchanged', () => {
    expect(deploymentBasePath('/')).toBe('')
    expect(hostBaseUrl('/')).toBe(globalThis.location.origin)
  })

  it('normalizes a path deployment for the router and API client', () => {
    expect(deploymentBasePath('/user/solarr/')).toBe('/user/solarr')
    expect(hostBaseUrl('/user/solarr/')).toBe(`${globalThis.location.origin}/user/solarr`)
  })
})
