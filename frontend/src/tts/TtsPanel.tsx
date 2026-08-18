import { useEffect, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import type { Episode } from '@/api/episodes'
import { listSubtitles, type SubtitleLine } from '@/api/subtitles'
import { DEFAULT_TTS_VOICE, generateTts, previewTtsLine, TTS_VOICES, type TtsVoiceOption } from '@/api/tts'
import { JobProgress } from '@/components/JobProgress'
import { Button } from '@/components/ui/button'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'

interface VoiceCardProps {
  option: TtsVoiceOption
  selected: boolean
  onSelect: () => void
  episodeId: number
  firstLineIndex: number
}

function VoiceCard({ option, selected, onSelect, episodeId, firstLineIndex }: VoiceCardProps) {
  const [audioUrl, setAudioUrl] = useState<string | null>(null)

  useEffect(() => {
    return () => { if (audioUrl) URL.revokeObjectURL(audioUrl) }
  }, [audioUrl])

  const demoMutation = useMutation({
    mutationFn: () => previewTtsLine(episodeId, { line_index: firstLineIndex, voice: option.value }),
    onSuccess: (blob) => setAudioUrl(URL.createObjectURL(blob)),
  })

  return (
    <div
      onClick={onSelect}
      className={`cursor-pointer rounded-lg border-2 p-3 transition-colors ${
        selected
          ? 'border-primary bg-primary/5'
          : 'border-border hover:border-primary/50'
      }`}
    >
      <div className="flex items-start justify-between gap-2">
        <div>
          <div className="flex items-center gap-1.5">
            <span className="text-base">{option.gender === 'female' ? '♀' : '♂'}</span>
            <span className="text-sm font-medium">{option.label}</span>
            {selected && <span className="text-xs text-primary font-medium">✓ Đang chọn</span>}
          </div>
          <p className="mt-0.5 text-xs text-muted-foreground">{option.description}</p>
        </div>
      </div>

      <div className="mt-2 flex items-center gap-2" onClick={(e) => e.stopPropagation()}>
        <Button
          type="button"
          variant="outline"
          size="sm"
          className="h-7 text-xs"
          disabled={demoMutation.isPending}
          onClick={() => demoMutation.mutate()}
        >
          {demoMutation.isPending ? '⏳ Đang tải...' : '▶ Nghe thử'}
        </Button>
        {audioUrl && (
          <audio controls src={audioUrl} className="h-7" style={{ maxWidth: '160px' }} />
        )}
      </div>
      {demoMutation.isError && (
        <p className="mt-1 text-xs text-destructive">{(demoMutation.error as Error).message}</p>
      )}
    </div>
  )
}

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

      <div className="flex flex-col gap-3">
        <p className="text-xs text-muted-foreground">Chọn giọng đọc — nhấn <strong>Nghe thử</strong> để preview bằng dòng phụ đề đầu tiên</p>
        <div className="grid grid-cols-2 gap-2">
          {TTS_VOICES.map((option) => (
            <VoiceCard
              key={option.value}
              option={option}
              selected={voice === option.value}
              onSelect={() => setVoice(option.value)}
              episodeId={episode.id}
              firstLineIndex={viTrack.lines[0]?.index ?? 0}
            />
          ))}
        </div>
        <Button
          type="button"
          size="sm"
          className="self-start"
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
