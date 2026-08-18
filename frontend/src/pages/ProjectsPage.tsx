import { useState, type FormEvent } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { createProject, listProjects, type Project } from '@/api/projects'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Skeleton } from '@/components/ui/skeleton'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'

interface ProjectsPageProps {
  onSelectProject: (projectId: number, projectName: string) => void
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

  const projects: Project[] = projectsQuery.data ?? []

  return (
    <div className="mx-auto flex max-w-3xl flex-col gap-8 p-6">
      <div>
        <h1 className="text-3xl font-bold">Dự án</h1>
        <p className="mt-1 text-muted-foreground">Quản lý các dự án dịch video Bilibili / Douyin của bạn.</p>
      </div>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">➕ Tạo dự án mới</CardTitle>
        </CardHeader>
        <CardContent>
          <form className="flex flex-col gap-4" onSubmit={handleSubmit}>
            <div className="flex flex-col gap-2">
              <Label htmlFor="project-name">Tên dự án <span className="text-destructive">*</span></Label>
              <Input
                id="project-name"
                placeholder="VD: Drama Trung 2024"
                value={name}
                onChange={(event) => setName(event.target.value)}
                required
              />
            </div>
            <div className="flex flex-col gap-2">
              <Label htmlFor="project-series">Tên series <span className="text-muted-foreground text-sm font-normal">(tuỳ chọn, dùng để tái dùng thumbnail)</span></Label>
              <Input
                id="project-series"
                placeholder="VD: Yêu Em Từ Cái Nhìn Đầu Tiên"
                value={seriesName}
                onChange={(event) => setSeriesName(event.target.value)}
              />
            </div>
            {createMutation.isError ? (
              <Alert variant="destructive">
                <AlertTitle>Không thể tạo dự án</AlertTitle>
                <AlertDescription>{(createMutation.error as Error).message}</AlertDescription>
              </Alert>
            ) : null}
            <Button type="submit" disabled={createMutation.isPending} className="w-fit">
              {createMutation.isPending ? 'Đang tạo...' : 'Tạo dự án'}
            </Button>
          </form>
        </CardContent>
      </Card>

      <div>
        <h2 className="mb-3 text-lg font-semibold">Danh sách dự án</h2>
        {projectsQuery.isLoading ? (
          <div className="flex flex-col gap-2">
            <Skeleton className="h-16 w-full" />
            <Skeleton className="h-16 w-full" />
          </div>
        ) : projectsQuery.isError ? (
          <Alert variant="destructive">
            <AlertTitle>Không tải được danh sách dự án</AlertTitle>
            <AlertDescription>{(projectsQuery.error as Error).message}</AlertDescription>
          </Alert>
        ) : projects.length === 0 ? (
          <div className="rounded-lg border border-dashed p-8 text-center">
            <p className="text-muted-foreground">Chưa có dự án nào. Tạo dự án đầu tiên ở trên.</p>
          </div>
        ) : (
          <div className="flex flex-col gap-2">
            {projects.map((project) => (
              <button
                key={project.id}
                onClick={() => onSelectProject(project.id, project.name)}
                className="flex items-center justify-between rounded-lg border bg-card p-4 text-left transition-colors hover:bg-accent hover:text-accent-foreground"
              >
                <div>
                  <p className="font-medium">{project.name}</p>
                  {project.series_name && (
                    <p className="text-sm text-muted-foreground">Series: {project.series_name}</p>
                  )}
                </div>
                <span className="text-muted-foreground">→</span>
              </button>
            ))}
          </div>
        )}
      </div>
    </div>
  )
}
