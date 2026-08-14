import { useState, type FormEvent } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { createEpisode, listEpisodes, type Episode, type Job } from '@/api/episodes'
import { retryJob } from '@/api/jobs'
import { importSubtitle, listSubtitles, transcribeEpisode, type SubtitleLine } from '@/api/subtitles'
import { translateTrack, updateSubtitleLine } from '@/api/translations'
import { BlurEditor } from '@/editor/BlurEditor'
import { SubtitleBurnPanel } from '@/subtitle/SubtitleBurnPanel'
import { TtsPanel } from '@/tts/TtsPanel'
import { ExportPanel } from '@/export/ExportPanel'
import { JobProgress } from '@/components/JobProgress'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Badge } from '@/components/ui/badge'
import { Skeleton } from '@/components/ui/skeleton'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'

const ACTIVE_JOB_STATUSES: Job['status'][] = ['pending', 'running', 'retrying']

const TONE_OPTIONS: { value: string; label: string }[] = [
  { value: 'neutral', label: 'Neutral' },
  { value: 'romance', label: 'Romance' },
  { value: 'comedy', label: 'Comedy' },
  { value: 'action', label: 'Action' },
]

function latestJobOf(episode: Episode): Job | null {
  if (episode.jobs.length === 0) return null
  return episode.jobs.reduce((latest, job) => (job.id > latest.id ? job : latest))
}

function latestJobOfType(episode: Episode, jobType: Job['job_type']): Job | null {
  const jobs = episode.jobs.filter((job) => job.job_type === jobType)
  if (jobs.length === 0) return null
  return jobs.reduce((latest, job) => (job.id > latest.id ? job : latest))
}

function formatTimestamp(seconds: number): string {
  const minutes = Math.floor(seconds / 60)
  const rest = (seconds % 60).toFixed(1).padStart(4, '0')
  return `${minutes}:${rest}`
}

interface EditableLineRowProps {
  line: SubtitleLine
  onSave: (text: string) => void
}

function EditableLineRow({ line, onSave }: EditableLineRowProps) {
  const [text, setText] = useState(line.text)

  function handleBlur() {
    if (text !== line.text) onSave(text)
  }

  return (
    <TableRow>
      <TableCell>{line.index}</TableCell>
      <TableCell>
        {formatTimestamp(line.start_seconds)} - {formatTimestamp(line.end_seconds)}
      </TableCell>
      <TableCell>
        <Input
          value={text}
          onChange={(event) => setText(event.target.value)}
          onBlur={handleBlur}
          onKeyDown={(event) => {
            if (event.key === 'Enter') event.currentTarget.blur()
          }}
        />
      </TableCell>
    </TableRow>
  )
}

interface SubtitleSectionProps {
  episode: Episode
  onRetryJob: (jobId: number) => void
  retryPending: boolean
  onJobTerminal: () => void
}

