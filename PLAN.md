# PLAN.md — Video Localization App (Douyin/Bilibili → Vietsub + Thuyết minh)

> Trạng thái: **Chờ duyệt** — chưa code Phase nào. Dừng lại chờ xác nhận trước khi bắt đầu Phase 1 (đúng yêu cầu quy trình).

## 0. Quyết định kiến trúc đã chốt (qua Q&A với khách hàng)

| Quyết định | Lựa chọn | Hệ quả thiết kế |
|---|---|---|
| Target OS | Đa nền tảng: Windows / macOS / Linux | Mọi dependency (ffmpeg, BBDown, whisper, docker) phải có đường cài đặt rõ ràng cho cả 3 OS. Không dùng path/API đặc thù OS trong code — bọc qua abstraction. Test cross-platform qua CI matrix (Phase 0). |
| GPU | Auto-detect, fallback CPU | `faster-whisper` khởi tạo với `device="auto"` (thử CUDA trước qua `ctranslate2`/`torch.cuda.is_available()`, nếu không có thì `device="cpu"`, `compute_type="int8"`). Cần test cả 2 nhánh (mock ở unit test, smoke test thật ở integration nếu máy CI có GPU thì chạy, không thì skip có đánh dấu). |
| Job queue | Docker chấp nhận được | Dùng **Celery + Redis** (qua `docker-compose.yml`), đúng tech stack gốc. `docker compose up -d redis` là bước cài đặt bắt buộc, ghi rõ trong `DEPLOYMENT.md`. |
| Phạm vi | Full 8 Phase tuần tự | Đi đúng Phase 0 → 8, mỗi Phase phải có test pass mới sang Phase sau. |

## 1. Tech stack cuối cùng

**Backend**: Python 3.11+, FastAPI (REST + WebSocket cho tiến độ job), Celery + Redis (job queue, chạy qua Docker), SQLite cho dev/single-user (đường nâng cấp lên PostgreSQL nếu cần, nhưng SQLite đủ vì app single-user local), SQLAlchemy + Alembic (migration).

**Download**: `yt-dlp` (baseline chung) · `BBDown` cho Bilibili (fallback `yt-dlp`) · `yt-dlp` → `douyin-downloader` (jiji262) → `Douyin_TikTok_Download_API` (chạy như service nội bộ, gọi qua HTTP) theo thứ tự fallback cho Douyin. Strategy pattern, interface `VideoDownloader`.

**Video/Audio**: `ffmpeg` (subprocess trực tiếp qua wrapper mỏng tự viết — quyết định thay vì `ffmpeg-python`, xem mục 2 bên dưới), `MoviePy` chỉ dùng cho các thao tác logic đơn giản cần dễ đọc (không dùng cho pipeline hiệu năng cao).

**STT**: `faster-whisper` (`large-v3-turbo`, auto GPU/CPU), `stable-ts` để cải thiện timestamp, fallback `whisper.cpp` cho máy CPU yếu/không có Python binding phù hợp.

**Subtitle**: `srt` (parse/ghi `.srt`), `pysubs2` (convert `.srt` → `.ass`, style hóa).

**Dịch thuật**: `openai` Python SDK trỏ `base_url` sang OpenRouter, key + model do người dùng nhập.

**TTS**: `edge-tts` mặc định (giọng `vi-VN-HoaiMyNeural` / `vi-VN-NamMinhNeural`), interface trừu tượng để cắm ElevenLabs/FPT.AI sau. `pyrubberband` (cần `rubberband` CLI cài hệ thống) hoặc ffmpeg `atempo` filter cho time-stretch — chọn `atempo` làm mặc định (không cần cài thêm binary ngoài ffmpeg đã có sẵn), `pyrubberband` là tùy chọn nâng cao nếu chất lượng atempo không đủ tốt.

**Frontend**: React + TypeScript, Vite, TailwindCSS, `fabric.js` (canvas vẽ/kéo vùng blur), React Query (gọi API + polling), WebSocket client cho tiến độ job real-time.

