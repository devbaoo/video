import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { DEFAULT_SUBTITLE_STYLE } from '@/api/subtitleBurn'
import { SubtitleStylePreview } from './SubtitleStylePreview'

describe('SubtitleStylePreview', () => {
  it('renders the sample text styled with the given config', () => {
    render(<SubtitleStylePreview style={DEFAULT_SUBTITLE_STYLE} />)

    const preview = screen.getByTestId('subtitle-style-preview')
    expect(preview).toHaveClass('items-end')

    const text = screen.getByText('Xin chào các bạn')
    expect(text).toHaveStyle({ color: 'rgb(255, 255, 255)', fontFamily: 'Noto Sans' })
  })

  it('aligns to the top and applies a background box when configured', () => {
    render(
      <SubtitleStylePreview
        style={{ ...DEFAULT_SUBTITLE_STYLE, position: 'top', background_box: true }}
      />,
    )

    expect(screen.getByTestId('subtitle-style-preview')).toHaveClass('items-start')
    const text = screen.getByText('Xin chào các bạn')
    expect(text.style.backgroundColor).not.toBe('transparent')
  })

  it('renders a custom sample text', () => {
    render(<SubtitleStylePreview style={DEFAULT_SUBTITLE_STYLE} sampleText="Hello world" />)

    expect(screen.getByText('Hello world')).toBeInTheDocument()
  })
})
