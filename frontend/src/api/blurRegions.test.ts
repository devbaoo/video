import { afterEach, describe, expect, it, vi } from 'vitest'
import {
  createBlurRegion,
  deleteBlurRegion,
  listBlurRegions,
  renderBlurRegions,
  updateBlurRegion,
} from './blurRegions'

const SAMPLE_REGION = {
  id: 1,
  episode_id: 3,
  keyframes_json: [{ timestamp: 1, x: 10, y: 20, w: 30, h: 40 }],
  start_time_seconds: 1,
  end_time_seconds: 1,
  created_at: '2026-08-13T00:00:00Z',
}

describe('blurRegions api', () => {
  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('listBlurRegions calls GET /episodes/{id}/blur-regions', async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response(JSON.stringify([SAMPLE_REGION]), { status: 200 }))
    vi.stubGlobal('fetch', fetchMock)

    const result = await listBlurRegions(3)

    expect(result).toEqual([SAMPLE_REGION])
    expect(fetchMock.mock.calls[0][0]).toBe('http://localhost:8000/episodes/3/blur-regions')
  })

  it('createBlurRegion posts keyframes to POST /episodes/{id}/blur-regions', async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response(JSON.stringify(SAMPLE_REGION), { status: 200 }))
    vi.stubGlobal('fetch', fetchMock)

    const result = await createBlurRegion(3, { keyframes: SAMPLE_REGION.keyframes_json })

    expect(result).toEqual(SAMPLE_REGION)
    const [url, init] = fetchMock.mock.calls[0]
    expect(url).toBe('http://localhost:8000/episodes/3/blur-regions')
    expect(init.method).toBe('POST')
    expect(JSON.parse(init.body)).toEqual({ keyframes: SAMPLE_REGION.keyframes_json })
  })

  it('updateBlurRegion puts keyframes to PUT /blur-regions/{id}', async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response(JSON.stringify(SAMPLE_REGION), { status: 200 }))
    vi.stubGlobal('fetch', fetchMock)

    await updateBlurRegion(1, { keyframes: SAMPLE_REGION.keyframes_json })

    const [url, init] = fetchMock.mock.calls[0]
    expect(url).toBe('http://localhost:8000/blur-regions/1')
    expect(init.method).toBe('PUT')
  })

  it('deleteBlurRegion calls DELETE /blur-regions/{id}', async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response(null, { status: 204 }))
    vi.stubGlobal('fetch', fetchMock)

    await deleteBlurRegion(1)

    const [url, init] = fetchMock.mock.calls[0]
    expect(url).toBe('http://localhost:8000/blur-regions/1')
    expect(init.method).toBe('DELETE')
  })

  it('renderBlurRegions calls POST /episodes/{id}/blur-regions/render', async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response(JSON.stringify({ job_id: 9 }), { status: 200 }))
    vi.stubGlobal('fetch', fetchMock)

    const result = await renderBlurRegions(3)

    expect(result).toEqual({ job_id: 9 })
    const [url, init] = fetchMock.mock.calls[0]
    expect(url).toBe('http://localhost:8000/episodes/3/blur-regions/render')
    expect(init.method).toBe('POST')
  })
})
