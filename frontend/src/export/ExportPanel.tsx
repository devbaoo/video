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
  { value: '1920x1080', label: '1920×1080 (Full HD)' },
  { value: '1280x720', label: '1280×720 (HD)' },
]

const BACKGROUND_MODE_OPTIONS: { value: ExportConfig['background_mode']; label: string }[] = [
  { value: 'vocal_remove', label: 'Xóa giọng gốc, giữ tiếng game' },
  { value: 'keep_low', label: 'Giữ âm gốc nhỏ' },
  { value: 'mute', label: 'Tắt hết âm gốc' },
]

function PrerequisiteError({ error }: { error: Error }) {
  try {
    const parsed = JSON.parse(error.message)
    const detail = parsed?.detail ?? parsed
    if (detail?.missing_prerequisites) {
      return (
        <ul className="list-disc pl-4 space-y-1">
          {(detail.missing_prerequisites as string[]).map((msg, i) => (
            <li key={i}>{msg}</li>
          ))}
        </ul>
      )
    }
  } catch {
    // not JSON, fall through
  }
  return <>{error.message}</>
}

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
      <h3 className="text-sm font-medium">Cài đặt xuất video</h3>

      <div className="flex flex-col gap-3 md:flex-row md:flex-wrap">
        <div className="flex flex-col gap-2">
          <Label htmlFor={`export-resolution-${episode.id}`}>Độ phân giải</Label>
          <Select
            value={config.resolution ?? 'source'}
            onValueChange={(value) => updateConfig('resolution', value === 'source' ? null : value)}
          >
            <SelectTrigger id={`export-resolution-${episode.id}`} className="w-48">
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
          <Label htmlFor={`export-genre-${episode.id}`}>Thể loại nội dung</Label>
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
          placeholder="Ví dụ: Series review ẩm thực tại Trung Quốc, phong cách hài hước và gần gũi, nhắm đến khán giả 18-30 tuổi..."
          rows={2}
        />
      </div>

      <div>
        <Button type="button" size="sm" disabled={exportMutation.isPending} onClick={() => exportMutation.mutate()}>
          {exportMutation.isPending ? 'Đang bắt đầu...' : '🚀 Xuất video'}
        </Button>
      </div>

      {exportMutation.isError ? (
        <Alert variant="destructive">
          <AlertTitle>Không thể xuất video</AlertTitle>
          <AlertDescription>
            <PrerequisiteError error={exportMutation.error as Error} />
          </AlertDescription>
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

function CopyButton({ text, label }: { text: string; label: string }) {
  const [copied, setCopied] = useState(false)

  async function handleCopy() {
    await navigator.clipboard.writeText(text)
    setCopied(true)
    setTimeout(() => setCopied(false), 2000)
  }

  return (
    <Button type="button" variant="outline" size="sm" onClick={handleCopy} className="shrink-0">
      {copied ? '✓ Đã sao chép' : `📋 ${label}`}
    </Button>
  )
}

function ExportResultView({ episodeId, result }: ExportResultViewProps) {
  const [title, setTitle] = useState(result.title)
  const [description, setDescription] = useState(result.description)
  const [thumbnailPrompt, setThumbnailPrompt] = useState(result.thumbnail_prompt)

  return (
    <div className="flex flex-col gap-4 rounded-md border p-4">
      <p className="text-sm font-medium text-green-600 dark:text-green-400">✅ Xuất video thành công!</p>

      <div className="flex flex-col gap-2">
        <div className="flex items-center justify-between gap-2">
          <Label htmlFor={`export-result-title-${episodeId}`}>Tiêu đề video</Label>
          <CopyButton text={title} label="Sao chép tiêu đề" />
        </div>
        <Input id={`export-result-title-${episodeId}`} value={title} onChange={(event) => setTitle(event.target.value)} />
      </div>

      <div className="flex flex-col gap-2">
        <div className="flex items-center justify-between gap-2">
          <Label htmlFor={`export-result-description-${episodeId}`}>Mô tả video</Label>
          <CopyButton text={description} label="Sao chép mô tả" />
        </div>
        <Textarea
          id={`export-result-description-${episodeId}`}
          value={description}
          onChange={(event) => setDescription(event.target.value)}
          rows={4}
        />
      </div>

      <div className="flex flex-col gap-2">
        <div className="flex items-center justify-between gap-2">
          <Label htmlFor={`export-result-thumbnail-${episodeId}`}>Prompt tạo thumbnail (AI)</Label>
          <CopyButton text={thumbnailPrompt} label="Sao chép prompt" />
        </div>
        <p className="text-xs text-muted-foreground">Dán prompt này vào Midjourney, DALL·E, hoặc Ideogram để tạo thumbnail.</p>
        <Textarea
          id={`export-result-thumbnail-${episodeId}`}
          value={thumbnailPrompt}
          onChange={(event) => setThumbnailPrompt(event.target.value)}
          rows={4}
        />
      </div>

      <div className="flex items-center gap-3">
        <a href={`${API_BASE_URL}/episodes/${episodeId}/final-video`} download>
          <Button type="button" variant="default" size="sm">
            ⬇️ Tải video final
          </Button>
        </a>
        <p className="text-xs text-muted-foreground">File MP4 đã ghép phụ đề và thuyết minh.</p>
      </div>
    </div>
  )
}
