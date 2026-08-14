import { API_BASE_URL } from './client'

export function frameUrl(episodeId: number, timestamp: number): string {
  return `${API_BASE_URL}/episodes/${episodeId}/frame?timestamp=${timestamp}`
}
