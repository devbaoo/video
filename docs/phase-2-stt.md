# Phase 2 — Speech-to-Text (Trung → SRT)

## Verify trước khi bắt đầu

```bash
cd backend && ./.venv/Scripts/python.exe -m pytest -v   # Phase 0+1 phải pass hết (trừ -m smoke)
```

## Mục tiêu

Transcribe video (đã tải ở Phase 1) ra `.srt` tiếng Trung, timestamp chính xác. Cho phép chọn transcribe tự động hoặc import `.srt` có sẵn.

## Cài thêm dependency

```
faster-whisper==1.0.3
stable-ts==2.17.5
srt==3.5.3
jiwer==3.0.4        # tính WER cho test
```
Cài qua `pip install --trusted-host pypi.org --trusted-host files.pythonhosted.org -r requirements.txt`.

Binary ngoài (fallback CPU yếu): **whisper.cpp** — build từ [ggerganov/whisper.cpp](https://github.com/ggerganov/whisper.cpp), tải model `ggml-large-v3-turbo.bin`, set `Settings.whisper_cpp_binary_path` + `whisper_cpp_model_path`. Chỉ cần cài nếu thực sự test nhánh fallback này (không bắt buộc để pass unit test — unit test sẽ mock).

## Settings mới (`app/core/config.py`)

```python
whisper_model_size: str = "large-v3-turbo"
whisper_device: str = "auto"          # "auto" | "cuda" | "cpu"
whisper_compute_type: str = "auto"    # "auto" -> float16 nếu cuda, int8 nếu cpu
stt_engine: str = "faster_whisper"    # "faster_whisper" | "whisper_cpp" (ép chọn khi cần)
whisper_cpp_binary_path: str | None = None
whisper_cpp_model_path: str | None = None
wer_threshold: float = 0.15            # ngưỡng chấp nhận WER cho integration test
```

## Cấu trúc file cần tạo

```
backend/app/
  core/
    audio_extract.py       # extract_audio(video_path, dest_wav_path) — ffmpeg subprocess
  stt/
    __init__.py
    base.py                  # Transcriber ABC, TranscriptionResult, TranscriptionSegment
    device.py                 # detect_device() -> (device, compute_type)
    faster_whisper_transcriber.py   # dùng stable-ts wrap faster-whisper
    whisper_cpp_transcriber.py       # fallback subprocess
  services/
    transcribe_service.py               # orchestrate extract audio -> transcribe -> validate srt -> lưu SubtitleTrack
  tasks/
    transcribe_tasks.py
  api/
    subtitles.py                          # POST .../transcribe, POST .../import, GET .../subtitles

backend/tests/unit/
  test_device_detection.py
  test_srt_validity.py           # validate output srt hợp lệ (parse lại bằng `srt`)
  test_transcribe_service.py      # mock Transcriber, test luồng lưu SubtitleTrack + import flow

backend/tests/integration/
  test_transcribe_smoke.py        # @pytest.mark.smoke — transcribe audio mẫu thật, tính WER

backend/tests/fixtures/
  stt_sample.wav                   # (⚠ bạn tự thêm — xem ghi chú bên dưới)
  stt_sample_reference.txt
```

> ⚠ **`stt_sample.wav` không có sẵn trong repo** — tôi (Claude) không thể tạo file audio thật. Trước khi chạy `test_transcribe_smoke.py`, bạn cần tự thu/lấy 1 đoạn audio tiếng Trung ngắn (~20-30s, giọng rõ, ít nhạc nền) từ nguồn hợp lệ (video test nội bộ hoặc tự thu), đặt vào `backend/tests/fixtures/stt_sample.wav` (16kHz mono PCM WAV), và gõ tay transcript chính xác vào `stt_sample_reference.txt`.

## Chi tiết implementation

### 1. `app/core/audio_extract.py`

```python
def extract_audio(video_path: Path, dest_wav_path: Path) -> Path:
    cmd = ["ffmpeg", "-y", "-i", str(video_path), "-vn", "-ac", "1", "-ar", "16000", str(dest_wav_path)]
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(f"ffmpeg audio extract failed: {result.stderr[-2000:]}")
    return dest_wav_path
```

### 2. `app/stt/device.py` — dùng `ctranslate2` (dependency có sẵn của `faster-whisper`), KHÔNG thêm `torch` (quá nặng)

```python
def detect_device() -> tuple[str, str]:
    settings = get_settings()
    if settings.whisper_device != "auto":
        device = settings.whisper_device
    else:
        import ctranslate2
        device = "cuda" if ctranslate2.get_cuda_device_count() > 0 else "cpu"

    if settings.whisper_compute_type != "auto":
        compute_type = settings.whisper_compute_type
    else:
        compute_type = "float16" if device == "cuda" else "int8"

    return device, compute_type
```

### 3. `app/stt/base.py`

```python
@dataclass
class TranscriptionSegment:
    index: int
    start_seconds: float
    end_seconds: float
    text: str

@dataclass
class TranscriptionResult:
    segments: list[TranscriptionSegment]
    language: str

    def to_srt_string(self) -> str:
        import srt
        subs = [srt.Subtitle(index=s.index, start=timedelta(seconds=s.start_seconds),
                              end=timedelta(seconds=s.end_seconds), content=s.text)
                for s in self.segments]
        return srt.compose(subs)

class TranscriptionError(Exception):
    def __init__(self, engine: str, message: str):
        self.engine = engine
        super().__init__(f"[{engine}] {message}")

class Transcriber(ABC):
    name: ClassVar[str]

    @abstractmethod
    def transcribe(self, audio_path: Path, language: str = "zh") -> TranscriptionResult: ...
```

### 4. `app/stt/faster_whisper_transcriber.py` — dùng `stable-ts` bọc `faster-whisper`

```python
class FasterWhisperTranscriber(Transcriber):
    name = "faster-whisper"

    def transcribe(self, audio_path: Path, language: str = "zh") -> TranscriptionResult:
        import stable_whisper
        device, compute_type = detect_device()
        settings = get_settings()
        try:
            model = stable_whisper.load_faster_whisper(
                settings.whisper_model_size, device=device, compute_type=compute_type,
            )
            result = model.transcribe(str(audio_path), language=language, vad=True)
        except Exception as e:  # CTranslate2/CUDA lỗi runtime (driver thiếu, out-of-memory...)
            raise TranscriptionError(self.name, str(e)) from e

        segments = [
            TranscriptionSegment(index=i + 1, start_seconds=seg.start, end_seconds=seg.end, text=seg.text.strip())
            for i, seg in enumerate(result.segments)
        ]
        return TranscriptionResult(segments=segments, language=language)
```

**Xử lý fallback GPU→CPU trong `transcribe_service.py` (không phải trong transcriber)**: nếu `device == "cuda"` và `FasterWhisperTranscriber` raise `TranscriptionError` với message chứa dấu hiệu lỗi CUDA (`"CUDA" in str(e)` hoặc `"cudnn" in str(e).lower()`), service tự động thử lại 1 lần với `device="cpu"` trước khi coi là fail hẳn — không cần người dùng tự chọn lại.

### 5. `app/stt/whisper_cpp_transcriber.py` — subprocess, dùng khi `Settings.stt_engine == "whisper_cpp"`

```python
class WhisperCppTranscriber(Transcriber):
    name = "whisper.cpp"

    def transcribe(self, audio_path: Path, language: str = "zh") -> TranscriptionResult:
        settings = get_settings()
        if not settings.whisper_cpp_binary_path or not settings.whisper_cpp_model_path:
            raise TranscriptionError(self.name, "whisper_cpp_binary_path/model_path chưa cấu hình")
        cmd = [settings.whisper_cpp_binary_path, "-m", settings.whisper_cpp_model_path,
               "-f", str(audio_path), "-l", language, "-osrt", "-of", str(audio_path.with_suffix(""))]
        result = subprocess.run(cmd, capture_output=True, text=True)
        if result.returncode != 0:
            raise TranscriptionError(self.name, result.stderr[-2000:])
        srt_path = audio_path.with_suffix(".srt")
        if not srt_path.exists():
            raise TranscriptionError(self.name, "no .srt output produced")
        # parse lại file .srt bằng `srt` package -> TranscriptionResult (tái dùng hàm parse chung)
```

### 6. `app/services/transcribe_service.py`

```python
def transcribe_episode(episode_id: int, job_id: int, db: Session) -> bool:
    episode = db.get(Episode, episode_id)
    job = db.get(Job, job_id)
    job.status = JobStatus.RUNNING
    db.commit()

    raw_video = _get_raw_video_asset(db, episode_id)  # AssetFile asset_type=RAW_VIDEO mới nhất
    wav_path = get_episode_dir(episode_id) / "audio_zh.wav"
    extract_audio(Path(raw_video.file_path), wav_path)

    engine = _pick_transcriber()  # theo Settings.stt_engine, có logic fallback GPU->CPU->whisper.cpp ở đây
    try:
        result = engine.transcribe(wav_path, language="zh")
    except TranscriptionError as e:
        job.status = JobStatus.FAILED
        job.error_message = str(e)
        db.commit()
        return False

    srt_path = get_episode_dir(episode_id) / "subtitle_zh_asr.srt"
    srt_path.write_text(result.to_srt_string(), encoding="utf-8")
    _validate_srt_file(srt_path)  # parse lại bằng `srt`, raise nếu lỗi format/overlap

    db.add(SubtitleTrack(episode_id=episode_id, language=SubtitleLanguage.ZH,
                          source=SubtitleSource.ASR, file_path=str(srt_path)))
    job.status = JobStatus.SUCCESS
    job.progress_percent = 100.0
    db.commit()
    return True


def import_subtitle(episode_id: int, uploaded_content: bytes, db: Session) -> SubtitleTrack:
    # validate bằng srt.parse trước khi lưu; raise ValueError nếu file không parse được
    # lưu file vào get_episode_dir(episode_id)/subtitle_zh_import.srt
    # tạo SubtitleTrack(source=SubtitleSource.IMPORT)
```

### 7. API (`app/api/subtitles.py`)

```
POST /episodes/{id}/subtitles/transcribe    -> tạo Job(job_type=TRANSCRIBE), enqueue Celery task, trả {job_id}
POST /episodes/{id}/subtitles/import         -> multipart upload .srt, validate ngay (400 nếu parse lỗi),
                                                 lưu trực tiếp (không qua Job/Celery vì không tốn thời gian)
GET  /episodes/{id}/subtitles                -> list SubtitleTrack của episode
```

## Frontend

> Xem `docs/frontend-conventions.md` trước — quy ước UI/API-client/testing dùng chung cho mọi Phase. Mục này chỉ mô tả phần riêng của Phase 2.

- **`frontend/src/api/subtitles.ts`** — type `SubtitleTrack`, `SubtitleLine` khớp `SubtitleTrack`/`.srt` parse output backend; hàm `transcribeEpisode(episodeId)` (POST `.../subtitles/transcribe` → `{job_id}`), `importSubtitle(episodeId, file)` (multipart POST `.../subtitles/import`), `listSubtitles(episodeId)` (GET `.../subtitles`).
- Trong `ProjectDetailPage` (hoặc 1 trang con episode riêng nếu danh sách hành động episode bắt đầu dài): nút "Transcribe" gọi `transcribeEpisode`, theo dõi tiến độ qua `JobProgress` (tái dùng, không viết lại WS logic) — khi terminal, invalidate query subtitles để hiển thị kết quả.
- Form import `.srt` có sẵn (input `type="file"` + nút "Import"), gọi `importSubtitle` trực tiếp (không qua Job/Celery, hiển thị kết quả/lỗi ngay theo response).
- Sau khi có `SubtitleTrack`: hiển thị danh sách dòng phụ đề tiếng Trung kèm timestamp (đọc từ `.srt` đã parse hoặc field trả về từ `listSubtitles`) — dạng bảng đơn giản, chưa cần edit ở Phase này (edit thuộc Phase 3).

## Test cần viết

**`tests/unit/test_device_detection.py`**
- Mock `ctranslate2.get_cuda_device_count` trả `1` → `detect_device()` = `("cuda", "float16")`.
- Mock trả `0` → `("cpu", "int8")`.
- `Settings.whisper_device = "cpu"` (ép cứng) → bỏ qua detect, trả `("cpu", ...)` luôn dù mock cuda > 0.

**`tests/unit/test_srt_validity.py`**
- Tạo `TranscriptionResult` giả với vài segment → `to_srt_string()` → parse lại bằng `srt.parse()` không lỗi.
- Timestamp tăng dần, không overlap (assert `segments[i].end <= segments[i+1].start` cho vài cặp liền kề).
- Case cố tình tạo segment overlap → `_validate_srt_file` (hàm nội bộ service) phải raise/return lỗi rõ ràng (không âm thầm bỏ qua).

**`tests/unit/test_transcribe_service.py`** (mock `Transcriber`, `extract_audio`, DB session thật SQLite in-memory hoặc `tmp_path`)
- `FasterWhisperTranscriber.transcribe` raise `TranscriptionError("cuda out of memory...")`, device ban đầu là `"cuda"` → service tự fallback CPU, gọi transcribe lần 2 → assert `Job.status == SUCCESS` nếu lần 2 thành công.
- `transcribe_episode` thành công → assert `SubtitleTrack` được tạo với `source=ASR`, `language=ZH`, file tồn tại trên đĩa (dùng `tmp_path` làm `storage_dir` qua monkeypatch settings).
- `import_subtitle` với nội dung `.srt` hợp lệ → tạo đúng `SubtitleTrack(source=IMPORT)`. Với nội dung sai format → raise `ValueError`, không tạo record.

**`tests/integration/test_transcribe_smoke.py`** (`@pytest.mark.smoke`, skip nếu thiếu `backend/tests/fixtures/stt_sample.wav`)
- Transcribe `stt_sample.wav` bằng `FasterWhisperTranscriber` thật → dùng `jiwer.wer(reference, hypothesis)` so với `stt_sample_reference.txt`, assert `wer < settings.wer_threshold` (0.15).
- Assert `.srt` sinh ra parse lại được bằng `srt.parse()`.

## Lệnh verify khi xong

```bash
cd backend
./.venv/Scripts/python.exe -m pytest -v
./.venv/Scripts/python.exe -m pytest -v -m smoke   # cần fixture audio + GPU hoặc CPU đủ mạnh (có thể chậm)
cd ../frontend
npm test -- --run       # toàn bộ vitest FE phải pass
npm run build             # build production, TypeScript strict phải sạch
```

## Definition of Done

- [x] Toàn bộ unit test pass, không phụ thuộc GPU/model thật (dùng mock). — `pytest -v` (backend): `37 passed, 4 deselected` (2026-08-13).
- [ ] Smoke test WER dưới ngưỡng với audio mẫu tự chuẩn bị. — **chưa verify được**, fixture `stt_sample.wav`/`stt_sample_reference.txt` vẫn chưa có (xem Vấn đề tồn đọng). `pytest -v -m smoke` chạy sạch: test tự `SKIPPED` (không fail).
- [x] Luồng import `.srt` có sẵn hoạt động độc lập, không gọi Whisper. — backend: `test_import_subtitle_valid_creates_track` + `test_import_subtitle_invalid_raises_and_creates_nothing` pass; frontend: test "imports an srt file for a ready episode" pass, gọi `importSubtitle` trực tiếp không qua Job/Celery.
- [x] Fallback GPU lỗi → tự chuyển CPU đã verify (test hoặc log thủ công khi tắt CUDA_VISIBLE_DEVICES). — `test_transcribe_episode_falls_back_to_cpu_on_cuda_error` + `test_transcribe_episode_fails_when_both_gpu_and_cpu_fail` pass (mock, không có GPU thật trên máy dev).
- [x] Frontend: `npm test -- --run` + `npm run build` pass thật; nút Transcribe theo dõi qua `JobProgress`, import `.srt` hoạt động, danh sách dòng phụ đề hiển thị đúng. — `npx vitest run`: `9 test files, 29 tests passed` (2026-08-13); `npm run build`: thành công (`tsc -b && vite build`, không lỗi TypeScript).
- [x] `CHANGELOG.md` + `docs/README.md` cập nhật.

## Nhật ký triển khai thực tế

_(Cập nhật liên tục trong lúc code — mỗi dòng: ngày + việc đã làm/quyết định đáng chú ý. Không dồn đến cuối Phase mới ghi.)_

- 2026-08-13: Cài dependency STT (`faster-whisper`, `stable-ts`, `ctranslate2`, `jiwer`, `openai-whisper` là transitive dep của `stable-ts`) vào `backend/.venv`. Gặp 3 lỗi packaging riêng của Windows, xử lý tuần tự:
  1. `ModuleNotFoundError: No module named 'pkg_resources'` khi build `openai-whisper` — do pip isolated-build env tự cài `setuptools` mới nhất (81+, đã bỏ `pkg_resources`). Fix: cài với `--no-build-isolation` để build mượn `setuptools==65.5.0` có sẵn trong venv chính (vẫn còn `pkg_resources`).
  2. `--no-build-isolation` cần `wheel` có sẵn trong venv chính (lệnh `bdist_wheel` của `setup.py`) — venv chưa có. Fix: `pip install wheel` trước.
  3. `OSError: [WinError 206] filename or extension too long` khi giải nén `torch` (dep của `openai-whisper`) — do Windows `MAX_PATH` 260 ký tự, vướng file license lồng sâu trong `torch`. Đây là giới hạn hệ thống, cần quyền Admin để sửa (bật `LongPathsEnabled` qua registry) — đã hỏi người dùng qua `AskUserQuestion` (3 lựa chọn: bật Long Paths / bỏ `stable-ts` dùng thẳng `faster-whisper` / chuyển venv sang path ngắn hơn). Người dùng chọn bật Long Paths, tự chạy lệnh `reg add "HKLM\SYSTEM\CurrentControlSet\Control\FileSystem" /v LongPathsEnabled /t REG_DWORD /d 1 /f` trong PowerShell Admin (tôi không có quyền Admin để tự chạy). Sau đó cài lại thành công.
- 2026-08-13: Thêm `python-multipart==0.0.12` vào `requirements.txt` — `app/api/subtitles.py` dùng `UploadFile` cho endpoint import, FastAPI yêu cầu package này mới parse được multipart form, thiếu sẽ lỗi runtime `RuntimeError: Form data requires "python-multipart" to be installed` (phát hiện khi chạy pytest).
- 2026-08-13: Quyết định thiết kế `SubtitleTrackRead` (schema): trả kèm field `lines: list[SubtitleLineRead]` được tính server-side (đọc + parse lại file `.srt` bằng package `srt` tại thời điểm response) thay vì chỉ trả `file_path` thô — giúp frontend hiển thị bảng dòng phụ đề ngay mà không cần tự parse `.srt` phía client. Phù hợp khung "either is fine" của doc gốc.
- 2026-08-13: Backend hoàn tất: `audio_extract.py`, `app/stt/{base,device,faster_whisper_transcriber,whisper_cpp_transcriber}.py`, `transcribe_service.py` (fallback GPU→CPU tự động 1 lần khi lỗi CUDA, `_pick_transcriber()` chọn theo `Settings.stt_engine`), `transcribe_tasks.py` (wire Celery), `schemas/subtitle.py`, `api/subtitles.py`, wire `main.py` + `jobs.py` retry map. Test unit: `test_device_detection.py`, `test_srt_validity.py`, `test_transcribe_service.py` (5 test, mock `Transcriber`/`extract_audio`/`detect_device`). Test integration: `test_transcribe_smoke.py` (skip nếu thiếu fixture). `pytest -v`: `37 passed, 4 deselected`.
- 2026-08-13: Frontend `api/subtitles.ts` — `transcribeEpisode`, `importSubtitle`, `listSubtitles`, types khớp schema backend. `importSubtitle` phải gọi `fetch` trực tiếp (bypass `apiFetch`) vì `apiFetch` ép `Content-Type: application/json`, xung đột với `multipart/form-data` cần boundary tự động của `FormData`. 4 test trong `subtitles.test.ts` pass.
- 2026-08-13: Wire UI vào `ProjectDetailPage.tsx`: tách `latestJobOf` (dùng cho refetch-interval polling, xét mọi loại job) khỏi `latestJobOfType(episode, jobType)` mới (dùng để render riêng job download vs job transcribe trên cùng 1 episode card, tránh 2 loại job đè lẫn nhau khi cả hai cùng tồn tại). Thêm component `SubtitleSection` (nút Transcribe + `JobProgress` tái dùng + alert lỗi/nút Retry cho job transcribe fail + form import `.srt` + bảng `Table` liệt kê `SubtitleTrack.lines`), chỉ hiển thị khi `episode.status === 'ready'` (raw video đã tải xong). Thêm 5 test mới vào `ProjectDetailPage.test.tsx` (transcribe button, retry cho job transcribe fail, import file, hiển thị bảng dòng phụ đề) — tổng 8 test trong file, 29 test toàn bộ frontend pass; `npm run build` sạch.
- 2026-08-13: (Đầu Phase 3) Chạy "Verify trước khi bắt đầu" phát hiện regression: commit `b388e3e` (Buzz transcriber integration) đổi `Settings.stt_engine` default từ `"faster_whisper"` sang `"buzz"`, khiến `test_transcribe_episode_falls_back_to_cpu_on_cuda_error` và `test_transcribe_episode_fails_when_both_gpu_and_cpu_fail` fail — 2 test này monkeypatch `FasterWhisperTranscriber.transcribe` nhưng `_pick_transcriber()` giờ trả về `BuzzTranscriber` theo default mới, mock không được gọi. Fix: pin rõ `_pick_transcriber` trả `FasterWhisperTranscriber()` trong 2 test đó (test đang test riêng nhánh fallback GPU→CPU của `faster-whisper`, không phụ thuộc default engine hiện tại là gì). `pytest -v`: `37 passed, 4 deselected` sau fix.

## Vấn đề tồn đọng / Sai khác so với plan

_(Bug chưa fix, thiếu fixture/dependency cần tự chuẩn bị, giả định chưa xác nhận (đánh dấu ⚠️ GIẢ ĐỊNH), rủi ro phát hiện thêm ngoài dự kiến, đề xuất cho Phase sau.)_

- `backend/tests/fixtures/stt_sample.wav` và `stt_sample_reference.txt` vẫn chưa có trong repo (đúng như ghi chú gốc ở đầu doc — Claude không tự tạo được audio thật). `test_transcribe_smoke.py` tự skip, chưa verify được ngưỡng WER thật trên máy này. Cần người dùng tự chuẩn bị audio mẫu tiếng Trung (~20-30s, 16kHz mono WAV) + transcript tham chiếu rồi chạy `pytest -v -m smoke` để verify khoản này của DoD.
- Nhánh fallback `whisper.cpp` (`WhisperCppTranscriber`, kích hoạt khi `Settings.stt_engine == "whisper_cpp"`) chưa có unit test riêng và chưa được exercise thực tế (chưa cài binary `whisper.cpp` + model `ggml-large-v3-turbo.bin` trên máy dev) — đúng như doc gốc ghi "không bắt buộc để pass unit test". Nếu sau này cần dùng nhánh này thật (máy không có GPU đủ mạnh cho `faster-whisper`), cần test lại thủ công trước khi tin tưởng.
- Toàn bộ test STT (unit + frontend) đều chạy trên mock/mô phỏng — chưa có lần transcribe thật nào bằng model Whisper thật trên máy dev này (do thiếu fixture audio ở trên), nên hành vi thực tế của `faster-whisper`/`stable-ts` (tốc độ, VRAM cần thiết, độ chính xác timestamp thật) vẫn chưa được quan sát trực tiếp, chỉ dựa trên tài liệu thư viện.
