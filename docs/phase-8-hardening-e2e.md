# Phase 8 — Hardening, E2E Testing & Bàn giao

## Verify trước khi bắt đầu

```bash
cd backend && ./.venv/Scripts/python.exe -m pytest -v
cd frontend && npm test && npm run build
```
Toàn bộ Phase 1-7 phải đã "Definition of Done" xong trước khi vào Phase này.

## Mục tiêu

Production-ready: E2E test luồng đầy đủ, edge case, hiệu năng video dài thật, tài liệu bàn giao, security review.

## Cài thêm dependency

```
# frontend
npm install -D @playwright/test
npx playwright install --with-deps chromium
```

## Cấu trúc file cần tạo

```
frontend/
  playwright.config.ts
  e2e/
    full-flow.spec.ts          # dán link -> qua từng bước -> export (seed state qua API, không chạy pipeline thật trong test)
    error-states.spec.ts        # UI hiển thị đúng khi Job.status=FAILED với error_message

backend/tests/unit/
  test_task_error_safety_net.py   # đảm bảo Celery task KHÔNG BAO GIỜ crash silent — luôn ghi Job.FAILED
  test_filename_safety.py           # regression guard: filename không derive trực tiếp từ title chưa sanitize

backend/tests/integration/
  test_edge_cases.py                 # các case dưới đây, gom vào 1 file có thể split nếu dài
  test_performance_long_video.py      # @pytest.mark.smoke, cần video dài thật ~20-30 phút (bạn tự chuẩn bị)

TESTING.md          # checklist QA thủ công
USER_GUIDE.md         # hướng dẫn dùng cho khách hàng
DEPLOYMENT.md           # cài đặt trên máy khách
```

## Chi tiết implementation

### 1. Safety net cho Celery task — QUAN TRỌNG, làm trước tiên

Hiện tại mỗi `service.py` (Phase 1-7) tự bắt lỗi cụ thể của nó (`DownloadError`, `TranscriptionError`, `TranslationError`...) và ghi `Job.status = FAILED`. Nhưng lỗi **không lường trước** (bug, lỗi hệ thống, hết dung lượng đĩa...) có thể làm Celery task crash mà **không** ghi gì vào `Job` → Job kẹt mãi ở `RUNNING`/`PENDING`, người dùng không biết chuyện gì xảy ra ("silent fail" — vi phạm yêu cầu gốc). Thêm decorator dùng chung cho MỌI task:

```python
# app/tasks/safety.py
def job_safe_task(func):
    @functools.wraps(func)
    def wrapper(*args, job_id: int, **kwargs):
        db = SessionLocal()
        try:
            return func(*args, job_id=job_id, db=db, **kwargs)
        except Exception as e:
            logger.exception(f"Job {job_id} crashed unexpectedly")
            job = db.get(Job, job_id)
            if job and job.status not in (JobStatus.SUCCESS, JobStatus.FAILED):
                job.status = JobStatus.FAILED
                job.error_message = f"Lỗi không lường trước: {type(e).__name__}: {e}"
                job.finished_at = utcnow()
                db.commit()
            raise   # vẫn raise để Celery ghi nhận task failed trong monitoring riêng của nó
        finally:
            db.close()
    return wrapper
```
Áp decorator này cho **toàn bộ 7 task** đã viết ở Phase 1-7 (`download_episode_task`, `transcribe_episode_task`, `translate_track_task`, `blur_render_task`, `subtitle_burn_task`, `tts_task`, `export_task`) — quay lại sửa từng file trong `app/tasks/`.

### 2. Edge case cần test (`tests/integration/test_edge_cases.py`)

| Case | Cách test | Kỳ vọng |
|---|---|---|
| Link die/private | Mock toàn bộ adapter chain raise `DownloadError` | `Job.status=FAILED`, `error_message` liệt kê lỗi từng adapter (đã có từ Phase 1, viết test **regression** lại ở đây) |
| API key sai/hết quota | Mock `client.chat.completions.create` raise `openai.AuthenticationError`/`openai.RateLimitError` | Task không crash (nhờ `job_safe_task`), `Job.error_message` chứa thông báo dễ hiểu (không lộ raw traceback/API key trong message) |
| Video quá dài | Xem mục 3 "Performance test" bên dưới | Không OOM, tiến độ % vẫn cập nhật hợp lý trong suốt quá trình |
| Mất mạng giữa chừng | Mock `httpx`/`yt_dlp`/`openai` raise `ConnectionError` ở giữa 1 job | `Job.status=FAILED` rõ ràng; gọi lại `POST /jobs/{id}/retry` → job chạy lại **đúng bước đó** (không phải từ đầu toàn pipeline) — assert các `AssetFile`/`SubtitleTrack` của bước TRƯỚC đó không bị xoá/ảnh hưởng |
| Font thiếu dấu tiếng Việt | Đã né bằng cách bundle font riêng ở Phase 5 (`fontsdir`) — viết test xác nhận `subtitle_fonts_dir` luôn được truyền vào lệnh ffmpeg (regression guard, không phụ thuộc font hệ điều hành) | Lệnh ffmpeg burn luôn chứa `fontsdir=` |
| Ký tự đặc biệt trong tên file | Đã né từ Phase 1 (yt-dlp lưu theo `%(id)s.%(ext)s`, BBDown lấy file mới nhất theo mtime — KHÔNG dùng `title` làm filename ở bất kỳ đâu trong toàn bộ pipeline) | `tests/unit/test_filename_safety.py`: grep toàn bộ `app/` xác nhận không có chỗ nào dùng `episode.title`/`result.title` để build `Path(...)` trực tiếp — chỉ dùng `episode_id` (int) làm tên thư mục/file |

