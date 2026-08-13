# Video Localization App

Công cụ nội bộ chạy local: tải video từ Douyin/Bilibili → speech-to-text → dịch Trung-Việt → blur → burn Vietsub → thuyết minh TTS đồng bộ → xuất video + content/thumbnail prompt.

Xem [`PLAN.md`](./PLAN.md) để biết kế hoạch triển khai theo từng Phase.

## Kiến trúc

- **Backend**: Python 3.11+, FastAPI, Celery + Redis (job queue), SQLite + SQLAlchemy/Alembic.
- **Frontend**: React + TypeScript, Vite, TailwindCSS.
- **Redis**: chạy qua Docker (`docker-compose.yml`).

## Yêu cầu môi trường

- Python 3.11+
- Node.js 20+
- Docker Desktop (chạy Redis)
- ffmpeg (từ Phase 2 trở đi)

## Cài đặt & chạy dev

### 1. Redis (Docker)

```bash
docker compose up -d
```

### 2. Backend

```bash
cd backend
python -m venv .venv
./.venv/Scripts/activate   # Windows PowerShell: .venv\Scripts\Activate.ps1
pip install -r requirements.txt
alembic upgrade head
uvicorn app.main:app --reload
```

Kiểm tra: `GET http://127.0.0.1:8000/health` → `{"status": "ok"}`.

> **Lưu ý mạng công ty**: nếu `pip install` báo lỗi `CERTIFICATE_VERIFY_FAILED` (do proxy SSL-inspection chặn giữa), thêm cờ:
> `pip install --trusted-host pypi.org --trusted-host files.pythonhosted.org -r requirements.txt`

### 3. Frontend

```bash
cd frontend
npm install
npm run dev
```

## Chạy test

```bash
# Backend
cd backend && python -m pytest -v

# Frontend
cd frontend && npm test
```

Test đánh dấu `@pytest.mark.smoke` gọi service ngoài thật (tốn phí/cần mạng), không chạy mặc định:

```bash
python -m pytest -v -m smoke
```

## Trạng thái dự án

Đang triển khai theo `PLAN.md`. Xem [`CHANGELOG.md`](./CHANGELOG.md) để biết tiến độ từng Phase.
