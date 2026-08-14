import { apiFetch } from './client'

export type SubtitlePosition = 'top' | 'bottom' | 'middle'

export interface SubtitleStyleConfig {
  position: SubtitlePosition
  font_family: string
  font_size: number
  primary_color_hex: string
  outline_color_hex: string
  outline_width: number
  background_box: boolean
  background_color_hex: string
  background_opacity: number
  margin_horizontal: number
  margin_vertical: number
  max_chars_per_line: number
  max_lines: number
}

export const DEFAULT_SUBTITLE_STYLE: SubtitleStyleConfig = {
  position: 'bottom',
  font_family: 'Noto Sans',
  font_size: 42,
  primary_color_hex: '#FFFFFF',
  outline_color_hex: '#000000',
  outline_width: 2.0,
  background_box: false,
  background_color_hex: '#000000',
  background_opacity: 0.5,
  margin_horizontal: 40,
  margin_vertical: 60,
  max_chars_per_line: 34,
  max_lines: 2,
}

export interface SubtitleBurnPayload {
  vi_track_id: number
  style: SubtitleStyleConfig
}

export interface SubtitleBurnResponse {
  job_id: number
}

export function burnSubtitle(
  episodeId: number,
  payload: SubtitleBurnPayload,
): Promise<SubtitleBurnResponse> {
  return apiFetch<SubtitleBurnResponse>(`/episodes/${episodeId}/subtitle-burn`, {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}
