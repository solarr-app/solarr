#!/usr/bin/env node
// Preview the working-tree SPA against a deployed Solarr's real data, read-only.
//
// Starts a relay on 127.0.0.1:8989 (where the Vite dev proxy sends `/api`)
// that forwards only GET/HEAD and the session login to the deployed host, and
// refuses every other method with 403. Then starts the Vite dev server. Sign
// in at the printed URL with an account on the deployed host; the password is
// typed in the browser and never passes through this script's arguments or
// files.
//
//   node tools/prod_preview.mjs [--upstream URL] [--port 5199]
//
// Ctrl-C stops both. Refused requests are logged as `REFUSED METHOD /path`.
import { spawn } from 'node:child_process'
import http from 'node:http'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { parseArgs } from 'node:util'

const { values } = parseArgs({
  options: {
    upstream: {
      type: 'string',
      default: process.env.SOLARR_PREVIEW_UPSTREAM,
    },
    port: { type: 'string', default: '5199' },
  },
})
if (!values.upstream) {
  console.error('Set SOLARR_PREVIEW_UPSTREAM or pass --upstream with the deployment URL.')
  process.exit(1)
}
const upstream = values.upstream.replace(/\/+$/, '')
const RELAY_PORT = 8989 // fixed by `server.proxy` in frontend/vite.config.ts
const SESSION_LOGIN = '/api/v1/session'
const DROPPED_RESPONSE_HEADERS = new Set([
  'content-encoding',
  'content-length',
  'transfer-encoding',
  'set-cookie',
  'connection',
])

function allowed(req) {
  return ['GET', 'HEAD'].includes(req.method) || (req.method === 'POST' && req.url === SESSION_LOGIN)
}

// The deployed host sets its cookie for its subpath over HTTPS; rewrite it so
// the browser sends it back to the http://localhost dev origin.
function localCookie(cookie) {
  return cookie
    .replace(/;\s*Path=[^;]*/i, '; Path=/')
    .replace(/;\s*Domain=[^;]*/i, '')
    .replace(/;\s*Secure/i, '')
}

const relay = http.createServer(async (req, res) => {
  if (!allowed(req)) {
    console.log('REFUSED', req.method, req.url)
    res.writeHead(403, { 'content-type': 'application/json' })
    res.end('{"detail":"read-only preview relay"}')
    return
  }
  const chunks = []
  for await (const chunk of req) chunks.push(chunk)
  const headers = { ...req.headers }
  delete headers.host
  delete headers['accept-encoding']
  delete headers.connection
  try {
    const up = await fetch(upstream + req.url, {
      method: req.method,
      headers,
      body: chunks.length ? Buffer.concat(chunks) : undefined,
      redirect: 'manual',
    })
    const out = {}
    up.headers.forEach((value, key) => {
      if (!DROPPED_RESPONSE_HEADERS.has(key)) out[key] = value
    })
    const cookies = up.headers.getSetCookie().map(localCookie)
    if (cookies.length) out['set-cookie'] = cookies
    res.writeHead(up.status, out)
    if ((up.headers.get('content-type') ?? '').includes('event-stream') && up.body) {
      for await (const chunk of up.body) res.write(chunk)
      res.end()
      return
    }
    res.end(Buffer.from(await up.arrayBuffer()))
  } catch (error) {
    res.writeHead(502, { 'content-type': 'text/plain' })
    res.end(String(error))
  }
})

relay.on('error', (error) => {
  if (error.code === 'EADDRINUSE') {
    console.error(`Port ${RELAY_PORT} is in use (a local Solarr host or another preview?). Stop it first.`)
  } else {
    console.error(error)
  }
  process.exit(1)
})

relay.listen(RELAY_PORT, '127.0.0.1', () => {
  console.log(`Read-only relay: 127.0.0.1:${RELAY_PORT} -> ${upstream}`)
  const frontend = join(dirname(fileURLToPath(import.meta.url)), '..', 'frontend')
  const vite = spawn(join(frontend, 'node_modules', '.bin', 'vp'), ['dev', '--port', values.port], {
    cwd: frontend,
    stdio: 'inherit',
  })
  console.log(`Open http://localhost:${values.port} and sign in with an account on the deployed host.`)
  const stop = () => {
    vite.kill('SIGTERM')
    relay.close()
  }
  process.on('SIGINT', stop)
  process.on('SIGTERM', stop)
  vite.on('exit', (code) => {
    relay.close()
    process.exit(code ?? 0)
  })
})
