# Phase 1 — Module Download video

## Verify trước khi bắt đầu

```bash
cd backend && ./.venv/Scripts/python.exe -m pytest -v   # phải thấy PASS hết (Phase 0)
```

## Mục tiêu

Dán link Douyin/Bilibili → tải video chất lượng cao nhất, tự động fallback qua nhiều tool khi 1 tool lỗi, tiến độ % hiển thị real-time, không silent fail.

## Cài thêm dependency

Thêm vào `backend/requirements.txt`:
```
yt-dlp==2026.7.4   # ⚠️ khác plan gốc (2024.10.7) — bản đó đã cũ ~2 năm tính đến khi code Phase này,
                    # yt-dlp cần update thường xuyên để bắt kịp thay đổi site Bilibili/Douyin nên dùng
                    # bản mới nhất tại thời điểm cài (kiểm tra qua `pip index versions yt-dlp`)
httpx==0.27.2   # đã có sẵn từ Phase 0, giữ nguyên
```
Cài: `./.venv/Scripts/python.exe -m pip install --trusted-host pypi.org --trusted-host files.pythonhosted.org -r requirements.txt`

Binary/tool ngoài cần cài thủ công trên máy dev (ghi rõ trong `DEPLOYMENT.md` ở Phase 8, nhưng cần có sẵn để chạy smoke test ở Phase này):
- **BBDown** (.NET CLI) — tải từ [nilaoda/BBDown releases](https://github.com/nilaoda/BBDown/releases), thêm vào PATH hoặc set `Settings.bbdown_path`.
- **ffmpeg + ffprobe** — cần từ Phase này trở đi để đọc metadata video sau khi tải (không phụ thuộc info adapter trả về, vì mỗi tool trả metadata khác nhau/không đầy đủ). Cài qua `winget install Gyan.FFmpeg` (Windows) hoặc theo OS tương ứng, thêm vào PATH.
- `douyin-downloader` (jiji262) và `Douyin_TikTok_Download_API` (Evil0ctal) — **API/CLI thực tế của 2 tool bên thứ 3 này chưa được xác nhận chi tiết trong plan** (repo có thể đã đổi kể từ khi viết plan). Trước khi code 2 adapter này, **phải tự clone repo và đọc README thực tế** để xác nhận cách gọi (CLI args hay HTTP endpoint) — khung interface bên dưới vẫn đúng, chỉ phần *implementation bên trong 2 adapter đó* cần điều chỉnh theo thực tế.

## Cấu trúc file cần tạo

```
backend/app/
  core/
    storage.py          # path helpers: get_episode_dir(episode_id) -> Path
    cookies.py           # get_cookie_path(platform) -> Path | None
    media_probe.py        # probe_video_metadata(path) -> VideoMetadata (dùng ffprobe qua subprocess)
  downloaders/
    __init__.py
    base.py               # VideoDownloader ABC, DownloadResult, DownloadError
    url_utils.py           # detect_platform(url), InvalidUrlError
    runner.py               # run_with_progress() — subprocess helper parse % từ stdout
    ytdlp_adapter.py         # dùng yt_dlp Python API (progress_hooks), KHÔNG subprocess
    bbdown_adapter.py         # subprocess gọi BBDown CLI
    douyin_downloader_adapter.py    # xem lưu ý ở trên
    douyin_tiktok_api_adapter.py     # xem lưu ý ở trên
    factory.py                        # DownloaderFactory.get_chain(platform)
  services/
    __init__.py
    download_service.py                # orchestrate fallback chain, ghi DB
  tasks/
    __init__.py
    download_tasks.py                    # Celery task wrap download_service
  api/
    projects.py                           # POST /projects
    episodes.py                            # POST /projects/{id}/episodes, GET /episodes/{id}
    jobs.py                                  # GET /jobs/{id}, POST /jobs/{id}/retry
    websocket.py                              # WS /ws/jobs/{id}
  schemas/
    __init__.py
    project.py, episode.py, job.py             # Pydantic request/response models

backend/tests/unit/
  test_url_utils.py
  test_download_factory.py
  test_download_service_fallback.py
  test_media_probe.py            # mock subprocess, parse sample ffprobe JSON output
  test_runner_progress_parsing.py

backend/tests/integration/
  test_download_smoke.py         # @pytest.mark.smoke — tải thật
```

## Chi tiết implementation

### 1. `app/core/storage.py`

```python
def get_episode_dir(episode_id: int) -> Path:
    d = Path(get_settings().storage_dir) / str(episode_id)
    d.mkdir(parents=True, exist_ok=True)
    return d
```
Thêm vào `Settings` (`app/core/config.py`): `storage_dir: str = "./data/storage"`, `cookies_dir: str = "./data/cookies"`, `bbdown_path: str | None = None`, `douyin_downloader_script_path: str | None = None`, `douyin_tiktok_api_base_url: str = "http://localhost:8001"`, `min_download_resolution_height: int = 720`.

### 2. `app/core/cookies.py`

```python
def get_cookie_path(platform: SourcePlatform) -> Path | None:
    p = Path(get_settings().cookies_dir) / f"{platform.value}.txt"
    return p if p.exists() else None
```
**Không bao giờ log nội dung file cookie.** Chỉ log `"cookie file found: {bool}"`.

### 3. `app/downloaders/base.py`

```python
@dataclass
class DownloadResult:
    file_path: Path
    title: str
    adapter_name: str
    # duration/width/height để None ở đây — service layer sẽ điền bằng ffprobe (media_probe.py)
    # sau khi download xong, không tin tưởng info do từng adapter tự trả (không đồng nhất)

class DownloadError(Exception):
    def __init__(self, adapter_name: str, message: str):
        self.adapter_name = adapter_name
        self.message = message
        super().__init__(f"[{adapter_name}] {message}")

ProgressCallback = Callable[[float], None]

class VideoDownloader(ABC):
    name: ClassVar[str]

    @abstractmethod
    def download(self, url: str, dest_dir: Path, on_progress: ProgressCallback | None = None) -> DownloadResult: ...
```

### 4. `app/downloaders/url_utils.py`

```python
BILIBILI_PATTERNS = [r"bilibili\.com/video/", r"^https?://b23\.tv/"]
DOUYIN_PATTERNS = [r"douyin\.com/video/", r"^https?://v\.douyin\.com/"]

class InvalidUrlError(ValueError): ...

def detect_platform(url: str) -> SourcePlatform:
    # match theo regex trên (case-insensitive); không match cái nào -> raise InvalidUrlError(url)
```

### 5. `app/downloaders/runner.py` — dùng cho BBDown (và tool CLI khác nếu có)

```python
def run_with_progress(
    cmd: list[str],
    progress_pattern: re.Pattern,
    on_progress: ProgressCallback | None,
    cwd: Path | None = None,
) -> tuple[int, str]:
    """Chạy subprocess, đọc stdout theo dòng, match progress_pattern (group 1 = số %),
    gọi on_progress(float). Trả về (returncode, full_output_last_4000_chars)."""
```
Regex ví dụ cho BBDown (xác nhận lại format thật khi cài — BBDown in ra dạng `... XX.X%...` khi tải): `re.compile(r"(\d{1,3}(?:\.\d+)?)%")` — lấy nhóm số cuối cùng tìm thấy trên mỗi dòng là an toàn nhất khi chưa chắc format chính xác.

### 6. `app/downloaders/ytdlp_adapter.py` — dùng Python API của `yt_dlp`, KHÔNG subprocess

```python
class YtDlpAdapter(VideoDownloader):
    name = "yt-dlp"

    def download(self, url, dest_dir, on_progress=None):
        def hook(d):
            if on_progress and d.get("status") == "downloading" and d.get("total_bytes"):
                on_progress(d["downloaded_bytes"] / d["total_bytes"] * 100)

        opts = {
            "outtmpl": str(dest_dir / "%(id)s.%(ext)s"),
            "format": "bestvideo+bestaudio/best",
            "merge_output_format": "mp4",
            "progress_hooks": [hook],
            "quiet": True,
            "no_warnings": True,
            "noplaylist": True,
        }
        cookie_path = get_cookie_path(detect_platform(url))
        if cookie_path:
            opts["cookiefile"] = str(cookie_path)

        try:
            with yt_dlp.YoutubeDL(opts) as ydl:
                info = ydl.extract_info(url, download=True)
                filepath = Path(ydl.prepare_filename(info))
        except yt_dlp.utils.DownloadError as e:
            raise DownloadError(self.name, str(e)) from e

        return DownloadResult(file_path=filepath, title=info.get("title", filepath.stem), adapter_name=self.name)
```

### 7. `app/downloaders/bbdown_adapter.py`

```python
BBDOWN_PROGRESS_RE = re.compile(r"(\d{1,3}(?:\.\d+)?)%")

class BBDownAdapter(VideoDownloader):
    name = "BBDown"

    def download(self, url, dest_dir, on_progress=None):
        binary = get_settings().bbdown_path or "BBDown"
        cmd = [
            binary, url,
            "-q", "8K 超高清, 1080P 高码率, HDR",
            "-e", "hevc,av1,avc",
            "--work-dir", str(dest_dir),
        ]
        try:
            returncode, output = run_with_progress(cmd, BBDOWN_PROGRESS_RE, on_progress, cwd=dest_dir)
        except FileNotFoundError as e:
            raise DownloadError(self.name, f"binary not found on PATH: {e}") from e

        if returncode != 0:
            raise DownloadError(self.name, output[-2000:])

        video_files = sorted(dest_dir.glob("*.mp4"), key=lambda p: p.stat().st_mtime, reverse=True)
        if not video_files:
            raise DownloadError(self.name, "no .mp4 output found after run")

        return DownloadResult(file_path=video_files[0], title=video_files[0].stem, adapter_name=self.name)
```

### 8. `app/downloaders/douyin_downloader_adapter.py` & `douyin_tiktok_api_adapter.py`

Viết interface giống các adapter trên (`class DouyinDownloaderAdapter(VideoDownloader): name = "douyin-downloader"` và `class DouyinTikTokApiAdapter(VideoDownloader): name = "douyin-tiktok-api"`).

**Đã clone thực tế 2 repo (2026-08-13) và xác nhận API thật, khác chi tiết so với mô tả mơ hồ ban đầu của plan:**

**`jiji262/douyin-downloader`** — là CLI Python script (`run.py`), KHÔNG phải HTTP service theo mặc định (có `--serve` mode nhưng không dùng ở đây cho đơn giản). Cách gọi xác nhận từ `cli/main.py`:
```
python run.py -u <url> -p <dest_dir>
```
- `-u/--url` (append) — URL cần tải, `-p/--path` — thư mục lưu.
- Output progress dùng `rich` progress bar (redraw qua ANSI escape code trong terminal), **không phải dòng text `"XX%"` đơn giản** như BBDown → không dùng `runner.run_with_progress` được (regex sẽ không match reliably qua ANSI control sequences). Quyết định: chạy đồng bộ bằng `subprocess.run` (không progress callback, giữ đúng lựa chọn "chạy đồng bộ không progress" mà plan đã cho phép), sau khi xong `glob(dest_dir, "**/*.mp4", recursive=True)` lấy file mới nhất theo mtime (tool tự tạo subfolder `AuthorName/post/...` bên trong `dest_dir`).
- Cần biến `Settings.douyin_downloader_script_path` trỏ tới `run.py` của repo đã clone riêng (không phải submodule trong repo này). Gọi bằng `sys.executable` — ⚠️ GIẢ ĐỊNH: yêu cầu interpreter Python hiện tại (venv của app này) đã cài đủ dependency của `douyin-downloader` (`requirements.txt` riêng của repo đó), **hoặc** user set `douyin_downloader_script_path` trỏ vào 1 wrapper/venv riêng — cần xác nhận với người dùng khi họ thực sự cấu hình adapter này (bản thân adapter này đứng thứ 2 trong fallback chain Douyin, không bắt buộc phải hoạt động ngay để Phase 1 hoàn thành, chỉ cần code đúng interface + test mock).

**`Evil0ctal/Douyin_TikTok_Download_API`** — xác nhận là HTTP microservice FastAPI thật, route thật (đọc trực tiếp `app/api/router.py` + `app/main.py` của repo):
- Base path: `app.include_router(api_router, prefix="/api")` → mọi endpoint có prefix `/api`.
- Endpoint dùng: `GET {base_url}/api/hybrid/video_data?url=<url>&minimal=true`.
- Response JSON: `{"code": 200, "router": "...", "data": {...}}` (Pydantic `ResponseModel`).
- `data.type` = `"video"` | `"image"`, `data.platform`, `data.video_id`, `data.video_data.nwm_video_url_HQ` (direct URL video không watermark, chất lượng cao — dùng field này để tải).
- Adapter: gọi `httpx.Client(base_url=...).get("/api/hybrid/video_data", params={"url": url, "minimal": "true"})`, parse `data.video_data.nwm_video_url_HQ`, raise `DownloadError` nếu thiếu field hoặc `data.type != "video"`, rồi tự `httpx.stream("GET", video_url)` ghi ra `dest_dir / f"{data['video_id']}.mp4"`, gọi `on_progress` theo `bytes đã tải / Content-Length` (nếu server không trả `Content-Length` thì bỏ qua progress, không lỗi).

Cả 2 đều raise `DownloadError(self.name, ...)` khi lỗi (network, parse response, tool không có sẵn) — không được để exception khác (`KeyError`, `httpx.HTTPError` thô, `subprocess.CalledProcessError`...) lọt ra ngoài `download()`, luôn bọc lại thành `DownloadError`.

### 9. `app/downloaders/factory.py`

```python
class DownloaderFactory:
    _CHAINS: dict[SourcePlatform, list[type[VideoDownloader]]] = {
        SourcePlatform.BILIBILI: [BBDownAdapter, YtDlpAdapter],
        SourcePlatform.DOUYIN: [YtDlpAdapter, DouyinDownloaderAdapter, DouyinTikTokApiAdapter],
    }

    @classmethod
    def get_chain(cls, platform: SourcePlatform) -> list[VideoDownloader]:
        return [adapter_cls() for adapter_cls in cls._CHAINS[platform]]
```

### 10. `app/core/media_probe.py`

```python
@dataclass
class VideoMetadata:
    duration_seconds: float
    width: int
    height: int
    video_codec: str

def probe_video_metadata(path: Path) -> VideoMetadata:
    # subprocess: ffprobe -v quiet -print_format json -show_format -show_streams <path>
    # parse JSON, lấy stream đầu tiên có codec_type == "video"
    # raise RuntimeError nếu ffprobe lỗi/không tìm thấy binary
```

### 11. `app/services/download_service.py` — orchestrator, KHÔNG raise, trả kết quả có cấu trúc

```python
@dataclass
class DownloadOutcome:
    success: bool
    result: DownloadResult | None
    metadata: VideoMetadata | None
    errors: list[str]   # 1 message mỗi adapter đã thử

def download_episode(episode_id: int, job_id: int, db: Session, progress_publisher=None) -> DownloadOutcome:
    episode = db.get(Episode, episode_id)
    job = db.get(Job, job_id)
    job.status = JobStatus.RUNNING
    job.started_at = utcnow()
    db.commit()

    dest_dir = get_episode_dir(episode_id)
    chain = DownloaderFactory.get_chain(episode.source_platform)
    errors: list[str] = []

    def on_progress(percent: float):
        job.progress_percent = percent
        db.commit()
        if progress_publisher:
            progress_publisher(job_id, percent, "running")

    for adapter in chain:
        try:
            result = adapter.download(episode.source_url, dest_dir, on_progress=on_progress)
            metadata = probe_video_metadata(result.file_path)

            db.add(AssetFile(
                episode_id=episode_id, asset_type=AssetType.RAW_VIDEO,
                file_path=str(result.file_path),
                metadata_json={
                    "duration_seconds": metadata.duration_seconds, "width": metadata.width,
                    "height": metadata.height, "codec": metadata.video_codec,
                    "adapter_used": adapter.name, "title": result.title,
                },
            ))
            episode.status = EpisodeStatus.READY
            job.status = JobStatus.SUCCESS
            job.progress_percent = 100.0
            job.finished_at = utcnow()
            db.commit()
            logger.info(f"Episode {episode_id} downloaded via adapter={adapter.name}")
            return DownloadOutcome(True, result, metadata, errors)
        except DownloadError as e:
            logger.warning(f"Episode {episode_id}: adapter {adapter.name} failed: {e.message}")
            errors.append(f"{adapter.name}: {e.message}")
            continue

    episode.status = EpisodeStatus.FAILED
    job.status = JobStatus.FAILED
    job.error_message = "; ".join(errors)
    job.finished_at = utcnow()
    db.commit()
    return DownloadOutcome(False, None, None, errors)
```

> Quyết định thiết kế: `download_episode` **không raise**, trả `DownloadOutcome` — để Celery task và test không cần try/except phức tạp, và để lỗi "tất cả adapter fail" luôn được ghi rõ vào `Job.error_message` (yêu cầu "không silent fail" từ đề bài gốc).

### 12. `app/tasks/download_tasks.py`

```python
@celery_app.task(bind=True, max_retries=0)  # retry là qua API /jobs/{id}/retry của người dùng, không auto-retry ở Celery
def download_episode_task(self, episode_id: int, job_id: int):
    db = SessionLocal()
    try:
        download_episode(episode_id, job_id, db)
    finally:
        db.close()
```

### 13. API endpoints (Pydantic schemas trong `app/schemas/`)

```
POST /projects                     {name: str, series_name?: str} -> {id, name, series_name}
POST /projects/{id}/episodes       {source_url: str, episode_number?: int}
                                    -> validate url (400 InvalidUrlError nếu sai), tạo Episode(status=PENDING),
                                       tạo Job(job_type=DOWNLOAD, status=PENDING), enqueue Celery task,
                                       trả {episode_id, job_id}
GET  /episodes/{id}                -> episode + list asset_files
GET  /jobs/{id}                    -> {id, job_type, status, progress_percent, error_message}
POST /jobs/{id}/retry              -> 409 nếu job.status != FAILED; ngược lại reset job (status=PENDING,
                                       progress_percent=0, error_message=None), enqueue lại task tương ứng job_type
WS   /ws/jobs/{id}                 -> loop: query Job mỗi 1s (asyncio.sleep(1)), gửi JSON
                                       {status, progress_percent, error_message}, đóng kết nối khi status
                                       thuộc {SUCCESS, FAILED}. (MVP dùng DB polling thay vì Redis pub/sub —
                                       đơn giản hơn, đủ "real-time" cho job chạy hàng chục giây-vài phút;
                                       cân nhắc đổi sang Redis pub/sub ở Phase sau nếu polling gây tải DB.)
GET  /projects                     -> list[ProjectRead], order theo id
                                       (bổ sung sau khi có FE — cần thiết cho ProjectsPage list)
GET  /projects/{id}/episodes       -> list[EpisodeRead] (404 nếu project không tồn tại)
                                       (bổ sung sau khi có FE — cần thiết cho ProjectDetailPage list)
```
`EpisodeRead` mở rộng thêm field `jobs: list[JobRead]` (serialize `Episode.jobs` relationship có sẵn, không thêm
cột DB) — để FE biết trạng thái job download của episode kể cả sau khi reload trang, không chỉ dựa vào
`job_id` trả về lúc tạo episode trong session hiện tại.

## Frontend

> Xem [`docs/frontend-conventions.md`](./frontend-conventions.md) trước — quy ước UI/API-client/testing dùng
> chung cho mọi Phase. Mục này chỉ mô tả phần riêng của Phase 1.

### Cấu trúc file

```
frontend/src/
  api/
    client.ts          # apiFetch<T>(), API_BASE_URL/WS_BASE_URL
    projects.ts         # Project, listProjects(), createProject()
    episodes.ts          # Episode/Job/AssetFile types, listEpisodes(projectId), createEpisode(projectId, payload)
    jobs.ts                # retryJob(jobId)
  components/
    JobProgress.tsx       # component tái dùng dùng chung mọi Phase — xem frontend-conventions.md mục 4
  pages/
    ProjectsPage.tsx        # list project + form tạo project mới
    ProjectDetailPage.tsx     # list episode + form paste URL tạo episode + trạng thái từng episode
  test/
    renderWithProviders.tsx    # helper QueryClientProvider dùng chung
  App.tsx / main.tsx              # điều hướng state-based ProjectsPage <-> ProjectDetailPage, QueryClientProvider
```

### Hành vi chính

- `ProjectsPage`: `useQuery` gọi `listProjects()`; form tên + series_name gọi `createProject()` qua
  `useMutation`, invalidate `['projects']` khi thành công; click 1 hàng trong bảng → `onSelectProject(id)`.
- `ProjectDetailPage`: `useQuery` gọi `listEpisodes(projectId)`, `refetchInterval` (hàm) = 2000ms khi còn
  episode có job `pending`/`running`/`retrying`, `false` khi không còn (tránh poll vô hạn); form dán URL gọi
  `createEpisode()`; mỗi episode lấy job có `id` lớn nhất từ `episode.jobs` làm "job hiện tại" —
  `pending`/`running`/`retrying` → render `<JobProgress jobId={...} onTerminal={...} />` (khi terminal thì
  invalidate query episodes để lấy `asset_files` mới); `failed` → hiện `error_message` + nút "Retry" gọi
  `retryJob()`; ngoài ra (`ready`) → liệt kê `asset_files`.
- `JobProgress`: xem `docs/frontend-conventions.md` mục 4 — định nghĩa/hành vi dùng chung, Phase 1 là nơi
  component này được tạo lần đầu.

## Test cần viết

**`tests/unit/test_url_utils.py`**
- `detect_platform` trả đúng `SourcePlatform.BILIBILI` / `DOUYIN` cho URL hợp lệ (test nhiều dạng: `bilibili.com/video/BV...`, `b23.tv/...`, `douyin.com/video/...`, `v.douyin.com/...`).
- URL không khớp pattern nào → raise `InvalidUrlError`.

**`tests/unit/test_download_factory.py`**
- `DownloaderFactory.get_chain(SourcePlatform.BILIBILI)` trả đúng thứ tự `[BBDownAdapter, YtDlpAdapter]` (assert `type(chain[0])`, `type(chain[1])`).
- Tương tự cho `DOUYIN` → 3 adapter đúng thứ tự.

**`tests/unit/test_download_service_fallback.py`** (dùng `pytest-mock`, `monkeypatch` `DownloaderFactory.get_chain` để trả về list mock adapter)
- Case 1: adapter[0] raise `DownloadError`, adapter[1] raise `DownloadError`, adapter[2] thành công → assert cả 3 `.download()` được gọi đúng 1 lần theo thứ tự (dùng `mock.call_args_list` hoặc gắn side_effect list), `DownloadOutcome.success is True`, `Job.status == SUCCESS`, `AssetFile` được tạo với `metadata_json["adapter_used"] == adapter[2].name`.
- Case 2: cả 3 adapter đều raise → `DownloadOutcome.success is False`, `Job.status == FAILED`, `Job.error_message` chứa cả 3 message lỗi (không silent fail).
- Case 3: adapter[0] thành công ngay → adapter[1], adapter[2] **không được gọi** (assert `mock.call_count == 0`).

**`tests/unit/test_runner_progress_parsing.py`**
- Chạy `run_with_progress` với 1 script Python tạm (tạo bằng `tmp_path`, in ra vài dòng `"12.5%"`, `"58.0%"`, `"100.0%"` rồi `sys.exit(0)`) → assert `on_progress` được gọi với đúng thứ tự giá trị `[12.5, 58.0, 100.0]`.
- Case exit code != 0 → assert `returncode != 0` trả về đúng, output chứa nội dung stderr/stdout đã in.

**`tests/unit/test_media_probe.py`**
- Mock `subprocess.run`/`Popen` trả JSON mẫu giống output thật của `ffprobe -show_format -show_streams` (tự soạn 1 JSON fixture) → assert `probe_video_metadata` parse đúng `duration_seconds`, `width`, `height`, `video_codec`.

**`tests/integration/test_download_smoke.py`** (đánh dấu `@pytest.mark.smoke`)
- Test riêng cho từng adapter với 1 URL công khai thật (Bilibili qua `BBDownAdapter`, Douyin qua `YtDlpAdapter`) → assert file tồn tại, `probe_video_metadata(...).height >= settings.min_download_resolution_height`.
- `pytest.skip(...)` nếu binary tương ứng không có trên máy (dùng `shutil.which("BBDown") is None` để skip có lý do rõ ràng thay vì fail).
- **Lưu ý**: verify đúng nghĩa "thứ tự fallback" với network thật rất khó làm deterministic (không ép được adapter đầu fail một cách tin cậy) — coverage chính cho logic fallback nằm ở `test_download_service_fallback.py` (mock). Smoke test ở đây chỉ xác nhận từng adapter *hoạt động độc lập* với dịch vụ thật.

**`backend/tests/unit/test_projects_api.py`, `test_episodes_api.py`** (dùng fixture `client` mới trong `conftest.py`)
- `GET /projects` rỗng → `[]`; có data → list đúng thứ tự `id`.
- `GET /projects/{id}/episodes` rỗng/có data đúng; project không tồn tại → 404.

**Frontend (`frontend/src/**/*.test.ts(x)`)**
- `api/client.test.ts`, `api/projects.test.ts`, `api/episodes.test.ts`, `api/jobs.test.ts` — mock `fetch`, assert đúng URL/method/body, `ApiError` khi response lỗi.
- `components/JobProgress.test.tsx` — mock `WebSocket`: mở đúng URL, render progress/status/error từ message, gọi `onTerminal` khi status terminal, đóng socket khi unmount.
- `pages/ProjectsPage.test.tsx` — render list, submit form tạo project, hiển thị lỗi khi API fail.
- `pages/ProjectDetailPage.test.tsx` — render `JobProgress` cho job đang chạy (mock component), nút Retry cho job failed, danh sách asset_files cho job success, submit form tạo episode.
- `App.test.tsx` — render `ProjectsPage` mặc định.

## Lệnh verify khi xong

```bash
cd backend
./.venv/Scripts/python.exe -m pytest -v                 # toàn bộ unit test phải pass
./.venv/Scripts/python.exe -m pytest -v -m smoke         # chạy riêng, cần BBDown/ffmpeg cài sẵn + mạng
./.venv/Scripts/python.exe -m alembic revision --autogenerate -m "no-op check"  # phải báo "no changes detected" (models Phase 1 không thêm bảng mới)
cd frontend
npm test -- --run       # toàn bộ vitest FE phải pass
npm run build             # build production, TypeScript strict phải sạch
```
Test WebSocket thủ công: chạy `uvicorn app.main:app --reload`, tạo project+episode qua `curl -X POST`, dùng `wscat -c ws://127.0.0.1:8000/ws/jobs/{job_id}` (hoặc script Python `websockets` client) quan sát `progress_percent` tăng dần tới 100 hoặc `status: failed`.

Verify thủ công UI end-to-end: `docker compose up -d redis`, start `uvicorn app.main:app`, start Celery worker (`--pool=solo` trên Windows), `cd frontend && npm run dev` → mở `http://localhost:5173` → tạo project → vào detail → dán URL → thấy tiến độ % tăng dần real-time qua `JobProgress` → thấy kết quả asset file hoặc lỗi rõ ràng + nút Retry hoạt động.

## Definition of Done

- [x] 5 file unit test trên pass (`pytest -v`, không có `-m smoke`) — thực tế 8 file/19 test, xem log ở "Nhật ký".
- [x] Smoke test chạy thật với ít nhất 1 video Bilibili công khai, file tải về đúng định dạng/resolution.
- [ ] Smoke test chạy thật với 1 video Douyin công khai — **KHÔNG đạt được, xem "Vấn đề tồn đọng"** (giới hạn hệ thống của Douyin anti-bot, không phải lỗi code).
- [x] `Job.error_message` luôn có nội dung rõ ràng khi tất cả adapter fail (verify bằng cách tạm sửa URL Bilibili thành domain sai để test thủ công qua API thật).
- [x] Cookie file (nếu có) không xuất hiện trong bất kỳ log nào (`grep -ri cookie` trên log output khi chạy download thật).
- [x] Backend: `GET /projects`, `GET /projects/{id}/episodes`, CORS, `EpisodeRead.jobs` — test pass thật (26 passed).
- [x] Frontend: `npm test -- --run` pass thật (21 tests / 8 files), `npm run build` sạch (TypeScript strict, production bundle).
- [x] Verify E2E qua HTTP/WS thật (không phải browser click-through — không có browser automation tool trong session này, xem "Nhật ký" 2026-08-13): CORS preflight + response headers đúng origin `http://localhost:5173`, tạo project/episode qua API thật, theo dõi job qua WS tới trạng thái `failed` với `error_message` rõ ràng, `POST /jobs/{id}/retry` chuyển job về `pending`→`running` đúng thiết kế, `GET /projects/{id}/episodes` trả đúng field `jobs` mà `ProjectDetailPage` cần.
- [x] `CHANGELOG.md` cập nhật mục Phase 1 (BE + FE), `docs/README.md` tick trạng thái.

## Nhật ký triển khai thực tế

_(Cập nhật liên tục trong lúc code — mỗi dòng: ngày + việc đã làm/quyết định đáng chú ý. Không dồn đến cuối Phase mới ghi.)_

- **2026-08-13** — Cập nhật `yt-dlp` pin từ `2024.10.7` (plan gốc, ~2 năm cũ) lên `2026.7.4` (bản mới nhất lúc code) vì yt-dlp cần theo sát thay đổi phía site thường xuyên; cài thành công, verify `yt_dlp.version.__version__ == "2026.07.04"`.
- **2026-08-13** — Clone thật `douyin-downloader` và `Douyin_TikTok_Download_API` về đọc source (không suy đoán API) để viết `douyin_downloader_adapter.py` và `douyin_tiktok_api_adapter.py` cho đúng CLI args / HTTP contract thật. Chi tiết ghi trong mục 8 của doc này.
- **2026-08-13** — `douyin-downloader`'s CLI in tiến độ qua thư viện `rich` (ANSI redraw, không phải plain text `%` theo dòng) nên `DouyinDownloaderAdapter` không dùng chung `run_with_progress` — chạy đồng bộ, không có progress callback (chỉ có final success/fail), có ghi chú trong code.
- **2026-08-13** — Viết xong toàn bộ `core/`, `downloaders/`, `services/`, `tasks/`, `schemas/`, `api/` theo cấu trúc plan; wire 4 router mới vào `main.py`.
- **2026-08-13** — Viết 8 file test (`conftest.py` + 5 unit + 1 smoke), chạy `pytest tests/unit -v`: **19 passed**. Chạy `pytest` mặc định (không `-m smoke`): **20 passed, 3 deselected** (bao gồm `test_migrations.py` cũ của Phase 0).
- **2026-08-13** — Chạy `alembic revision --autogenerate -m "phase1 noop check"`: file sinh ra có `upgrade()`/`downgrade()` rỗng (chỉ `pass`) → xác nhận không có model/bảng mới ở Phase 1, đã xoá file migration tạm này sau khi verify.
- **2026-08-13** — Tìm URL Bilibili thật ổn định cho smoke test: thử `BV1GJ411x7h7` (chết — "may be deleted or geo-restricted"), cuối cùng chốt `https://www.bilibili.com/video/BV1uv411q7Mv` (video "MC", ~313s), verify bằng `yt-dlp --simulate`.
- **2026-08-13** — Chạy thật `pytest tests/integration/test_download_smoke.py -m smoke`: `test_ytdlp_adapter_downloads_bilibili_video` **PASSED** (tải thật ~94s, ffprobe xác nhận height=1080 ≥ 720). `test_bbdown_adapter_downloads_bilibili_video` **SKIPPED** (BBDown binary không có trên máy dev — đúng theo thiết kế `pytest.skip`). `test_ytdlp_adapter_downloads_douyin_video` **SKIPPED** (Douyin yêu cầu cookie thật, xem "Vấn đề tồn đọng").
- **2026-08-13** — Phát hiện bug thật khi chạy manual end-to-end qua API: `Celery(...)` trong `celery_app.py` không import `app.tasks.download_tasks` nên worker khởi động với `[tasks]` rỗng → task `download_episode_task` không bao giờ được đăng ký, job sẽ treo mãi ở `PENDING`. Sửa bằng cách thêm `include=["app.tasks.download_tasks"]` vào constructor `Celery(...)`. Verify lại: worker log hiện `[tasks] . app.tasks.download_tasks.download_episode_task`.
- **2026-08-13** — Chạy `docker compose up -d redis`, start uvicorn + celery worker (`--pool=solo`, cần thiết trên Windows vì pool mặc định `prefork` dùng `fork()` không có trên Windows), test full flow qua API thật: `POST /projects` → `POST /projects/1/episodes` (URL Bilibili thật) → poll `GET /jobs/1` mỗi 10s thấy `progress_percent` tăng dần 12% → 100%, `status` chuyển `running` → `success`. `GET /episodes/1` trả về `status: ready`, `asset_files` có 1 file `raw_video` tại `data/storage/1/BV1uv411q7Mv.mp4` với metadata ffprobe thật (`height: 1080, codec: hevc, duration: 313.39s`).
- **2026-08-13** — Test WebSocket thật: `websockets` client Python connect `ws://127.0.0.1:8123/ws/jobs/1` (job đã success), nhận đúng 1 message `{"status":"success","progress_percent":100.0,"error_message":null}` rồi socket đóng — đúng thiết kế "đóng khi status terminal".
- **2026-08-13** — Test `Job.error_message` khi tất cả adapter fail: tạo episode với `BV1000000000` (không tồn tại) qua API thật. Kết quả `job.error_message` = `"BBDown: binary not found on PATH: ...; yt-dlp: ERROR: 1000000000: An extractor error has occurred. (caused by KeyError('bvid')); ..."` — có nội dung rõ ràng từ cả 2 adapter, `episode.status` chuyển `failed` đúng thiết kế.
- **2026-08-13** — `grep -i cookie` trên log uvicorn + celery worker sau toàn bộ smoke/manual test: chỉ có đúng 1 dòng `cookie file found: False` — không có nội dung cookie thật bị leak, đúng yêu cầu bảo mật.
- **2026-08-13** — Người dùng yêu cầu bổ sung FE cho Phase 1 (plan gốc thiếu hoàn toàn phần frontend dù mục tiêu yêu cầu "tiến độ % hiển thị real-time") + áp dụng chính sách BE+FE mới cho mọi Phase kể từ đây. Backend bổ sung: `GET /projects`, `GET /projects/{id}/episodes`, `EpisodeRead.jobs`, CORS (`app/core/config.py` thêm `cors_allowed_origins`, `app/main.py` thêm `CORSMiddleware`), fixture `client` trong `conftest.py`. Chạy `pytest -v`: **26 passed** (thêm `test_projects_api.py`, `test_episodes_api.py`).
- **2026-08-13** — Quyết định UI design system qua `AskUserQuestion` với người dùng: **shadcn/ui + Tailwind v4** (style `new-york`, base color `neutral`) + hướng visual **"Neutral/minimal SaaS dashboard"** với 1 màu accent indigo (`--primary`/`--ring` trong `index.css`). Ghi thành quy tắc dùng chung tại `docs/frontend-conventions.md`, áp dụng từ Phase 1 trở đi.
- **2026-08-13** — Cài `shadcn` CLI (pin v3.8.5) + Tailwind v4, thêm component `button`, `input`, `label`, `card`, `table`, `badge`, `alert`, `skeleton`, `progress` qua `npx shadcn add`. Cài `@tanstack/react-query@5.101.4`. Viết `api/client.ts`, `api/projects.ts`, `api/episodes.ts`, `api/jobs.ts` + test (mock `fetch`).
- **2026-08-13** — Viết `components/JobProgress.tsx` (component tái dùng — nhận `jobId`, mở `WS /ws/jobs/{id}`, hiển thị `Progress`+`Badge`, gọi `onTerminal` khi status terminal) + `JobProgress.test.tsx` (mock `WebSocket`). Lần chạy đầu 2/5 test fail vì state update từ `socket.onmessage` gọi ngoài `act()` không kịp flush trước assertion — sửa bằng cách bọc `act(() => { socket.emit(...) })`. Sau fix: pass hết.
- **2026-08-13** — Viết `pages/ProjectsPage.tsx`, `pages/ProjectDetailPage.tsx` + test, `test/renderWithProviders.tsx`, wire lại `App.tsx`/`main.tsx`/`App.test.tsx`. Phát hiện 2 lỗi nhỏ khi viết test/build: (1) `useMutation({mutationFn: bareApiFn})` — TanStack Query v5 gọi hàm với thêm 1 tham số context, phải assert `spy.mock.calls[0][0]` thay vì `toHaveBeenCalledWith`; (2) TypeScript strict báo `TS18048 possibly undefined` cho `query.data` dù đã qua nhánh loading/error trong ternary — sửa bằng `(query.data ?? []).map(...)`. Cả 2 đã ghi vào `docs/frontend-conventions.md` mục 6/7 để không lặp lại ở Phase sau.
- **2026-08-13** — Chạy `npm test -- --run`: **21 passed (8 test files)**. Chạy `npm run build`: production build sạch, không lỗi TypeScript (276.44 kB JS / 33.56 kB CSS gzip).
- **2026-08-13** — Verify E2E: `docker compose up -d redis` (đã chạy sẵn), `alembic upgrade head` (no-op, không có bảng mới), start `uvicorn` (`GET /health` → `{"status":"ok"}`), start Celery worker `--pool=solo` (log xác nhận `Connected to redis://localhost:6379/0`, `celery@... ready`, task `download_episode_task` đã đăng ký), start Vite dev server (đã có sẵn 1 instance chạy ở port 5173 từ trước, dùng lại; dọn instance dư ở 5174). **Không có browser automation tool trong session này** — thay vào đó verify bằng cách gọi trực tiếp đúng HTTP/WS request mà FE thực hiện: (1) `OPTIONS /projects` với `Origin: http://localhost:5173` → CORS preflight trả `access-control-allow-origin: http://localhost:5173` đúng; (2) `POST /projects` (có `Origin` header) → tạo thành công, response cũng có CORS header; (3) `GET /projects` → list đúng; (4) `POST /projects/2/episodes` với URL Bilibili không tồn tại (test case fail theo plan) → `{episode_id: 3, job_id: 3}`; (5) connect `WS /ws/jobs/3` bằng script Python `websockets` → nhận đúng 1 message `{"status":"failed","progress_percent":0.0,"error_message":"BBDown: binary not found on PATH...; yt-dlp: ERROR: ... 404 Not Found..."}` — đúng format `JobProgress` component cần; (6) `POST /jobs/3/retry` → job chuyển `pending`→`running` đúng thiết kế; (7) `GET /projects/2/episodes` → xác nhận field `jobs` trong response khớp chính xác kiểu `Episode`/`Job` mà `ProjectDetailPage.tsx`/`latestJobOf()` tiêu thụ (`{id, project_id, ..., status: "failed", jobs: [{id: 3, status: "failed", ...}]}`).

## Vấn đề tồn đọng / Sai khác so với plan

_(Bug chưa fix, thiếu fixture/dependency cần tự chuẩn bị, giả định chưa xác nhận (đánh dấu ⚠️ GIẢ ĐỊNH), rủi ro phát hiện thêm ngoài dự kiến, đề xuất cho Phase sau.)_

- **⚠️ CHƯA ĐẠT DoD — Douyin smoke test cần cookie thật, không tự động hoá được trong session này.** Đọc trực tiếp source code `yt-dlp` (`extractor/tiktok.py`, class `DouyinIE._real_extract`, dòng ~1475-1488): mọi request tới `https://www.douyin.com/aweme/v1/web/aweme/detail/` từ môi trường/IP hiện tại đều trả JSON rỗng, extractor raise `"Fresh cookies (not necessarily logged in) are needed"` — đây là hành vi anti-bot có tính hệ thống (cần cookie `s_v_web_id` sinh ra bởi JS challenge của Douyin), **không phải do chọn sai video ID**. Đã thử 2 URL khác nhau (`douyin.com/video/7372484719365098803` và 1 short-link `v.douyin.com` tự đoán — short-link không hợp lệ/hết hạn) đều không giúp ích vì nguyên nhân là hệ thống, không phải URL. **Cần người dùng cung cấp** file cookie thật (`data/cookies/douyin.txt`, format Netscape, xem `app/core/cookies.py`) xuất từ trình duyệt đã đăng nhập/đã pass challenge, rồi set biến môi trường `TEST_DOUYIN_URL` trỏ tới 1 video công khai để chạy lại `pytest tests/integration/test_download_smoke.py::test_ytdlp_adapter_downloads_douyin_video -m smoke` và xác nhận. Cho tới lúc đó, test này sẽ luôn `SKIPPED` (đã code `pytest.skip` với lý do rõ ràng thay vì fail cứng, vì đây là giới hạn ngoại cảnh chứ không phải lỗi code) — **cần người dùng xác nhận cách xử lý**: (a) chấp nhận Phase 1 done với mục Douyin smoke chưa verify được và bổ sung cookie sau, hay (b) cung cấp cookie ngay để verify đầy đủ trước khi coi Phase 1 hoàn tất.
- BBDown binary không cài trên máy dev hiện tại (`shutil.which("BBDown") is None`) → `test_bbdown_adapter_downloads_bilibili_video` luôn `SKIPPED` trên máy này. Không phải bug — đúng theo thiết kế `pytest.skip` của plan gốc. Máy khác có cài BBDown sẽ tự chạy test này.
- Bug đã sửa trong Phase này (không phải tồn đọng, ghi lại để tránh tái diễn): `celery_app.py` thiếu `include=["app.tasks.download_tasks"]` khiến worker không đăng ký task — nếu sau này thêm task mới trong `app/tasks/` mà không thấy chạy, kiểm tra `[tasks]` list khi worker khởi động trước.
- **Đề xuất cho Phase sau**: WebSocket hiện poll DB mỗi 1s (MVP, đã ghi trong plan) — nếu về sau có nhiều job đồng thời, cân nhắc chuyển sang Redis pub/sub để giảm tải DB. Không làm ở Phase 1 vì ngoài phạm vi.
- **2026-08-13** — Người dùng xác nhận: chấp nhận đóng Phase 1 với tồn đọng Douyin smoke test ở trên, sẽ bổ sung cookie thật (`data/cookies/douyin.txt`) để verify lại sau, không chặn tiến độ các Phase kế tiếp.
- **⚠️ GIẢ ĐỊNH — Verify E2E frontend không qua browser thật**: session này không có browser automation tool khả dụng, nên bước "verify thủ công UI" trong Definition of Done được thay bằng gọi trực tiếp đúng HTTP/WS request mà FE thực hiện (xem "Nhật ký" 2026-08-13, mục Verify E2E) — xác nhận khớp 100% giữa response BE thật và kiểu dữ liệu/behavior FE code kỳ vọng (CORS header, JSON shape, WS message format, trạng thái job qua retry). Đây không phải click-through UI thật trên trình duyệt. Nếu người dùng muốn xác nhận thêm bằng mắt qua UI thật, cần tự mở `http://localhost:5173` kiểm tra hoặc yêu cầu verify lại ở session có browser tool.
