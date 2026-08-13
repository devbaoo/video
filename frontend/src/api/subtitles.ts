import { API_BASE_URL, ApiError, apiFetch } from './client'

export type SubtitleLanguage = 'zh' | 'vi'
export type SubtitleSource = 'asr' | 'import' | 'translated'

export interface SubtitleLine {
  index: number
  start_seconds: number
  end_seconds: number
  text: string
}

export interface SubtitleTrack {
  id: number
  episode_id: number
  language: SubtitleLanguage
  source: SubtitleSource
  file_path: string
  created_at: string
  lines: SubtitleLine[]
}

export interface TranscribeResponse {
  job_id: number
}

export function transcribeEpisode(episodeId: number): Promise<TranscribeResponse> {
  return apiFetch<TranscribeResponse>(`/episodes/${episodeId}/subtitles/transcribe`, {
    method: 'POST',
  })
}

export async function importSubtitle(episodeId: number, file: File): Promise<SubtitleTrack> {
  const formData = new FormData()
  formData.append('file', file)

  const response = await fetch(`${API_BASE_URL}/episodes/${episodeId}/subtitles/import`, {
    method: 'POST',
    body: formData,
  })

  if (!response.ok) {
    const detail = await response.text()
    throw new ApiError(response.status, detail || response.statusText)
  }

  return (await response.json()) as SubtitleTrack
}

export function listSubtitles(episodeId: number): Promise<SubtitleTrack[]> {
  return apiFetch<SubtitleTrack[]>(`/episodes/${episodeId}/subtitles`)
}
