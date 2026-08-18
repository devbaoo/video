import { act, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { BlurCanvas, rectToBox, type BoxRegion } from './BlurCanvas'

const { FakeRect, FakeCanvas } = vi.hoisted(() => {
  class FakeRect {
    left: number
    top: number
    width: number
    height: number
    scaleX: number
    scaleY: number
    hasControls: boolean
    hasBorders: boolean

    constructor(props: Record<string, unknown>) {
      this.left = (props.left as number) ?? 0
      this.top = (props.top as number) ?? 0
      this.width = (props.width as number) ?? 0
      this.height = (props.height as number) ?? 0
      this.scaleX = (props.scaleX as number) ?? 1
      this.scaleY = (props.scaleY as number) ?? 1
      this.hasControls = (props.hasControls as boolean) ?? false
      this.hasBorders = (props.hasBorders as boolean) ?? false
    }

    set(props: Record<string, unknown>) {
      Object.assign(this, props)
      return this
    }
  }

  class FakeCanvas {
    handlers = new Map<string, (event: unknown) => void>()
    added: unknown[] = []
    removed: unknown[] = []
    requestRenderAll = () => {}
    dispose = () => {}
    setDimensions = vi.fn()
    setActiveObject = vi.fn()
    static instances: FakeCanvas[] = []

    constructor(_el: unknown, _opts: unknown) {
      FakeCanvas.instances.push(this)
    }

    on(event: string, handler: (event: unknown) => void) {
      this.handlers.set(event, handler)
    }

    add(obj: unknown) {
      this.added.push(obj)
    }

    remove(obj: unknown) {
      this.removed.push(obj)
    }

    getScenePoint(e: { x: number; y: number }) {
      return e
    }

    fire(event: string, payload: unknown) {
      this.handlers.get(event)?.(payload)
    }
  }

  return { FakeRect, FakeCanvas }
})

class FakeResizeObserver {
  static instances: FakeResizeObserver[] = []
  callback: (entries: { contentRect: { width: number } }[]) => void

  constructor(callback: (entries: { contentRect: { width: number } }[]) => void) {
    this.callback = callback
    FakeResizeObserver.instances.push(this)
  }

  observe() {}
  disconnect() {}

  trigger(width: number) {
    this.callback([{ contentRect: { width } }])
  }
}

vi.mock('fabric', () => ({
  Canvas: FakeCanvas,
  Rect: FakeRect,
}))

function latestCanvas(): InstanceType<typeof FakeCanvas> {
  return FakeCanvas.instances[FakeCanvas.instances.length - 1]
}

function latestResizeObserver(): FakeResizeObserver {
  return FakeResizeObserver.instances[FakeResizeObserver.instances.length - 1]
}

describe('rectToBox', () => {
  it('multiplies width/height by scaleX/scaleY', () => {
    const rect = new FakeRect({ left: 10, top: 20, width: 50, height: 40, scaleX: 2, scaleY: 1.5 })
    expect(rectToBox(rect as unknown as import('fabric').Rect)).toEqual({ x: 10, y: 20, w: 100, h: 60 })
  })
})

describe('BlurCanvas', () => {
  beforeEach(() => {
    vi.stubGlobal('ResizeObserver', FakeResizeObserver)
    vi.spyOn(HTMLMediaElement.prototype, 'play').mockResolvedValue(undefined)
    vi.spyOn(HTMLMediaElement.prototype, 'pause').mockImplementation(() => {})
  })

  afterEach(() => {
    vi.clearAllMocks()
    vi.unstubAllGlobals()
    FakeCanvas.instances = []
    FakeResizeObserver.instances = []
  })

  // Native video is 1920x1080; ResizeObserver reports a 960px-wide container, so scale = 0.5
  // (native -> display) throughout these tests.
  function renderCanvas(activeBox: BoxRegion | null, overrides: Partial<Parameters<typeof BlurCanvas>[0]> = {}) {
    const onTimeUpdate = vi.fn()
    const onBoxChange = vi.fn()
    const onBoxCreate = vi.fn()
    const utils = render(
      <BlurCanvas
        episodeId={1}
        videoWidth={1920}
        videoHeight={1080}
        currentTime={2}
        isPlaying={false}
        activeBox={activeBox}
        onTimeUpdate={onTimeUpdate}
        onBoxChange={onBoxChange}
        onBoxCreate={onBoxCreate}
        {...overrides}
      />,
    )
    act(() => {
      latestResizeObserver().trigger(960)
    })
    return { canvas: latestCanvas(), onTimeUpdate, onBoxChange, onBoxCreate, ...utils }
  }

  it('shows the whole video at a scaled size instead of a cropped native-resolution frame', () => {
    const { canvas } = renderCanvas(null)

    const video = screen.getByTestId('blur-video') as HTMLVideoElement
    expect(video).toHaveAttribute('src', 'http://localhost:8000/episodes/1/video')
    expect(video.className).toContain('h-full')
    expect(video.className).toContain('w-full')

    // Fabric canvas wrapper div is present; dimensions are applied via setDimensions
    expect(screen.getByTestId('blur-canvas-container')).toBeInTheDocument()
    expect(canvas.setDimensions).toHaveBeenCalledWith({ width: 960, height: 540 })
  })

  it('renders an unavailable message instead of a canvas when video metadata is missing', () => {
    render(
      <BlurCanvas
        episodeId={1}
        videoWidth={0}
        videoHeight={0}
        currentTime={0}
        isPlaying={false}
        activeBox={null}
        onTimeUpdate={vi.fn()}
        onBoxChange={vi.fn()}
        onBoxCreate={vi.fn()}
      />,
    )
    expect(screen.queryByTestId('blur-video')).not.toBeInTheDocument()
    expect(screen.getByText(/cannot render preview/i)).toBeInTheDocument()
  })

  it('draws a new rectangle via mouse down/move/up and reports coordinates in video-native space', () => {
    const { canvas, onBoxCreate } = renderCanvas(null)

    canvas.fire('mouse:down', { e: { x: 20, y: 20 } })
    canvas.fire('mouse:move', { e: { x: 120, y: 140 } })
    canvas.fire('mouse:up', { e: { x: 120, y: 140 } })

    // display box {x:20,y:20,w:100,h:120} / scale(0.5) -> native
    expect(onBoxCreate).toHaveBeenCalledWith({ x: 40, y: 40, w: 200, h: 240 })
  })

  it('ignores a drag smaller than the minimum draw size', () => {
    const { canvas, onBoxCreate } = renderCanvas(null)

    canvas.fire('mouse:down', { e: { x: 10, y: 10 } })
    canvas.fire('mouse:move', { e: { x: 12, y: 11 } })
    canvas.fire('mouse:up', { e: { x: 12, y: 11 } })

    expect(onBoxCreate).not.toHaveBeenCalled()
  })

  it('reports updated coordinates via onBoxChange in video-native space when the active rect is modified', () => {
    const { canvas, onBoxChange } = renderCanvas({ x: 10, y: 10, w: 200, h: 160 })

    const rect = canvas.added[canvas.added.length - 1] as InstanceType<typeof FakeRect>
    rect.set({ left: 60, top: 80, scaleX: 1.2, scaleY: 1 })
    canvas.fire('object:modified', { target: rect })

    // display box {x:60,y:80,w:120,h:80} / scale(0.5) -> native
    expect(onBoxChange).toHaveBeenCalledWith({ x: 120, y: 160, w: 240, h: 160 })
  })

  it('does not report changes for objects other than the active rect', () => {
    const { canvas, onBoxChange } = renderCanvas({ x: 10, y: 10, w: 200, h: 160 })

    canvas.fire('object:modified', { target: new FakeRect({}) })

    expect(onBoxChange).not.toHaveBeenCalled()
  })
})