**Testing**: `pytest` + `pytest-asyncio` + `pytest-mock`, `Playwright` (E2E), `vitest` + React Testing Library (frontend unit), `ffmpeg-python` **chỉ dùng trong test** để probe output (duration/resolution/track count) — tách biệt: pipeline chính dùng subprocess wrapper tự viết để kiểm soát lỗi rõ ràng, nhưng test dùng `ffmpeg-python`/`ffprobe` cho tiện assert.

**Containerization**: `docker-compose.yml` chỉ chứa Redis (+ Douyin_TikTok_Download_API service nếu cần). Backend/Frontend chạy native (không đóng gói full app vào Docker) để giữ khả năng truy cập GPU/binary hệ thống dễ dàng trên máy người dùng.

### 2. Một số điều chỉnh so với đề xuất gốc (và lý do)

- **ffmpeg**: dùng subprocess wrapper tự viết (không phải `ffmpeg-python`) cho pipeline chính, vì `ffmpeg-python` là lớp mỏng sinh command line — với filter phức tạp (blur theo keyframe, burn `.ass`, atempo per-segment) viết command trực tiếp dễ debug/log hơn. `ffmpeg-python` vẫn dùng trong test suite để probe.
- **DB**: SQLite thay vì "SQLite/PostgreSQL" mơ hồ — app single-user local, không cần PostgreSQL, giảm 1 dependency cần cài. SQLAlchemy ORM giữ đường nâng cấp nếu sau này cần multi-user.
- **atempo làm mặc định** thay vì `pyrubberband`, vì `pyrubberband` cần cài `rubberband-cli` là binary ngoài — thêm 1 điểm cài đặt lỗi trên Windows. `atempo` có sẵn trong ffmpeg đã là dependency bắt buộc.

---

## 2. Data model (Phase 0)

```
Project
  id, name, series_name (nullable — dùng cho reuse thumbnail template),
  created_at, updated_at

Episode
  id, project_id (FK), episode_number (nullable), source_url,
  source_platform (douyin|bilibili), status, created_at

Job
  id, episode_id (FK), job_type (download|transcribe|translate|blur_render|
    subtitle_burn|tts|export), status (pending|running|success|failed|
    retrying), progress_percent, error_message, celery_task_id,
    created_at, started_at, finished_at
  -- 1 Episode có nhiều Job, mỗi bước pipeline = 1 Job, cho phép re-run
     riêng lẻ (idempotency yêu cầu ở mục 0 của prompt gốc)

SubtitleTrack
  id, episode_id (FK), language (zh|vi), source (asr|import|translated),
  file_path, created_at
  -- version theo track riêng biệt (không overwrite) để giữ lịch sử edit tay

AssetFile
  id, episode_id (FK), asset_type (raw_video|blurred_video|
    burned_video|narration_audio|final_video|thumbnail_prompt),
  file_path, metadata_json (duration, resolution, codec...), created_at

ThumbnailTemplate
  id, project_id (FK), style_prompt, layout_description, created_at
  -- lưu theo Project/series để tái sử dụng ở Phase 7 (điểm 6 chưa có
     trong bảng gốc nhưng cần thiết cho yêu cầu "giữ nguyên style, chỉ đổi số tập")

BlurRegion
  id, episode_id (FK), keyframes_json (list of {timestamp, x, y, w, h}),
  created_at
```

---

## 3. Cấu trúc thư mục (dự kiến)

```
backend/
  app/
    api/            # FastAPI routers
    core/           # config, db session, celery app
    models/         # SQLAlchemy models
    downloaders/     # strategy pattern: base + adapters
    stt/             # faster-whisper wrapper
    translation/     # OpenRouter client + prompt templates
    subtitle/        # srt/ass parsing + styling
    video/           # ffmpeg wrappers (blur, burn, mux)
    tts/             # edge-tts wrapper + sync algorithm
    export/          # final export + content/thumbnail generation
  tests/
    unit/
    integration/
  alembic/
frontend/
  src/
    pages/
    components/
    editor/          # fabric.js blur editor
    api/             # typed API client + WS hook
  tests/
docker-compose.yml   # Redis (+ douyin fallback service tùy chọn)
PLAN.md
README.md
CHANGELOG.md
```

---

## 4. Chi tiết từng Phase

