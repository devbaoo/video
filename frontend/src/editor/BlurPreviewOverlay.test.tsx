import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { BlurPreviewOverlay } from './BlurPreviewOverlay'

describe('BlurPreviewOverlay', () => {
  it('renders nothing when there is no box', () => {
    const { container } = render(<BlurPreviewOverlay box={null} />)
    expect(container).toBeEmptyDOMElement()
  })

  it('renders a blurred overlay positioned and sized to match the box', () => {
    render(<BlurPreviewOverlay box={{ left: 10, top: 20, width: 100, height: 50 }} />)

    const overlay = screen.getByTestId('blur-preview-overlay')
    expect(overlay).toHaveStyle({ left: '10px', top: '20px', width: '100px', height: '50px' })
    expect(overlay.style.backdropFilter).toContain('blur(')
  })
})
