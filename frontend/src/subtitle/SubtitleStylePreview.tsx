import { useRef, useState, useEffect } from 'react'
import type { SubtitleStyleConfig } from '@/api/subtitleBurn'

interface SubtitleStylePreviewProps {
  style: SubtitleStyleConfig
  sampleText?: string
  videoWidth?: number
  videoHeight?: number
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

export function SubtitleStylePreview({
  style,
  sampleText = 'Xin chào các bạn',
  videoWidth = 1920,
  videoHeight = 1080,
}: SubtitleStylePreviewProps) {
  const containerRef = useRef<HTMLDivElement>(null)
  const [containerWidth, setContainerWidth] = useState(0)

  useEffect(() => {
    const el = containerRef.current
    if (!el) return
    const observer = new ResizeObserver((entries) => {
      const w = entries[0]?.contentRect.width
      if (w) setContainerWidth(w)
    })
    observer.observe(el)
    return () => observer.disconnect()
  }, [])

  // Scale factor: how many CSS pixels per video pixel in this preview box
  const scale = containerWidth > 0 && videoWidth > 0 ? containerWidth / videoWidth : 1 / 2.5
  const scaledFontSize = style.font_size * scale
  const scaledOutlineWidth = style.outline_width * scale
  const scaledMarginH = style.margin_horizontal * scale
  const scaledMarginV = style.margin_vertical * scale

  return (
    <div
      ref={containerRef}
      data-testid="subtitle-style-preview"
      className={`flex w-full justify-center overflow-hidden rounded-md bg-neutral-800 ${POSITION_ALIGN[style.position]}`}
      style={{ aspectRatio: `${videoWidth} / ${videoHeight}` }}
    >
      <span
        style={{
          fontFamily: style.font_family,
          fontSize: `${scaledFontSize}px`,
          lineHeight: 1.3,
          color: style.primary_color_hex,
          WebkitTextStroke: `${scaledOutlineWidth}px ${style.outline_color_hex}`,
          paintOrder: 'stroke fill',
          backgroundColor: style.background_box
            ? hexToRgba(style.background_color_hex, style.background_opacity)
            : 'transparent',
          padding: style.background_box ? '0.15em 0.4em' : undefined,
          borderRadius: style.background_box ? '4px' : undefined,
          marginLeft: scaledMarginH,
          marginRight: scaledMarginH,
          marginTop: style.position === 'top' ? scaledMarginV : undefined,
          marginBottom: style.position === 'bottom' ? scaledMarginV : undefined,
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
