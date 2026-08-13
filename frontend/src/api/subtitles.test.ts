import { afterEach, describe, expect, it, vi } from 'vitest'
import { importSubtitle, listSubtitles, transcribeEpisode } from './subtitles'

describe('subtitles api', () => {
  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('transcribeEpisode calls POST /episodes/{id}/subtitles/transcribe', async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response(JSON.stringify({ job_id: 9 }), { status: 200 }))
    vi.stubGlobal('fetch', fetchMock)

    const result = await transcribeEpisode(3)

    expect(result).toEqual({ job_id: 9 })
    const [url, init] = fetchMock.mock.calls[0]
    expect(url).toBe('http://localhost:8000/episodes/3/subtitles/transcribe')
    expect(init.method).toBe('POST')
  })

  it('importSubtitle posts multipart form data without a manual Content-Type header', async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(
        JSON.stringify({
          id: 1,
          episode_id: 3,
          language: 'zh',
          source: 'import',
          file_path: '/data/sub.srt',
          created_at: '2026-08-13T00:00:00Z',
          lines: [],
        }),
        { status: 200 },
      ),
    )
    vi.stubGlobal('fetch', fetchMock)
    const file = new File(['1\n00:00:00,000 --> 00:00:01,000\n你好\n'], 'sub.srt', { type: 'text/plain' })

    const result = await importSubtitle(3, file)

    expect(result.source).toBe('import')
    const [url, init] = fetchMock.mock.calls[0]
    expect(url).toBe('http://localhost:8000/episodes/3/subtitles/import')
    expect(init.method).toBe('POST')
    expect(init.body).toBeInstanceOf(FormData)
    expect(init.headers).toBeUndefined()
  })

  it('importSubtitle throws ApiError on non-ok response', async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response('invalid srt format', { status: 400 }))
    vi.stubGlobal('fetch', fetchMock)
    const file = new File(['garbage'], 'sub.srt', { type: 'text/plain' })

    await expect(importSubtitle(3, file)).rejects.toThrow('invalid srt format')
  })

  it('listSubtitles calls GET /episodes/{id}/subtitles', async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response(JSON.stringify([]), { status: 200 }))
    vi.stubGlobal('fetch', fetchMock)

    const result = await listSubtitles(3)

    expect(result).toEqual([])
    expect(fetchMock.mock.calls[0][0]).toBe('http://localhost:8000/episodes/3/subtitles')
  })
})
