# Changelog

## Phase 3 — Dịch SRT (Trung → Việt) qua LLM API

- `app/translation/` module: `openrouter_client.py` (khởi tạo `openai.OpenAI` client trỏ `base_url` OpenRouter), `prompt_templates.py` (`TONE_DESCRIPTIONS` cho 4 tone: neutral/romance/comedy/action), `translator.py` (`SrtTranslator` — dịch theo batch có context window, structured JSON output, retry khi LLM trả sai số dòng/JSON hỏng, raise `TranslationError` sau khi hết `translation_max_retries`).
- Cache dịch theo content-hash (`TranslationCache`, khoá `sha256(text|tone|model|target_language)`) — gọi lại `translate_subtitle_track` với cùng tham số không tốn thêm API call (idempotent).
- `translate_service.translate_subtitle_track()`: đọc `SubtitleTrack` nguồn (zh) → dịch từng dòng qua `SrtTranslator` → giữ nguyên 100% index/timestamp, chỉ thay text → ghi `SubtitleTrack(language=vi, source=translated)` mới, không sửa track nguồn. Celery task `translate_tasks.py` chạy tách khỏi `JOB_TYPE_TASKS` dict dùng chung (task cần thêm tham số `tone/model/target_language` ngoài `episode_id, job_id`).
- API: `POST /subtitles/{track_id}/translate` (tạo Job, enqueue Celery), `GET /subtitles/{track_id}/lines`, `PATCH /subtitles/{track_id}/lines/{index}` (sửa tay 1 dòng đã dịch, không gọi lại LLM).
- 20 unit test mới (translator snapshot, retry/malformed-JSON, cache idempotency, SRT round-trip giữ nguyên timestamp, API list/patch) + smoke test thật (`-m smoke`, skip nếu thiếu `OPENROUTER_API_KEY`). Full suite: `50 passed, 5 deselected`.
- **Frontend**: `api/translations.ts` (`translateTrack`, `listSubtitleLines`, `updateSubtitleLine`), shadcn `select` component (dùng `radix-ui` unified package có sẵn, không thêm dependency mới). `ProjectDetailPage` — mỗi track zh có nút "Translate to Vietnamese" (chọn tone + nhập model, theo dõi qua `JobProgress` tái dùng, giữ nguyên nút khi job fail để dịch lại — dựa vào cache nên không tốn thêm phí); track `source=translated` hiển thị bảng dòng phụ đề sửa được tại chỗ (inline edit, lưu qua PATCH khi blur). 3 test mới, tổng 32 test frontend pass, `npm run build` sạch.
- Backend thêm dependency `openai` (SDK, dùng với `base_url` OpenRouter) + migration `TranslationCache`.
- `get_openrouter_client()` giờ tự detect chuẩn API theo prefix của `OPENROUTER_API_KEY`: key `sk-ant-...` (Anthropic thật) → gọi qua chuẩn Anthropic Messages API (`app/translation/anthropic_adapter.py`, adapter giả shape response của OpenAI SDK nên không phải sửa `translator.py`); key khác → giữ nguyên chuẩn OpenAI-compatible Chat Completions như cũ. Mục tiêu: người dùng chỉ cần paste `base_url` + `api_key` bất kỳ provider nào, không cần chọn "flavor" thủ công. Thêm dependency `anthropic`.
- Anthropic client giờ gửi kèm `default_headers={"User-Agent": "curl/8.7.1"}` — gateway nội bộ thật của user (Cloudflare) chặn `403` do bot-fight rule chặn User-Agent mặc định của SDK, không phải lỗi format request; fix bằng header này (khớp config đã xác nhận hoạt động từ 1 tool khác gọi cùng gateway). `anthropic_adapter.py` cũng sửa để lọc đúng `TextBlock` thay vì giả định `content[0]` luôn là text (model extended-thinking như `claude-sonnet-4-6` trả `ThinkingBlock` trước).
- ✅ Smoke test dịch thật **đã verify PASS** qua gateway nội bộ thật của user (model `claude-sonnet-4-6`): 2 dòng dịch đọc tự nhiên, đúng nghĩa. Full suite: `56 passed, 5 deselected`. Chưa test UI qua browser thật (không có browser tool trong môi trường này) — chỉ verify qua Vitest/Testing Library + build.

## Phase 2 — Speech-to-Text (Trung → SRT)

