import { useState, type FormEvent } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { createEpisode, listEpisodes, type Episode, type Job } from '@/api/episodes'
import { retryJob } from '@/api/jobs'
import { JobProgress } from '@/components/JobProgress'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Badge } from '@/components/ui/badge'
import { Skeleton } from '@/components/ui/skeleton'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'

const ACTIVE_JOB_STATUSES: Job['status'][] = ['pending', 'running', 'retrying']

function latestJobOf(episode: Episode): Job | null {
  if (episode.jobs.length === 0) return null
  return episode.jobs.reduce((latest, job) => (job.id > latest.id ? job : latest))
}

interface ProjectDetailPageProps {
  projectId: number
  onBack: () => void
}

export function ProjectDetailPage({ projectId, onBack }: ProjectDetailPageProps) {
  const queryClient = useQueryClient()
  const [sourceUrl, setSourceUrl] = useState('')

  const episodesQuery = useQuery({
    queryKey: ['episodes', projectId],
    queryFn: () => listEpisodes(projectId),
    refetchInterval: (query) => {
      const episodes = query.state.data
      const hasActiveJob = episodes?.some((episode) => {
        const latest = latestJobOf(episode)
        return latest !== null && ACTIVE_JOB_STATUSES.includes(latest.status)
      })
      return hasActiveJob ? 2000 : false
    },
  })

  const createEpisodeMutation = useMutation({
    mutationFn: (url: string) => createEpisode(projectId, { source_url: url }),
    onSuccess: () => {
      setSourceUrl('')
      queryClient.invalidateQueries({ queryKey: ['episodes', projectId] })
    },
  })

  const retryMutation = useMutation({
    mutationFn: (jobId: number) => retryJob(jobId),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['episodes', projectId] })
    },
  })

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!sourceUrl.trim()) return
    createEpisodeMutation.mutate(sourceUrl.trim())
  }

  function handleJobTerminal() {
    queryClient.invalidateQueries({ queryKey: ['episodes', projectId] })
  }

  return (
    <div className="mx-auto flex max-w-3xl flex-col gap-6 p-6">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-2xl font-semibold">Episodes</h1>
          <p className="text-sm text-muted-foreground">Download and track episodes for this project.</p>
        </div>
        <Button variant="outline" onClick={onBack}>
          Back to projects
        </Button>
      </div>

      <Card>
        <CardHeader>
          <CardTitle>New episode</CardTitle>
        </CardHeader>
        <CardContent>
          <form className="flex flex-col gap-4" onSubmit={handleSubmit}>
            <div className="flex flex-col gap-2">
              <Label htmlFor="episode-url">Source URL</Label>
              <Input
                id="episode-url"
                placeholder="https://www.bilibili.com/video/..."
                value={sourceUrl}
                onChange={(event) => setSourceUrl(event.target.value)}
                required
              />
            </div>
            {createEpisodeMutation.isError ? (
              <Alert variant="destructive">
                <AlertTitle>Could not create episode</AlertTitle>
                <AlertDescription>{(createEpisodeMutation.error as Error).message}</AlertDescription>
              </Alert>
            ) : null}
            <Button type="submit" disabled={createEpisodeMutation.isPending}>
              {createEpisodeMutation.isPending ? 'Submitting...' : 'Download episode'}
            </Button>
          </form>
        </CardContent>
      </Card>

      <div className="flex flex-col gap-4">
        {episodesQuery.isLoading ? (
          <>
            <Skeleton className="h-24 w-full" />
            <Skeleton className="h-24 w-full" />
          </>
        ) : episodesQuery.isError ? (
          <Alert variant="destructive">
            <AlertTitle>Could not load episodes</AlertTitle>
            <AlertDescription>{(episodesQuery.error as Error).message}</AlertDescription>
          </Alert>
        ) : (episodesQuery.data ?? []).length === 0 ? (
          <p className="text-sm text-muted-foreground">No episodes yet.</p>
        ) : (
          (episodesQuery.data ?? []).map((episode) => {
            const latestJob = latestJobOf(episode)
            return (
              <Card key={episode.id}>
                <CardHeader>
                  <CardTitle className="flex items-center justify-between text-base">
                    <span className="truncate">{episode.source_url}</span>
                    <Badge variant="outline">{episode.source_platform}</Badge>
                  </CardTitle>
                </CardHeader>
                <CardContent className="flex flex-col gap-3">
                  {latestJob && ACTIVE_JOB_STATUSES.includes(latestJob.status) ? (
                    <JobProgress jobId={latestJob.id} onTerminal={handleJobTerminal} />
                  ) : latestJob?.status === 'failed' ? (
                    <div className="flex flex-col gap-2">
                      <Alert variant="destructive">
                        <AlertTitle>Download failed</AlertTitle>
                        <AlertDescription>{latestJob.error_message ?? 'Unknown error'}</AlertDescription>
                      </Alert>
                      <Button
                        variant="outline"
                        size="sm"
                        className="w-fit"
                        disabled={retryMutation.isPending}
                        onClick={() => retryMutation.mutate(latestJob.id)}
                      >
                        Retry
                      </Button>
                    </div>
                  ) : episode.asset_files.length > 0 ? (
                    <ul className="flex flex-col gap-1 text-sm text-muted-foreground">
                      {episode.asset_files.map((asset) => (
                        <li key={asset.id}>
                          {asset.asset_type}: {asset.file_path}
                        </li>
                      ))}
                    </ul>
                  ) : (
                    <Badge variant="secondary">{episode.status}</Badge>
                  )}
                </CardContent>
              </Card>
            )
          })
        )}
      </div>
    </div>
  )
}
