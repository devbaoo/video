import { useState } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import type { Episode } from '@/api/episodes'
import { API_BASE_URL } from '@/api/client'
import {
  DEFAULT_EXPORT_CONFIG,
  exportEpisode,
  getExportResult,
  type ExportConfig,
  type ExportResult,
} from '@/api/export'
import { JobProgress } from '@/components/JobProgress'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Textarea } from '@/components/ui/textarea'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'

const RESOLUTION_OPTIONS: { value: string; label: string }[] = [
  { value: 'source', label: 'Giữ nguyên gốc' },
  { value: '1920x1080', label: '1920x1080' },
  { value: '1280x720', label: '1280x720' },
]

const BACKGROUND_MODE_OPTIONS: { value: ExportConfig['background_mode']; label: string }[] = [
  { value: 'keep_low', label: 'Giữ âm gốc nhỏ' },
  { value: 'mute', label: 'Tắt âm gốc' },
]

interface ExportPanelProps {
  episode: Episode
}

export function ExportPanel({ episode }: ExportPanelProps) {
  const queryClient = useQueryClient()
  const [config, setConfig] = useState<ExportConfig>(DEFAULT_EXPORT_CONFIG)
  const [jobId, setJobId] = useState<number | null>(null)
  const [result, setResult] = useState<ExportResult | null>(null)
  const [resultError, setResultError] = useState<string | null>(null)

  const exportMutation = useMutation({
    mutationFn: () => exportEpisode(episode.id, config),
    onSuccess: (data) => {
      setResult(null)
      setResultError(null)
      setJobId(data.job_id)
    },
  })

  function updateConfig<K extends keyof ExportConfig>(key: K, value: ExportConfig[K]) {
    setConfig((prev) => ({ ...prev, [key]: value }))
  }

  async function handleJobTerminal() {
    queryClient.invalidateQueries({ queryKey: ['episodes', episode.project_id] })
    try {
      const data = await getExportResult(episode.id)
      setResult(data)
    } catch (error) {
      setResultError((error as Error).message)
    }
  }

  return (
    <div className="flex flex-col gap-3 border-t pt-3">
      <h3 className="text-sm font-medium">Xuất video</h3>

      <div className="flex flex-col gap-3 md:flex-row md:flex-wrap">
        <div className="flex flex-col gap-2">
          <Label htmlFor={`export-resolution-${episode.id}`}>Resolution</Label>
          <Select
            value={config.resolution ?? 'source'}
            onValueChange={(value) => updateConfig('resolution', value === 'source' ? null : value)}
          >
            <SelectTrigger id={`export-resolution-${episode.id}`} className="w-44">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {RESOLUTION_OPTIONS.map((option) => (
                <SelectItem key={option.value} value={option.value}>
                  {option.label}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>

        <div className="flex flex-col gap-2">
          <Label htmlFor={`export-bg-mode-${episode.id}`}>Âm thanh gốc</Label>
          <Select
            value={config.background_mode}
            onValueChange={(value) => updateConfig('background_mode', value as ExportConfig['background_mode'])}
          >
            <SelectTrigger id={`export-bg-mode-${episode.id}`} className="w-48">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {BACKGROUND_MODE_OPTIONS.map((option) => (
                <SelectItem key={option.value} value={option.value}>
                  {option.label}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>

        <div className="flex flex-col gap-2">
          <Label htmlFor={`export-genre-${episode.id}`}>Thể loại</Label>
          <Input
            id={`export-genre-${episode.id}`}
            value={config.genre}
            onChange={(event) => updateConfig('genre', event.target.value)}
            className="w-48"
          />
        </div>
      </div>

      <div className="flex flex-col gap-2">
        <Label htmlFor={`export-series-context-${episode.id}`}>Bối cảnh series (tuỳ chọn)</Label>
        <Textarea
          id={`export-series-context-${episode.id}`}
          value={config.series_context ?? ''}
          onChange={(event) => updateConfig('series_context', event.target.value || null)}
        />
      </div>

      <div>
        <Button type="button" size="sm" disabled={exportMutation.isPending} onClick={() => exportMutation.mutate()}>
          {exportMutation.isPending ? 'Starting...' : 'Export'}
        </Button>
      </div>

      {exportMutation.isError ? (
        <Alert variant="destructive">
          <AlertTitle>Không thể bắt đầu export</AlertTitle>
          <AlertDescription>{(exportMutation.error as Error).message}</AlertDescription>
        </Alert>
      ) : null}

      {jobId ? <JobProgress jobId={jobId} onTerminal={handleJobTerminal} /> : null}

      {resultError ? (
        <Alert variant="destructive">
          <AlertTitle>Không lấy được kết quả export</AlertTitle>
          <AlertDescription>{resultError}</AlertDescription>
        </Alert>
      ) : null}

      {result ? <ExportResultView episodeId={episode.id} result={result} /> : null}
    </div>
  )
}

interface ExportResultViewProps {
  episodeId: number
  result: ExportResult
}

function ExportResultView({ episodeId, result }: ExportResultViewProps) {
  const [title, setTitle] = useState(result.title)
  const [description, setDescription] = useState(result.description)
  const [thumbnailPrompt, setThumbnailPrompt] = useState(result.thumbnail_prompt)

  return (
    <div className="flex flex-col gap-3 rounded-md border p-3">
      <div className="flex flex-col gap-2">
        <Label htmlFor={`export-result-title-${episodeId}`}>Title</Label>
        <Input id={`export-result-title-${episodeId}`} value={title} onChange={(event) => setTitle(event.target.value)} />
      </div>
      <div className="flex flex-col gap-2">
        <Label htmlFor={`export-result-description-${episodeId}`}>Description</Label>
        <Textarea
          id={`export-result-description-${episodeId}`}
          value={description}
          onChange={(event) => setDescription(event.target.value)}
        />
      </div>
      <div className="flex flex-col gap-2">
        <Label htmlFor={`export-result-thumbnail-${episodeId}`}>Thumbnail prompt</Label>
        <Textarea
          id={`export-result-thumbnail-${episodeId}`}
          value={thumbnailPrompt}
          onChange={(event) => setThumbnailPrompt(event.target.value)}
        />
      </div>
      <a
        href={`${API_BASE_URL}/episodes/${episodeId}/final-video`}
        download
        className="text-sm font-medium text-primary underline underline-offset-4"
      >
        Tải video final
      </a>
    </div>
  )
}
