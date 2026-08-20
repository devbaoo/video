import { useState, type FormEvent } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { createEpisode, listEpisodes, startAutoPipeline, type Episode, type Job } from '@/api/episodes'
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
import { Separator } from '@/components/ui/separator'
import { AutoEpisodeCard } from '@/components/AutoEpisodeCard'

const ACTIVE_JOB_STATUSES: Job['status'][] = ['pending', 'running', 'retrying']

const ASSET_TYPE_LABELS: Record<string, string> = {
  raw_video: 'Video gốc',
  blurred_video: 'Video đã blur',
  burned_video: 'Video có phụ đề',
  narration_audio: 'Audio thuyết minh',
}

const TONE_OPTIONS: { value: string; label: string }[] = [
  { value: 'neutral', label: 'Trung lập' },
  { value: 'romance', label: 'Lãng mạn' },
  { value: 'comedy', label: 'Hài hước' },
  { value: 'action', label: 'Hành động' },
]

const MODEL_OPTIONS: { value: string; label: string }[] = [
  { value: 'qwen/qwen3.8-max', label: 'Qwen3.8 Max (mặc định)' },
  { value: 'deepseek/deepseek-v4-pro', label: 'DeepSeek V4 Pro' },
]

const DEFAULT_MODEL = 'qwen/qwen3.8-max'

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

// Step wrapper component for pipeline steps
interface PipelineStepProps {
  step: number
  title: string
  description?: string
  badge?: React.ReactNode
  children: React.ReactNode
  variant?: 'default' | 'optional'
}

