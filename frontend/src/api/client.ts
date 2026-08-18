export const API_BASE_URL: string =
  (import.meta.env.VITE_API_BASE_URL as string | undefined) ?? 'http://localhost:8000'

// Derive WebSocket base URL at runtime.
// Dev (VITE_API_BASE_URL=http://...): convert http→ws.
// Docker (VITE_API_BASE_URL=/api): derive from browser's current host so it works on any machine.
// Fallback (nothing set): dev default ws://localhost:8000.
function buildWsBaseUrl(): string {
  const apiBase = (import.meta.env.VITE_API_BASE_URL as string | undefined) ?? ''
  if (apiBase.startsWith('http')) {
    return apiBase.replace(/^http/, 'ws')
  }
  if (apiBase.startsWith('/') && typeof window !== 'undefined') {
    const proto = window.location.protocol === 'https:' ? 'wss' : 'ws'
    return `${proto}://${window.location.host}`
  }
  return 'ws://localhost:8000'
}

export const WS_BASE_URL: string =
  (import.meta.env.VITE_WS_BASE_URL as string | undefined) ?? buildWsBaseUrl()

export class ApiError extends Error {
  status: number

  constructor(status: number, message: string) {
    super(message)
    this.name = 'ApiError'
    this.status = status
  }
}

export async function apiFetch<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API_BASE_URL}${path}`, {
    ...init,
    headers: { 'Content-Type': 'application/json', ...init?.headers },
  })

  if (!response.ok) {
    const detail = await response.text()
    throw new ApiError(response.status, detail || response.statusText)
  }

  if (response.status === 204) {
    return undefined as T
  }

  return (await response.json()) as T
}
