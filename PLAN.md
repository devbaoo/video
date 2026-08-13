# PLAN.md — Video Localization App (Douyin/Bilibili → Vietsub + Thuyết minh)

> Trạng thái: **Đã duyệt, đang triển khai.** Phase 0 done. Plan implementation **chi tiết từng Phase** (file cần tạo, signature, test case, lệnh verify) đã chuyển sang [`docs/`](./docs/README.md) — mỗi Phase 1 file tự đầy đủ ngữ cảnh, mở session mới ở máy khác chỉ cần đọc đúng 1 file trong đó là code tiếp được ngay, không cần lịch sử conversation này. File `PLAN.md` này chỉ còn giữ vai trò tài liệu tổng quan (quyết định kiến trúc, tech stack, data model) — **không sửa/xoá phần chi tiết Phase ở dưới nữa, cập nhật trong `docs/` thay vì đây.**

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

## 4. Chi tiết từng Phase → xem [`docs/`](./docs/README.md)

Plan implementation chi tiết (file cần tạo, class/function signature, thứ tự implement, test case cụ thể, lệnh verify) của từng Phase nằm trong thư mục `docs/`, mỗi Phase 1 file riêng, tự đầy đủ ngữ cảnh:

- [`docs/phase-0-setup.md`](./docs/phase-0-setup.md) — ✅ Done, kèm bản đồ codebase hiện có.
- [`docs/phase-1-download.md`](./docs/phase-1-download.md)
- [`docs/phase-2-stt.md`](./docs/phase-2-stt.md)
- [`docs/phase-3-translation.md`](./docs/phase-3-translation.md)
- [`docs/phase-4-blur-editor.md`](./docs/phase-4-blur-editor.md)
- [`docs/phase-5-subtitle-burn.md`](./docs/phase-5-subtitle-burn.md)
- [`docs/phase-6-tts-sync.md`](./docs/phase-6-tts-sync.md) — Phase khó nhất, có spec thuật toán đồng bộ chi tiết.
- [`docs/phase-7-export-content.md`](./docs/phase-7-export-content.md)
- [`docs/phase-8-hardening-e2e.md`](./docs/phase-8-hardening-e2e.md)

Mỗi file có mục tiêu/deliverables/acceptance criteria/rủi ro như tóm tắt gốc bên dưới, cộng thêm: cấu trúc file cần tạo, pseudocode signature cụ thể, danh sách test case chi tiết (không chỉ mô tả chung chung), và checklist "Definition of Done".

---

## 5. Idempotency & cache (áp dụng xuyên suốt, không phải 1 Phase riêng)

- Mỗi bước pipeline = 1 `Job` gắn với `Episode`, có thể re-run riêng lẻ qua API `POST /episodes/{id}/jobs/{job_type}/retry` mà không ảnh hưởng Job khác đã xong.
- Kết quả tốn phí (dịch, TTS) cache theo hash nội dung đầu vào + tham số (model/voice/tone) trong bảng riêng `TranslationCache`/`TtsCache` (bổ sung vào schema Phase 0 khi implement) — tránh gọi lại API khi chỉ đổi bước sau (VD sửa config blur không làm mất cache dịch).

## 6. Câu hỏi còn mở (sẽ chốt trong quá trình implement từng Phase, không chặn việc bắt đầu)

- Ngưỡng WER chính xác cho Phase 2 (đề xuất <15%, sẽ tinh chỉnh khi có mẫu thật).
- Công thức map `ratio` → `rate%` chính xác của `edge-tts` ở Phase 6 (cần đo thực nghiệm).
- Danh sách font tiếng Việt bundle sẵn cho Phase 5/8.

---

**Bước tiếp theo**: Phase 0 đã xong (xem `CHANGELOG.md`). Tiếp tục theo [`docs/phase-1-download.md`](./docs/phase-1-download.md).
