import { afterEach, describe, expect, it, vi } from 'vitest'
import { createProject, listProjects } from './projects'

describe('projects api', () => {
  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('listProjects calls GET /projects', async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify([{ id: 1, name: 'A', series_name: null }]), { status: 200 }),
    )
    vi.stubGlobal('fetch', fetchMock)

    const result = await listProjects()

    expect(result).toEqual([{ id: 1, name: 'A', series_name: null }])
    const [url, init] = fetchMock.mock.calls[0]
    expect(url).toBe('http://localhost:8000/projects')
    expect(init.method).toBeUndefined()
  })

  it('createProject calls POST /projects with body', async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ id: 2, name: 'B', series_name: 'S' }), { status: 200 }),
    )
    vi.stubGlobal('fetch', fetchMock)

    const result = await createProject({ name: 'B', series_name: 'S' })

    expect(result).toEqual({ id: 2, name: 'B', series_name: 'S' })
    const [url, init] = fetchMock.mock.calls[0]
    expect(url).toBe('http://localhost:8000/projects')
    expect(init.method).toBe('POST')
    expect(JSON.parse(init.body as string)).toEqual({ name: 'B', series_name: 'S' })
  })
})