- STT engine `faster-whisper` (qua `stable-ts`) với auto device detection (`ctranslate2.get_cuda_device_count()`), fallback tự động sang CPU khi transcribe lỗi CUDA lần đầu; fallback binary `whisper.cpp` sẵn sàng qua `Settings.stt_engine` (chưa exercise thực tế trên máy dev, xem "Vấn đề tồn đọng" trong `docs/phase-2-stt.md`).
- `transcribe_service.py`: extract audio (ffmpeg) → transcribe → validate `.srt` sinh ra (parse lại bằng `srt`, raise nếu overlap/lỗi format) → lưu `SubtitleTrack(source=ASR)`. `import_subtitle()` validate + lưu `.srt` có sẵn (`source=IMPORT`), không qua Job/Celery.
- API: `POST /episodes/{id}/subtitles/transcribe` (tạo Job, enqueue Celery), `POST /episodes/{id}/subtitles/import` (multipart, validate ngay), `GET /episodes/{id}/subtitles` (trả kèm `lines` đã parse sẵn từ `.srt`, không chỉ `file_path` thô).
- 5 unit test transcribe service (mock Transcriber, luồng fallback GPU→CPU, luồng import hợp lệ/không hợp lệ) + test device detection + test srt validity + smoke test thật (`-m smoke`, skip nếu thiếu fixture audio mẫu — người dùng cần tự chuẩn bị `backend/tests/fixtures/stt_sample.wav` + `stt_sample_reference.txt`).
- **Frontend**: `api/subtitles.ts` (`transcribeEpisode`, `importSubtitle` multipart, `listSubtitles`). `ProjectDetailPage` — mỗi episode `status === 'ready'` hiển thị section Subtitles: nút Transcribe (theo dõi qua `JobProgress` tái dùng), retry khi transcribe fail, form import `.srt`, bảng liệt kê dòng phụ đề (index/timestamp/text). 8 test mới cho `ProjectDetailPage`, tổng 29 test frontend pass, `npm run build` sạch.
- Backend `requirements.txt` thêm `python-multipart` (bắt buộc cho `UploadFile` của FastAPI).
- ⚠️ Smoke test WER chưa verify được trên máy dev hiện tại — thiếu fixture audio mẫu tiếng Trung thật (chi tiết: `docs/phase-2-stt.md` mục "Vấn đề tồn đọng").

## Phase 1 — Module Download video

- Downloader adapter pattern (`VideoDownloader` ABC) với fallback chain theo platform: Bilibili (BBDown → yt-dlp), Douyin (yt-dlp → douyin-downloader → douyin-tiktok-api).
- `download_service.download_episode()` orchestrator không raise, luôn trả `DownloadOutcome` có cấu trúc; ffprobe xác thực metadata thật sau khi tải xong (không tin metadata adapter báo).
- Celery task `download_episode_task`, API `POST /projects`, `POST /projects/{id}/episodes`, `GET /episodes/{id}`, `GET /jobs/{id}`, `POST /jobs/{id}/retry`, `WS /ws/jobs/{id}` (progress poll DB mỗi 1s).
- Cookie handling (`app/core/cookies.py`) chỉ log boolean tồn tại file, không log nội dung.
- 19 unit test (url_utils, factory, service fallback, runner progress parsing, media_probe) + smoke test thật (`-m smoke`, không chạy mặc định) cho Bilibili (yt-dlp, BBDown) và Douyin (yt-dlp).
- Verify thật qua API + Celery worker + Redis: full flow tạo episode → download thật → progress WebSocket → success, và trường hợp tất cả adapter fail → `error_message` rõ ràng.
- ⚠️ Douyin smoke test chưa verify được đầy đủ trong môi trường dev hiện tại — yt-dlp yêu cầu cookie thật do Douyin anti-bot (chi tiết: `docs/phase-1-download.md` mục "Vấn đề tồn đọng").
- **Frontend**: `ProjectsPage` (list + tạo project), `ProjectDetailPage` (list episode, tạo episode từ URL, trạng thái job theo từng episode), component tái dùng `JobProgress` (theo dõi job qua `WS /ws/jobs/{id}`, dùng lại ở mọi Phase sau có Celery job). UI dựng trên shadcn/ui (`new-york`, base `neutral`) + Tailwind v4, 1 màu accent indigo. Data fetching qua `@tanstack/react-query`. 21 test (8 file) pass, `npm run build` sạch.
- Backend bổ sung phục vụ FE: `GET /projects`, `GET /projects/{id}/episodes`, `EpisodeRead.jobs`, CORS cho `http://localhost:5173`.
- Quy ước frontend dùng chung cho mọi Phase: `docs/frontend-conventions.md` (mới) — từ Phase 1 trở đi, 1 Phase chỉ Done khi có cả BE lẫn FE pass thật.

## Phase 0 — Setup & Kiến trúc

- Khởi tạo repo, cấu trúc thư mục `backend/` + `frontend/`.
- Backend: FastAPI app skeleton, `/health` endpoint, SQLAlchemy models (`Project`, `Episode`, `Job`, `SubtitleTrack`, `AssetFile`, `ThumbnailTemplate`, `BlurRegion`), Alembic migration đầu tiên.
- Frontend: Vite + React + TypeScript + TailwindCSS v4, vitest + React Testing Library.
- `docker-compose.yml` cho Redis (job queue Celery ở Phase sau).
- CI: GitHub Actions chạy `pytest` (backend) + `vitest`/build (frontend) trên matrix Ubuntu/Windows.
