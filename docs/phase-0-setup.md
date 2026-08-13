# Phase 0 — Setup & Kiến trúc (✅ Done)

Recap ngắn cho session mới: đây là bản đồ codebase hiện có sau Phase 0, để không cần đọc lại toàn bộ lịch sử conversation.

## Cây thư mục hiện có

```
backend/
  app/
    main.py                  # FastAPI app instance, include_router(health_router)
    core/
      config.py               # Settings (pydantic-settings), get_settings() cached
      db.py                    # SQLAlchemy engine/SessionLocal/get_db()
      celery_app.py            # Celery app, broker/backend = settings.redis_url
    models/
      base.py                  # Base (DeclarativeBase), TimestampMixin (created_at/updated_at)
      enums.py                 # SourcePlatform, EpisodeStatus, JobType, JobStatus,
                                #   SubtitleLanguage, SubtitleSource, AssetType
      project.py, episode.py, job.py, subtitle_track.py,
      asset_file.py, thumbnail_template.py, blur_region.py
    api/
      health.py                # GET /health -> {"status": "ok"}
  alembic/
    env.py                     # đã trỏ target_metadata = Base.metadata,
                                #   đọc sqlalchemy.url từ get_settings().database_url
                                #   (ưu tiên env var DATABASE_URL nếu set — dùng cho test)
    versions/cf4d42df2498_initial_schema.py   # tạo 7 bảng
  tests/
    unit/test_health.py
    integration/test_migrations.py            # chạy `alembic upgrade head` qua subprocess
                                                #   với DATABASE_URL=sqlite tạm, assert đủ bảng
  requirements.txt
  pyproject.toml               # [tool.pytest.ini_options]: pythonpath=["."],
                                #   testpaths=["tests"], marker "smoke" bị exclude mặc định
                                #   (addopts = "-m 'not smoke'")
  .venv/                       # đã tạo, Python 3.11.9, deps đã cài (gitignored)

frontend/
  src/
    App.tsx                    # placeholder "Video Localization App"
    App.test.tsx                # vitest + RTL, render + assert heading
    main.tsx
    index.css                   # @import "tailwindcss"; (Tailwind v4, không cần postcss.config)
    test/setup.ts                # import '@testing-library/jest-dom/vitest'
  vite.config.ts               # defineConfig từ 'vitest/config', plugins: [react(), tailwindcss()],
                                #   test: { environment: 'jsdom', globals: true, setupFiles: [...] }
  package.json                 # scripts: dev, build, test (= vitest run), preview, lint (oxlint)

docker-compose.yml             # 1 service "redis" (redis:7-alpine), port 6379, healthcheck
.github/workflows/ci.yml       # 2 job: backend-tests (pytest), frontend-tests (vitest + build)
                                #   matrix os: [ubuntu-latest, windows-latest]
PLAN.md                        # tech stack, data model, quyết định kiến trúc (mục 0-3 vẫn là nguồn
                                #   tham chiếu chính; phần chi tiết Phase đã chuyển sang docs/)
README.md, CHANGELOG.md
```

## Data model đã có (7 bảng, xem field đầy đủ trong `backend/app/models/*.py`)

`Project` · `Episode` (FK project) · `Job` (FK episode) · `SubtitleTrack` (FK episode) · `AssetFile` (FK episode) · `ThumbnailTemplate` (FK project) · `BlurRegion` (FK episode).

Mỗi bước pipeline (download/transcribe/translate/blur_render/subtitle_burn/tts/export) = 1 `Job` row gắn với `Episode`, cho phép re-run riêng lẻ (`JobType` enum đã định nghĩa đủ 7 giá trị).

## Quy ước đã thiết lập, PHẢI theo tiếp ở các Phase sau

- **Models mới**: thêm file trong `app/models/`, export trong `app/models/__init__.py` (bắt buộc — Alembic autogenerate và mọi nơi import `app.models` để đăng ký metadata đều dựa vào đây).
- **Migration mới**: `cd backend && ./.venv/Scripts/python.exe -m alembic revision --autogenerate -m "<mô tả>"` rồi review file sinh ra trước khi `alembic upgrade head`.
- **Enum mới/giá trị mới**: thêm vào `app/models/enums.py`, kế thừa `str, enum.Enum`.
- **Test integration gọi service ngoài thật** (API dịch, TTS, download thật...): đánh dấu `@pytest.mark.smoke`.
- **Settings mới**: thêm field vào `Settings` trong `app/core/config.py`, có default hợp lý, đọc qua `.env` (không hardcode secret).
- **API router mới**: tạo file trong `app/api/`, include vào `app/main.py` qua `app.include_router(...)`.
- **Cài package Python mới**: thêm vào `backend/requirements.txt`, cài bằng
  `./.venv/Scripts/python.exe -m pip install --trusted-host pypi.org --trusted-host files.pythonhosted.org -r requirements.txt`
  (máy dev có thể sau proxy SSL-inspection công ty — xem `README.md`).

## Verify môi trường trước khi bắt đầu Phase 1 (chạy lại nếu là máy/session mới)

```bash
# Backend
cd backend
./.venv/Scripts/python.exe -m pytest -v          # phải thấy 2 passed
./.venv/Scripts/python.exe -m alembic upgrade head

# Frontend
cd frontend
npm test                                          # phải thấy 1 passed
npm run build                                     # phải build sạch

# Redis
docker compose up -d                              # từ thư mục gốc repo
docker exec video-localization-redis redis-cli ping   # phải trả PONG
```

Nếu venv/`node_modules` chưa có (máy mới hoàn toàn): `python -m venv backend/.venv` rồi cài lại `requirements.txt`; `cd frontend && npm install`.

## Nhật ký triển khai thực tế

- 2026-08-13: Máy dev chưa có Python thật (chỉ có Microsoft Store alias) → cài Python 3.11.9 qua `winget install Python.Python.3.11`. Docker Desktop cài sẵn nhưng daemon chưa chạy → phải tự mở app (`Start-Process "Docker Desktop.exe"`) rồi chờ daemon sẵn sàng trước khi `docker compose up`.
- 2026-08-13: Tailwind cài được là v4 (không phải v3 như lúc viết `PLAN.md` giả định ngầm) → dùng plugin `@tailwindcss/vite` + `@import "tailwindcss";` trong CSS, KHÔNG cần `postcss.config`/`tailwind.config.js` kiểu v3. Đã cập nhật đúng trong `vite.config.ts` thực tế.
- 2026-08-13: Toàn bộ 53 file Phase 0 đã commit (`ea32eec`), backend `pytest` 2/2 pass, frontend `vitest` 1/1 pass + build sạch, Redis container healthy.

## Vấn đề tồn đọng / Sai khác so với plan

- Máy dev nằm sau proxy SSL-inspection công ty (cert self-signed) → `pip install` mặc định bị `CERTIFICATE_VERIFY_FAILED`. Workaround: thêm `--trusted-host pypi.org --trusted-host files.pythonhosted.org` cho mọi lệnh `pip install` (đã ghi vào `README.md` và `docs/phase-0-setup.md` mục quy ước). npm không bị ảnh hưởng bởi proxy này.
- CI workflow (`.github/workflows/ci.yml`) đã viết nhưng **chưa từng chạy thật trên GitHub** — repo mới chỉ có commit local, chưa push lên remote. Cần push + kiểm tra CI thật chạy pass trước khi coi CI là "đã verify" (hiện tại chỉ mới verify các lệnh tương đương chạy local).
