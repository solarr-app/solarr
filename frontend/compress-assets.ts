import { readFile, writeFile } from 'node:fs/promises'
import path from 'node:path'
import { promisify } from 'node:util'
import { brotliCompress, constants, gzip } from 'node:zlib'

import type { Plugin } from 'vite'

const brotli = promisify(brotliCompress)
const gzipped = promisify(gzip)

/**
 * Write a `.br` and a `.gz` copy beside every file under `assets/`, which the
 * host serves as they are (ADR-0086). Browsers offer Brotli only over HTTPS and
 * on localhost, so both are needed.
 *
 * `index.html` has no copy: tools/hatch_build.py rewrites it after the build.
 */
export function compressAssets(): Plugin {
  return {
    name: 'solarr:compress-assets',
    apply: 'build',
    applyToEnvironment: (environment) => environment.name === 'client',
    writeBundle: {
      // Last, so the copies hold what every other plugin finished writing.
      order: 'post',
      sequential: true,
      async handler(options, bundle) {
        const directory = options.dir
        if (directory === undefined) this.error('the client build has no output directory')
        await Promise.all(
          Object.keys(bundle)
            .filter((name) => name.startsWith('assets/'))
            .map(async (name) => {
              const file = path.join(directory, name)
              const source = await readFile(file)
              const [br, gz] = await Promise.all([
                brotli(source, { params: { [constants.BROTLI_PARAM_SIZE_HINT]: source.length } }),
                gzipped(source, { level: constants.Z_BEST_COMPRESSION }),
              ])
              await Promise.all([writeFile(`${file}.br`, br), writeFile(`${file}.gz`, gz)])
            }),
        )
      },
    },
  }
}
