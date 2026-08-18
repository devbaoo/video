import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { act, render, screen } from '@testing-library/react'
import { JobProgress } from './JobProgress'

class FakeWebSocket {
  static instances: FakeWebSocket[] = []
  url: string
  onmessage: ((event: MessageEvent<string>) => void) | null = null
  close = vi.fn()

  constructor(url: string) {
    this.url = url
    FakeWebSocket.instances.push(this)
  }

  emit(data: unknown) {
    this.onmessage?.({ data: JSON.stringify(data) } as MessageEvent<string>)
  }
}

describe('JobProgress', () => {
  beforeEach(() => {
    FakeWebSocket.instances = []
    vi.stubGlobal('WebSocket', FakeWebSocket)
  })

  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('opens a websocket to the job progress endpoint', () => {
    render(<JobProgress jobId={42} />)

    expect(FakeWebSocket.instances).toHaveLength(1)
    expect(FakeWebSocket.instances[0].url).toBe('ws://localhost:8000/ws/jobs/42')
  })

  it('renders status and progress from incoming messages', () => {
    render(<JobProgress jobId={42} />)
    const socket = FakeWebSocket.instances[0]

    act(() => {
      socket.emit({ status: 'running', progress_percent: 42, error_message: null })
    })

    expect(screen.getByText('Đang chạy')).toBeInTheDocument()
  })

  it('renders the error message when present', () => {
    render(<JobProgress jobId={42} />)
    const socket = FakeWebSocket.instances[0]

    act(() => {
      socket.emit({ status: 'failed', progress_percent: 10, error_message: 'boom' })
    })

    expect(screen.getByText('boom')).toBeInTheDocument()
    expect(screen.getByText('Thất bại')).toBeInTheDocument()
  })

  it('calls onTerminal when a terminal status arrives', () => {
    const onTerminal = vi.fn()
    render(<JobProgress jobId={42} onTerminal={onTerminal} />)
    const socket = FakeWebSocket.instances[0]

    act(() => {
      socket.emit({ status: 'success', progress_percent: 100, error_message: null })
    })

    expect(onTerminal).toHaveBeenCalledWith('success')
  })

  it('closes the websocket on unmount', () => {
    const { unmount } = render(<JobProgress jobId={42} />)
    const socket = FakeWebSocket.instances[0]

    unmount()

    expect(socket.close).toHaveBeenCalled()
  })
})
