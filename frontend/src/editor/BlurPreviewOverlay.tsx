export interface DisplayBox {
  left: number
  top: number
  width: number
  height: number
}

interface BlurPreviewOverlayProps {
  box: DisplayBox | null
}

// Visual approximation of the ffmpeg boxblur output — a CSS backdrop-filter blur is not
// pixel-identical to ffmpeg's blur kernel, but gives the user a live, accurate-looking
// preview of roughly how strong/where the real blur will be, unlike a flat tinted box.
const BLUR_RADIUS_PX = 20

export function BlurPreviewOverlay({ box }: BlurPreviewOverlayProps) {
  if (!box) return null

  return (
    <div
      data-testid="blur-preview-overlay"
      className="pointer-events-none absolute rounded-sm"
      style={{
        left: box.left,
        top: box.top,
        width: box.width,
        height: box.height,
        backdropFilter: `blur(${BLUR_RADIUS_PX}px)`,
        WebkitBackdropFilter: `blur(${BLUR_RADIUS_PX}px)`,
      }}
    />
  )
}
