import { apiFetch } from './client'

export interface Keyframe {
  timestamp: number
  x: number
  y: number
  w: number
  h: number
}

export interface BlurRegion {
  id: number
  episode_id: number
  keyframes_json: Keyframe[]
  start_time_seconds: number
  end_time_seconds: number
  created_at: string
}

export interface BlurRegionPayload {
  keyframes: Keyframe[]
}

export interface BlurRenderResponse {
  job_id: number
}

export function listBlurRegions(episodeId: number): Promise<BlurRegion[]> {
  return apiFetch<BlurRegion[]>(`/episodes/${episodeId}/blur-regions`)
}

export function createBlurRegion(
  episodeId: number,
  payload: BlurRegionPayload,
): Promise<BlurRegion> {
  return apiFetch<BlurRegion>(`/episodes/${episodeId}/blur-regions`, {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export function updateBlurRegion(
  regionId: number,
  payload: BlurRegionPayload,
): Promise<BlurRegion> {
  return apiFetch<BlurRegion>(`/blur-regions/${regionId}`, {
    method: 'PUT',
    body: JSON.stringify(payload),
  })
}

export function deleteBlurRegion(regionId: number): Promise<void> {
  return apiFetch<void>(`/blur-regions/${regionId}`, { method: 'DELETE' })
}

export function renderBlurRegions(episodeId: number): Promise<BlurRenderResponse> {
  return apiFetch<BlurRenderResponse>(`/episodes/${episodeId}/blur-regions/render`, {
    method: 'POST',
  })
}
