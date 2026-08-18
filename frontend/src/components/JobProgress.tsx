import { useEffect, useRef, useState } from 'react'
import { WS_BASE_URL } from '@/api/client'
import type { JobStatus } from '@/api/episodes'
import { Progress } from '@/components/ui/progress'
import { Badge } from '@/components/ui/badge'

interface JobProgressMessage {
  status: JobStatus
  progress_percent: number
  error_message: string | null
}

const TERMINAL_STATUSES: JobStatus[] = ['success', 'failed']

const STATUS_LABELS: Record<string, string> = {
  connecting: 'Đang kết nối...',
  pending: 'Đang chờ',
  running: 'Đang chạy',
  retrying: 'Đang thử lại',
  success: 'Hoàn thành ✓',
  failed: 'Thất bại',
}

interface JobProgressProps {
  jobId: number
  onTerminal?: (status: JobStatus) => void
}

export function JobProgress({ jobId, onTerminal }: JobProgressProps) {
  const [message, setMessage] = useState<JobProgressMessage | null>(null)
  const onTerminalRef = useRef(onTerminal)
  onTerminalRef.current = onTerminal

  useEffect(() => {
    const socket = new WebSocket(`${WS_BASE_URL}/ws/jobs/${jobId}`)

    socket.onmessage = (event: MessageEvent<string>) => {
      const data = JSON.parse(event.data) as JobProgressMessage
      setMessage(data)
      if (TERMINAL_STATUSES.includes(data.status)) {
        onTerminalRef.current?.(data.status)
      }
    }

    return () => {
      socket.close()
    }
  }, [jobId])

  if (message === null) {
    return (
      <div className="flex items-center gap-2" role="status">
        <Progress value={0} className="flex-1" />
        <Badge variant="secondary">Đang kết nối...</Badge>
      </div>
    )
  }

  return (
    <div className="flex flex-col gap-1" role="status">
      <div className="flex items-center gap-2">
        <Progress value={message.progress_percent} className="flex-1" />
        <span className="text-xs tabular-nums text-muted-foreground w-10 text-right">
          {Math.round(message.progress_percent)}%
        </span>
        <Badge variant={message.status === 'failed' ? 'destructive' : message.status === 'success' ? 'default' : 'secondary'}>
          {STATUS_LABELS[message.status] ?? message.status}
        </Badge>
      </div>
      {message.error_message ? (
        <p className="text-sm text-destructive">{message.error_message}</p>
      ) : null}
    </div>
  )
}
