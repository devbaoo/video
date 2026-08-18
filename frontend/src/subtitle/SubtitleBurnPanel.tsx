import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import type { Episode } from '@/api/episodes'
import { listSubtitles } from '@/api/subtitles'
import { burnSubtitle, DEFAULT_SUBTITLE_STYLE, type SubtitleStyleConfig } from '@/api/subtitleBurn'
import { burnedVideoUrl } from '@/api/videos'
import { JobProgress } from '@/components/JobProgress'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { SubtitleStylePreview } from './SubtitleStylePreview'

const POSITION_OPTIONS: { value: SubtitleStyleConfig['position']; label: string }[] = [
  { value: 'bottom', label: 'Dưới' },
  { value: 'top', label: 'Trên' },
  { value: 'middle', label: 'Giữa' },
]

interface SubtitleBurnPanelProps {
  episode: Episode
}

export function SubtitleBurnPanel({ episode }: SubtitleBurnPanelProps) {
  const queryClient = useQueryClient()
  const [style, setStyle] = useState<SubtitleStyleConfig>(DEFAULT_SUBTITLE_STYLE)
  const [jobId, setJobId] = useState<number | null>(null)
  const [showAdvanced, setShowAdvanced] = useState(false)
  const [done, setDone] = useState(false)
  const [burnVersion, setBurnVersion] = useState(0)

  const hasBurnedVideo = episode.asset_files.some((a) => a.asset_type === 'burned_video')
  const rawVideo = episode.asset_files.find((a) => a.asset_type === 'raw_video')
  const videoWidth = Number((rawVideo?.metadata_json?.width as number | undefined) ?? 1920)
  const videoHeight = Number((rawVideo?.metadata_json?.height as number | undefined) ?? 1080)

  const subtitlesQuery = useQuery({
    queryKey: ['subtitles', episode.id],
    queryFn: () => listSubtitles(episode.id),
  })

  const burnMutation = useMutation({
    mutationFn: (trackId: number) => burnSubtitle(episode.id, { vi_track_id: trackId, style }),
    onSuccess: (data) => {
      setDone(false)
      setJobId(data.job_id)
    },
  })

  function updateStyle<K extends keyof SubtitleStyleConfig>(key: K, value: SubtitleStyleConfig[K]) {
    setStyle((prev) => ({ ...prev, [key]: value }))
  }

  function handleJobTerminal() {
    setDone(true)
    setBurnVersion((v) => v + 1)
    queryClient.invalidateQueries({ queryKey: ['episodes', episode.project_id] })
  }

  const viTrack = (subtitlesQuery.data ?? []).find((track) => track.language === 'vi')

  if (!viTrack) {
    return (
      <div className="rounded-md border border-dashed p-4 text-sm text-muted-foreground">
        Cần hoàn thành <strong>Bước 3 — Dịch sang tiếng Việt</strong> trước khi thực hiện bước này.
      </div>
    )
  }

  return (
    <div className="flex flex-col gap-3 border-t pt-3">
      <h3 className="text-sm font-medium">Cài đặt phụ đề</h3>

      <div className="flex flex-col gap-4 lg:flex-row">
        <div className="flex w-full flex-col gap-3 lg:w-72 lg:shrink-0">
          {/* Basic settings */}
          <div className="flex flex-col gap-2">
            <Label htmlFor={`sub-position-${episode.id}`}>Vị trí</Label>
            <Select
              value={style.position}
              onValueChange={(value) => updateStyle('position', value as SubtitleStyleConfig['position'])}
            >
              <SelectTrigger id={`sub-position-${episode.id}`}>
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                {POSITION_OPTIONS.map((option) => (
                  <SelectItem key={option.value} value={option.value}>
                    {option.label}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>

          <div className="flex flex-col gap-1">
            <div className="flex items-center justify-between">
              <Label htmlFor={`sub-margin-v-slider-${episode.id}`}>Khoảng cách lề dọc</Label>
              <span className="rounded bg-muted px-1.5 py-0.5 font-mono text-xs">
                {style.margin_vertical}px
              </span>
            </div>
            <input
              id={`sub-margin-v-slider-${episode.id}`}
              type="range"
              min={0}
              max={300}
              step={5}
              value={style.margin_vertical}
              onChange={(e) => updateStyle('margin_vertical', Number(e.target.value))}
              className="w-full accent-green-500"
            />
            <div className="flex justify-between text-xs text-muted-foreground">
              <span>Sát mép (0)</span>
              <span>Xa mép (300)</span>
            </div>
          </div>

          <div className="flex flex-col gap-2">
            <Label htmlFor={`sub-font-${episode.id}`}>Font chữ</Label>
            <Input
              id={`sub-font-${episode.id}`}
              value={style.font_family}
              onChange={(event) => updateStyle('font_family', event.target.value)}
            />
          </div>

          <div className="flex items-end gap-2">
            <div className="flex flex-col gap-2">
              <Label htmlFor={`sub-size-${episode.id}`}>Cỡ chữ</Label>
              <Input
                id={`sub-size-${episode.id}`}
                type="number"
                min={1}
                value={style.font_size}
                onChange={(event) => updateStyle('font_size', Number(event.target.value))}
                className="w-24"
              />
            </div>
            <div className="flex flex-col gap-2">
              <Label htmlFor={`sub-outline-width-${episode.id}`}>Viền chữ</Label>
              <Input
                id={`sub-outline-width-${episode.id}`}
                type="number"
                min={0}
                step={0.5}
                value={style.outline_width}
                onChange={(event) => updateStyle('outline_width', Number(event.target.value))}
                className="w-24"
              />
            </div>
          </div>

          <div className="flex items-end gap-2">
            <div className="flex flex-col gap-2">
              <Label htmlFor={`sub-color-${episode.id}`}>Màu chữ</Label>
              <Input
                id={`sub-color-${episode.id}`}
                type="color"
                value={style.primary_color_hex}
                onChange={(event) => updateStyle('primary_color_hex', event.target.value)}
                className="h-9 w-16 p-1"
              />
            </div>
            <div className="flex flex-col gap-2">
              <Label htmlFor={`sub-outline-color-${episode.id}`}>Màu viền</Label>
              <Input
                id={`sub-outline-color-${episode.id}`}
                type="color"
                value={style.outline_color_hex}
                onChange={(event) => updateStyle('outline_color_hex', event.target.value)}
                className="h-9 w-16 p-1"
              />
            </div>
          </div>

          {/* Advanced settings toggle */}
          <Button
            type="button"
            variant="ghost"
            size="sm"
            className="self-start px-0 text-xs text-muted-foreground hover:text-foreground"
            onClick={() => setShowAdvanced(!showAdvanced)}
          >
            {showAdvanced ? '▲ Ẩn cài đặt nâng cao' : '▼ Cài đặt nâng cao'}
          </Button>

          {showAdvanced && (
            <div className="flex flex-col gap-3">
              <div className="flex items-center gap-2">
                <input
                  id={`sub-bg-box-${episode.id}`}
                  type="checkbox"
                  checked={style.background_box}
                  onChange={(event) => updateStyle('background_box', event.target.checked)}
                  className="h-4 w-4"
                />
                <Label htmlFor={`sub-bg-box-${episode.id}`}>Nền dưới chữ</Label>
              </div>

              {style.background_box ? (
                <div className="flex items-end gap-2">
                  <div className="flex flex-col gap-2">
                    <Label htmlFor={`sub-bg-color-${episode.id}`}>Màu nền</Label>
                    <Input
                      id={`sub-bg-color-${episode.id}`}
                      type="color"
                      value={style.background_color_hex}
                      onChange={(event) => updateStyle('background_color_hex', event.target.value)}
                      className="h-9 w-16 p-1"
                    />
                  </div>
                  <div className="flex flex-col gap-2">
                    <Label htmlFor={`sub-bg-opacity-${episode.id}`}>Độ mờ (%)</Label>
                    <Input
                      id={`sub-bg-opacity-${episode.id}`}
                      type="number"
                      min={0}
                      max={100}
                      step={10}
                      value={Math.round(style.background_opacity * 100)}
                      onChange={(event) => updateStyle('background_opacity', Number(event.target.value) / 100)}
                      className="w-24"
                    />
                  </div>
                </div>
              ) : null}

              <div className="flex flex-col gap-2">
                <Label htmlFor={`sub-margin-h-${episode.id}`}>Lề ngang</Label>
                <Input
                  id={`sub-margin-h-${episode.id}`}
                  type="number"
                  min={0}
                  value={style.margin_horizontal}
                  onChange={(event) => updateStyle('margin_horizontal', Number(event.target.value))}
                  className="w-24"
                />
              </div>

              <div className="flex items-end gap-2">
                <div className="flex flex-col gap-2">
                  <Label htmlFor={`sub-max-chars-${episode.id}`}>Ký tự/dòng</Label>
                  <Input
                    id={`sub-max-chars-${episode.id}`}
                    type="number"
                    min={1}
                    value={style.max_chars_per_line}
                    onChange={(event) => updateStyle('max_chars_per_line', Number(event.target.value))}
                    className="w-24"
                  />
                </div>
                <div className="flex flex-col gap-2">
                  <Label htmlFor={`sub-max-lines-${episode.id}`}>Số dòng tối đa</Label>
                  <Input
                    id={`sub-max-lines-${episode.id}`}
                    type="number"
                    min={1}
                    value={style.max_lines}
                    onChange={(event) => updateStyle('max_lines', Number(event.target.value))}
                    className="w-24"
                  />
                </div>
              </div>
            </div>
          )}

          <Button
            type="button"
            size="sm"
            disabled={burnMutation.isPending}
            onClick={() => burnMutation.mutate(viTrack.id)}
          >
            {burnMutation.isPending ? 'Đang bắt đầu...' : '▶ Ghép phụ đề vào video'}
          </Button>
          {burnMutation.isError ? (
            <Alert variant="destructive">
              <AlertTitle>Không thể ghép phụ đề</AlertTitle>
              <AlertDescription>{(burnMutation.error as Error).message}</AlertDescription>
            </Alert>
          ) : null}
          {jobId ? <JobProgress jobId={jobId} onTerminal={handleJobTerminal} /> : null}
          {done && !jobId ? (
            <p className="text-sm text-green-600 dark:text-green-400">✅ Đã ghép phụ đề thành công.</p>
          ) : null}
        </div>

        <div className="min-w-0 flex-1">
          {hasBurnedVideo ? (
            <div className="flex flex-col gap-2">
              <p className="text-xs text-muted-foreground">Video thật sau burn (preview chính xác 100%):</p>
              <video
                key={burnVersion}
                src={burnedVideoUrl(episode.id)}
                controls
                muted
                playsInline
                className="w-full rounded-md"
              />
            </div>
          ) : (
            <div className="flex flex-col gap-2">
              <p className="text-xs text-muted-foreground">Preview ước lượng (burn xong sẽ hiện video thật):</p>
              <SubtitleStylePreview style={style} videoWidth={videoWidth} videoHeight={videoHeight} />
            </div>
          )}
        </div>
      </div>
    </div>
  )
}
