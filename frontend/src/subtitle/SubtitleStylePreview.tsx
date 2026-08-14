import type { SubtitleStyleConfig } from '@/api/subtitleBurn'

interface SubtitleStylePreviewProps {
  style: SubtitleStyleConfig
  sampleText?: string
}

const POSITION_ALIGN: Record<SubtitleStyleConfig['position'], string> = {
  top: 'items-start',
  middle: 'items-center',
  bottom: 'items-end',
}

function hexToRgba(hex: string, alpha: number): string {
  const value = hex.replace('#', '')
  const r = parseInt(value.slice(0, 2), 16)
  const g = parseInt(value.slice(2, 4), 16)
  const b = parseInt(value.slice(4, 6), 16)
  return `rgba(${r}, ${g}, ${b}, ${alpha})`
}

// Static approximation of how the burned-in subtitle will look — CSS text-stroke/box-shadow
// is not pixel-identical to the ASS renderer ffmpeg uses, but it is enough for the user to
// judge position/size/color/wrap-width before spending time on a real burn render.
export function SubtitleStylePreview({ style, sampleText = 'Xin chào các bạn' }: SubtitleStylePreviewProps) {
  return (
    <div
      data-testid="subtitle-style-preview"
      className={`flex aspect-video w-full justify-center overflow-hidden rounded-md bg-neutral-800 p-4 ${POSITION_ALIGN[style.position]}`}
    >
      <span
        style={{
          fontFamily: style.font_family,
          fontSize: `${style.font_size / 2.5}px`,
          lineHeight: 1.3,
          color: style.primary_color_hex,
          WebkitTextStroke: `${style.outline_width}px ${style.outline_color_hex}`,
          paintOrder: 'stroke fill',
          backgroundColor: style.background_box
            ? hexToRgba(style.background_color_hex, style.background_opacity)
            : 'transparent',
          padding: style.background_box ? '0.15em 0.4em' : undefined,
          borderRadius: style.background_box ? '4px' : undefined,
          marginLeft: style.margin_horizontal / 4,
          marginRight: style.margin_horizontal / 4,
          marginTop: style.position === 'top' ? style.margin_vertical / 4 : undefined,
          marginBottom: style.position === 'bottom' ? style.margin_vertical / 4 : undefined,
          whiteSpace: 'pre-wrap',
          textAlign: 'center',
          maxWidth: '100%',
        }}
      >
        {sampleText}
      </span>
    </div>
  )
}
