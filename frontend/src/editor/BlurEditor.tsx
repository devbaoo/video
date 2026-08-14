import { useState } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import type { Episode } from '@/api/episodes'
import type { Keyframe } from '@/api/blurRegions'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { Separator } from '@/components/ui/separator'
import { Skeleton } from '@/components/ui/skeleton'
import { JobProgress } from '@/components/JobProgress'
import { BlurCanvas, type BoxRegion } from './BlurCanvas'
import { Timeline } from './Timeline'
import { useBlurRegions } from './useBlurRegions'

function interpolateKeyframe(keyframes: Keyframe[], t: number): Keyframe | null {
  if (keyframes.length === 0) return null
  const sorted = [...keyframes].sort((a, b) => a.timestamp - b.timestamp)
  if (t <= sorted[0].timestamp) return sorted[0]
  const last = sorted[sorted.length - 1]
  if (t >= last.timestamp) return last
  for (let i = 0; i < sorted.length - 1; i++) {
    const a = sorted[i]
    const b = sorted[i + 1]
    if (a.timestamp <= t && t <= b.timestamp) {
      const ratio = (t - a.timestamp) / (b.timestamp - a.timestamp)
      return { timestamp: t, x: a.x + (b.x - a.x) * ratio, y: a.y + (b.y - a.y) * ratio, w: a.w, h: a.h }
    }
  }
  return last
}

interface BlurEditorProps {
  episode: Episode
}

export function BlurEditor({ episode }: BlurEditorProps) {
  const queryClient = useQueryClient()
  const [currentTime, setCurrentTime] = useState(0)
  const [isPlaying, setIsPlaying] = useState(false)

  const rawVideo = episode.asset_files.find((asset) => asset.asset_type === 'raw_video')
  const duration = Number((rawVideo?.metadata_json?.duration_seconds as number | undefined) ?? 0)
  const videoWidth = Number((rawVideo?.metadata_json?.width as number | undefined) ?? 0)
  const videoHeight = Number((rawVideo?.metadata_json?.height as number | undefined) ?? 0)

  const {
    regions,
    isLoading,
    selectedIndex,
    setSelectedIndex,
    addRegion,
    removeRegion,
    setKeyframe,
    removeKeyframe,
    saveRegion,
    isSaving,
    saveError,
    renderRegions,
    isRendering,
    renderJobId,
    renderError,
  } = useBlurRegions(episode.id)

  const selectedRegion = selectedIndex !== null ? (regions[selectedIndex] ?? null) : null
  const activeKeyframe = selectedRegion ? interpolateKeyframe(selectedRegion.keyframes, currentTime) : null
  const activeBox: BoxRegion | null = activeKeyframe
    ? { x: activeKeyframe.x, y: activeKeyframe.y, w: activeKeyframe.w, h: activeKeyframe.h }
    : null

  function handleBoxCreate(box: BoxRegion) {
    addRegion({ timestamp: currentTime, ...box })
  }

  function handleBoxChange(box: BoxRegion) {
    if (selectedIndex === null) return
    setKeyframe(selectedIndex, { timestamp: currentTime, ...box })
  }

  function handleAddKeyframeHere() {
    if (selectedIndex === null || !activeBox) return
    setKeyframe(selectedIndex, { timestamp: currentTime, ...activeBox })
  }

  function handleRenderTerminal() {
    queryClient.invalidateQueries({ queryKey: ['episodes', episode.project_id] })
  }

  function handleSeek(time: number) {
    setIsPlaying(false)
    setCurrentTime(time)
  }

  if (isLoading) {
    return <Skeleton className="h-64 w-full" />
  }

  return (
    <div className="flex flex-col gap-3 border-t pt-3">
      <h3 className="text-sm font-medium">Blur editor</h3>

      <div className="flex flex-col gap-4 lg:flex-row">
        {/* Left: tool rail — region list, save/delete, render */}
        <div className="flex w-full flex-col gap-3 lg:w-64 lg:shrink-0">
          <div className="flex flex-col gap-2">
            <span className="text-xs font-medium text-muted-foreground">Regions</span>
            <div className="flex flex-wrap items-center gap-2">
              {regions.map((region, index) => (
                <Button
                  key={region.id ?? `new-${index}`}
                  type="button"
                  size="sm"
                  variant={selectedIndex === index ? 'default' : 'outline'}
                  onClick={() => setSelectedIndex(index)}
                >
                  Region {index + 1} ({region.keyframes.length} kf)
                </Button>
              ))}
              <Button type="button" size="sm" variant="outline" onClick={() => setSelectedIndex(null)}>
                + New region (draw on video)
              </Button>
            </div>
          </div>

          {selectedRegion ? (
            <div className="flex items-center gap-2">
              <Button
                type="button"
                size="sm"
                disabled={isSaving || selectedRegion.keyframes.length === 0}
                onClick={() => selectedIndex !== null && saveRegion(selectedIndex)}
              >
                {isSaving ? 'Saving...' : 'Save region'}
              </Button>
              <Button
                type="button"
                size="sm"
                variant="destructive"
                onClick={() => selectedIndex !== null && removeRegion(selectedIndex)}
              >
                Delete region
              </Button>
            </div>
          ) : null}
          {saveError ? (
            <Alert variant="destructive">
              <AlertTitle>Could not save region</AlertTitle>
              <AlertDescription>{saveError.message}</AlertDescription>
            </Alert>
          ) : null}

          <Separator />

          <div className="flex items-center gap-2">
            <Button type="button" size="sm" variant="outline" disabled={isRendering} onClick={() => renderRegions()}>
              {isRendering ? 'Starting...' : 'Render'}
            </Button>
          </div>
          {renderError ? (
            <Alert variant="destructive">
              <AlertTitle>Could not start render</AlertTitle>
              <AlertDescription>{renderError.message}</AlertDescription>
            </Alert>
          ) : null}
          {renderJobId ? <JobProgress jobId={renderJobId} onTerminal={handleRenderTerminal} /> : null}
        </div>

        {/* Right: video preview + timeline, CapCut-style */}
        <div className="flex min-w-0 flex-1 flex-col gap-2">
          <BlurCanvas
            episodeId={episode.id}
            videoWidth={videoWidth}
            videoHeight={videoHeight}
            currentTime={currentTime}
            isPlaying={isPlaying}
            activeBox={activeBox}
            onTimeUpdate={setCurrentTime}
            onBoxCreate={handleBoxCreate}
            onBoxChange={handleBoxChange}
          />

          <Timeline
            currentTime={currentTime}
            duration={duration}
            isPlaying={isPlaying}
            onSeek={handleSeek}
            onTogglePlay={() => setIsPlaying((playing) => !playing)}
            keyframes={selectedRegion?.keyframes ?? []}
            onAddKeyframeHere={handleAddKeyframeHere}
            onRemoveKeyframe={(timestamp) => {
              if (selectedIndex !== null) removeKeyframe(selectedIndex, timestamp)
            }}
            addDisabled={selectedIndex === null || !activeBox}
          />
        </div>
      </div>
    </div>
  )
}
