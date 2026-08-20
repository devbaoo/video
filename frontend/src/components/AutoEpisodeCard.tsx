import { useEffect, useState } from 'react'
import { API_BASE_URL } from '@/api/client'
import type { Episode, Job } from '@/api/episodes'
import { getExportResult, type ExportResult } from '@/api/export'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Progress } from '@/components/ui/progress'
import { Skeleton } from '@/components/ui/skeleton'

const STEP_LABELS: Record<string, string> = {
  download: 'Tải video',
  transcribe: 'Nhận dạng giọng nói',
  translate: 'Dịch sang tiếng Việt',
  tts: 'Tổng hợp thuyết minh',
  export: 'Xuất video cuối',
  auto_pipeline: 'Đang xử lý...',
}

function getCurrentStep(episode: Episode, progress: number): string {
  // Content & thumbnail generation runs at 90-100%, no sub-job created for it
  if (progress >= 90) return 'Tạo tiêu đề, mô tả & thumbnail'
  const running = episode.jobs.find((j) => j.status === 'running')
  if (running) return STEP_LABELS[running.job_type] ?? running.job_type
  const pending = episode.jobs.find((j) => j.status === 'pending')
  if (pending) return STEP_LABELS[pending.job_type] ?? pending.job_type
  return ''
}

interface AutoEpisodeCardProps {
  episode: Episode
  autoJob: Job
}

export function AutoEpisodeCard({ episode, autoJob }: AutoEpisodeCardProps) {
  const isDone = autoJob.status === 'success'
  const isFailed = autoJob.status === 'failed'
  const isRunning = autoJob.status === 'running' || autoJob.status === 'pending'

  const progress = autoJob.progress_percent ?? 0
  const currentStep = isRunning ? getCurrentStep(episode, progress) : ''

  const [exportResult, setExportResult] = useState<ExportResult | null>(null)

  useEffect(() => {
    if (!isDone) return
    getExportResult(episode.id).then(setExportResult).catch(() => {})
  }, [isDone, episode.id])

  return (
    <div className="flex flex-col gap-4">
      {/* Header */}
      <div className="flex items-center justify-between gap-2">
        <span className="min-w-0 flex-1 break-all font-mono text-xs text-muted-foreground">
          {episode.source_url}
        </span>
        <div className="flex shrink-0 items-center gap-2">
          <Badge variant="outline" className="shrink-0">{episode.source_platform}</Badge>
          {isDone && (
            <Badge variant="secondary" className="bg-green-100 text-green-700 dark:bg-green-900 dark:text-green-300">
              ✓ Hoàn thành
            </Badge>
          )}
          {isFailed && (
            <Badge variant="destructive">Thất bại</Badge>
          )}
          {isRunning && (
            <Badge variant="secondary">Đang chạy</Badge>
          )}
        </div>
      </div>

      {/* Progress */}
      {isRunning && (
        <div className="flex flex-col gap-2">
          <div className="flex items-center justify-between text-sm">
            <span className="text-muted-foreground">{currentStep || 'Đang khởi động...'}</span>
            <span className="font-medium">{Math.round(progress)}%</span>
          </div>
          <Progress value={progress} className="h-2" />
          <p className="text-xs text-muted-foreground">
            Pipeline: Tải → STT → Dịch → TTS → Xuất video → Content
          </p>
        </div>
      )}

      {/* Error */}
      {isFailed && (
        <Alert variant="destructive">
          <AlertTitle>Pipeline thất bại</AlertTitle>
          <AlertDescription>{autoJob.error_message ?? 'Lỗi không xác định'}</AlertDescription>
        </Alert>
      )}

      {/* Results */}
      {isDone && (
        <div className="flex flex-col gap-4">
          <p className="text-sm text-green-600 dark:text-green-400">
            Video đã sẵn sàng để tải xuống
          </p>

          {/* Title & Description — skeleton while loading */}
          {exportResult === null ? (
            <div className="rounded-md border p-3 space-y-2">
              <Skeleton className="h-4 w-24" />
              <Skeleton className="h-5 w-full" />
              <Skeleton className="h-4 w-16 mt-2" />
              <Skeleton className="h-16 w-full" />
            </div>
          ) : exportResult.title ? (
            <div className="rounded-md border p-3 space-y-2">
              <div>
                <span className="text-xs font-medium text-muted-foreground">Title</span>
                <p className="text-sm font-semibold">{exportResult.title}</p>
              </div>
              {exportResult.description && (
                <div>
                  <span className="text-xs font-medium text-muted-foreground">Description</span>
                  <p className="text-sm whitespace-pre-wrap">{exportResult.description}</p>
                </div>
              )}
            </div>
          ) : null}

          {/* Thumbnail — skeleton while loading, warning if failed */}
          {exportResult === null ? (
            <div className="space-y-2">
              <Skeleton className="h-4 w-20" />
              <Skeleton className="h-48 w-full max-w-md rounded-md" />
            </div>
          ) : exportResult.has_thumbnail_image ? (
            <div className="space-y-2">
              <span className="text-xs font-medium text-muted-foreground">Thumbnail</span>
              <img
                src={`${API_BASE_URL}/episodes/${episode.id}/thumbnail`}
                alt="Thumbnail"
                className="w-full max-w-md rounded-md border"
              />
            </div>
          ) : (
            <Alert>
              <AlertTitle className="text-sm">Thumbnail không tạo được</AlertTitle>
              <AlertDescription className="text-xs">
                Bước tạo thumbnail thất bại (API lỗi hoặc timeout). Video và phụ đề vẫn tải được bình thường.
              </AlertDescription>
            </Alert>
          )}

          {/* Download buttons */}
          <div className="flex flex-wrap gap-2">
            <Button asChild variant="default" size="sm">
              <a href={`${API_BASE_URL}/episodes/${episode.id}/final-video`} download>
                Tải video (.mp4)
              </a>
            </Button>
            <Button asChild variant="outline" size="sm">
              <a href={`${API_BASE_URL}/episodes/${episode.id}/vi-srt`} download>
                Tải phụ đề (.srt)
              </a>
            </Button>
            {exportResult?.has_thumbnail_image && (
              <Button asChild variant="outline" size="sm">
                <a href={`${API_BASE_URL}/episodes/${episode.id}/thumbnail`} download>
                  Tải thumbnail (.png)
                </a>
              </Button>
            )}
          </div>
        </div>
      )}
    </div>
  )
}
