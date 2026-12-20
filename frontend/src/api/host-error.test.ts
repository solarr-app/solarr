import { expect, test } from 'vite-plus/test'

import { explainedRefusal, HostError } from './host-error'

test('only the refusal the caller can explain is replaced by its sentence', () => {
  const conflict = new HostError('root folder already exists', 409)
  expect(explainedRefusal(conflict, 'Already a root folder.')?.message).toBe(
    'Already a root folder.',
  )
  // Any other status is the host explaining something else, in its own words.
  const invalid = new HostError('path must be absolute', 422)
  expect(explainedRefusal(invalid, 'Already a root folder.')).toBe(invalid)
  expect(explainedRefusal(invalid, 'Still in use.', 422)?.message).toBe('Still in use.')
  const network = new Error('Failed to fetch')
  expect(explainedRefusal(network, 'Already a root folder.')).toBe(network)
  expect(explainedRefusal(null, 'Already a root folder.')).toBeNull()
})