### 3. Performance test với video dài thật (`tests/integration/test_performance_long_video.py`, `@pytest.mark.smoke`)

- Chuẩn bị 1 video thật dài ~20-30 phút (bạn tự chuẩn bị, không có trong repo).
- Chạy tuần tự Phase 1 (nếu muốn test cả download) → 2 → ... → 7, đo thời gian từng bước bằng `time.perf_counter()`, log ra bảng.
- Theo dõi memory qua `resource.getrusage(resource.RUSAGE_SELF).ru_maxrss` (Linux/Mac) hoặc `psutil.Process().memory_info().rss` (cross-platform, thêm `psutil` vào `requirements.txt` nếu dùng) trước/sau mỗi bước — assert không có bước nào giữ toàn bộ audio/video trong RAM (`faster-whisper` stream theo segment, ffmpeg luôn subprocess riêng nên không cộng dồn vào RAM Python — chủ yếu cần kiểm tra không có chỗ nào lỡ `read()` toàn bộ file video vào memory).
- Ghi kết quả (thời gian mỗi bước, peak memory) vào `CHANGELOG.md` mục Phase 8 — đây là dữ liệu thực nghiệm, không phải con số cố định trong plan.

### 4. Frontend Playwright E2E

`frontend/playwright.config.ts`: `baseURL: "http://localhost:5173"`, `webServer` tự động chạy `npm run dev` (frontend) — **backend cần chạy sẵn thủ công** (`uvicorn` + `docker compose up redis` + Celery worker) trước khi chạy Playwright, ghi rõ trong README phần "Chạy E2E test".

`full-flow.spec.ts` — chiến lược: **seed state qua API trực tiếp** (không click từng bước pipeline thật qua UI, vì tốn phí/thời gian và logic pipeline đã test kỹ ở Phase 1-7 backend) → chỉ verify **UI hiển thị đúng trạng thái** và **điều hướng đúng**:
```typescript
test('luồng đầy đủ: tạo project -> xem trạng thái từng bước -> tới trang export', async ({ page, request }) => {
  const project = await (await request.post('/api/projects', { data: { name: 'Test' } })).json();
  const episode = await (await request.post(`/api/projects/${project.id}/episodes`, { data: { source_url: 'https://bilibili.com/video/BVxxxx' } })).json();
  // seed trực tiếp qua API test-only endpoint hoặc gọi thẳng DB fixture (xem ghi chú dưới) để giả lập
  // các Job đã SUCCESS ở bước trước, chỉ để lại bước cuối cần thao tác UI thật
  await page.goto(`/episodes/${episode.episode_id}`);
  await expect(page.getByText('Tải video')).toBeVisible();
  // ... click qua các bước, assert UI phản ánh đúng Job.status/progress_percent
});
```
> Cân nhắc thêm 1 endpoint **chỉ bật khi `Settings.environment == "test"`** (VD `POST /_test/seed-episode-state`) để Playwright dựng nhanh trạng thái trung gian mà không cần chạy lại toàn bộ pipeline thật — tránh E2E test chậm/tốn phí. Route này PHẢI chặn cứng nếu `environment != "test"` (kiểm tra bằng 1 unit test riêng đảm bảo route trả 404 ở môi trường không phải test).

`error-states.spec.ts`: seed 1 Job với `status=FAILED, error_message="..."` → assert UI hiển thị đúng message, có nút "Thử lại" gọi đúng `POST /jobs/{id}/retry`.

## `TESTING.md` — checklist QA thủ công (viết file này ở Phase 8, khung nội dung bắt buộc có)

- **Chất lượng bản dịch** (Phase 3): tiêu chí đọc — tự nhiên, đúng ngữ cảnh, giữ tone đã chọn, không dịch máy móc; cách review — đọc song song sub Trung/Việt.
- **Chất lượng giọng đọc TTS** (Phase 6): tiêu chí — phát âm rõ, không "robot hoá" ở đoạn atempo, ngữ điệu tự nhiên; cách review — nghe từng dòng có `sync_warning=True` trước tiên (dễ lỗi nhất).
- **Độ khớp Vietsub/thuyết minh với hình**: xem video hoàn chỉnh, kiểm tra không có sub/audio bị trễ/sớm rõ rệt.
- **Kiểm tra font tiếng Việt**: xem đủ dấu (ăâêôơưđ + 5 dấu thanh) trên video xuất ra ở ít nhất 2 máy khác nhau (nếu có).
- **Kiểm tra thumbnail prompt reuse**: tạo 2 tập cùng series qua UI thật, so sánh prompt bằng mắt.
- Checklist dạng bảng `[ ]` để tick tay, gắn theo từng field trên.

