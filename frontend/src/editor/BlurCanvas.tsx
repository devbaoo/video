import { useEffect, useRef, useState } from 'react'
import { Canvas, Rect } from 'fabric'
import { videoUrl } from '@/api/videos'
import { toDisplayBox, toNativeBox, type BoxRegion } from './coordinateScale'
import { BlurPreviewOverlay, type DisplayBox } from './BlurPreviewOverlay'

export type { BoxRegion } from './coordinateScale'

const MIN_DRAW_SIZE = 5

export function rectToBox(rect: Rect): BoxRegion {
  return {
    x: rect.left ?? 0,
    y: rect.top ?? 0,
    w: (rect.width ?? 0) * (rect.scaleX ?? 1),
    h: (rect.height ?? 0) * (rect.scaleY ?? 1),
  }
}

function makeRect(box: BoxRegion, editable: boolean): Rect {
  return new Rect({
    left: box.x,
    top: box.y,
    width: box.w,
    height: box.h,
    fill: 'transparent',
    stroke: '#6366f1',
    strokeWidth: 2,
    hasControls: editable,
    hasBorders: editable,
  })
}

interface BlurCanvasProps {
  episodeId: number
  videoWidth: number
  videoHeight: number
  currentTime: number
  isPlaying: boolean
  activeBox: BoxRegion | null
  onTimeUpdate: (time: number) => void
  onBoxChange: (box: BoxRegion) => void
  onBoxCreate: (box: BoxRegion) => void
}

