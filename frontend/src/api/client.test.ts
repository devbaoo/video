import { afterEach, describe, expect, it, vi } from 'vitest'
import { apiFetch, ApiError } from './client'

describe('apiFetch', () => {
  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('returns parsed JSON on success', async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ id: 1 }), { status: 200 }),
    )
    vi.stubGlobal('fetch', fetchMock)

    const result = await apiFetch<{ id: number }>('/projects')

    expect(result).toEqual({ id: 1 })
    expect(fetchMock).toHaveBeenCalledWith(
      'http://localhost:8000/projects',
      expect.objectContaining({ headers: expect.objectContaining({ 'Content-Type': 'application/json' }) }),
    )
  })

  it('throws ApiError with status and body text on non-ok response', async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response('project not found', { status: 404, statusText: 'Not Found' }),
    )
    vi.stubGlobal('fetch', fetchMock)

    await expect(apiFetch('/projects/999')).rejects.toMatchObject({
      status: 404,
      message: 'project not found',
    })
  })

  it('is an instance of ApiError on failure', async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response('', { status: 500 }))
    vi.stubGlobal('fetch', fetchMock)

    await expect(apiFetch('/projects')).rejects.toBeInstanceOf(ApiError)
  })
})
