import { API_BASE_URL } from './client'

export function videoUrl(episodeId: number): string {
  return `${API_BASE_URL}/episodes/${episodeId}/video`
}

export function blurredVideoUrl(episodeId: number): string {
  return `${API_BASE_URL}/episodes/${episodeId}/video?blurred=true`
}
