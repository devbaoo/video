import { apiFetch } from './client'
import type { SubtitleLine } from './subtitles'

export interface TranslateRequest {
  tone: string
  model: string
  target_language: string
}

export interface TranslateResponse {
  job_id: number
}

export function translateTrack(trackId: number, payload: TranslateRequest): Promise<TranslateResponse> {
  return apiFetch<TranslateResponse>(`/subtitles/${trackId}/translate`, {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export function listSubtitleLines(trackId: number): Promise<SubtitleLine[]> {
  return apiFetch<SubtitleLine[]>(`/subtitles/${trackId}/lines`)
}

export function updateSubtitleLine(trackId: number, index: number, text: string): Promise<SubtitleLine> {
  return apiFetch<SubtitleLine>(`/subtitles/${trackId}/lines/${index}`, {
    method: 'PATCH',
    body: JSON.stringify({ text }),
  })
}
