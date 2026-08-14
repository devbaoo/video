export interface BoxRegion {
  x: number
  y: number
  w: number
  h: number
}

/** Converts a box from video-native pixel space (stored/API space) to on-screen display space. */
export function toDisplayBox(box: BoxRegion, scale: number): BoxRegion {
  return { x: box.x * scale, y: box.y * scale, w: box.w * scale, h: box.h * scale }
}

/** Converts a box from on-screen display space back to video-native pixel space (stored/API space). */
export function toNativeBox(box: BoxRegion, scale: number): BoxRegion {
  return { x: box.x / scale, y: box.y / scale, w: box.w / scale, h: box.h / scale }
}
