import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { renderWithProviders } from '@/test/renderWithProviders'
import { TtsPanel } from './TtsPanel'
import * as subtitlesApi from '@/api/subtitles'
import * as ttsApi from '@/api/tts'
import type { Episode } from '@/api/episodes'

vi.mock('@/components/JobProgress', () => ({
  JobProgress: ({ jobId }: { jobId: number }) => <div data-testid="job-progress">job {jobId}</div>,
}))

const EPISODE: Episode = {
  id: 1,
  project_id: 5,
  episode_number: 1,
  source_url: 'https://bilibili.com/x',
  source_platform: 'bilibili',
  status: 'ready',
  asset_files: [],
  jobs: [],
}

const VI_TRACK = {
  id: 2,
  episode_id: 1,
  language: 'vi' as const,
  source: 'translated' as const,
  file_path: '/data/sub_vi.srt',
  created_at: '2026-08-14T00:00:00Z',
  lines: [
    { index: 1, start_seconds: 0, end_seconds: 2.4, text: 'Xin chào các bạn.' },
    { index: 2, start_seconds: 2.6, end_seconds: 4.0, text: 'Hôm nay trời đẹp.' },
  ],
}

describe('TtsPanel', () => {
  beforeEach(() => {
    URL.createObjectURL = vi.fn(() => 'blob:fake-audio')
    URL.revokeObjectURL = vi.fn()
  })

  afterEach(() => {
    vi.restoreAllMocks()
  })

  it('shows a placeholder when there is no vi subtitle track yet', async () => {
    vi.spyOn(subtitlesApi, 'listSubtitles').mockResolvedValue([])

    renderWithProviders(<TtsPanel episode={EPISODE} />)

    await waitFor(() => {
      expect(subtitlesApi.listSubtitles).toHaveBeenCalledWith(1)
    })
    expect(await screen.findByText(/cần hoàn thành/i)).toBeInTheDocument()
  })

  it('generates narration with the default voice and shows JobProgress', async () => {
    vi.spyOn(subtitlesApi, 'listSubtitles').mockResolvedValue([VI_TRACK])
    const generateSpy = vi.spyOn(ttsApi, 'generateTts').mockResolvedValue({ job_id: 55 })
    const user = userEvent.setup()

    renderWithProviders(<TtsPanel episode={EPISODE} />)

    await user.click(await screen.findByRole('button', { name: /tạo thuyết minh/i }))

    await waitFor(() => {
      expect(generateSpy).toHaveBeenCalledWith(1, { vi_track_id: 2, voice: 'vi-VN-HoaiMyNeural' })
    })
    expect(await screen.findByTestId('job-progress')).toHaveTextContent('job 55')
  })

  it('previews a specific line and renders an audio element for it', async () => {
    vi.spyOn(subtitlesApi, 'listSubtitles').mockResolvedValue([VI_TRACK])
    const previewSpy = vi
      .spyOn(ttsApi, 'previewTtsLine')
      .mockResolvedValue(new Blob(['x'], { type: 'audio/mpeg' }))
    const user = userEvent.setup()

    renderWithProviders(<TtsPanel episode={EPISODE} />)

    const previewButtons = await screen.findAllByRole('button', { name: /nghe thử/i })
    // Dòng thứ 2 trong bảng (line index 2).
    await user.click(previewButtons[1])

    await waitFor(() => {
      expect(previewSpy).toHaveBeenCalledWith(1, { line_index: 2, voice: 'vi-VN-HoaiMyNeural' })
    })
    const audio = await screen.findByTestId('preview-audio-2')
    expect(audio).toHaveAttribute('src', 'blob:fake-audio')
  })

  it('shows an error when starting narration fails', async () => {
    vi.spyOn(subtitlesApi, 'listSubtitles').mockResolvedValue([VI_TRACK])
    vi.spyOn(ttsApi, 'generateTts').mockRejectedValue(new Error('no vi track'))
    const user = userEvent.setup()

    renderWithProviders(<TtsPanel episode={EPISODE} />)

    await user.click(await screen.findByRole('button', { name: /tạo thuyết minh/i }))

    expect(await screen.findByText('no vi track')).toBeInTheDocument()
  })
})
