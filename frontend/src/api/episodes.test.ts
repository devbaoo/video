import { afterEach, describe, expect, it, vi } from 'vitest'
import { createEpisode, listEpisodes } from './episodes'

describe('episodes api', () => {
  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('listEpisodes calls GET /projects/{id}/episodes', async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response(JSON.stringify([]), { status: 200 }))
    vi.stubGlobal('fetch', fetchMock)

    const result = await listEpisodes(7)

    expect(result).toEqual([])
    expect(fetchMock.mock.calls[0][0]).toBe('http://localhost:8000/projects/7/episodes')
  })

  it('createEpisode calls POST /projects/{id}/episodes with body', async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ episode_id: 1, job_id: 2 }), { status: 200 }),
    )
    vi.stubGlobal('fetch', fetchMock)

    const result = await createEpisode(7, { source_url: 'https://bilibili.com/x' })

    expect(result).toEqual({ episode_id: 1, job_id: 2 })
    const [url, init] = fetchMock.mock.calls[0]
    expect(url).toBe('http://localhost:8000/projects/7/episodes')
    expect(init.method).toBe('POST')
    expect(JSON.parse(init.body as string)).toEqual({ source_url: 'https://bilibili.com/x' })
  })
})
