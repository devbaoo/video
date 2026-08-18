import { API_BASE_URL, ApiError, apiFetch } from './client'

// Danh sách voice xkiro — PHẢI khớp backend `settings.tts_available_voices`
// (app/core/config.py). Không có endpoint riêng để lấy list nên mirror hằng số ở đây.
export interface TtsVoiceOption {
  value: string
  label: string
  gender: 'female' | 'male'
  description: string
}

export const TTS_VOICES: TtsVoiceOption[] = [
  {
    value: 'sweet-female-vietnamese',
    label: 'Nữ — Ngọt ngào',
    gender: 'female',
    description: 'Giọng nữ tự nhiên, phù hợp review phim, vlog',
  },
  {
    value: 'confident-male-vietnamese',
    label: 'Nam — Tự tin',
    gender: 'male',
    description: 'Giọng nam rõ ràng, phù hợp tin tức, phân tích',
  },
]

export const DEFAULT_TTS_VOICE = TTS_VOICES[0].value

export interface TtsGeneratePayload {
  vi_track_id: number
  voice: string
}

export interface TtsGenerateResponse {
  job_id: number
}

export interface TtsPreviewPayload {
  line_index: number
  voice: string
}

export function generateTts(
  episodeId: number,
  payload: TtsGeneratePayload,
): Promise<TtsGenerateResponse> {
  return apiFetch<TtsGenerateResponse>(`/episodes/${episodeId}/tts`, {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

/**
 * Preview 1 dòng thuyết minh — đồng bộ, trả blob audio/mpeg (KHÔNG qua Job/WS). Không dùng
 * `apiFetch` vì nó luôn `.json()`; response ở đây là file nhị phân nên đọc `.blob()` trực tiếp.
 * Caller dùng `URL.createObjectURL(blob)` để phát bằng `<audio>`.
 */
export async function previewTtsLine(
  episodeId: number,
  payload: TtsPreviewPayload,
): Promise<Blob> {
  const response = await fetch(`${API_BASE_URL}/episodes/${episodeId}/tts/preview`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  })
  if (!response.ok) {
    const detail = await response.text()
    throw new ApiError(response.status, detail || response.statusText)
  }
  return response.blob()
}
