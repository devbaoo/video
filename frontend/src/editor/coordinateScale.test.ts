import { describe, expect, it } from 'vitest'
import { toDisplayBox, toNativeBox } from './coordinateScale'

describe('toDisplayBox', () => {
  it('scales a native-space box down to display space', () => {
    expect(toDisplayBox({ x: 100, y: 200, w: 300, h: 400 }, 0.5)).toEqual({ x: 50, y: 100, w: 150, h: 200 })
  })
})

describe('toNativeBox', () => {
  it('scales a display-space box up to native space', () => {
    expect(toNativeBox({ x: 50, y: 100, w: 150, h: 200 }, 0.5)).toEqual({ x: 100, y: 200, w: 300, h: 400 })
  })

  it('round-trips with toDisplayBox for an arbitrary scale', () => {
    const native = { x: 37, y: 84, w: 220, h: 96 }
    const scale = 0.372
    const result = toNativeBox(toDisplayBox(native, scale), scale)
    expect(result.x).toBeCloseTo(native.x)
    expect(result.y).toBeCloseTo(native.y)
    expect(result.w).toBeCloseTo(native.w)
    expect(result.h).toBeCloseTo(native.h)
  })
})
