# Backend Dockerfile for Video Localization Service
FROM python:3.11-slim

# Install system dependencies
RUN apt-get update && apt-get install -y \
    ffmpeg \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Set working directory
WORKDIR /app

# Copy requirements and install Python dependencies
# Use Docker-specific requirements without stable-ts (avoids openai-whisper build issues)
COPY requirements-docker.txt ./requirements.txt
RUN pip install --no-cache-dir --upgrade pip
RUN pip install --no-cache-dir -r requirements.txt

# Copy application code
COPY app/ ./app/
COPY alembic/ ./alembic/
COPY alembic.ini ./
COPY pyproject.toml ./

# Create data directory for storage
RUN mkdir -p data/storage

# Expose port
EXPOSE 8123

# Default environment variables (can be overridden in docker-compose)
ENV DATABASE_URL=sqlite:///./data/video_localization.db \
    REDIS_URL=redis://redis:6379/0 \
    STT_ENGINE=faster-whisper \
    WHISPER_MODEL_SIZE=large-v3

# Run database migrations and start server
CMD alembic upgrade head && \
    uvicorn app.main:app --host 0.0.0.0 --port 8123
