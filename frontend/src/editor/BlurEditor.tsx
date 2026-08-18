import { useState } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import type { Episode } from '@/api/episodes'
import type { Keyframe } from '@/api/blurRegions'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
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

  const hasBlurredVideo = episode.asset_files.some((a) => a.asset_type === 'blurred_video')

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


  function handleAddNewRegion() {
    if (videoWidth <= 0 || videoHeight <= 0) return
    const w = Math.round(videoWidth * 0.3)
    const h = Math.round(videoHeight * 0.2)
    const x = Math.round((videoWidth - w) / 2)
    const y = Math.round((videoHeight - h) / 2)
    addRegion({ timestamp: currentTime, x, y, w, h })
  }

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
      <h3 className="text-sm font-medium">Blur</h3>

      {/* Video canvas — full container width */}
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
        hasBlurredVideo={hasBlurredVideo}
      />

      <Timeline
        currentTime={currentTime}
        duration={duration}
        isPlaying={isPlaying}
        onSeek={handleSeek}
        onTogglePlay={() => setIsPlaying((p) => !p)}
        keyframes={selectedRegion?.keyframes ?? []}
        onAddKeyframeHere={handleAddKeyframeHere}
        onRemoveKeyframe={(timestamp) => {
          if (selectedIndex !== null) removeKeyframe(selectedIndex, timestamp)
        }}
        addDisabled={selectedIndex === null || !activeBox}
      />

      {/* 3-column control cards */}
      <div className="grid grid-cols-1 items-start gap-3 md:grid-cols-2">

        {/* ── Card 1: Blur regions ── */}
        <div className="flex flex-col gap-2.5 rounded-lg border p-3">
          <div className="flex items-center gap-2">
            <span className="h-2 w-2 rounded-full bg-indigo-500" />
            <span className="text-xs font-semibold">Vùng blur</span>
          </div>

          <div className="flex flex-wrap gap-1.5">
            {regions.map((region, index) => (
              <button
                key={region.id ?? `new-${index}`}
                type="button"
                onClick={() => setSelectedIndex(index)}
                className={`rounded px-2 py-0.5 text-xs transition-colors ${
                  selectedIndex === index
                    ? 'bg-indigo-500 text-white'
                    : 'border border-muted-foreground/30 text-muted-foreground hover:border-indigo-400 hover:text-foreground'
                }`}
              >
                Vùng {index + 1}
                <span className="ml-1 opacity-60">({region.keyframes.length}kf)</span>
              </button>
            ))}
            <Button
              type="button"
              size="sm"
              variant="outline"
              className="h-6 px-2 text-xs"
              disabled={videoWidth <= 0 || videoHeight <= 0}
              onClick={handleAddNewRegion}
            >
              + Thêm
            </Button>
          </div>

          {selectedRegion && (
            <div className="flex items-center gap-1.5">
              <Button
                type="button"
                size="sm"
                className="h-7 flex-1 text-xs"
                disabled={isSaving || selectedRegion.keyframes.length === 0}
                onClick={() => selectedIndex !== null && saveRegion(selectedIndex)}
              >
                {isSaving ? 'Đang lưu...' : '✓ Lưu vùng'}
              </Button>
              <Button
                type="button"
                size="sm"
                variant="destructive"
                className="h-7 px-2.5 text-xs"
                onClick={() => selectedIndex !== null && removeRegion(selectedIndex)}
              >
                Xóa
              </Button>
            </div>
          )}

          {saveError && (
            <Alert variant="destructive" className="py-2">
              <AlertDescription className="text-xs">{saveError.message}</AlertDescription>
            </Alert>
          )}
        </div>


        {/* ── Card 3: Render blur ── */}
        <div className="flex flex-col gap-2.5 rounded-lg border p-3">
          <div className="flex items-center gap-2">
            <span className="h-2 w-2 rounded-full bg-orange-500" />
            <span className="text-xs font-semibold">Render blur</span>
          </div>

          <Button
            type="button"
            size="sm"
            disabled={isRendering || regions.length === 0}
            onClick={() => renderRegions()}
            title="Tạo video mới với các vùng đã chọn bị làm mờ bằng ffmpeg"
          >
            {isRendering ? 'Đang render...' : '▶ Áp hiệu ứng blur'}
          </Button>

          {regions.length === 0 && (
            <p className="text-xs text-muted-foreground">
              Cần lưu ít nhất 1 vùng trước.
            </p>
          )}

          {hasBlurredVideo && !isRendering && !renderJobId && (
            <p className="text-xs text-green-600 dark:text-green-400">
              ✓ Đã render. Bấm "Đã blur" trên video để xem kết quả.
            </p>
          )}

          {renderError && (
            <Alert variant="destructive" className="py-2">
              <AlertTitle className="text-xs font-semibold">Render thất bại</AlertTitle>
              <AlertDescription className="text-xs">{renderError.message}</AlertDescription>
            </Alert>
          )}

          {renderJobId && <JobProgress jobId={renderJobId} onTerminal={handleRenderTerminal} />}
        </div>

      </div>
    </div>
  )
}