## `USER_GUIDE.md` — khung nội dung bắt buộc có

Hướng dẫn từng bước cho người dùng cuối (đội sản xuất nội dung, không rành kỹ thuật): dán link → chọn nguồn → theo dõi tiến độ → review/sửa bản dịch → vẽ vùng blur → chọn style sub → chọn giọng đọc → export → lấy title/description/thumbnail prompt. Kèm ảnh chụp màn hình (chụp sau khi UI hoàn thiện, không làm ở bước viết plan này) + mục "Xử lý lỗi thường gặp" (map với bảng edge case ở mục 2 trên, viết bằng ngôn ngữ người dùng cuối hiểu được, không dùng thuật ngữ kỹ thuật).

## `DEPLOYMENT.md` — khung nội dung bắt buộc có

- Yêu cầu hệ thống theo OS (Windows/macOS/Linux) — liệt kê cụ thể theo Settings đã thêm qua các Phase: Python 3.11+, Node 20+, Docker Desktop, ffmpeg+ffprobe, BBDown, font bundle, (tuỳ chọn) whisper.cpp binary+model, (tuỳ chọn) douyin-downloader/Douyin_TikTok_Download_API.
- Bảng biến môi trường cần set trong `backend/.env` (liệt kê từ TOÀN BỘ `Settings` field đã thêm qua Phase 1-7 — tổng hợp lại 1 chỗ).
- Lưu ý pháp lý (đã có trong `PLAN.md` mục cảnh báo — copy nguyên vào đây): các tool download bên thứ 3 chỉ dùng cho mục đích học tập/cá nhân, người dùng tự chịu trách nhiệm bản quyền nội dung tải về.
- Các bước cài đặt tuần tự (copy/mở rộng từ `README.md` "Cài đặt & chạy dev", nhưng viết cho **máy khách hàng** — không giả định đã có sẵn dev tools).

## Security review checklist (thực hiện thủ công, ghi kết quả vào báo cáo bàn giao)

- [ ] `grep -rn "api_key\|API_KEY" backend/app/ --include=*.py` → xác nhận không có chỗ nào log/print giá trị (chỉ log `bool(có/không)` nếu cần).
- [ ] `git log --all -p | grep -i "sk-\|api_key.*="` → xác nhận chưa từng commit key thật vào git history (nếu có → cần rotate key + cân nhắc rewrite history).
- [ ] `.env`, `data/`, `*.cookie` có trong `.gitignore` (đã có từ Phase 0 — xác nhận lại).
- [ ] File cookie (Phase 1) không bao giờ xuất hiện trong log — grep log output thật khi chạy download có cookie.
- [ ] CORS trên FastAPI (`app/main.py`) chỉ allow `localhost`/`127.0.0.1` (app chạy local, không cần mở rộng — nếu đã thêm `CORSMiddleware` ở Phase nào đó, review lại origin list).

## Lệnh verify khi xong

```bash
cd backend
./.venv/Scripts/python.exe -m pytest -v          # toàn bộ unit + integration (trừ smoke)
./.venv/Scripts/python.exe -m pytest -v -m smoke  # cần đầy đủ binary/API key/mạng

cd frontend
npm test
npx playwright test
```

## Definition of Done

- [ ] `job_safe_task` áp dụng cho toàn bộ 7 Celery task, có test xác nhận task lỗi không lường trước vẫn ghi `Job.FAILED` thay vì kẹt `RUNNING`.
- [ ] Toàn bộ edge case ở bảng mục 2 có test hoặc quy trình verify thủ công ghi lại kết quả.
- [ ] Performance test với video dài thật đã chạy, số liệu ghi vào `CHANGELOG.md`.
- [ ] Playwright E2E pass với ít nhất `full-flow.spec.ts` + `error-states.spec.ts`.
- [ ] `TESTING.md`, `USER_GUIDE.md`, `DEPLOYMENT.md` đã viết đủ nội dung thật (không còn khung sườn), đã tự thực hành theo `DEPLOYMENT.md` trên 1 máy sạch (hoặc VM) để xác nhận hướng dẫn đúng.
- [ ] Security review checklist tick đủ, không có phát hiện nào chưa xử lý.
- [ ] `CHANGELOG.md` + `docs/README.md` cập nhật — đánh dấu dự án sẵn sàng bàn giao.

## Nhật ký triển khai thực tế

_(Cập nhật liên tục trong lúc code — mỗi dòng: ngày + việc đã làm/quyết định đáng chú ý. Không dồn đến cuối Phase mới ghi. Nhớ ghi số liệu performance test video dài vào đây.)_

- (chưa có)

## Vấn đề tồn đọng / Sai khác so với plan

_(Bug chưa fix, thiếu fixture/dependency cần tự chuẩn bị, giả định chưa xác nhận (đánh dấu ⚠️ GIẢ ĐỊNH), rủi ro phát hiện thêm ngoài dự kiến.)_

- (chưa có)