### Phase 0 — Setup & Kiến trúc
**Mục tiêu**: khung dự án chạy được, CI xanh, schema DB dựng xong.
**Deliverables**: repo structure như mục 3; `docker-compose.yml` (Redis); FastAPI app với `/health` endpoint; Alembic migration đầu tiên tạo đủ 6 bảng ở mục 2; CI (GitHub Actions) chạy `pytest` + `vitest` trên push.
**Acceptance criteria**:
- `docker compose up -d && uvicorn app.main:app` → `GET /health` trả `200 {"status":"ok"}`.
- `alembic upgrade head` chạy sạch trên DB rỗng.
- CI pipeline pass trên ít nhất Windows + Linux runner (matrix).
**Rủi ro**: Redis/Docker Desktop chưa cài trên máy dev → tài liệu hóa rõ trong `DEPLOYMENT.md` ngay từ Phase này.

### Phase 1 — Module Download video
**Mục tiêu**: dán link → tải video chất lượng cao nhất, có fallback tự động.
**Deliverables**: interface `VideoDownloader.download(url) -> DownloadResult`; adapter `BBDownAdapter` (Bilibili, `-q "8K 超高清, 1080P 高码率, HDR" -e "hevc,av1,avc"`) + fallback `YtDlpAdapter`; adapter Douyin theo thứ tự `YtDlpAdapter` → `DouyinDownloaderAdapter` (jiji262) → `DouyinTikTokApiAdapter` (gọi HTTP tới service nội bộ); `DownloaderFactory` chọn theo platform detect từ URL; cấu hình cookie lưu qua biến môi trường/keyring (không log ra console); Celery task `download_episode` cập nhật `Job.progress_percent`.
**Acceptance criteria**:
- Unit test: URL validator (Douyin/Bilibili/invalid) — 100% nhánh.
- Unit test: `DownloaderFactory` thử đúng thứ tự adapter khi mock adapter trước fail (assert gọi adapter kế tiếp, không gọi lại adapter đã fail).
- Integration test (đánh dấu `@pytest.mark.smoke`, không chạy trong CI mặc định): tải 1 video Bilibili công khai qua BBDown, 1 video Douyin công khai qua ít nhất 2 adapter khác nhau (ép fail adapter đầu để test fallback thật) → assert file tồn tại, resolution ≥ kỳ vọng, log ghi rõ adapter đã thành công.
- Lỗi tất cả adapter đều fail → `Job.status = failed` kèm `error_message` liệt kê lỗi từng adapter (không silent fail).
**Rủi ro**: Douyin/Bilibili đổi API bất kỳ lúc nào → đã xử lý bằng strategy pattern + fallback chain; cần thêm cảnh báo (log level WARNING) khi 1 adapter liên tục fail để dev biết cần cập nhật.

### Phase 2 — Speech-to-Text (Trung → SRT)
**Mục tiêu**: transcribe video ra `.srt` tiếng Trung chính xác cao.
**Deliverables**: `WhisperTranscriber` wrapper quanh `faster-whisper` (`large-v3-turbo`, `device="auto"`), tích hợp `stable-ts` để refine timestamp; endpoint/Job cho phép chọn "transcribe tự động" hoặc "import `.srt` có sẵn"; fallback `whisper.cpp` khi không detect được CUDA và máy yếu (đo qua config/flag, không tự động phức tạp hóa — cho phép người dùng ép chọn engine).
**Acceptance criteria**:
- Unit test: parser output của `faster-whisper` → `.srt` hợp lệ (parse lại bằng `srt` không lỗi, timestamp tăng dần, không overlap).
- Integration test: transcribe 1 audio mẫu tiếng Trung ~30s có transcript tham chiếu sẵn, tính WER, assert dưới ngưỡng (đề xuất WER < 15% cho phim/video nói rõ ràng — điều chỉnh sau khi có mẫu thật).
- Test riêng "import .srt có sẵn" bỏ qua transcribe, dùng thẳng file import.
**Rủi ro**: GPU không có/driver lỗi → wrapper phải catch lỗi CUDA cụ thể và tự fallback CPU thay vì crash; thời gian transcribe CPU lâu → tiến độ % phải cập nhật theo segment, không chỉ 0%→100% đột ngột.

