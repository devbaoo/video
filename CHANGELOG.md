# Changelog

## Phase 4 — Video Editor: hiệu ứng Blur

- `app/video/` module: `keyframe.py` (`interpolate_region` — nội suy tuyến tính x/y giữa keyframe, clamp 2 đầu, w/h cố định theo keyframe đầu), `blur_filter_builder.py` (`build_blur_filter_complex` — sinh chuỗi `ffmpeg -filter_complex` động theo số vùng blur: `split` → `crop`+`boxblur` → `overlay` với `enable='between(t,start,end)'` để blur chỉ active đúng khoảng thời gian của từng vùng), `ffmpeg_runner.py` (dùng chung Phase 4/5/6/7, parse `-progress pipe:1`), `frame_extractor.py` (lấy 1 frame JPEG tại timestamp bất kỳ, dùng cho canvas nền + verify test).
- Fix quan trọng so với pseudocode gốc trong doc: biểu thức `x`/`y` sinh bởi `_piecewise_expr` chứa dấu `,` (từ nested `if(lt(t,...),...)`) phải bọc trong dấu nháy đơn (`x='...'`) khi gán filter option, nếu không ffmpeg filtergraph parser hiểu nhầm là kết thúc filter giữa chừng (`"No option name near 'if(lt(t'"`).
- `blur_render_service.py` + `blur_tasks.py` (`JobType.BLUR_RENDER`), khi vùng blur rỗng fallback `-c copy` remux thay vì filter_complex rỗng. API: CRUD `blur_regions.py` (tự tính `start/end_time_seconds` từ min/max keyframe timestamp) + `POST .../render`, `frames.py` (`GET /episodes/{id}/frame?timestamp=`).
- Đo độ mờ bằng Laplacian variance thủ công (Pillow + numpy, không cần scipy/OpenCV) — dùng cho cả integration test lẫn verify thủ công sau này.
- 13 unit/integration test mới (nội suy, filter builder — có test so khớp chuỗi expression tuyệt đối, progress parsing, render `testsrc` thật đo Laplacian variance). Full backend suite: `69 passed, 5 deselected`.
- **Frontend**: `fabric@^7.4.0` canvas vẽ/kéo/resize rectangle (`BlurCanvas.tsx`), `Timeline.tsx` (scrub + thêm/xoá keyframe), `useBlurRegions.ts` hook quản lý state region cục bộ + save/render qua API, `BlurEditor.tsx` (component tự thêm, gom UI thành khối hoàn chỉnh, wire vào `ProjectDetailPage` dưới `SubtitleSection`). 12 test files, 48 passed, `npm run build` sạch.
- Bug fix phát hiện khi test render thật qua Celery worker thật: `app/core/celery_app.py` thiếu `app.tasks.translate_tasks` và `app.tasks.blur_tasks` trong `include=[...]` — worker thật không đăng ký các task này (job dispatch qua queue thật sẽ lỗi "unregistered task"), dù test backend vẫn pass vì gọi thẳng hàm task. Bug có từ Phase 3, chỉ lộ ra khi chạy qua worker thật lần đầu ở Phase này.
- ✅ Verify thật qua API + Celery worker thật + ffmpeg thật, dùng video Bilibili thật 313s (không phải clip tổng hợp) với 2 vùng blur overlap (5 keyframe tổng): render mất **~134s**, output không lệch duration/audio-video sync. Laplacian variance (so cùng bounding-box, cùng timestamp giữa gốc và đã render) xác nhận blur đúng vùng, đúng khoảng thời gian active, tắt đúng ngoài khoảng active — chưa cần chuyển chiến lược segment+concat. Chưa test UI qua browser thật (không có browser tool trong môi trường này) — chỉ verify qua Vitest/Testing Library + build + luồng API/worker/ffmpeg thật.

### Rework UI/UX Blur editor (2026-08-14) — sau phản hồi thực tế người dùng, style CapCut

- Người dùng test bản "Done" và báo 4 vấn đề thật: preview không hiển thị full khung hình, kéo/thả lag/delay, layout khó dùng, khung blur không phải blur thật (chỉ tô màu). Root-cause từng lỗi đọc chi tiết ở `docs/phase-4-blur-editor.md` mục "Rework UI/UX Blur editor".
- **Backend**: `GET /episodes/{id}/video` (mới) — stream MP4 thật, tự implement HTTP Range/206 thủ công (Starlette `FileResponse` pin 0.38.6 không tự hỗ trợ Range — xác nhận qua test thật). 4 test mới, full suite `73 passed, 5 deselected`.
- **Frontend**: `BlurCanvas.tsx` viết lại hoàn toàn — dùng `<video>` thật (không còn fetch JPEG per-tick) + tách coordinate space "video-native" (lưu DB/API, không đổi) vs "display" (responsive qua `ResizeObserver`, không hardcode 960x540 nữa) qua `coordinateScale.ts` (`toDisplayBox`/`toNativeBox`). `BlurPreviewOverlay.tsx` (mới) — CSS `backdrop-filter: blur()` cho preview blur sống động khi kéo (xấp xỉ hình ảnh, không pixel-identical với `boxblur` ffmpeg — có ghi chú rõ trong code). `BlurEditor.tsx` layout 2 cột kiểu CapCut (trái: region list/nút, phải: video+timeline). `Timeline.tsx` giữ nguyên phần scrub, seek giờ hoàn toàn cục bộ (không network) nhờ `<video>` thật.
- Thêm shadcn `Separator` (qua CLI, đúng quy ước). Test: `coordinateScale.test.ts`, `BlurPreviewOverlay.test.tsx`, `Timeline.test.tsx` (mới), `BlurCanvas.test.tsx` (viết lại). Tổng `15 test files, 60 passed`, `npm run build` sạch.
- UI/UX checklist pass thủ công (contrast/keyboard/ARIA/touch-target/responsive) — fix nút Play/Pause đạt touch target 44×44px. Yêu cầu gốc "dùng skill UI trên GitHub" (`ui-ux-pro-max-skill`) không chạy được thật (là CLI tool cần cài riêng, không phải file hướng dẫn) — áp dụng thủ công checklist ưu tiên mà skill đó mô tả thay thế, cần người dùng xác nhận cách xử lý này (xem "Vấn đề tồn đọng" trong phase doc).
- Chưa test UI qua browser thật (không có browser tool trong môi trường này) — người dùng cần tự click-through, xem checklist cụ thể trong phase doc.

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
