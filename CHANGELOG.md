# Changelog

## Phase 0 — Setup & Kiến trúc

- Khởi tạo repo, cấu trúc thư mục `backend/` + `frontend/`.
- Backend: FastAPI app skeleton, `/health` endpoint, SQLAlchemy models (`Project`, `Episode`, `Job`, `SubtitleTrack`, `AssetFile`, `ThumbnailTemplate`, `BlurRegion`), Alembic migration đầu tiên.
- Frontend: Vite + React + TypeScript + TailwindCSS v4, vitest + React Testing Library.
- `docker-compose.yml` cho Redis (job queue Celery ở Phase sau).
- CI: GitHub Actions chạy `pytest` (backend) + `vitest`/build (frontend) trên matrix Ubuntu/Windows.