### Phase 3 — Dịch SRT (Trung → Việt) qua LLM API
**Mục tiêu**: dịch tự nhiên, đúng ngữ cảnh, giữ timestamp.
**Deliverables**: `SrtTranslator` dùng OpenAI SDK trỏ OpenRouter; prompt template có tham số `tone` (ngôn tình/hài/hành động/trung tính...); batching theo cụm N dòng liền kề kèm 1-2 dòng context trước/sau (chỉ trả về dòng cần dịch, dùng structured output/JSON mode để parse an toàn); endpoint edit tay từng dòng trên UI (PATCH 1 dòng, không cần dịch lại cả file); cache kết quả dịch theo hash(nội dung gốc + tone + model) để không dịch lại khi re-run.
**Acceptance criteria**:
- Unit test: parser SRT giữ đúng timestamp/index sau round-trip dịch (input N dòng → output N dòng, index/timestamp khớp 100%).
- Snapshot test: 1 file mẫu cố định, dịch qua mock LLM trả response cố định → so khớp snapshot (phát hiện regression khi đổi prompt).
- Integration test thật (`@pytest.mark.smoke`, cần API key): dịch 1 file mẫu ngắn, review thủ công chất lượng, assert không có dòng rỗng/lỗi JSON parse.
**Rủi ro**: LLM trả sai format/thiếu dòng → validate strict số lượng dòng trả về khớp input, retry với prompt nhắc lại nếu lệch; chi phí API → cache là bắt buộc, không tùy chọn.

### Phase 4 — Video Editor: hiệu ứng Blur
**Mục tiêu**: chọn vùng + thời gian cần blur, render ra video.
**Deliverables**: frontend timeline + canvas (`fabric.js`) tạo/kéo/resize rectangle, gắn keyframe theo thời điểm; backend nhận `keyframes_json` (list `{timestamp, x, y, w, h}`), nội suy tuyến tính giữa các keyframe; render qua ffmpeg filter graph (`boxblur`/`gblur` + `overlay`/`crop`/`sendcmd` để blur theo thời gian và tọa độ động — cần dựng filter graph động theo số lượng + timing của từng BlurRegion, đây là phần kỹ thuật khó của Phase, dùng `sendcmd`/`geq` hoặc chia video thành segment theo thời gian nếu filter động quá phức tạp).
**Acceptance criteria**:
- Unit test: hàm nội suy keyframe (input 2+ keyframe, thời điểm giữa → tọa độ đúng theo linear interpolation, thời điểm ngoài range → giữ giá trị keyframe gần nhất).
- Integration test: render clip mẫu ngắn (~5s) có 1 vùng blur cố định trong khoảng [1s,3s] → extract frame tại 0.5s (chưa blur), 2s (đã blur), 4s (hết blur) bằng ffmpeg, so sánh độ mờ (variance of Laplacian hoặc so sánh histogram) để xác nhận đúng frame nào bị blur.
**Rủi ro**: filter graph động theo nhiều vùng/nhiều keyframe có thể phức tạp/chậm với video dài → đánh giá thực tế ở Phase này, nếu cần sẽ chuyển sang chiến lược "render theo segment rồi concat" thay vì 1 filter graph khổng lồ.

### Phase 5 — Burn Vietsub vào video
**Mục tiêu**: burn phụ đề Việt có style tùy chỉnh, đẹp như CapCut.
**Deliverables**: `SrtToAssConverter` (dùng `pysubs2`) nhận config (vị trí, font, cỡ chữ, màu chữ, màu/độ mờ nền, viền, căn lề, max dòng/khung) → sinh `.ass`; auto word-wrap câu dài theo giới hạn ký tự/khung hình để không tràn; render qua ffmpeg filter `ass`.
**Acceptance criteria**:
- Unit test: convert `.srt` mẫu → `.ass`, parse lại bằng `pysubs2`, assert style fields khớp config đã truyền vào (font/size/color/position).
- Unit test: word-wrap — câu dài giả lập → assert số ký tự/dòng ≤ ngưỡng cấu hình.
- Integration test: render với ≥3 bộ config khác nhau (vị trí top/bottom, font khác nhau) → assert video output tồn tại, duration khớp gốc, ffprobe không báo lỗi encode.
**Rủi ro**: font tiếng Việt có dấu không có sẵn trên máy render → Phase 8 sẽ test riêng edge case font, nhưng Phase 5 cần bundle sẵn ít nhất 1 font Unicode đầy đủ (VD Noto Sans) kèm theo app để làm mặc định an toàn.

