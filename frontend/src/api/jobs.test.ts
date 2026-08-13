import { afterEach, describe, expect, it, vi } from 'vitest'
import { retryJob } from './jobs'

describe('jobs api', () => {
  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('retryJob calls POST /jobs/{id}/retry', async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(
        JSON.stringify({ id: 3, job_type: 'download', status: 'pending', progress_percent: 0, error_message: null }),
        { status: 200 },
      ),
    )
    vi.stubGlobal('fetch', fetchMock)

    const result = await retryJob(3)

    expect(result.status).toBe('pending')
    const [url, init] = fetchMock.mock.calls[0]
    expect(url).toBe('http://localhost:8000/jobs/3/retry')
    expect(init.method).toBe('POST')
  })
})