function SubtitleSection({ episode, onRetryJob, retryPending, onJobTerminal }: SubtitleSectionProps) {
  const queryClient = useQueryClient()
  const [selectedFile, setSelectedFile] = useState<File | null>(null)
  const [tone, setTone] = useState('neutral')
  const [model, setModel] = useState('openai/gpt-4o-mini')

  const subtitlesQuery = useQuery({
    queryKey: ['subtitles', episode.id],
    queryFn: () => listSubtitles(episode.id),
  })

  const transcribeMutation = useMutation({
    mutationFn: () => transcribeEpisode(episode.id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['episodes', episode.project_id] })
    },
  })

  const translateMutation = useMutation({
    mutationFn: (sourceTrackId: number) =>
      translateTrack(sourceTrackId, { tone, model, target_language: 'vi' }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['episodes', episode.project_id] })
    },
  })

  const updateLineMutation = useMutation({
    mutationFn: ({ trackId, index, text }: { trackId: number; index: number; text: string }) =>
      updateSubtitleLine(trackId, index, text),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['subtitles', episode.id] })
    },
  })

  const importMutation = useMutation({
    mutationFn: (file: File) => importSubtitle(episode.id, file),
    onSuccess: () => {
      setSelectedFile(null)
      queryClient.invalidateQueries({ queryKey: ['subtitles', episode.id] })
    },
  })

  function handleImportSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!selectedFile) return
    importMutation.mutate(selectedFile)
  }

  function handleTranscribeTerminal() {
    queryClient.invalidateQueries({ queryKey: ['subtitles', episode.id] })
    onJobTerminal()
  }

  function handleTranslateTerminal() {
    queryClient.invalidateQueries({ queryKey: ['subtitles', episode.id] })
    onJobTerminal()
  }

  const latestTranscribeJob = latestJobOfType(episode, 'transcribe')
  const latestTranslateJob = latestJobOfType(episode, 'translate')
  const sourceZhTrack = (subtitlesQuery.data ?? []).find((track) => track.language === 'zh')

  return (
    <div className="flex flex-col gap-3 border-t pt-3">
      <h3 className="text-sm font-medium">Subtitles (zh)</h3>

      {latestTranscribeJob && ACTIVE_JOB_STATUSES.includes(latestTranscribeJob.status) ? (
        <JobProgress jobId={latestTranscribeJob.id} onTerminal={handleTranscribeTerminal} />
      ) : latestTranscribeJob?.status === 'failed' ? (
        <div className="flex flex-col gap-2">
          <Alert variant="destructive">
            <AlertTitle>Transcribe failed</AlertTitle>
            <AlertDescription>{latestTranscribeJob.error_message ?? 'Unknown error'}</AlertDescription>
          </Alert>
          <Button
            variant="outline"
            size="sm"
            className="w-fit"
            disabled={retryPending}
            onClick={() => onRetryJob(latestTranscribeJob.id)}
          >
            Retry
          </Button>
        </div>
      ) : (
        <Button
          variant="outline"
          size="sm"
          className="w-fit"
          disabled={transcribeMutation.isPending}
          onClick={() => transcribeMutation.mutate()}
        >
          {transcribeMutation.isPending ? 'Starting...' : 'Transcribe'}
        </Button>
      )}
      {transcribeMutation.isError ? (
        <Alert variant="destructive">
          <AlertTitle>Could not start transcribe</AlertTitle>
          <AlertDescription>{(transcribeMutation.error as Error).message}</AlertDescription>
        </Alert>
      ) : null}

      <form className="flex items-end gap-2" onSubmit={handleImportSubmit}>
        <div className="flex flex-col gap-2">
          <Label htmlFor={`import-srt-${episode.id}`}>Import .srt</Label>
          <Input
            id={`import-srt-${episode.id}`}
            type="file"
            accept=".srt"
            onChange={(event) => setSelectedFile(event.target.files?.[0] ?? null)}
          />
        </div>
        <Button type="submit" variant="outline" size="sm" disabled={!selectedFile || importMutation.isPending}>
          {importMutation.isPending ? 'Importing...' : 'Import'}
        </Button>
      </form>
      {importMutation.isError ? (
        <Alert variant="destructive">
          <AlertTitle>Could not import subtitle</AlertTitle>
          <AlertDescription>{(importMutation.error as Error).message}</AlertDescription>
        </Alert>
      ) : null}

      {sourceZhTrack ? (
        <div className="flex flex-col gap-2 border-t pt-3">
          <h4 className="text-sm font-medium">Translate to Vietnamese</h4>
          {latestTranslateJob && ACTIVE_JOB_STATUSES.includes(latestTranslateJob.status) ? (
            <JobProgress jobId={latestTranslateJob.id} onTerminal={handleTranslateTerminal} />
          ) : (
            <>
              {latestTranslateJob?.status === 'failed' ? (
                <Alert variant="destructive">
                  <AlertTitle>Translate failed</AlertTitle>
                  <AlertDescription>{latestTranslateJob.error_message ?? 'Unknown error'}</AlertDescription>
                </Alert>
              ) : null}
              <div className="flex items-end gap-2">
                <div className="flex flex-col gap-2">
                  <Label htmlFor={`tone-${episode.id}`}>Tone</Label>
                  <Select value={tone} onValueChange={setTone}>
                    <SelectTrigger id={`tone-${episode.id}`} className="w-40">
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      {TONE_OPTIONS.map((option) => (
                        <SelectItem key={option.value} value={option.value}>
                          {option.label}
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                </div>
                <div className="flex flex-col gap-2">
                  <Label htmlFor={`model-${episode.id}`}>Model</Label>
                  <Input
                    id={`model-${episode.id}`}
                    value={model}
                    onChange={(event) => setModel(event.target.value)}
                    className="w-56"
                  />
                </div>
                <Button
                  variant="outline"
                  size="sm"
                  disabled={translateMutation.isPending || !model.trim()}
                  onClick={() => translateMutation.mutate(sourceZhTrack.id)}
                >
                  {translateMutation.isPending ? 'Starting...' : 'Translate'}
                </Button>
              </div>
              {translateMutation.isError ? (
                <Alert variant="destructive">
                  <AlertTitle>Could not start translate</AlertTitle>
                  <AlertDescription>{(translateMutation.error as Error).message}</AlertDescription>
                </Alert>
              ) : null}
            </>
          )}
        </div>
      ) : null}

      {(subtitlesQuery.data ?? []).map((track) => (
        <div key={track.id} className="flex flex-col gap-2">
          <div className="flex items-center gap-2">
            <Badge variant="outline">{track.language}</Badge>
            <Badge variant="secondary">{track.source}</Badge>
          </div>
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>#</TableHead>
                <TableHead>Time</TableHead>
                <TableHead>Text</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {track.lines.map((line) =>
                track.source === 'translated' ? (
                  <EditableLineRow
                    key={`${line.index}-${line.text}`}
                    line={line}
                    onSave={(text) => updateLineMutation.mutate({ trackId: track.id, index: line.index, text })}
                  />
                ) : (
                  <TableRow key={line.index}>
                    <TableCell>{line.index}</TableCell>
                    <TableCell>
                      {formatTimestamp(line.start_seconds)} - {formatTimestamp(line.end_seconds)}
                    </TableCell>
                    <TableCell className="whitespace-normal">{line.text}</TableCell>
                  </TableRow>
                ),
              )}
            </TableBody>
          </Table>
        </div>
      ))}
    </div>
  )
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
    <div className="mx-auto flex max-w-6xl flex-col gap-6 p-6">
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
            const latestDownloadJob = latestJobOfType(episode, 'download')
            return (
              <Card key={episode.id}>
                <CardHeader>
                  <CardTitle className="flex items-center justify-between text-base">
                    <span className="truncate">{episode.source_url}</span>
                    <Badge variant="outline">{episode.source_platform}</Badge>
                  </CardTitle>
                </CardHeader>
                <CardContent className="flex flex-col gap-3">
                  {latestDownloadJob && ACTIVE_JOB_STATUSES.includes(latestDownloadJob.status) ? (
                    <JobProgress jobId={latestDownloadJob.id} onTerminal={handleJobTerminal} />
                  ) : latestDownloadJob?.status === 'failed' ? (
                    <div className="flex flex-col gap-2">
                      <Alert variant="destructive">
                        <AlertTitle>Download failed</AlertTitle>
                        <AlertDescription>{latestDownloadJob.error_message ?? 'Unknown error'}</AlertDescription>
                      </Alert>
                      <Button
                        variant="outline"
                        size="sm"
                        className="w-fit"
                        disabled={retryMutation.isPending}
                        onClick={() => retryMutation.mutate(latestDownloadJob.id)}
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

                  {episode.status === 'ready' ? (
                    <SubtitleSection
                      episode={episode}
                      onRetryJob={(jobId) => retryMutation.mutate(jobId)}
                      retryPending={retryMutation.isPending}
                      onJobTerminal={handleJobTerminal}
                    />
                  ) : null}

                  {episode.status === 'ready' ? <BlurEditor episode={episode} /> : null}

                  {episode.status === 'ready' ? <SubtitleBurnPanel episode={episode} /> : null}

                  {episode.status === 'ready' ? <TtsPanel episode={episode} /> : null}

                  {episode.status === 'ready' ? <ExportPanel episode={episode} /> : null}
                </CardContent>
              </Card>
            )
          })
        )}
      </div>
    </div>
  )
}
