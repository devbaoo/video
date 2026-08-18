import { afterEach, describe, expect, it, vi } from 'vitest'
import { screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { renderWithProviders } from '@/test/renderWithProviders'
import { ProjectsPage } from './ProjectsPage'
import * as projectsApi from '@/api/projects'

describe('ProjectsPage', () => {
  afterEach(() => {
    vi.restoreAllMocks()
  })

  it('renders projects returned by the API', async () => {
    vi.spyOn(projectsApi, 'listProjects').mockResolvedValue([
      { id: 1, name: 'My Show', series_name: 'Series A' },
    ])

    renderWithProviders(<ProjectsPage onSelectProject={vi.fn()} />)

    expect(await screen.findByText('My Show')).toBeInTheDocument()
  })

  it('calls onSelectProject when a project row is clicked', async () => {
    vi.spyOn(projectsApi, 'listProjects').mockResolvedValue([
      { id: 1, name: 'My Show', series_name: null },
    ])
    const onSelectProject = vi.fn()
    const user = userEvent.setup()

    renderWithProviders(<ProjectsPage onSelectProject={onSelectProject} />)

    const row = await screen.findByText('My Show')
    await user.click(row)

    expect(onSelectProject).toHaveBeenCalledWith(1, 'My Show')
  })

  it('submits the create-project form', async () => {
    vi.spyOn(projectsApi, 'listProjects').mockResolvedValue([])
    const createSpy = vi.spyOn(projectsApi, 'createProject').mockResolvedValue({
      id: 2,
      name: 'New Show',
      series_name: null,
    })
    const user = userEvent.setup()

    renderWithProviders(<ProjectsPage onSelectProject={vi.fn()} />)

    await user.type(await screen.findByLabelText(/tên dự án/i), 'New Show')
    await user.click(screen.getByRole('button', { name: /tạo dự án/i }))

    await waitFor(() => {
      expect(createSpy.mock.calls[0][0]).toEqual({ name: 'New Show', series_name: null })
    })
  })
})
