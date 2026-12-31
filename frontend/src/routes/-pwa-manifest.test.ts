import { readFileSync } from 'node:fs'
import path from 'node:path'

import { expect, test } from 'vite-plus/test'

import { Route } from './__root'

type ManifestIcon = {
  src: string
  sizes: string
  type: string
  purpose?: string
}

type WebManifest = {
  name: string
  short_name: string
  display: string
  start_url: string
  scope: string
  background_color: string
  theme_color: string
  icons: ManifestIcon[]
}

const publicDir = path.resolve(import.meta.dirname, '../../public')
const pngSignature = Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a])

function readPngDimensions(filePath: string): { height: number; width: number } {
  const bytes = readFileSync(filePath)
  expect(bytes.subarray(0, 8)).toEqual(pngSignature)
  return {
    width: bytes.readUInt32BE(16),
    height: bytes.readUInt32BE(20),
  }
}

test('manifest.webmanifest declares installable standalone metadata with relative URLs', () => {
  const raw = readFileSync(path.join(publicDir, 'manifest.webmanifest'), 'utf-8')
  const manifest = JSON.parse(raw) as WebManifest

  expect(manifest).toMatchObject({
    background_color: '#09090b',
    display: 'standalone',
    name: 'Solarr',
    scope: './',
    short_name: 'Solarr',
    start_url: './',
    theme_color: '#09090b',
  })

  expect(manifest.icons).toEqual([
    {
      purpose: 'any',
      sizes: '192x192',
      src: './icon-192.png',
      type: 'image/png',
    },
    {
      purpose: 'any',
      sizes: '512x512',
      src: './icon-512.png',
      type: 'image/png',
    },
    {
      purpose: 'maskable',
      sizes: '512x512',
      src: './icon-maskable-512.png',
      type: 'image/png',
    },
  ])
})

test('every manifest icon and apple-touch-icon exists as a valid PNG with exact dimensions', () => {
  const raw = readFileSync(path.join(publicDir, 'manifest.webmanifest'), 'utf-8')
  const manifest = JSON.parse(raw) as WebManifest

  for (const icon of manifest.icons) {
    expect(icon.src.startsWith('./')).toBe(true)
    const [expectedWidth, expectedHeight] = icon.sizes.split('x').map(Number)
    const filePath = path.resolve(publicDir, icon.src)
    expect(readPngDimensions(filePath)).toEqual({
      height: expectedHeight,
      width: expectedWidth,
    })
  }

  expect(readPngDimensions(path.join(publicDir, 'apple-touch-icon.png'))).toEqual({
    height: 180,
    width: 180,
  })
})

test('the root document head emits manifest, apple-touch-icon, and mobile PWA meta tags', async () => {
  const head = await Route.options.head?.({} as never)
  expect(head?.links).toEqual(
    expect.arrayContaining([
      { crossOrigin: 'use-credentials', href: '/manifest.webmanifest', rel: 'manifest' },
      { href: '/apple-touch-icon.png', rel: 'apple-touch-icon', sizes: '180x180' },
    ]),
  )
  expect(head?.meta).toEqual(
    expect.arrayContaining([
      { content: '#09090b', name: 'theme-color' },
      { content: 'yes', name: 'apple-mobile-web-app-capable' },
      { content: 'Solarr', name: 'apple-mobile-web-app-title' },
    ]),
  )
})
