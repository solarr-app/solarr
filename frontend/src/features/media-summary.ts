import type { MediaFacts } from '../api/media-analysis'

/**
 * Codec and HDR names as players and release names write them. They are
 * proper names, not words to translate.
 */
const VIDEO_CODECS: Readonly<Record<string, string>> = {
  av1: 'AV1',
  h264: 'H.264',
  hevc: 'HEVC',
  mpeg2video: 'MPEG-2',
  mpeg4: 'MPEG-4',
  vc1: 'VC-1',
  vp9: 'VP9',
  vvc: 'VVC',
}

const AUDIO_CODECS: Readonly<Record<string, string>> = {
  aac: 'AAC',
  ac3: 'AC3',
  dts: 'DTS',
  eac3: 'EAC3',
  flac: 'FLAC',
  mp3: 'MP3',
  opus: 'Opus',
  truehd: 'TrueHD',
  vorbis: 'Vorbis',
}

const HDR: Readonly<Record<string, string>> = {
  'dolby-vision': 'Dolby Vision',
  'dolby-vision-hdr10': 'Dolby Vision HDR10',
  'dolby-vision-hdr10-plus': 'Dolby Vision HDR10+',
  'dolby-vision-hlg': 'Dolby Vision HLG',
  'dolby-vision-sdr': 'Dolby Vision SDR',
  hdr10: 'HDR10',
  'hdr10-plus': 'HDR10+',
  hlg10: 'HLG',
  pq10: 'PQ10',
}

export type MediaSummary = {
  /** Distinct audio languages, in stream order; empty when none is stated. */
  audioLanguages: readonly string[]
  subtitleLanguages: readonly string[]
  /** Resolution, codec, HDR and the first audio track, as one line of facts. */
  technical: readonly string[]
}

function distinct(values: readonly string[]): readonly string[] {
  return [...new Set(values.filter((value) => value.trim() !== ''))]
}

export function mediaSummary(media: MediaFacts): MediaSummary {
  const technical: string[] = []
  const video = media.video
  if (video !== null && video !== undefined) {
    if (video.width > 0 && video.height > 0) technical.push(`${video.width}×${video.height}`)
    technical.push(VIDEO_CODECS[video.codec] ?? video.codec.toUpperCase())
    const hdr = HDR[video.hdr]
    if (hdr !== undefined) technical.push(hdr)
  }
  const audio = media.audio[0]
  if (audio !== undefined) {
    const codec = AUDIO_CODECS[audio.codec] ?? audio.codec.toUpperCase()
    const layout = /^\d\.\d/.exec(audio.channel_layout)?.[0]
    technical.push(layout === undefined ? codec : `${codec} ${layout}`)
  }
  return {
    audioLanguages: distinct(media.audio.map((track) => track.language)),
    subtitleLanguages: distinct(media.subtitles.map((track) => track.language)),
    technical,
  }
}
