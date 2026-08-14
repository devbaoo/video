import type { Keyframe } from '@/api/blurRegions'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'

function formatSeconds(seconds: number): string {
  return `${seconds.toFixed(1)}s`
}

interface TimelineProps {
  currentTime: number
  duration: number
  isPlaying: boolean
  onSeek: (time: number) => void
  onTogglePlay: () => void
  keyframes: Keyframe[]
  onAddKeyframeHere: () => void
  onRemoveKeyframe: (timestamp: number) => void
  addDisabled: boolean
}

export function Timeline({
  currentTime,
  duration,
  isPlaying,
  onSeek,
  onTogglePlay,
  keyframes,
  onAddKeyframeHere,
  onRemoveKeyframe,
  addDisabled,
}: TimelineProps) {
  return (
    <div className="flex flex-col gap-2">
      <div className="flex items-center gap-2">
        <Button
          type="button"
          size="icon-lg"
          className="size-11"
          variant="outline"
          aria-label={isPlaying ? 'Pause' : 'Play'}
          onClick={onTogglePlay}
        >
          {isPlaying ? '⏸' : '▶'}
        </Button>
        <input
          type="range"
          aria-label="Seek time"
          min={0}
          max={duration}
          step={0.1}
          value={currentTime}
          onChange={(event) => onSeek(Number(event.target.value))}
          className="w-full accent-primary"
        />
      </div>
      <div className="flex items-center justify-between text-sm text-muted-foreground">
        <span>
          {formatSeconds(currentTime)} / {formatSeconds(duration)}
        </span>
        <Button type="button" size="sm" variant="outline" disabled={addDisabled} onClick={onAddKeyframeHere}>
          Add keyframe here
        </Button>
      </div>
      {keyframes.length > 0 ? (
        <ul className="flex flex-wrap gap-2">
          {keyframes.map((keyframe) => (
            <li key={keyframe.timestamp}>
              <Badge variant="secondary" className="gap-1">
                {formatSeconds(keyframe.timestamp)}
                <button
                  type="button"
                  aria-label={`Remove keyframe at ${keyframe.timestamp}s`}
                  onClick={() => onRemoveKeyframe(keyframe.timestamp)}
                  className="ml-1 leading-none"
                >
                  ×
                </button>
              </Badge>
            </li>
          ))}
        </ul>
      ) : (
        <p className="text-xs text-muted-foreground">No keyframes yet.</p>
      )}
    </div>
  )
}