function PipelineStep({ step, title, description, badge, children, variant = 'default' }: PipelineStepProps) {
  return (
    <div className="flex flex-col gap-3">
      <div className="flex items-center gap-3">
        <div className={`flex h-7 w-7 shrink-0 items-center justify-center rounded-full text-sm font-semibold
          ${variant === 'optional'
            ? 'bg-muted text-muted-foreground'
            : 'bg-primary text-primary-foreground'
          }`}>
          {step}
        </div>
        <div className="flex items-center gap-2">
          <h3 className="font-semibold">{title}</h3>
          {variant === 'optional' && (
            <span className="text-xs text-muted-foreground">(tuỳ chọn)</span>
          )}
          {badge}
        </div>
        {description && <p className="text-sm text-muted-foreground">{description}</p>}
      </div>
      <div className="ml-10">{children}</div>
    </div>
  )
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
      <TableCell className="text-muted-foreground">{line.index}</TableCell>
      <TableCell className="whitespace-nowrap text-xs text-muted-foreground">
        {formatTimestamp(line.start_seconds)} – {formatTimestamp(line.end_seconds)}
      </TableCell>
      <TableCell>
        <Input
          value={text}
          onChange={(event) => setText(event.target.value)}
          onBlur={handleBlur}
          onKeyDown={(event) => {
            if (event.key === 'Enter') event.currentTarget.blur()
          }}
          className="h-8 text-sm"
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
  const [model, setModel] = useState(DEFAULT_MODEL)
  const [showAllZhLines, setShowAllZhLines] = useState(false)
  const [showAllViLines, setShowAllViLines] = useState(false)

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
  const subtitles = subtitlesQuery.data ?? []
  const sourceZhTrack = subtitles.find((track) => track.language === 'zh')
  const viTrack = subtitles.find((track) => track.language === 'vi')

  return (
    <div className="flex flex-col gap-6">
      {/* Step 2: Transcribe */}
      <PipelineStep step={2} title="Nhận dạng giọng nói (STT)">
        <div className="flex flex-col gap-3">
          {latestTranscribeJob && ACTIVE_JOB_STATUSES.includes(latestTranscribeJob.status) ? (
            <JobProgress jobId={latestTranscribeJob.id} onTerminal={handleTranscribeTerminal} />
          ) : latestTranscribeJob?.status === 'failed' ? (
            <div className="flex flex-col gap-2">
              <Alert variant="destructive">
                <AlertTitle>Nhận dạng thất bại</AlertTitle>
                <AlertDescription>{latestTranscribeJob.error_message ?? 'Lỗi không xác định'}</AlertDescription>
              </Alert>
              <Button
                variant="outline" size="sm" className="w-fit"
                disabled={retryPending}
                onClick={() => onRetryJob(latestTranscribeJob.id)}
              >
                Thử lại
              </Button>
            </div>
          ) : sourceZhTrack ? (
            <div className="flex items-center gap-2 text-sm text-green-600 dark:text-green-400">
              <span>✅</span>
              <span>{sourceZhTrack.lines.length} dòng phụ đề đã nhận dạng</span>
              <Button
                variant="ghost" size="sm" className="h-7 text-xs"
                disabled={transcribeMutation.isPending}
                onClick={() => transcribeMutation.mutate()}
              >
                Chạy lại
              </Button>
            </div>
          ) : (
            <div className="flex flex-col gap-3">
              <div className="flex items-center gap-2">
                <Button
                  size="sm" disabled={transcribeMutation.isPending}
                  onClick={() => transcribeMutation.mutate()}
                >
                  {transcribeMutation.isPending ? 'Đang bắt đầu...' : '🎤 Bắt đầu nhận dạng'}
                </Button>
                <span className="text-sm text-muted-foreground">hoặc</span>
              </div>
              <form className="flex items-end gap-2" onSubmit={handleImportSubmit}>
                <div className="flex flex-col gap-1">
                  <Label htmlFor={`import-srt-${episode.id}`} className="text-xs">Nhập file .srt thủ công</Label>
                  <Input
                    id={`import-srt-${episode.id}`}
                    type="file" accept=".srt"
                    onChange={(event) => setSelectedFile(event.target.files?.[0] ?? null)}
                    className="h-8 text-xs"
                  />
                </div>
                <Button type="submit" variant="outline" size="sm"
                  disabled={!selectedFile || importMutation.isPending}
                >
                  {importMutation.isPending ? 'Đang nhập...' : 'Nhập'}
                </Button>
              </form>
            </div>
          )}
          {transcribeMutation.isError && (
            <Alert variant="destructive">
              <AlertDescription>{(transcribeMutation.error as Error).message}</AlertDescription>
            </Alert>
          )}
          {importMutation.isError && (
            <Alert variant="destructive">
              <AlertDescription>{(importMutation.error as Error).message}</AlertDescription>
            </Alert>
          )}

          {/* Show zh subtitle lines */}
          {sourceZhTrack && sourceZhTrack.lines.length > 0 && (
            <div className="flex flex-col gap-1">
              <div className="rounded-md border overflow-hidden">
                <Table>
                  <TableHeader>
                    <TableRow>
                      <TableHead className="w-12">#</TableHead>
                      <TableHead className="w-32">Thời gian</TableHead>
                      <TableHead>Phụ đề gốc (中文)</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {(showAllZhLines ? sourceZhTrack.lines : sourceZhTrack.lines.slice(0, 5)).map((line) => (
                      <TableRow key={line.index}>
                        <TableCell className="text-muted-foreground text-xs">{line.index}</TableCell>
                        <TableCell className="text-xs text-muted-foreground whitespace-nowrap">
                          {formatTimestamp(line.start_seconds)}
                        </TableCell>
                        <TableCell className="text-sm">{line.text}</TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              </div>
              {sourceZhTrack.lines.length > 5 && (
                <Button variant="ghost" size="sm" className="self-start text-xs"
                  onClick={() => setShowAllZhLines(!showAllZhLines)}
                >
                  {showAllZhLines ? 'Thu gọn' : `Xem tất cả ${sourceZhTrack.lines.length} dòng`}
                </Button>
              )}
            </div>
          )}
        </div>
      </PipelineStep>

      {/* Step 3: Translate */}
      {sourceZhTrack && (
        <PipelineStep step={3} title="Dịch sang tiếng Việt">
          <div className="flex flex-col gap-3">
            {latestTranslateJob && ACTIVE_JOB_STATUSES.includes(latestTranslateJob.status) ? (
              <JobProgress jobId={latestTranslateJob.id} onTerminal={handleTranslateTerminal} />
            ) : (
              <>
                {latestTranslateJob?.status === 'failed' && (
                  <Alert variant="destructive">
                    <AlertTitle>Dịch thất bại</AlertTitle>
                    <AlertDescription>{latestTranslateJob.error_message ?? 'Lỗi không xác định'}</AlertDescription>
                  </Alert>
                )}
                {viTrack ? (
                  <div className="flex items-center gap-2 text-sm text-green-600 dark:text-green-400">
                    <span>✅</span>
                    <span>{viTrack.lines.length} dòng đã dịch</span>
                    <Button
                      variant="ghost" size="sm" className="h-7 text-xs"
                      disabled={translateMutation.isPending}
                      onClick={() => translateMutation.mutate(sourceZhTrack.id)}
                    >
                      Dịch lại
                    </Button>
                  </div>
                ) : (
                  <div className="flex flex-wrap items-end gap-2">
                    <div className="flex flex-col gap-1">
                      <Label htmlFor={`tone-${episode.id}`} className="text-xs">Giọng văn</Label>
                      <Select value={tone} onValueChange={setTone}>
                        <SelectTrigger id={`tone-${episode.id}`} className="h-8 w-36 text-sm">
                          <SelectValue />
                        </SelectTrigger>
                        <SelectContent>
                          {TONE_OPTIONS.map((option) => (
                            <SelectItem key={option.value} value={option.value}>{option.label}</SelectItem>
                          ))}
                        </SelectContent>
                      </Select>
                    </div>
                    <div className="flex flex-col gap-1">
                      <Label htmlFor={`model-${episode.id}`} className="text-xs">Model AI</Label>
                      <Select value={model} onValueChange={setModel}>
                        <SelectTrigger id={`model-${episode.id}`} className="h-8 w-52 text-sm">
                          <SelectValue />
                        </SelectTrigger>
                        <SelectContent>
                          {MODEL_OPTIONS.map((option) => (
                            <SelectItem key={option.value} value={option.value}>{option.label}</SelectItem>
                          ))}
                        </SelectContent>
                      </Select>
                    </div>
                    <Button
                      size="sm"
                      disabled={translateMutation.isPending || !model.trim()}
                      onClick={() => translateMutation.mutate(sourceZhTrack.id)}
                    >
                      {translateMutation.isPending ? 'Đang bắt đầu...' : '🌐 Dịch'}
                    </Button>
                  </div>
                )}
                {translateMutation.isError && (
                  <Alert variant="destructive">
                    <AlertDescription>{(translateMutation.error as Error).message}</AlertDescription>
                  </Alert>
                )}
              </>
            )}

            {/* Show vi subtitle lines (editable) */}
            {viTrack && viTrack.lines.length > 0 && (
              <div className="flex flex-col gap-1">
                <p className="text-xs text-muted-foreground">Click vào ô text để sửa, nhấn Enter hoặc click ra ngoài để lưu.</p>
                <div className="rounded-md border overflow-hidden">
                  <Table>
                    <TableHeader>
                      <TableRow>
                        <TableHead className="w-12">#</TableHead>
                        <TableHead className="w-32">Thời gian</TableHead>
                        <TableHead>Phụ đề tiếng Việt</TableHead>
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {(showAllViLines ? viTrack.lines : viTrack.lines.slice(0, 10)).map((line) => (
                        <EditableLineRow
                          key={`${line.index}-${line.text}`}
                          line={line}
                          onSave={(text) =>
                            updateLineMutation.mutate({ trackId: viTrack.id, index: line.index, text })
                          }
                        />
                      ))}
                    </TableBody>
                  </Table>
                </div>
                {viTrack.lines.length > 10 && (
                  <Button variant="ghost" size="sm" className="self-start text-xs"
                    onClick={() => setShowAllViLines(!showAllViLines)}
                  >
                    {showAllViLines ? 'Thu gọn' : `Xem tất cả ${viTrack.lines.length} dòng`}
                  </Button>
                )}
              </div>
            )}
          </div>
        </PipelineStep>
      )}
    </div>
  )
}

interface ProjectDetailPageProps {
  projectId: number
  onBack: () => void
}

export function ProjectDetailPage({ projectId, onBack }: ProjectDetailPageProps) {
  const queryClient = useQueryClient()
  const [isAutoMode, setIsAutoMode] = useState(false)
  const [sourceUrl, setSourceUrl] = useState('')
  const [episodeNumberInput, setEpisodeNumberInput] = useState('')
  const [autoVoice, setAutoVoice] = useState('sweet-female-vietnamese')
  const [autoTone, setAutoTone] = useState('neutral')
  const [autoModel, setAutoModel] = useState(DEFAULT_MODEL)
  const [autoBgMode, setAutoBgMode] = useState<'keep_low' | 'mute' | 'vocal_remove'>('vocal_remove')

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
    mutationFn: ({ url, episodeNumber }: { url: string; episodeNumber: number | null }) =>
      createEpisode(projectId, { source_url: url, episode_number: episodeNumber }),
    onSuccess: () => {
      setSourceUrl('')
      setEpisodeNumberInput('')
      queryClient.invalidateQueries({ queryKey: ['episodes', projectId] })
    },
  })

  const autoPipelineMutation = useMutation({
    mutationFn: ({
      url,
      episodeNumber,
    }: {
      url: string
      episodeNumber: number | null
    }) =>
      startAutoPipeline(projectId, {
        source_url: url,
        episode_number: episodeNumber,
        config: {
          voice: autoVoice,
          tone: autoTone,
          translation_model: autoModel,
          background_mode: autoBgMode,
        },
      }),
    onSuccess: () => {
      setSourceUrl('')
      setEpisodeNumberInput('')
      queryClient.invalidateQueries({ queryKey: ['episodes', projectId] })
    },
  })

  const retryMutation = useMutation({
    mutationFn: (jobId: number) => retryJob(jobId),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['episodes', projectId] })
    },
  })

  function parseBilibiliEpisodeNumber(url: string): number | null {
    try {
      const p = new URL(url).searchParams.get('p')
      if (p && /^\d+$/.test(p)) return parseInt(p, 10)
    } catch {
      // invalid URL
    }
    return null
  }

  function handleUrlChange(value: string) {
    setSourceUrl(value)
    const detected = parseBilibiliEpisodeNumber(value)
    if (detected !== null) {
      setEpisodeNumberInput(String(detected))
    }
  }

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!sourceUrl.trim()) return
    const episodeNumber = episodeNumberInput.trim() ? parseInt(episodeNumberInput.trim(), 10) : null
    if (isAutoMode) {
      autoPipelineMutation.mutate({ url: sourceUrl.trim(), episodeNumber })
    } else {
      createEpisodeMutation.mutate({ url: sourceUrl.trim(), episodeNumber })
    }
  }

  function handleJobTerminal() {
    queryClient.invalidateQueries({ queryKey: ['episodes', projectId] })
  }

  const episodes: Episode[] = episodesQuery.data ?? []

  return (
    <div className="mx-auto flex max-w-5xl flex-col gap-6 p-6">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-2xl font-bold">Tập phim</h1>
          <p className="text-sm text-muted-foreground">Thêm link video và chạy pipeline dịch thuật.</p>
        </div>
        <Button variant="outline" size="sm" onClick={onBack}>
          ← Về trang dự án
        </Button>
      </div>

      {/* Add new episode */}
      <Card>
        <CardHeader>
          <CardTitle className="flex items-center justify-between text-base">
            <span>➕ Thêm tập mới</span>
            <div className="flex items-center gap-1 rounded-lg border p-1 text-sm">
              <button
                type="button"
                onClick={() => setIsAutoMode(false)}
                className={`rounded px-3 py-1 transition-colors ${
                  !isAutoMode
                    ? 'bg-primary text-primary-foreground'
                    : 'text-muted-foreground hover:text-foreground'
                }`}
              >
                Thủ công
              </button>
              <button
                type="button"
                onClick={() => setIsAutoMode(true)}
                className={`rounded px-3 py-1 transition-colors ${
                  isAutoMode
                    ? 'bg-primary text-primary-foreground'
                    : 'text-muted-foreground hover:text-foreground'
                }`}
              >
                ⚡ Tự động
              </button>
            </div>
          </CardTitle>
          {isAutoMode && (
            <p className="text-xs text-muted-foreground">
              Tự động chạy toàn bộ: Tải video → STT → Dịch tiếng Việt → TTS thuyết minh → Xuất video. Bỏ qua blur và burn subtitle.
            </p>
          )}
        </CardHeader>
        <CardContent>
          <form className="flex flex-col gap-3" onSubmit={handleSubmit}>
            <div className="flex flex-col gap-1">
              <Label htmlFor="episode-url">Đường dẫn video</Label>
              <Input
                id="episode-url"
                placeholder="https://www.bilibili.com/video/BV... hoặc https://www.douyin.com/video/..."
                value={sourceUrl}
                onChange={(event) => handleUrlChange(event.target.value)}
                required
              />
            </div>
            <div className="flex flex-col gap-1">
              <Label htmlFor="episode-number">
                Số tập{' '}
                <span className="text-sm font-normal text-muted-foreground">(tuỳ chọn, tự điền từ URL nếu có)</span>
              </Label>
              <Input
                id="episode-number"
                type="number"
                min={1}
                placeholder="VD: 3"
                value={episodeNumberInput}
                onChange={(event) => setEpisodeNumberInput(event.target.value)}
                className="w-32"
              />
            </div>

            {isAutoMode && (
              <>
                <Separator />
                <p className="text-sm font-medium">Cài đặt tự động</p>
                <div className="grid grid-cols-2 gap-3">
                  <div className="flex flex-col gap-1">
                    <Label>Giọng thuyết minh</Label>
                    <Select value={autoVoice} onValueChange={setAutoVoice}>
                      <SelectTrigger>
                        <SelectValue />
                      </SelectTrigger>
                      <SelectContent>
                        <SelectItem value="sweet-female-vietnamese">Xkiro — Nữ (sweet)</SelectItem>
                        <SelectItem value="confident-male-vietnamese">Xkiro — Nam (confident)</SelectItem>
                      </SelectContent>
                    </Select>
                  </div>
                  <div className="flex flex-col gap-1">
                    <Label>Tông dịch</Label>
                    <Select value={autoTone} onValueChange={setAutoTone}>
                      <SelectTrigger>
                        <SelectValue />
                      </SelectTrigger>
                      <SelectContent>
                        {TONE_OPTIONS.map((opt) => (
                          <SelectItem key={opt.value} value={opt.value}>
                            {opt.label}
                          </SelectItem>
                        ))}
                      </SelectContent>
                    </Select>
                  </div>
                  <div className="flex flex-col gap-1">
                    <Label>Model dịch</Label>
                    <Select value={autoModel} onValueChange={setAutoModel}>
                      <SelectTrigger>
                        <SelectValue />
                      </SelectTrigger>
                      <SelectContent>
                        {MODEL_OPTIONS.map((opt) => (
                          <SelectItem key={opt.value} value={opt.value}>
                            {opt.label}
                          </SelectItem>
                        ))}
                      </SelectContent>
                    </Select>
                  </div>
                  <div className="flex flex-col gap-1">
                    <Label>Âm nền</Label>
                    <Select value={autoBgMode} onValueChange={(v) => setAutoBgMode(v as 'keep_low' | 'mute' | 'vocal_remove')}>
                      <SelectTrigger>
                        <SelectValue />
                      </SelectTrigger>
                      <SelectContent>
                        <SelectItem value="vocal_remove">Xóa giọng gốc, giữ tiếng game</SelectItem>
                        <SelectItem value="mute">Tắt hết âm gốc</SelectItem>
                        <SelectItem value="keep_low">Giữ âm gốc nhỏ</SelectItem>
                      </SelectContent>
                    </Select>
                  </div>
                </div>
              </>
            )}

            {(createEpisodeMutation.isError || autoPipelineMutation.isError) && (
              <Alert variant="destructive">
                <AlertDescription>
                  {((isAutoMode ? autoPipelineMutation.error : createEpisodeMutation.error) as Error)?.message}
                </AlertDescription>
              </Alert>
            )}
            <Button
              type="submit"
              disabled={isAutoMode ? autoPipelineMutation.isPending : createEpisodeMutation.isPending}
              className="w-fit"
            >
              {isAutoMode
                ? autoPipelineMutation.isPending
                  ? 'Đang khởi động...'
                  : '⚡ Bắt đầu tự động'
                : createEpisodeMutation.isPending
                  ? 'Đang tạo...'
                  : '⬇️ Tải video'}
            </Button>
          </form>
        </CardContent>
      </Card>

      {/* Episode list */}
      {episodesQuery.isLoading ? (
        <div className="flex flex-col gap-3">
          <Skeleton className="h-40 w-full" />
          <Skeleton className="h-40 w-full" />
        </div>
      ) : episodesQuery.isError ? (
        <Alert variant="destructive">
          <AlertTitle>Không tải được danh sách tập phim</AlertTitle>
          <AlertDescription>{(episodesQuery.error as Error).message}</AlertDescription>
        </Alert>
      ) : episodes.length === 0 ? (
        <div className="rounded-lg border border-dashed p-8 text-center">
          <p className="text-muted-foreground">Chưa có tập nào. Thêm đường dẫn video ở trên để bắt đầu.</p>
        </div>
      ) : (
        episodes.map((episode) => {
          const autoJob = latestJobOfType(episode, 'auto_pipeline')
          const latestDownloadJob = latestJobOfType(episode, 'download')
          const isReady = episode.status === 'ready'

          // Auto mode episode: simplified view with progress + download
          if (autoJob) {
            return (
              <Card key={episode.id} className="overflow-hidden">
                <CardHeader className="pb-3">
                  <CardTitle className="flex items-center gap-2 text-sm">
                    <Badge variant="secondary" className="shrink-0">⚡ Auto</Badge>
                    {episode.episode_number != null && (
                      <span className="text-muted-foreground">Tập {episode.episode_number}</span>
                    )}
                  </CardTitle>
                </CardHeader>
                <CardContent>
                  <AutoEpisodeCard episode={episode} autoJob={autoJob} />
                </CardContent>
              </Card>
            )
          }

          return (
            <Card key={episode.id} className="overflow-hidden">
              <CardHeader className="pb-3">
                <CardTitle className="flex items-center justify-between gap-3 text-sm">
                  <span className="min-w-0 flex-1 break-all font-mono text-xs text-muted-foreground">
                    {episode.source_url}
                  </span>
                  <div className="flex shrink-0 items-center gap-2">
                    <Badge variant="outline" className="shrink-0">{episode.source_platform}</Badge>
                    {isReady && (
                      <Badge variant="secondary" className="bg-green-100 text-green-700 dark:bg-green-900 dark:text-green-300">
                        ✓ Sẵn sàng
                      </Badge>
                    )}
                  </div>
                </CardTitle>
              </CardHeader>

              <CardContent className="flex flex-col gap-6">
                {/* Step 1: Download */}
                <PipelineStep step={1} title="Tải video">
                  {latestDownloadJob && ACTIVE_JOB_STATUSES.includes(latestDownloadJob.status) ? (
                    <JobProgress jobId={latestDownloadJob.id} onTerminal={handleJobTerminal} />
                  ) : latestDownloadJob?.status === 'failed' ? (
                    <div className="flex flex-col gap-2">
                      <Alert variant="destructive">
                        <AlertTitle>Tải video thất bại</AlertTitle>
                        <AlertDescription>{latestDownloadJob.error_message ?? 'Lỗi không xác định'}</AlertDescription>
                      </Alert>
                      <Button
                        variant="outline" size="sm" className="w-fit"
                        disabled={retryMutation.isPending}
                        onClick={() => retryMutation.mutate(latestDownloadJob.id)}
                      >
                        Thử lại
                      </Button>
                    </div>
                  ) : episode.asset_files.length > 0 ? (
                    <div className="flex flex-col gap-1">
                      <p className="text-sm text-green-600 dark:text-green-400">✅ Đã tải xong</p>
                      {episode.asset_files.map((asset) => (
                        <p key={asset.id} className="text-xs text-muted-foreground">
                          {ASSET_TYPE_LABELS[asset.asset_type] ?? asset.asset_type}: {asset.file_path.split('/').pop() ?? asset.file_path}
                        </p>
                      ))}
                    </div>
                  ) : (
                    <Badge variant="secondary">{episode.status}</Badge>
                  )}
                </PipelineStep>

                {/* Steps 2-3 (Subtitles) - only show when ready */}
                {isReady && (
                  <>
                    <Separator />
                    <SubtitleSection
                      episode={episode}
                      onRetryJob={(jobId) => retryMutation.mutate(jobId)}
                      retryPending={retryMutation.isPending}
                      onJobTerminal={handleJobTerminal}
                    />
                  </>
                )}

                {/* Step 4: Blur Editor (optional) */}
                {isReady && (
                  <>
                    <Separator />
                    <PipelineStep step={4} title="Blur" variant="optional">
                      <BlurEditor episode={episode} />
                    </PipelineStep>
                  </>
                )}

                {/* Step 5: Subtitle Burn */}
                {isReady && (
                  <>
                    <Separator />
                    <PipelineStep step={5} title="Burn phụ đề vào video">
                      <SubtitleBurnPanel episode={episode} />
                    </PipelineStep>
                  </>
                )}

                {/* Step 6: TTS (optional) */}
                {isReady && (
                  <>
                    <Separator />
                    <PipelineStep step={6} title="Thuyết minh TTS" variant="optional">
                      <TtsPanel episode={episode} />
                    </PipelineStep>
                  </>
                )}

                {/* Step 7: Export */}
                {isReady && (
                  <>
                    <Separator />
                    <PipelineStep step={7} title="Xuất video cuối">
                      <ExportPanel episode={episode} />
                    </PipelineStep>
                  </>
                )}
              </CardContent>
            </Card>
          )
        })
      )}
    </div>
  )
}
