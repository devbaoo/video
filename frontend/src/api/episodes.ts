import { apiFetch } from './client'

export type SourcePlatform = 'douyin' | 'bilibili'
export type EpisodeStatus = 'pending' | 'downloading' | 'ready' | 'failed'
export type JobType =
  | 'download'
  | 'transcribe'
  | 'translate'
  | 'blur_render'
  | 'subtitle_burn'
  | 'tts'
  | 'export'
  | 'auto_pipeline'
export type JobStatus = 'pending' | 'running' | 'success' | 'failed' | 'retrying'
export type AssetType =
  | 'raw_video'
  | 'blurred_video'
  | 'burned_video'
  | 'narration_audio'
  | 'final_video'
  | 'thumbnail_prompt'
  | 'thumbnail_image'

export interface Job {
  id: number
  job_type: JobType
  status: JobStatus
  progress_percent: number
  error_message: string | null
}

export interface AssetFile {
  id: number
  asset_type: AssetType
  file_path: string
  metadata_json: Record<string, unknown> | null
}

export interface Episode {
  id: number
  project_id: number
  episode_number: number | null
  source_url: string
  source_platform: SourcePlatform
  status: EpisodeStatus
  asset_files: AssetFile[]
  jobs: Job[]
}

export interface EpisodeCreatePayload {
  source_url: string
  episode_number?: number | null
}

export interface EpisodeCreateResponse {
  episode_id: number
  job_id: number
}

export interface AutoPipelineConfig {
  voice?: string
  tone?: string
  translation_model?: string
  background_mode?: 'keep_low' | 'mute' | 'vocal_remove'
  video_codec?: string
  video_bitrate?: string
  audio_bitrate?: string
}

export interface AutoPipelineStartPayload {
  source_url: string
  episode_number?: number | null
  config?: AutoPipelineConfig
}

export interface AutoPipelineStartResponse {
  episode_id: number
  job_id: number
}

export function listEpisodes(projectId: number): Promise<Episode[]> {
  return apiFetch<Episode[]>(`/projects/${projectId}/episodes`)
}

export function createEpisode(
  projectId: number,
  payload: EpisodeCreatePayload,
): Promise<EpisodeCreateResponse> {
  return apiFetch<EpisodeCreateResponse>(`/projects/${projectId}/episodes`, {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export function startAutoPipeline(
  projectId: number,
  payload: AutoPipelineStartPayload,
): Promise<AutoPipelineStartResponse> {
  return apiFetch<AutoPipelineStartResponse>(`/projects/${projectId}/episodes/auto-start`, {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}
