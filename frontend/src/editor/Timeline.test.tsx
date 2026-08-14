import { fireEvent, render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import { Timeline } from './Timeline'

function renderTimeline(overrides: Partial<Parameters<typeof Timeline>[0]> = {}) {
  const onSeek = vi.fn()
  const onTogglePlay = vi.fn()
  const onAddKeyframeHere = vi.fn()
  const onRemoveKeyframe = vi.fn()
  const utils = render(
    <Timeline
      currentTime={2}
      duration={10}
      isPlaying={false}
      onSeek={onSeek}
      onTogglePlay={onTogglePlay}
      keyframes={[{ timestamp: 1, x: 0, y: 0, w: 10, h: 10 }]}
      onAddKeyframeHere={onAddKeyframeHere}
      onRemoveKeyframe={onRemoveKeyframe}
      addDisabled={false}
      {...overrides}
    />,
  )
  return { onSeek, onTogglePlay, onAddKeyframeHere, onRemoveKeyframe, ...utils }
}

describe('Timeline', () => {
  it('shows a Play button when paused and toggles play on click', () => {
    const { onTogglePlay } = renderTimeline({ isPlaying: false })

    const button = screen.getByRole('button', { name: 'Play' })
    fireEvent.click(button)

    expect(onTogglePlay).toHaveBeenCalled()
  })

  it('shows a Pause button when playing', () => {
    renderTimeline({ isPlaying: true })
    expect(screen.getByRole('button', { name: 'Pause' })).toBeInTheDocument()
  })

  it('calls onSeek when the scrub bar changes', () => {
    const { onSeek } = renderTimeline()

    fireEvent.change(screen.getByLabelText('Seek time'), { target: { value: '5' } })

    expect(onSeek).toHaveBeenCalledWith(5)
  })

  it('calls onAddKeyframeHere when the button is clicked', () => {
    const { onAddKeyframeHere } = renderTimeline()

    fireEvent.click(screen.getByRole('button', { name: 'Add keyframe here' }))

    expect(onAddKeyframeHere).toHaveBeenCalled()
  })

  it('calls onRemoveKeyframe with the keyframe timestamp', () => {
    const { onRemoveKeyframe } = renderTimeline()

    fireEvent.click(screen.getByRole('button', { name: 'Remove keyframe at 1s' }))

    expect(onRemoveKeyframe).toHaveBeenCalledWith(1)
  })
})
