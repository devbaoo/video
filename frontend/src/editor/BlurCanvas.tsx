import { useEffect, useRef, useState } from 'react'
import { Canvas, Rect } from 'fabric'
import { videoUrl, blurredVideoUrl } from '@/api/videos'
import { toDisplayBox, toNativeBox, type BoxRegion } from './coordinateScale'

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

function makeBlurRect(box: BoxRegion, editable: boolean): Rect {
  return new Rect({
    left: box.x,
    top: box.y,
    width: box.w,
    height: box.h,
    originX: 'left',
    originY: 'top',
    fill: editable ? 'transparent' : 'rgba(99, 102, 241, 0.15)',
    stroke: '#6366f1',
    strokeWidth: 1.5,
    strokeUniform: true,
    cornerColor: '#6366f1',
    cornerStrokeColor: '#fff',
    cornerSize: 10,
    cornerStyle: 'circle' as const,
    transparentCorners: false,
    padding: 4,
    hasControls: editable,
    hasBorders: false,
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
  hasBlurredVideo?: boolean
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
  hasBlurredVideo,
}: BlurCanvasProps) {
  const containerRef = useRef<HTMLDivElement>(null)
  const videoElRef = useRef<HTMLVideoElement>(null)
  const fabricWrapperRef = useRef<HTMLDivElement>(null)
  // Direct-DOM ref for the blur preview overlay — updated on every Fabric drag event
  // without going through React state to ensure zero-lag sync with the Fabric rect.
  const blurPreviewRef = useRef<HTMLDivElement>(null)
  const fabricCanvasRef = useRef<Canvas | null>(null)
  const rectRef = useRef<Rect | null>(null)
  const drawingRef = useRef<{ startX: number; startY: number; rect: Rect } | null>(null)
  const timeUpdateRafRef = useRef<number | null>(null)
  const currentTimeRef = useRef(currentTime)
  currentTimeRef.current = currentTime

  const [displaySize, setDisplaySize] = useState({ width: 0, height: 0 })
  const [showBlurred, setShowBlurred] = useState(false)

  const scale = videoWidth > 0 && displaySize.width > 0 ? displaySize.width / videoWidth : 0
  const scaleRef = useRef(scale)
  scaleRef.current = scale

  const onTimeUpdateRef = useRef(onTimeUpdate)
  onTimeUpdateRef.current = onTimeUpdate
  const onBoxChangeRef = useRef(onBoxChange)
  onBoxChangeRef.current = onBoxChange
  const onBoxCreateRef = useRef(onBoxCreate)
  onBoxCreateRef.current = onBoxCreate

  const videoSrc = showBlurred ? blurredVideoUrl(episodeId) : videoUrl(episodeId)
  const prevVideoSrcRef = useRef(videoSrc)

  // Responsive: fill the container's available width, maintain native aspect ratio.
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

  // Create the Fabric canvas by manually appending a <canvas> element into the wrapper div.
  // React owns only the wrapper — Fabric's injected DOM stays invisible to the reconciler,
  // preventing the React 19 insertBefore crash.
  useEffect(() => {
    const wrapper = fabricWrapperRef.current
    if (!wrapper) return

    const canvasEl = document.createElement('canvas')
    wrapper.appendChild(canvasEl)
    const canvas = new Canvas(canvasEl, { selection: false })
    fabricCanvasRef.current = canvas

    // Direct-DOM helper: syncs the CSS blur preview div position to a Fabric rect without
    // triggering a React re-render (needed for lag-free real-time drag feedback).
    function syncPreviewToRect(target: Rect) {
      const div = blurPreviewRef.current
      if (!div) return
      div.style.display = 'block'
      div.style.left = `${target.left ?? 0}px`
      div.style.top = `${target.top ?? 0}px`
      div.style.width = `${(target.width ?? 0) * (target.scaleX ?? 1)}px`
      div.style.height = `${(target.height ?? 0) * (target.scaleY ?? 1)}px`
    }

    canvas.on('mouse:down', (event) => {
      if (rectRef.current) return
      const pointer = canvas.getScenePoint(event.e)
      const rect = makeBlurRect({ x: pointer.x, y: pointer.y, w: 0, h: 0 }, false)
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
    })

    canvas.on('mouse:up', () => {
      const drawing = drawingRef.current
      drawingRef.current = null
      if (!drawing) return
      const box = rectToBox(drawing.rect)
      if (box.w < MIN_DRAW_SIZE || box.h < MIN_DRAW_SIZE) {
        canvas.remove(drawing.rect)
        canvas.requestRenderAll()
        return
      }
      drawing.rect.set({ hasControls: true, hasBorders: true, fill: 'transparent' })
      rectRef.current = drawing.rect
      syncPreviewToRect(drawing.rect)
      canvas.requestRenderAll()
      onBoxCreateRef.current(toNativeBox(box, scaleRef.current))
    })

    // Sync preview overlay position during live drag (zero-lag direct DOM update)
    canvas.on('object:moving', (event) => {
      if (event.target !== rectRef.current) return
      syncPreviewToRect(event.target as Rect)
    })
    canvas.on('object:scaling', (event) => {
      if (event.target !== rectRef.current) return
      syncPreviewToRect(event.target as Rect)
    })

    canvas.on('object:modified', (event) => {
      if (event.target !== rectRef.current) return
      onBoxChangeRef.current(toNativeBox(rectToBox(event.target as Rect), scaleRef.current))
    })

    return () => {
      canvas.dispose()
      fabricCanvasRef.current = null
      rectRef.current = null
      while (wrapper.firstChild) wrapper.removeChild(wrapper.firstChild)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  useEffect(() => {
    const canvas = fabricCanvasRef.current
    if (!canvas || displaySize.width <= 0 || displaySize.height <= 0) return
    canvas.setDimensions({ width: displaySize.width, height: displaySize.height })
    canvas.requestRenderAll()
  }, [displaySize])

  // Sync blur region rect + CSS preview overlay with activeBox (native coords from parent)
  useEffect(() => {
    const canvas = fabricCanvasRef.current
    const previewDiv = blurPreviewRef.current
    if (!canvas || scale <= 0) return

    if (activeBox === null) {
      if (rectRef.current) {
        canvas.remove(rectRef.current)
        rectRef.current = null
        canvas.requestRenderAll()
      }
      if (previewDiv) previewDiv.style.display = 'none'
      return
    }

    const display = toDisplayBox(activeBox, scale)

    if (previewDiv) {
      previewDiv.style.display = 'block'
      previewDiv.style.left = `${display.x}px`
      previewDiv.style.top = `${display.y}px`
      previewDiv.style.width = `${display.w}px`
      previewDiv.style.height = `${display.h}px`
    }

    if (rectRef.current) {
      rectRef.current.set({
        left: display.x,
        top: display.y,
        width: display.w,
        height: display.h,
        scaleX: 1,
        scaleY: 1,
      })
      rectRef.current.setCoords()
      canvas.setActiveObject(rectRef.current)
    } else {
      const rect = makeBlurRect(display, true)
      rectRef.current = rect
      canvas.add(rect)
      canvas.setActiveObject(rect)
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
      video.play().catch(() => {})
    } else {
      video.pause()
    }
  }, [isPlaying])

  // Reload video when source switches (raw ↔ blurred) and restore playhead position
  useEffect(() => {
    if (prevVideoSrcRef.current === videoSrc) return
    prevVideoSrcRef.current = videoSrc
    const video = videoElRef.current
    if (!video) return
    const t = currentTimeRef.current
    video.load()
    video.addEventListener('loadedmetadata', () => { video.currentTime = t }, { once: true })
  }, [videoSrc])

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


  return (
    <div
      ref={containerRef}
      className="relative w-full overflow-hidden rounded-lg border bg-black"
      style={{ aspectRatio: `${videoWidth} / ${videoHeight}` }}
    >
      <video
        ref={videoElRef}
        src={videoSrc}
        muted
        playsInline
        className="absolute inset-0 h-full w-full"
        onTimeUpdate={handleTimeUpdate}
        data-testid="blur-video"
      />

      {/* CSS blur preview — between video and Fabric canvas so backdrop-filter only blurs
          video pixels. Positioned via direct DOM ref for zero-lag drag sync. */}
      <div
        ref={blurPreviewRef}
        className="pointer-events-none absolute"
        style={{
          display: 'none',
          backdropFilter: 'blur(14px)',
          WebkitBackdropFilter: 'blur(14px)',
        }}
      />

      {/* Fabric canvas — above blur preview so handles render on top */}
      <div
        ref={fabricWrapperRef}
        className="absolute inset-0"
        data-testid="blur-canvas-container"
      />


      {/* Raw ↔ Blurred video toggle — only shown after blur render is complete */}
      {hasBlurredVideo && (
        <div className="absolute right-2 top-2 flex overflow-hidden rounded-md border border-white/20 bg-black/60 text-xs backdrop-blur-sm">
          <button
            type="button"
            onClick={() => setShowBlurred(false)}
            className={`px-2.5 py-1 transition-colors ${
              !showBlurred ? 'bg-white/20 font-medium text-white' : 'text-white/60 hover:text-white/80'
            }`}
          >
            Gốc
          </button>
          <button
            type="button"
            onClick={() => setShowBlurred(true)}
            className={`px-2.5 py-1 transition-colors ${
              showBlurred ? 'bg-indigo-500/80 font-medium text-white' : 'text-white/60 hover:text-white/80'
            }`}
          >
            Đã blur
          </button>
        </div>
      )}
    </div>
  )
}
