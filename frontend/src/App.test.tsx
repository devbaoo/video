import { afterEach, describe, expect, it, vi } from 'vitest'
import { screen } from '@testing-library/react'
import { renderWithProviders } from '@/test/renderWithProviders'
import App from './App'
import * as projectsApi from '@/api/projects'

describe('App', () => {
  afterEach(() => {
    vi.restoreAllMocks()
  })

  it('renders the projects page by default', async () => {
    vi.spyOn(projectsApi, 'listProjects').mockResolvedValue([])

    renderWithProviders(<App />)

    expect(await screen.findByRole('heading', { name: /projects/i })).toBeInTheDocument()
  })
})
