import { afterEach, describe, expect, it, vi } from 'vitest'
import { screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { renderWithProviders } from '@/test/renderWithProviders'
import { ExportPanel } from './ExportPanel'
import * as exportApi from '@/api/export'
import { DEFAULT_EXPORT_CONFIG } from '@/api/export'
import type { Episode } from '@/api/episodes'

vi.mock('@/components/JobProgress', () => ({
  JobProgress: ({ jobId, onTerminal }: { jobId: number; onTerminal?: (status: string) => void }) => (
    <div data-testid="job-progress">
      job {jobId}
      <button type="button" onClick={() => onTerminal?.('success')}>
        simulate-terminal
      </button>
    </div>
  ),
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

describe('ExportPanel', () => {
  afterEach(() => {
    vi.restoreAllMocks()
  })

  it('starts an export with the default config and shows JobProgress', async () => {
    const exportSpy = vi.spyOn(exportApi, 'exportEpisode').mockResolvedValue({ job_id: 42 })
    const user = userEvent.setup()

    renderWithProviders(<ExportPanel episode={EPISODE} />)

    await user.click(screen.getByRole('button', { name: /xuất video/i }))

    await waitFor(() => {
      expect(exportSpy.mock.calls[0][0]).toBe(1)
      expect(exportSpy.mock.calls[0][1]).toEqual(DEFAULT_EXPORT_CONFIG)
    })
    expect(await screen.findByTestId('job-progress')).toHaveTextContent('job 42')
  })

  it('sends the updated genre when the user changes the config form', async () => {
    const exportSpy = vi.spyOn(exportApi, 'exportEpisode').mockResolvedValue({ job_id: 43 })
    const user = userEvent.setup()

    renderWithProviders(<ExportPanel episode={EPISODE} />)

    const genreInput = screen.getByLabelText('Thể loại nội dung')
    await user.type(genreInput, 'tình cảm')
    await user.click(screen.getByRole('button', { name: /xuất video/i }))

    await waitFor(() => {
      expect(exportSpy.mock.calls[0][1]).toEqual({ ...DEFAULT_EXPORT_CONFIG, genre: 'tình cảm' })
    })
  })

  it('shows an error alert when starting the export fails', async () => {
    vi.spyOn(exportApi, 'exportEpisode').mockRejectedValue(new Error('no asset found'))
    const user = userEvent.setup()

    renderWithProviders(<ExportPanel episode={EPISODE} />)

    await user.click(screen.getByRole('button', { name: /xuất video/i }))

    expect(await screen.findByText('no asset found')).toBeInTheDocument()
  })

  it('fetches and displays the export result when the job terminates', async () => {
    vi.spyOn(exportApi, 'exportEpisode').mockResolvedValue({ job_id: 44 })
    vi.spyOn(exportApi, 'getExportResult').mockResolvedValue({
      final_video_path: '/data/1/final_export.mp4',
      title: 'Tiêu đề',
      description: 'Mô tả',
      thumbnail_prompt: 'Prompt X',
      has_thumbnail_image: false,
    })
    const user = userEvent.setup()

    renderWithProviders(<ExportPanel episode={EPISODE} />)

    await user.click(screen.getByRole('button', { name: /xuất video/i }))
    await screen.findByTestId('job-progress')
    await user.click(screen.getByRole('button', { name: 'simulate-terminal' }))

    expect(await screen.findByLabelText('Tiêu đề video')).toHaveValue('Tiêu đề')
    expect(screen.getByLabelText('Mô tả video')).toHaveValue('Mô tả')
    expect(screen.getByLabelText('Prompt tạo thumbnail (AI)')).toHaveValue('Prompt X')
    expect(screen.getByRole('link', { name: /tải video final/i })).toHaveAttribute(
      'href',
      'http://localhost:8000/episodes/1/final-video',
    )
  })

  it('shows an error alert when fetching the export result fails', async () => {
    vi.spyOn(exportApi, 'exportEpisode').mockResolvedValue({ job_id: 45 })
    vi.spyOn(exportApi, 'getExportResult').mockRejectedValue(new Error('no export result found'))
    const user = userEvent.setup()

    renderWithProviders(<ExportPanel episode={EPISODE} />)

    await user.click(screen.getByRole('button', { name: /xuất video/i }))
    await screen.findByTestId('job-progress')
    await user.click(screen.getByRole('button', { name: 'simulate-terminal' }))

    expect(await screen.findByText('no export result found')).toBeInTheDocument()
  })
})
