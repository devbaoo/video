import { useEffect, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import type { Episode } from '@/api/episodes'
import { listSubtitles, type SubtitleLine } from '@/api/subtitles'
import { DEFAULT_TTS_VOICE, generateTts, previewTtsLine, TTS_VOICES } from '@/api/tts'
import { JobProgress } from '@/components/JobProgress'
import { Button } from '@/components/ui/button'
import { Label } from '@/components/ui/label'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'

function formatTimestamp(seconds: number): string {
  const minutes = Math.floor(seconds / 60)
  const rest = (seconds % 60).toFixed(1).padStart(4, '0')
  return `${minutes}:${rest}`
}

interface LinePreviewRowProps {
  episodeId: number
  voice: string
  line: SubtitleLine
}

function LinePreviewRow({ episodeId, voice, line }: LinePreviewRowProps) {
  const [audioUrl, setAudioUrl] = useState<string | null>(null)

  // Thu hồi object URL khi thay bằng URL mới hoặc khi unmount, tránh rò rỉ bộ nhớ blob.
  useEffect(() => {
    return () => {
      if (audioUrl) URL.revokeObjectURL(audioUrl)
    }
  }, [audioUrl])

  const previewMutation = useMutation({
    mutationFn: () => previewTtsLine(episodeId, { line_index: line.index, voice }),
    onSuccess: (blob) => {
      setAudioUrl(URL.createObjectURL(blob))
    },
  })

  return (
    <TableRow>
      <TableCell>{line.index}</TableCell>
      <TableCell className="whitespace-nowrap text-muted-foreground">
        {formatTimestamp(line.start_seconds)} - {formatTimestamp(line.end_seconds)}
      </TableCell>
      <TableCell className="whitespace-normal">{line.text}</TableCell>
      <TableCell className="whitespace-nowrap">
        <div className="flex items-center gap-2">
          <Button
            type="button"
            variant="outline"
            size="sm"
            disabled={previewMutation.isPending}
            onClick={() => previewMutation.mutate()}
          >
            {previewMutation.isPending ? 'Đang tải...' : '▶ Nghe thử'}
          </Button>
          {audioUrl ? (
            <audio controls src={audioUrl} data-testid={`preview-audio-${line.index}`} className="h-8" />
          ) : null}
        </div>
        {previewMutation.isError ? (
          <p className="text-sm text-destructive">{(previewMutation.error as Error).message}</p>
        ) : null}
      </TableCell>
    </TableRow>
  )
}

interface TtsPanelProps {
  episode: Episode
}

export function TtsPanel({ episode }: TtsPanelProps) {
  const queryClient = useQueryClient()
  const [voice, setVoice] = useState(DEFAULT_TTS_VOICE)
  const [jobId, setJobId] = useState<number | null>(null)
  const [showAllLines, setShowAllLines] = useState(false)
  const [done, setDone] = useState(false)

  const subtitlesQuery = useQuery({
    queryKey: ['subtitles', episode.id],
    queryFn: () => listSubtitles(episode.id),
  })

  const generateMutation = useMutation({
    mutationFn: (trackId: number) => generateTts(episode.id, { vi_track_id: trackId, voice }),
    onSuccess: (data) => {
      setDone(false)
      setJobId(data.job_id)
    },
  })

  function handleJobTerminal() {
    setDone(true)
    queryClient.invalidateQueries({ queryKey: ['episodes', episode.project_id] })
  }

  const viTrack = (subtitlesQuery.data ?? []).find((track) => track.language === 'vi')

  if (!viTrack) {
    return (
      <div className="rounded-md border border-dashed p-4 text-sm text-muted-foreground">
        Cần hoàn thành <strong>Bước 3 — Dịch sang tiếng Việt</strong> trước khi thực hiện bước này.
      </div>
    )
  }

  const visibleLines = showAllLines ? viTrack.lines : viTrack.lines.slice(0, 10)

  return (
    <div className="flex flex-col gap-3 border-t pt-3">
      <h3 className="text-sm font-medium">Cài đặt thuyết minh tự động</h3>

      <div className="flex items-end gap-2">
        <div className="flex flex-col gap-2">
          <Label htmlFor={`tts-voice-${episode.id}`}>Giọng đọc</Label>
          <Select value={voice} onValueChange={setVoice}>
            <SelectTrigger id={`tts-voice-${episode.id}`} className="w-56">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {TTS_VOICES.map((option) => (
                <SelectItem key={option.value} value={option.value}>
                  {option.label}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>
        <Button
          type="button"
          size="sm"
          disabled={generateMutation.isPending}
          onClick={() => generateMutation.mutate(viTrack.id)}
        >
          {generateMutation.isPending ? 'Đang bắt đầu...' : '🎙️ Tạo thuyết minh'}
        </Button>
      </div>

      {generateMutation.isError ? (
        <Alert variant="destructive">
          <AlertTitle>Không thể tạo thuyết minh</AlertTitle>
          <AlertDescription>{(generateMutation.error as Error).message}</AlertDescription>
        </Alert>
      ) : null}

      {jobId ? <JobProgress jobId={jobId} onTerminal={handleJobTerminal} /> : null}
      {done && !jobId ? (
        <p className="text-sm text-green-600 dark:text-green-400">✅ Đã tạo thuyết minh thành công.</p>
      ) : null}

      <div className="flex flex-col gap-1">
        <div className="rounded-md border overflow-hidden">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>#</TableHead>
                <TableHead>Thời gian</TableHead>
                <TableHead>Phụ đề</TableHead>
                <TableHead>Nghe thử</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {visibleLines.map((line) => (
                <LinePreviewRow key={line.index} episodeId={episode.id} voice={voice} line={line} />
              ))}
            </TableBody>
          </Table>
        </div>
        {viTrack.lines.length > 10 && (
          <Button variant="ghost" size="sm" className="self-start text-xs"
            onClick={() => setShowAllLines(!showAllLines)}
          >
            {showAllLines ? 'Thu gọn' : `Xem tất cả ${viTrack.lines.length} dòng`}
          </Button>
        )}
      </div>
    </div>
  )
}
