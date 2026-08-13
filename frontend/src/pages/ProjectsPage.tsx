import { useState, type FormEvent } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { createProject, listProjects, type Project } from '@/api/projects'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { Skeleton } from '@/components/ui/skeleton'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'

interface ProjectsPageProps {
  onSelectProject: (projectId: number) => void
}

export function ProjectsPage({ onSelectProject }: ProjectsPageProps) {
  const queryClient = useQueryClient()
  const [name, setName] = useState('')
  const [seriesName, setSeriesName] = useState('')

  const projectsQuery = useQuery({ queryKey: ['projects'], queryFn: listProjects })

  const createMutation = useMutation({
    mutationFn: createProject,
    onSuccess: () => {
      setName('')
      setSeriesName('')
      queryClient.invalidateQueries({ queryKey: ['projects'] })
    },
  })

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!name.trim()) return
    createMutation.mutate({ name: name.trim(), series_name: seriesName.trim() || null })
  }

  return (
    <div className="mx-auto flex max-w-3xl flex-col gap-6 p-6">
      <div>
        <h1 className="text-2xl font-semibold">Projects</h1>
        <p className="text-sm text-muted-foreground">Manage your video localization projects.</p>
      </div>

      <Card>
        <CardHeader>
          <CardTitle>New project</CardTitle>
        </CardHeader>
        <CardContent>
          <form className="flex flex-col gap-4" onSubmit={handleSubmit}>
            <div className="flex flex-col gap-2">
              <Label htmlFor="project-name">Name</Label>
              <Input
                id="project-name"
                value={name}
                onChange={(event) => setName(event.target.value)}
                required
              />
            </div>
            <div className="flex flex-col gap-2">
              <Label htmlFor="project-series">Series name</Label>
              <Input
                id="project-series"
                value={seriesName}
                onChange={(event) => setSeriesName(event.target.value)}
              />
            </div>
            {createMutation.isError ? (
              <Alert variant="destructive">
                <AlertTitle>Could not create project</AlertTitle>
                <AlertDescription>{(createMutation.error as Error).message}</AlertDescription>
              </Alert>
            ) : null}
            <Button type="submit" disabled={createMutation.isPending}>
              {createMutation.isPending ? 'Creating...' : 'Create project'}
            </Button>
          </form>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>All projects</CardTitle>
        </CardHeader>
        <CardContent>
          {projectsQuery.isLoading ? (
            <div className="flex flex-col gap-2">
              <Skeleton className="h-8 w-full" />
              <Skeleton className="h-8 w-full" />
            </div>
          ) : projectsQuery.isError ? (
            <Alert variant="destructive">
              <AlertTitle>Could not load projects</AlertTitle>
              <AlertDescription>{(projectsQuery.error as Error).message}</AlertDescription>
            </Alert>
          ) : (projectsQuery.data ?? []).length === 0 ? (
            <p className="text-sm text-muted-foreground">No projects yet.</p>
          ) : (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Name</TableHead>
                  <TableHead>Series</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {(projectsQuery.data ?? []).map((project: Project) => (
                  <TableRow
                    key={project.id}
                    className="cursor-pointer"
                    onClick={() => onSelectProject(project.id)}
                  >
                    <TableCell>{project.name}</TableCell>
                    <TableCell>{project.series_name ?? '—'}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}
        </CardContent>
      </Card>
    </div>
  )
}
