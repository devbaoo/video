import { createElement, type ReactNode } from 'react'
import { act, renderHook, waitFor } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { afterEach, describe, expect, it, vi } from 'vitest'
import * as blurRegionsApi from '@/api/blurRegions'
import { addOrUpdateKeyframe, removeKeyframeAt, useBlurRegions } from './useBlurRegions'

const KF_1 = { timestamp: 1, x: 10, y: 10, w: 50, h: 50 }
const KF_2 = { timestamp: 2, x: 20, y: 20, w: 50, h: 50 }

function wrapper({ children }: { children: ReactNode }) {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  })
  return createElement(QueryClientProvider, { client: queryClient }, children)
}

describe('addOrUpdateKeyframe', () => {
  it('inserts a new keyframe in timestamp order', () => {
    const result = addOrUpdateKeyframe([KF_1], KF_2)
    expect(result).toEqual([KF_1, KF_2])
  })

  it('replaces a keyframe at the same timestamp instead of duplicating', () => {
    const moved = { ...KF_1, x: 99 }
    const result = addOrUpdateKeyframe([KF_1, KF_2], moved)
    expect(result).toEqual([moved, KF_2])
  })
})

describe('removeKeyframeAt', () => {
  it('removes the keyframe matching the given timestamp', () => {
    const result = removeKeyframeAt([KF_1, KF_2], 1)
    expect(result).toEqual([KF_2])
  })

  it('leaves the array unchanged when timestamp is not found', () => {
    const result = removeKeyframeAt([KF_1], 5)
    expect(result).toEqual([KF_1])
  })
})

describe('useBlurRegions hook', () => {
  afterEach(() => {
    vi.restoreAllMocks()
  })

  it('adds a region locally, edits its keyframes, then saves via createBlurRegion', async () => {
    vi.spyOn(blurRegionsApi, 'listBlurRegions').mockResolvedValue([])
    const createSpy = vi.spyOn(blurRegionsApi, 'createBlurRegion').mockResolvedValue({
      id: 1,
      episode_id: 3,
      keyframes_json: [KF_1, KF_2],
      start_time_seconds: 1,
      end_time_seconds: 2,
      created_at: '2026-08-13T00:00:00Z',
    })

    const { result } = renderHook(() => useBlurRegions(3), { wrapper })

    await waitFor(() => expect(result.current.isLoading).toBe(false))

    act(() => {
      result.current.addRegion(KF_1)
    })
    expect(result.current.regions).toEqual([{ id: null, keyframes: [KF_1] }])

    act(() => {
      result.current.setKeyframe(0, KF_2)
    })
    expect(result.current.regions[0].keyframes).toEqual([KF_1, KF_2])

    act(() => {
      result.current.saveRegion(0)
    })

    await waitFor(() => expect(result.current.isSaving).toBe(false))
    expect(createSpy.mock.calls[0][0]).toBe(3)
    expect(createSpy.mock.calls[0][1]).toEqual({ keyframes: [KF_1, KF_2] })
  })

  it('removes a region locally and calls deleteBlurRegion when it was already persisted', async () => {
    vi.spyOn(blurRegionsApi, 'listBlurRegions').mockResolvedValue([
      {
        id: 7,
        episode_id: 3,
        keyframes_json: [KF_1],
        start_time_seconds: 1,
        end_time_seconds: 1,
        created_at: '2026-08-13T00:00:00Z',
      },
    ])
    const deleteSpy = vi.spyOn(blurRegionsApi, 'deleteBlurRegion').mockResolvedValue(undefined)

    const { result } = renderHook(() => useBlurRegions(3), { wrapper })

    await waitFor(() => expect(result.current.regions).toEqual([{ id: 7, keyframes: [KF_1] }]))

    act(() => {
      result.current.removeRegion(0)
    })

    expect(result.current.regions).toEqual([])
    await waitFor(() => expect(deleteSpy.mock.calls[0][0]).toBe(7))
  })
})