export function BlurCanvas({
  episodeId,
  videoWidth,
  videoHeight,
  currentTime,
  isPlaying,
  activeBox,
  onTimeUpdate,
  onBoxChange,
  onBoxCreate,
}: BlurCanvasProps) {
  const containerRef = useRef<HTMLDivElement>(null)
  const videoElRef = useRef<HTMLVideoElement>(null)
  const canvasElRef = useRef<HTMLCanvasElement>(null)
  const fabricCanvasRef = useRef<Canvas | null>(null)
  const rectRef = useRef<Rect | null>(null)
  const drawingRef = useRef<{ startX: number; startY: number; rect: Rect } | null>(null)
  const timeUpdateRafRef = useRef<number | null>(null)

  const [displaySize, setDisplaySize] = useState({ width: 0, height: 0 })
  const [liveBox, setLiveBox] = useState<BoxRegion | null>(null)

  const scale = videoWidth > 0 && displaySize.width > 0 ? displaySize.width / videoWidth : 0
  const scaleRef = useRef(scale)
  scaleRef.current = scale

  const onTimeUpdateRef = useRef(onTimeUpdate)
  onTimeUpdateRef.current = onTimeUpdate
  const onBoxChangeRef = useRef(onBoxChange)
  onBoxChangeRef.current = onBoxChange
  const onBoxCreateRef = useRef(onBoxCreate)
  onBoxCreateRef.current = onBoxCreate

  // Responsive sizing: fill the container's available width, keep the real video's aspect ratio.
  // Coordinates on the fabric canvas live in this "display space" — converted to/from the
  // video-native pixel space (what the backend/ffmpeg actually operates on) via `scale`.
  useEffect(() => {
    const el = containerRef.current
    if (!el || videoWidth <= 0 || videoHeight <= 0) return
    const observer = new ResizeObserver((entries) => {
      const width = entries[0]?.contentRect.width
      if (!width) return
      setDisplaySize({ width, height: width * (videoHeight / videoWidth) })
    })
    observer.observe(el)
    return () => observer.disconnect()
  }, [videoWidth, videoHeight])

  useEffect(() => {
    if (!canvasElRef.current) return
    const canvas = new Canvas(canvasElRef.current, { selection: false })
    fabricCanvasRef.current = canvas

    canvas.on('mouse:down', (event) => {
      if (rectRef.current) return
      const pointer = canvas.getScenePoint(event.e)
      const rect = makeRect({ x: pointer.x, y: pointer.y, w: 0, h: 0 }, false)
      canvas.add(rect)
      drawingRef.current = { startX: pointer.x, startY: pointer.y, rect }
    })

    canvas.on('mouse:move', (event) => {
      const drawing = drawingRef.current
      if (!drawing) return
      const pointer = canvas.getScenePoint(event.e)
      const box: BoxRegion = {
        x: Math.min(pointer.x, drawing.startX),
        y: Math.min(pointer.y, drawing.startY),
        w: Math.abs(pointer.x - drawing.startX),
        h: Math.abs(pointer.y - drawing.startY),
      }
      drawing.rect.set({ left: box.x, top: box.y, width: box.w, height: box.h })
      canvas.requestRenderAll()
      setLiveBox(box)
    })

    canvas.on('mouse:up', () => {
      const drawing = drawingRef.current
      drawingRef.current = null
      if (!drawing) return
      const box = rectToBox(drawing.rect)
      if (box.w < MIN_DRAW_SIZE || box.h < MIN_DRAW_SIZE) {
        canvas.remove(drawing.rect)
        canvas.requestRenderAll()
        setLiveBox(null)
        return
      }
      drawing.rect.set({ hasControls: true, hasBorders: true })
      rectRef.current = drawing.rect
      canvas.requestRenderAll()
      setLiveBox(null)
      onBoxCreateRef.current(toNativeBox(box, scaleRef.current))
    })

    function reportLiveEdit(event: { target?: unknown }) {
      if (event.target !== rectRef.current) return
      setLiveBox(rectToBox(event.target as Rect))
    }
    canvas.on('object:moving', reportLiveEdit)
    canvas.on('object:scaling', reportLiveEdit)

    canvas.on('object:modified', (event) => {
      if (event.target !== rectRef.current) return
      setLiveBox(null)
      onBoxChangeRef.current(toNativeBox(rectToBox(event.target as Rect), scaleRef.current))
    })

    return () => {
      canvas.dispose()
      fabricCanvasRef.current = null
      rectRef.current = null
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  useEffect(() => {
    const canvas = fabricCanvasRef.current
    if (!canvas || displaySize.width <= 0 || displaySize.height <= 0) return
    canvas.setDimensions({ width: displaySize.width, height: displaySize.height })
    canvas.requestRenderAll()
  }, [displaySize])

  useEffect(() => {
    const canvas = fabricCanvasRef.current
    if (!canvas || scale <= 0) return
    if (activeBox === null) {
      if (rectRef.current) {
        canvas.remove(rectRef.current)
        rectRef.current = null
        canvas.requestRenderAll()
      }
      return
    }
    const display = toDisplayBox(activeBox, scale)
    if (rectRef.current) {
      rectRef.current.set({ left: display.x, top: display.y, width: display.w, height: display.h, scaleX: 1, scaleY: 1 })
    } else {
      const rect = makeRect(display, true)
      rectRef.current = rect
      canvas.add(rect)
    }
    canvas.requestRenderAll()
  }, [activeBox, scale])

  useEffect(() => {
    const video = videoElRef.current
    if (!video) return
    if (Math.abs(video.currentTime - currentTime) > 0.05) {
      video.currentTime = currentTime
    }
  }, [currentTime])

  useEffect(() => {
    const video = videoElRef.current
    if (!video) return
    if (isPlaying) {
      video.play().catch(() => {
        // Autoplay-policy rejections are expected if the browser blocks unattended playback.
      })
    } else {
      video.pause()
    }
  }, [isPlaying])

  useEffect(() => {
    return () => {
      if (timeUpdateRafRef.current !== null) cancelAnimationFrame(timeUpdateRafRef.current)
    }
  }, [])

  function handleTimeUpdate() {
    if (timeUpdateRafRef.current !== null) return
    timeUpdateRafRef.current = requestAnimationFrame(() => {
      timeUpdateRafRef.current = null
      const video = videoElRef.current
      if (video) onTimeUpdateRef.current(video.currentTime)
    })
  }

  if (videoWidth <= 0 || videoHeight <= 0) {
    return <p className="text-sm text-muted-foreground">Video metadata unavailable — cannot render preview.</p>
  }

  const activeDisplayBox = scale > 0 && activeBox ? toDisplayBox(activeBox, scale) : null
  const source = liveBox ?? activeDisplayBox
  const overlayBox: DisplayBox | null = source
    ? { left: source.x, top: source.y, width: source.w, height: source.h }
    : null

  return (
    <div
      ref={containerRef}
      className="relative w-full overflow-hidden rounded-md border bg-black"
      style={{ aspectRatio: `${videoWidth} / ${videoHeight}` }}
    >
      {/* object-fit intentionally left as default (fill): the container's aspect-ratio already
          matches the video's native aspect ratio, so display pixels map linearly to video-native
          pixels via `scale` with no letterbox offset to account for. */}
      <video
        ref={videoElRef}
        src={videoUrl(episodeId)}
        muted
        playsInline
        className="absolute inset-0 h-full w-full"
        onTimeUpdate={handleTimeUpdate}
        data-testid="blur-video"
      />
      <BlurPreviewOverlay box={overlayBox} />
      <canvas
        ref={canvasElRef}
        width={displaySize.width}
        height={displaySize.height}
        className="absolute inset-0"
        data-testid="blur-canvas"
      />
    </div>
  )
}
