import { afterEach, describe, expect, it, vi } from 'vitest'
import { screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { renderWithProviders } from '@/test/renderWithProviders'
import { SubtitleBurnPanel } from './SubtitleBurnPanel'
import * as subtitlesApi from '@/api/subtitles'
import * as subtitleBurnApi from '@/api/subtitleBurn'
import { DEFAULT_SUBTITLE_STYLE } from '@/api/subtitleBurn'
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
  lines: [],
}

describe('SubtitleBurnPanel', () => {
  afterEach(() => {
    vi.restoreAllMocks()
  })

  it('shows a placeholder when there is no vi subtitle track yet', async () => {
    vi.spyOn(subtitlesApi, 'listSubtitles').mockResolvedValue([])

    renderWithProviders(<SubtitleBurnPanel episode={EPISODE} />)

    await waitFor(() => {
      expect(subtitlesApi.listSubtitles).toHaveBeenCalledWith(1)
    })
    expect(await screen.findByText(/cần hoàn thành/i)).toBeInTheDocument()
  })

  it('starts a burn with the default style and shows JobProgress', async () => {
    vi.spyOn(subtitlesApi, 'listSubtitles').mockResolvedValue([VI_TRACK])
    const burnSpy = vi.spyOn(subtitleBurnApi, 'burnSubtitle').mockResolvedValue({ job_id: 77 })
    const user = userEvent.setup()

    renderWithProviders(<SubtitleBurnPanel episode={EPISODE} />)

    await user.click(await screen.findByRole('button', { name: /ghép phụ đề vào video/i }))

    await waitFor(() => {
      expect(burnSpy.mock.calls[0][0]).toBe(1)
      expect(burnSpy.mock.calls[0][1]).toEqual({ vi_track_id: 2, style: DEFAULT_SUBTITLE_STYLE })
    })
    expect(await screen.findByTestId('job-progress')).toHaveTextContent('job 77')
  })

  it('sends the updated position when the user changes the style form', async () => {
    vi.spyOn(subtitlesApi, 'listSubtitles').mockResolvedValue([VI_TRACK])
    const burnSpy = vi.spyOn(subtitleBurnApi, 'burnSubtitle').mockResolvedValue({ job_id: 78 })
    const user = userEvent.setup()

    renderWithProviders(<SubtitleBurnPanel episode={EPISODE} />)

    const fontInput = await screen.findByLabelText('Font chữ')
    await user.clear(fontInput)
    await user.type(fontInput, 'Be Vietnam Pro')
    await user.click(screen.getByRole('button', { name: /ghép phụ đề vào video/i }))

    await waitFor(() => {
      expect(burnSpy.mock.calls[0][1]).toEqual({
        vi_track_id: 2,
        style: { ...DEFAULT_SUBTITLE_STYLE, font_family: 'Be Vietnam Pro' },
      })
    })
  })

  it('shows an error alert when starting the burn fails', async () => {
    vi.spyOn(subtitlesApi, 'listSubtitles').mockResolvedValue([VI_TRACK])
    vi.spyOn(subtitleBurnApi, 'burnSubtitle').mockRejectedValue(new Error('font missing'))
    const user = userEvent.setup()

    renderWithProviders(<SubtitleBurnPanel episode={EPISODE} />)

    await user.click(await screen.findByRole('button', { name: /ghép phụ đề vào video/i }))

    expect(await screen.findByText('font missing')).toBeInTheDocument()
  })
})
