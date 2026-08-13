import { afterEach, describe, expect, it, vi } from 'vitest'
import { screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { renderWithProviders } from '@/test/renderWithProviders'
import { ProjectDetailPage } from './ProjectDetailPage'
import * as episodesApi from '@/api/episodes'
import * as jobsApi from '@/api/jobs'

vi.mock('@/components/JobProgress', () => ({
  JobProgress: ({ jobId }: { jobId: number }) => <div data-testid="job-progress">job {jobId}</div>,
}))

describe('ProjectDetailPage', () => {
  afterEach(() => {
    vi.restoreAllMocks()
  })

  it('renders JobProgress for an episode with a running job', async () => {
    vi.spyOn(episodesApi, 'listEpisodes').mockResolvedValue([
      {
        id: 1,
        project_id: 5,
        episode_number: 1,
        source_url: 'https://bilibili.com/x',
        source_platform: 'bilibili',
        status: 'downloading',
        asset_files: [],
        jobs: [{ id: 10, job_type: 'download', status: 'running', progress_percent: 40, error_message: null }],
      },
    ])

    renderWithProviders(<ProjectDetailPage projectId={5} onBack={vi.fn()} />)

    expect(await screen.findByTestId('job-progress')).toHaveTextContent('job 10')
  })

  it('shows a retry button and error for a failed job', async () => {
    vi.spyOn(episodesApi, 'listEpisodes').mockResolvedValue([
      {
        id: 1,
        project_id: 5,
        episode_number: 1,
        source_url: 'https://bilibili.com/x',
        source_platform: 'bilibili',
        status: 'failed',
        asset_files: [],
        jobs: [
          { id: 10, job_type: 'download', status: 'failed', progress_percent: 10, error_message: 'network error' },
        ],
      },
    ])
    const retrySpy = vi.spyOn(jobsApi, 'retryJob').mockResolvedValue({
      id: 10,
      job_type: 'download',
      status: 'pending',
      progress_percent: 0,
      error_message: null,
    })
    const user = userEvent.setup()

    renderWithProviders(<ProjectDetailPage projectId={5} onBack={vi.fn()} />)

    expect(await screen.findByText('network error')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: /retry/i }))

    await waitFor(() => {
      expect(retrySpy).toHaveBeenCalledWith(10)
    })
  })

  it('lists asset files for a successful episode', async () => {
    vi.spyOn(episodesApi, 'listEpisodes').mockResolvedValue([
      {
        id: 1,
        project_id: 5,
        episode_number: 1,
        source_url: 'https://bilibili.com/x',
        source_platform: 'bilibili',
        status: 'ready',
        asset_files: [{ id: 1, asset_type: 'raw_video', file_path: '/data/raw.mp4', metadata_json: null }],
        jobs: [{ id: 10, job_type: 'download', status: 'success', progress_percent: 100, error_message: null }],
      },
    ])

    renderWithProviders(<ProjectDetailPage projectId={5} onBack={vi.fn()} />)

    expect(await screen.findByText(/\/data\/raw\.mp4/)).toBeInTheDocument()
  })

  it('submits the create-episode form', async () => {
    vi.spyOn(episodesApi, 'listEpisodes').mockResolvedValue([])
    const createSpy = vi.spyOn(episodesApi, 'createEpisode').mockResolvedValue({ episode_id: 2, job_id: 20 })
    const user = userEvent.setup()

    renderWithProviders(<ProjectDetailPage projectId={5} onBack={vi.fn()} />)

    await user.type(await screen.findByLabelText('Source URL'), 'https://bilibili.com/y')
    await user.click(screen.getByRole('button', { name: /download episode/i }))

    await waitFor(() => {
      expect(createSpy).toHaveBeenCalledWith(5, { source_url: 'https://bilibili.com/y' })
    })
  })
})
