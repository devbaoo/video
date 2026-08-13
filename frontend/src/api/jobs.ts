import { apiFetch } from './client'
import type { Job } from './episodes'

export function retryJob(jobId: number): Promise<Job> {
  return apiFetch<Job>(`/jobs/${jobId}/retry`, { method: 'POST' })
}
