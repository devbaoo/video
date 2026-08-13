import { afterEach, describe, expect, it, vi } from 'vitest'
import { screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { renderWithProviders } from '@/test/renderWithProviders'
import { ProjectDetailPage } from './ProjectDetailPage'
import * as episodesApi from '@/api/episodes'
import * as jobsApi from '@/api/jobs'
import * as subtitlesApi from '@/api/subtitles'
import * as translationsApi from '@/api/translations'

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
    vi.spyOn(subtitlesApi, 'listSubtitles').mockResolvedValue([])

    renderWithProviders(<ProjectDetailPage projectId={5} onBack={vi.fn()} />)

    expect(await screen.findByText(/\/data\/raw\.mp4/)).toBeInTheDocument()
  })

  it('starts a transcribe job for a ready episode', async () => {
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
    vi.spyOn(subtitlesApi, 'listSubtitles').mockResolvedValue([])
    const transcribeSpy = vi.spyOn(subtitlesApi, 'transcribeEpisode').mockResolvedValue({ job_id: 99 })
    const user = userEvent.setup()

    renderWithProviders(<ProjectDetailPage projectId={5} onBack={vi.fn()} />)

    await user.click(await screen.findByRole('button', { name: /transcribe/i }))

    await waitFor(() => {
      expect(transcribeSpy).toHaveBeenCalledWith(1)
    })
  })

  it('shows an error and retry button for a failed transcribe job', async () => {
    vi.spyOn(episodesApi, 'listEpisodes').mockResolvedValue([
      {
        id: 1,
        project_id: 5,
        episode_number: 1,
        source_url: 'https://bilibili.com/x',
        source_platform: 'bilibili',
        status: 'ready',
        asset_files: [{ id: 1, asset_type: 'raw_video', file_path: '/data/raw.mp4', metadata_json: null }],
        jobs: [
          { id: 10, job_type: 'download', status: 'success', progress_percent: 100, error_message: null },
          {
            id: 11,
            job_type: 'transcribe',
            status: 'failed',
            progress_percent: 0,
            error_message: 'cuda error',
          },
        ],
      },
    ])
    vi.spyOn(subtitlesApi, 'listSubtitles').mockResolvedValue([])
    const retrySpy = vi.spyOn(jobsApi, 'retryJob').mockResolvedValue({
      id: 11,
      job_type: 'transcribe',
      status: 'pending',
      progress_percent: 0,
      error_message: null,
    })
    const user = userEvent.setup()

    renderWithProviders(<ProjectDetailPage projectId={5} onBack={vi.fn()} />)

    expect(await screen.findByText('cuda error')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: /retry/i }))

    await waitFor(() => {
      expect(retrySpy).toHaveBeenCalledWith(11)
    })
  })

  it('imports an srt file for a ready episode', async () => {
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
    vi.spyOn(subtitlesApi, 'listSubtitles').mockResolvedValue([])
    const importSpy = vi.spyOn(subtitlesApi, 'importSubtitle').mockResolvedValue({
      id: 1,
      episode_id: 1,
      language: 'zh',
      source: 'import',
      file_path: '/data/sub.srt',
      created_at: '2026-08-13T00:00:00Z',
      lines: [],
    })
    const user = userEvent.setup()
    const file = new File(['1\n00:00:00,000 --> 00:00:01,000\n你好\n'], 'sub.srt', { type: 'text/plain' })

    renderWithProviders(<ProjectDetailPage projectId={5} onBack={vi.fn()} />)

    const fileInput = await screen.findByLabelText('Import .srt')
    await user.upload(fileInput, file)
    await user.click(screen.getByRole('button', { name: /^import$/i }))

    await waitFor(() => {
      expect(importSpy).toHaveBeenCalledWith(1, file)
    })
  })

  it('renders subtitle lines in a table once a track exists', async () => {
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
    vi.spyOn(subtitlesApi, 'listSubtitles').mockResolvedValue([
      {
        id: 1,
        episode_id: 1,
        language: 'zh',
        source: 'asr',
        file_path: '/data/sub.srt',
        created_at: '2026-08-13T00:00:00Z',
        lines: [{ index: 1, start_seconds: 0, end_seconds: 1.5, text: '你好' }],
      },
    ])

    renderWithProviders(<ProjectDetailPage projectId={5} onBack={vi.fn()} />)

    expect(await screen.findByText('你好')).toBeInTheDocument()
  })

  it('starts a translate job for a zh subtitle track', async () => {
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
    vi.spyOn(subtitlesApi, 'listSubtitles').mockResolvedValue([
      {
        id: 1,
        episode_id: 1,
        language: 'zh',
        source: 'asr',
        file_path: '/data/sub_zh.srt',
        created_at: '2026-08-13T00:00:00Z',
        lines: [{ index: 1, start_seconds: 0, end_seconds: 1.5, text: '你好' }],
      },
    ])
    const translateSpy = vi.spyOn(translationsApi, 'translateTrack').mockResolvedValue({ job_id: 99 })
    const user = userEvent.setup()

    renderWithProviders(<ProjectDetailPage projectId={5} onBack={vi.fn()} />)

    await user.click(await screen.findByRole('button', { name: /^translate$/i }))

    await waitFor(() => {
      expect(translateSpy).toHaveBeenCalledWith(1, {
        tone: 'neutral',
        model: 'openai/gpt-4o-mini',
        target_language: 'vi',
      })
    })
  })

  it('shows an error alert and lets the user resubmit a failed translate job', async () => {
    vi.spyOn(episodesApi, 'listEpisodes').mockResolvedValue([
      {
        id: 1,
        project_id: 5,
        episode_number: 1,
        source_url: 'https://bilibili.com/x',
        source_platform: 'bilibili',
        status: 'ready',
        asset_files: [{ id: 1, asset_type: 'raw_video', file_path: '/data/raw.mp4', metadata_json: null }],
        jobs: [
          { id: 10, job_type: 'download', status: 'success', progress_percent: 100, error_message: null },
          {
            id: 12,
            job_type: 'translate',
            status: 'failed',
            progress_percent: 0,
            error_message: 'LLM trả JSON không hợp lệ',
          },
        ],
      },
    ])
    vi.spyOn(subtitlesApi, 'listSubtitles').mockResolvedValue([
      {
        id: 1,
        episode_id: 1,
        language: 'zh',
        source: 'asr',
        file_path: '/data/sub_zh.srt',
        created_at: '2026-08-13T00:00:00Z',
        lines: [{ index: 1, start_seconds: 0, end_seconds: 1.5, text: '你好' }],
      },
    ])

    renderWithProviders(<ProjectDetailPage projectId={5} onBack={vi.fn()} />)

    expect(await screen.findByText('LLM trả JSON không hợp lệ')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /^translate$/i })).toBeInTheDocument()
  })

  it('edits a translated line inline and saves it via PATCH', async () => {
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
    vi.spyOn(subtitlesApi, 'listSubtitles').mockResolvedValue([
      {
        id: 1,
        episode_id: 1,
        language: 'zh',
        source: 'asr',
        file_path: '/data/sub_zh.srt',
        created_at: '2026-08-13T00:00:00Z',
        lines: [{ index: 1, start_seconds: 0, end_seconds: 1.5, text: '你好' }],
      },
      {
        id: 2,
        episode_id: 1,
        language: 'vi',
        source: 'translated',
        file_path: '/data/sub_vi.srt',
        created_at: '2026-08-13T00:00:00Z',
        lines: [{ index: 1, start_seconds: 0, end_seconds: 1.5, text: 'Xin chào' }],
      },
    ])
    const updateSpy = vi.spyOn(translationsApi, 'updateSubtitleLine').mockResolvedValue({
      index: 1,
      start_seconds: 0,
      end_seconds: 1.5,
      text: 'Chào bạn',
    })
    const user = userEvent.setup()

    renderWithProviders(<ProjectDetailPage projectId={5} onBack={vi.fn()} />)

    const lineInput = await screen.findByDisplayValue('Xin chào')
    await user.clear(lineInput)
    await user.type(lineInput, 'Chào bạn')
    await user.tab()

    await waitFor(() => {
      expect(updateSpy).toHaveBeenCalledWith(2, 1, 'Chào bạn')
    })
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
