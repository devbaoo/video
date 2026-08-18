import { useEffect, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  createBlurRegion,
  deleteBlurRegion,
  listBlurRegions,
  renderBlurRegions,
  updateBlurRegion,
  type BlurRegion,
  type Keyframe,
} from '@/api/blurRegions'


export interface DraftRegion {
  id: number | null
  keyframes: Keyframe[]
}

function toDraftRegion(region: BlurRegion): DraftRegion {
  return { id: region.id, keyframes: region.keyframes_json }
}

export function addOrUpdateKeyframe(keyframes: Keyframe[], keyframe: Keyframe): Keyframe[] {
  const withoutSameTimestamp = keyframes.filter((k) => k.timestamp !== keyframe.timestamp)
  return [...withoutSameTimestamp, keyframe].sort((a, b) => a.timestamp - b.timestamp)
}

export function removeKeyframeAt(keyframes: Keyframe[], timestamp: number): Keyframe[] {
  return keyframes.filter((k) => k.timestamp !== timestamp)
}

export function useBlurRegions(episodeId: number) {
  const queryClient = useQueryClient()
  const [draftRegions, setDraftRegions] = useState<DraftRegion[]>([])
  const [selectedIndex, setSelectedIndex] = useState<number | null>(null)

  const regionsQuery = useQuery({
    queryKey: ['blur-regions', episodeId],
    queryFn: () => listBlurRegions(episodeId),
  })

  useEffect(() => {
    if (regionsQuery.data) {
      setDraftRegions(regionsQuery.data.map(toDraftRegion))
    }
  }, [regionsQuery.data])

  const saveMutation = useMutation({
    mutationFn: ({ id, keyframes }: { id: number | null; keyframes: Keyframe[] }) =>
      id === null ? createBlurRegion(episodeId, { keyframes }) : updateBlurRegion(id, { keyframes }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['blur-regions', episodeId] })
    },
  })

  const deleteMutation = useMutation({
    mutationFn: (id: number) => deleteBlurRegion(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['blur-regions', episodeId] })
    },
  })

  const renderMutation = useMutation({
    mutationFn: async () => {
      // Auto-save all unsaved/modified regions before rendering
      for (let i = 0; i < draftRegions.length; i++) {
        const region = draftRegions[i]
        if (region.keyframes.length === 0) continue
        if (region.id === null) {
          await createBlurRegion(episodeId, { keyframes: region.keyframes })
        } else {
          await updateBlurRegion(region.id, { keyframes: region.keyframes })
        }
      }
      await queryClient.invalidateQueries({ queryKey: ['blur-regions', episodeId] })
      return renderBlurRegions(episodeId)
    },
  })

  function addRegion(keyframe: Keyframe) {
    setDraftRegions((regions) => {
      const next = [...regions, { id: null, keyframes: [keyframe] }]
      setSelectedIndex(next.length - 1)
      return next
    })
    saveMutation.mutate(
      { id: null, keyframes: [keyframe] },
      {
        onSuccess: (created) => {
          setDraftRegions((regions) =>
            regions.map((r) =>
              r.id === null && r.keyframes.length === 1 && r.keyframes[0].timestamp === keyframe.timestamp
                ? { ...r, id: created.id }
                : r,
            ),
          )
        },
      },
    )
  }

  function removeRegion(index: number) {
    const region = draftRegions[index]
    setDraftRegions((regions) => regions.filter((_, i) => i !== index))
    setSelectedIndex(null)
    if (region?.id !== null && region?.id !== undefined) {
      deleteMutation.mutate(region.id)
    }
  }

  function setKeyframe(index: number, keyframe: Keyframe) {
    setDraftRegions((regions) => {
      const updated = regions.map((region, i) =>
        i === index ? { ...region, keyframes: addOrUpdateKeyframe(region.keyframes, keyframe) } : region,
      )
      return updated
    })
    // Auto-save to backend so F5 doesn't lose config
    const region = draftRegions[index]
    if (region) {
      const updatedKeyframes = addOrUpdateKeyframe(region.keyframes, keyframe)
      saveMutation.mutate({ id: region.id, keyframes: updatedKeyframes })
    }
  }

  function removeKeyframe(index: number, timestamp: number) {
    setDraftRegions((regions) =>
      regions.map((region, i) =>
        i === index ? { ...region, keyframes: removeKeyframeAt(region.keyframes, timestamp) } : region,
      ),
    )
  }

  function saveRegion(index: number) {
    const region = draftRegions[index]
    if (!region || region.keyframes.length === 0) return
    saveMutation.mutate({ id: region.id, keyframes: region.keyframes })
  }

  return {
    regions: draftRegions,
    isLoading: regionsQuery.isLoading,
    isError: regionsQuery.isError,
    selectedIndex,
    setSelectedIndex,
    addRegion,
    removeRegion,
    setKeyframe,
    removeKeyframe,
    saveRegion,
    isSaving: saveMutation.isPending,
    saveError: saveMutation.error as Error | null,
    isDeleting: deleteMutation.isPending,
    renderRegions: renderMutation.mutate,
    isRendering: renderMutation.isPending,
    renderJobId: renderMutation.data?.job_id ?? null,
    renderError: renderMutation.error as Error | null,
  }
}
