import { apiFetch } from './client'

export interface ExportConfig {
  video_codec: string
  video_bitrate: string
  audio_bitrate: string
  resolution: string | null
  background_mode: 'keep_low' | 'mute' | 'vocal_remove'
  genre: string
  series_context: string | null
  model: string
}

export const DEFAULT_EXPORT_CONFIG: ExportConfig = {
  video_codec: 'libx264',
  video_bitrate: '6M',
  audio_bitrate: '192k',
  resolution: null,
  background_mode: 'vocal_remove',
  genre: '',
  series_context: null,
  model: 'qwen/qwen3.8-max',
}

export interface ExportResponse {
  job_id: number
}

export interface ExportResult {
  final_video_path: string
  title: string
  description: string
  thumbnail_prompt: string
  has_thumbnail_image: boolean
}

export function exportEpisode(episodeId: number, config: ExportConfig): Promise<ExportResponse> {
  return apiFetch<ExportResponse>(`/episodes/${episodeId}/export`, {
    method: 'POST',
    body: JSON.stringify(config),
  })
}

export function getExportResult(episodeId: number): Promise<ExportResult> {
  return apiFetch<ExportResult>(`/episodes/${episodeId}/export-result`)
}
