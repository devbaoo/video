import { afterEach, describe, expect, it, vi } from 'vitest'
import { generateTts, previewTtsLine } from './tts'
import { ApiError } from './client'

describe('tts api', () => {
  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('generateTts posts vi_track_id + voice to POST /episodes/{id}/tts', async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response(JSON.stringify({ job_id: 9 }), { status: 200 }))
    vi.stubGlobal('fetch', fetchMock)

    const result = await generateTts(4, { vi_track_id: 11, voice: 'vi-VN-HoaiMyNeural' })

    expect(result).toEqual({ job_id: 9 })
    const [url, init] = fetchMock.mock.calls[0]
    expect(url).toBe('http://localhost:8000/episodes/4/tts')
    expect(init.method).toBe('POST')
    expect(JSON.parse(init.body)).toEqual({ vi_track_id: 11, voice: 'vi-VN-HoaiMyNeural' })
  })

  it('previewTtsLine posts line_index + voice and returns the audio blob', async () => {
    const blob = new Blob(['fake-mp3'], { type: 'audio/mpeg' })
    const fetchMock = vi.fn().mockResolvedValue(new Response(blob, { status: 200 }))
    vi.stubGlobal('fetch', fetchMock)

    const result = await previewTtsLine(4, { line_index: 3, voice: 'vi-VN-NamMinhNeural' })

    expect(result).toBeInstanceOf(Blob)
    const [url, init] = fetchMock.mock.calls[0]
    expect(url).toBe('http://localhost:8000/episodes/4/tts/preview')
    expect(init.method).toBe('POST')
    expect(JSON.parse(init.body)).toEqual({ line_index: 3, voice: 'vi-VN-NamMinhNeural' })
  })

  it('previewTtsLine throws ApiError on non-ok response', async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response('line not found', { status: 404 }))
    vi.stubGlobal('fetch', fetchMock)

    await expect(previewTtsLine(4, { line_index: 99, voice: 'vi-VN-HoaiMyNeural' })).rejects.toBeInstanceOf(
      ApiError,
    )
  })
})
