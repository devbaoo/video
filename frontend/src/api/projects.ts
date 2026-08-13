import { apiFetch } from './client'

export interface Project {
  id: number
  name: string
  series_name: string | null
}

export interface ProjectCreatePayload {
  name: string
  series_name?: string | null
}

export function listProjects(): Promise<Project[]> {
  return apiFetch<Project[]>('/projects')
}

export function createProject(payload: ProjectCreatePayload): Promise<Project> {
  return apiFetch<Project>('/projects', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}