### Phase 6 — Text-to-Speech thuyết minh + đồng bộ timestamp (Phase khó nhất)
**Mục tiêu**: sinh thuyết minh Việt khớp timeline gốc.

**Chiến lược đồng bộ đề xuất (cascading, ưu tiên giữ giọng tự nhiên trước, can thiệp mạnh sau)**:

1. **Generate lần 1 ở rate mặc định (0%)** cho từng dòng, đo `actual_duration` qua ffprobe, so với `target_duration` = duration khung sub gốc.
2. Tính `ratio = target_duration / actual_duration`.
   - Nếu `0.97 ≤ ratio ≤ 1.03`: giữ nguyên, không can thiệp.
   - Nếu lệch trong khoảng **±30%** (`0.7 ≤ ratio ≤ 1.3`... quy đổi sang % của edge-tts): **generate lại lần 2** với tham số `rate` của `edge-tts` điều chỉnh tương ứng (VD `ratio=0.85` → cần đọc nhanh hơn → `rate="+15%"`). Đây là bước ưu tiên vì giữ giọng tự nhiên nhất, chỉ tốn 1 lần generate lại (có cache theo text+rate để tránh gọi lại khi re-run).
3. Nếu sau bước 2 vẫn lệch (rate đã ở biên an toàn ±30% mà vẫn không đủ, hoặc rate hiệu quả thực tế của edge-tts không tuyến tính hoàn hảo): áp **time-stretch bằng ffmpeg `atempo`** (pitch-preserving) cho phần lệch còn lại, giới hạn hệ số co giãn bổ sung trong khoảng **±15%** để tránh nghe robot/méo giọng. `atempo` chỉ nhận 0.5–2.0 mỗi lần, nếu cần hệ số ngoài range thì chain nhiều `atempo` filter.
4. Nếu vẫn không đủ (câu dịch quá dài so với khung gốc) — không ép time-stretch quá ngưỡng tự nhiên: **giãn khung thời gian** bằng cách lấn sang khoảng lặng (gap) của dòng kế tiếp nếu có sẵn slack (kiểm tra `next_line.start - current_line.end`); nếu không đủ slack, **đánh dấu dòng này là `sync_warning=true`** kèm độ lệch (ms) để người dùng review tay trên UI (không tự động cắt xén nội dung dịch — quyết định rút gọn văn bản là thao tác tay, có gợi ý nhưng không tự làm).
5. Ghép toàn bộ audio theo timeline gốc (anchor = timestamp gốc của từng dòng `.srt`), chèn silence đúng độ dài giữa các dòng dựa trên gap thực tế sau khi đã điều chỉnh ở bước 3-4.
6. Trộn với audio nền gốc: option giữ nhạc nền ở volume thấp (ffmpeg `amix` với `weights`) hoặc tắt hẳn (mute track gốc, giữ track thuyết minh).

**Trade-off đã cân nhắc**: pure time-stretch toàn bộ (bỏ qua bước rate-adjustment) đơn giản hơn nhưng dễ nghe "robot" nếu co giãn nhiều; pure rate-adjustment không đủ nếu câu dịch quá dài do khác biệt cấu trúc câu Việt-Trung. Cascading 4 bước trên cân bằng giữa tự nhiên và độ khớp, có ngưỡng rõ ràng thay vì "đồng bộ chung chung". Tham khảo cách `ffsubsync` đo lệch audio-subtitle cho phần logic đo `actual_duration`/gap ở bước 1 và 4.

**Deliverables**: `TtsSynthesizer` interface (implement `EdgeTtsSynthesizer` trước) + `SyncAdjuster` (áp dụng 4 bước trên) + `AudioMuxer` (ghép track + mix nền).
**Acceptance criteria**:
- Unit test: `SyncAdjuster` với các case giả lập (ratio trong ngưỡng OK / cần rate-adjust / cần atempo / cần cảnh báo tay) — assert đúng nhánh xử lý được chọn.
- Integration test: full pipeline 1 đoạn ~10-15 dòng sub ngắn, đo lại duration audio output từng dòng bằng ffprobe, assert lệch so với khung gốc trong ±200ms (trừ các dòng đã đánh dấu `sync_warning`).
**Rủi ro**: `edge-tts` `rate` không tuyến tính hoàn hảo với duration thực tế → cần đo thực nghiệm với vài mẫu trước khi chốt công thức map ratio→rate% chính xác (sẽ ghi kết quả thực nghiệm vào code comment/test fixture).

