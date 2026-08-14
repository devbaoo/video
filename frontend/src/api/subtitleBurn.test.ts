import { afterEach, describe, expect, it, vi } from 'vitest'
import { burnSubtitle, DEFAULT_SUBTITLE_STYLE } from './subtitleBurn'

describe('subtitleBurn api', () => {
  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('burnSubtitle posts vi_track_id + style to POST /episodes/{id}/subtitle-burn', async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response(JSON.stringify({ job_id: 42 }), { status: 200 }))
    vi.stubGlobal('fetch', fetchMock)

    const result = await burnSubtitle(3, { vi_track_id: 7, style: DEFAULT_SUBTITLE_STYLE })

    expect(result).toEqual({ job_id: 42 })
    const [url, init] = fetchMock.mock.calls[0]
    expect(url).toBe('http://localhost:8000/episodes/3/subtitle-burn')
    expect(init.method).toBe('POST')
    expect(JSON.parse(init.body)).toEqual({ vi_track_id: 7, style: DEFAULT_SUBTITLE_STYLE })
  })
})
