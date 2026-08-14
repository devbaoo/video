import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import type { Episode } from '@/api/episodes'
import { listSubtitles } from '@/api/subtitles'
import { burnSubtitle, DEFAULT_SUBTITLE_STYLE, type SubtitleStyleConfig } from '@/api/subtitleBurn'
import { JobProgress } from '@/components/JobProgress'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { SubtitleStylePreview } from './SubtitleStylePreview'

const POSITION_OPTIONS: { value: SubtitleStyleConfig['position']; label: string }[] = [
  { value: 'bottom', label: 'Bottom' },
  { value: 'top', label: 'Top' },
  { value: 'middle', label: 'Middle' },
]

interface SubtitleBurnPanelProps {
  episode: Episode
}

export function SubtitleBurnPanel({ episode }: SubtitleBurnPanelProps) {
  const queryClient = useQueryClient()
  const [style, setStyle] = useState<SubtitleStyleConfig>(DEFAULT_SUBTITLE_STYLE)
  const [jobId, setJobId] = useState<number | null>(null)

  const subtitlesQuery = useQuery({
    queryKey: ['subtitles', episode.id],
    queryFn: () => listSubtitles(episode.id),
  })

  const burnMutation = useMutation({
    mutationFn: (trackId: number) => burnSubtitle(episode.id, { vi_track_id: trackId, style }),
    onSuccess: (data) => {
      setJobId(data.job_id)
    },
  })

  function updateStyle<K extends keyof SubtitleStyleConfig>(key: K, value: SubtitleStyleConfig[K]) {
    setStyle((prev) => ({ ...prev, [key]: value }))
  }

  function handleJobTerminal() {
    queryClient.invalidateQueries({ queryKey: ['episodes', episode.project_id] })
  }

  const viTrack = (subtitlesQuery.data ?? []).find((track) => track.language === 'vi')
  if (!viTrack) return null

  return (
    <div className="flex flex-col gap-3 border-t pt-3">
      <h3 className="text-sm font-medium">Burn subtitle</h3>

      <div className="flex flex-col gap-4 lg:flex-row">
        <div className="flex w-full flex-col gap-3 lg:w-72 lg:shrink-0">
          <div className="flex flex-col gap-2">
            <Label htmlFor={`sub-position-${episode.id}`}>Position</Label>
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

          <div className="flex flex-col gap-2">
            <Label htmlFor={`sub-font-${episode.id}`}>Font family</Label>
            <Input
              id={`sub-font-${episode.id}`}
              value={style.font_family}
              onChange={(event) => updateStyle('font_family', event.target.value)}
            />
          </div>

          <div className="flex items-end gap-2">
            <div className="flex flex-col gap-2">
              <Label htmlFor={`sub-size-${episode.id}`}>Font size</Label>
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
              <Label htmlFor={`sub-outline-width-${episode.id}`}>Outline width</Label>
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
              <Label htmlFor={`sub-color-${episode.id}`}>Text color</Label>
              <Input
                id={`sub-color-${episode.id}`}
                type="color"
                value={style.primary_color_hex}
                onChange={(event) => updateStyle('primary_color_hex', event.target.value)}
                className="h-9 w-16 p-1"
              />
            </div>
            <div className="flex flex-col gap-2">
              <Label htmlFor={`sub-outline-color-${episode.id}`}>Outline color</Label>
              <Input
                id={`sub-outline-color-${episode.id}`}
                type="color"
                value={style.outline_color_hex}
                onChange={(event) => updateStyle('outline_color_hex', event.target.value)}
                className="h-9 w-16 p-1"
              />
            </div>
          </div>

          <div className="flex items-center gap-2">
            <input
              id={`sub-bg-box-${episode.id}`}
              type="checkbox"
              checked={style.background_box}
              onChange={(event) => updateStyle('background_box', event.target.checked)}
              className="h-4 w-4"
            />
            <Label htmlFor={`sub-bg-box-${episode.id}`}>Background box</Label>
          </div>

          {style.background_box ? (
            <div className="flex items-end gap-2">
              <div className="flex flex-col gap-2">
                <Label htmlFor={`sub-bg-color-${episode.id}`}>Background color</Label>
                <Input
                  id={`sub-bg-color-${episode.id}`}
                  type="color"
                  value={style.background_color_hex}
                  onChange={(event) => updateStyle('background_color_hex', event.target.value)}
                  className="h-9 w-16 p-1"
                />
              </div>
              <div className="flex flex-col gap-2">
                <Label htmlFor={`sub-bg-opacity-${episode.id}`}>Opacity</Label>
                <Input
                  id={`sub-bg-opacity-${episode.id}`}
                  type="number"
                  min={0}
                  max={1}
                  step={0.1}
                  value={style.background_opacity}
                  onChange={(event) => updateStyle('background_opacity', Number(event.target.value))}
                  className="w-24"
                />
              </div>
            </div>
          ) : null}

          <div className="flex items-end gap-2">
            <div className="flex flex-col gap-2">
              <Label htmlFor={`sub-margin-h-${episode.id}`}>Margin H</Label>
              <Input
                id={`sub-margin-h-${episode.id}`}
                type="number"
                min={0}
                value={style.margin_horizontal}
                onChange={(event) => updateStyle('margin_horizontal', Number(event.target.value))}
                className="w-24"
              />
            </div>
            <div className="flex flex-col gap-2">
              <Label htmlFor={`sub-margin-v-${episode.id}`}>Margin V</Label>
              <Input
                id={`sub-margin-v-${episode.id}`}
                type="number"
                min={0}
                value={style.margin_vertical}
                onChange={(event) => updateStyle('margin_vertical', Number(event.target.value))}
                className="w-24"
              />
            </div>
          </div>

          <div className="flex items-end gap-2">
            <div className="flex flex-col gap-2">
              <Label htmlFor={`sub-max-chars-${episode.id}`}>Max chars/line</Label>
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
              <Label htmlFor={`sub-max-lines-${episode.id}`}>Max lines</Label>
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

          <Button
            type="button"
            size="sm"
            disabled={burnMutation.isPending}
            onClick={() => burnMutation.mutate(viTrack.id)}
          >
            {burnMutation.isPending ? 'Starting...' : 'Burn'}
          </Button>
          {burnMutation.isError ? (
            <Alert variant="destructive">
              <AlertTitle>Could not start burn</AlertTitle>
              <AlertDescription>{(burnMutation.error as Error).message}</AlertDescription>
            </Alert>
          ) : null}
          {jobId ? <JobProgress jobId={jobId} onTerminal={handleJobTerminal} /> : null}
        </div>

        <div className="min-w-0 flex-1">
          <SubtitleStylePreview style={style} />
        </div>
      </div>
    </div>
  )
}