### Phase 7 — Xuất video hoàn chỉnh + sinh Content
**Mục tiêu**: export file final + title/description + thumbnail prompt (có reuse template theo series).
**Deliverables**: `Exporter` ghép video blur + sub burned-in + audio thuyết minh → file cuối (chọn codec/bitrate/resolution qua config); `ContentGenerator` (LLM sinh title/description dựa trên bản dịch SRT + genre/series input); `ThumbnailPromptGenerator`: tập đầu series → sinh + lưu `ThumbnailTemplate` (style/layout); tập tiếp theo → load template có sẵn theo `project_id`, chỉ thay chi tiết số tập trong prompt (không gọi LLM sinh lại toàn bộ style).
**Acceptance criteria**:
- Integration test: full export end-to-end trên project mẫu vài giây (từ download giả lập/fixture → transcribe → dịch → blur → burn → tts → export), assert file final tồn tại, có đủ video+audio track, duration khớp.
- Test riêng "reuse template": tạo tập 1 (sinh template mới), tạo tập 2 cùng `project_id` → assert `style_prompt`/`layout_description` trả về giống hệt tập 1, chỉ phần text số tập khác.
**Rủi ro**: LLM đôi khi không tuân thủ đúng format template khi tái sử dụng → validate output có giữ đúng các field cố định (style keyword) trước khi lưu, retry nếu lệch.

### Phase 8 — Hardening, E2E Testing & Bàn giao
**Mục tiêu**: production-ready, tài liệu đầy đủ.
**Deliverables**: Playwright E2E (luồng đầy đủ dán link → qua từng bước → export, dùng fixture video ngắn); test edge case (link die, API key sai/hết quota, video dài, mất mạng giữa job, font thiếu dấu tiếng Việt, ký tự đặc biệt trong filename); test hiệu năng với video dài thật (đo thời gian từng bước, memory); `TESTING.md` (checklist QA tay: chất lượng dịch, chất lượng giọng đọc, độ khớp Vietsub); `USER_GUIDE.md`; `DEPLOYMENT.md` (cài đặt theo từng OS: ffmpeg, Python, Node, Docker, model whisper, BBDown, cookie setup); security review (grep codebase đảm bảo API key không log/không commit, `.gitignore` cho file cookie/`.env`).
**Acceptance criteria**: toàn bộ test suite (trừ smoke test tốn phí) pass trong CI; checklist `TESTING.md` được review ít nhất 1 lần thủ công trên 1 project thật end-to-end.

---

## 5. Idempotency & cache (áp dụng xuyên suốt, không phải 1 Phase riêng)

- Mỗi bước pipeline = 1 `Job` gắn với `Episode`, có thể re-run riêng lẻ qua API `POST /episodes/{id}/jobs/{job_type}/retry` mà không ảnh hưởng Job khác đã xong.
- Kết quả tốn phí (dịch, TTS) cache theo hash nội dung đầu vào + tham số (model/voice/tone) trong bảng riêng `TranslationCache`/`TtsCache` (bổ sung vào schema Phase 0 khi implement) — tránh gọi lại API khi chỉ đổi bước sau (VD sửa config blur không làm mất cache dịch).

## 6. Câu hỏi còn mở (sẽ chốt trong quá trình implement từng Phase, không chặn việc bắt đầu)

- Ngưỡng WER chính xác cho Phase 2 (đề xuất <15%, sẽ tinh chỉnh khi có mẫu thật).
- Công thức map `ratio` → `rate%` chính xác của `edge-tts` ở Phase 6 (cần đo thực nghiệm).
- Danh sách font tiếng Việt bundle sẵn cho Phase 5/8.

---

**Bước tiếp theo**: chờ bạn duyệt plan này. Sau khi duyệt, tôi sẽ bắt đầu Phase 0 (setup repo, docker-compose, schema, CI).
