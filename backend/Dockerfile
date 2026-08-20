FROM python:3.11-slim

RUN apt-get update && apt-get install -y \
    ffmpeg \
    curl \
    unzip \
    libsndfile1 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Install PyTorch CPU (demucs dependency) — CPU-only wheel, smaller than GPU
RUN pip install --no-cache-dir \
    torch==2.4.1+cpu torchaudio==2.4.1+cpu \
    --index-url https://download.pytorch.org/whl/cpu

COPY requirements-docker.txt ./requirements.txt
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir -r requirements.txt

# Download BBDown Linux binary (yt-dlp is the fallback if this fails)
RUN BBDOWN_URL=$(curl -sf "https://api.github.com/repos/nilaoda/BBDown/releases/latest" | \
    python3 -c "import sys,json; d=json.load(sys.stdin); a=next((x for x in d.get('assets',[]) if 'linux' in x['name'].lower() and x['name'].endswith('.zip')),None); print(a['browser_download_url'] if a else '')") && \
    if [ -n "$BBDOWN_URL" ]; then \
      curl -fL "$BBDOWN_URL" -o /tmp/bbdown.zip && \
      unzip /tmp/bbdown.zip -d /tmp/bbdown_dir && \
      find /tmp/bbdown_dir -name "BBDown" -type f | head -1 | xargs -I{} mv {} /usr/local/bin/BBDown && \
      chmod +x /usr/local/bin/BBDown && \
      rm -rf /tmp/bbdown.zip /tmp/bbdown_dir && \
      echo "BBDown installed OK"; \
    else \
      echo "BBDown GitHub API unavailable, falling back to yt-dlp"; \
    fi || echo "BBDown install failed, will use yt-dlp fallback"

COPY app/ ./app/
COPY alembic/ ./alembic/
COPY alembic.ini ./
COPY pyproject.toml ./
COPY assets/ ./assets/

RUN mkdir -p data/storage data/cookies

EXPOSE 8123

ENV DATABASE_URL=sqlite:///./data/video_localization.db \
    REDIS_URL=redis://redis:6379/0 \
    STT_ENGINE=faster-whisper \
    WHISPER_MODEL_SIZE=large-v3

CMD alembic upgrade head && \
    uvicorn app.main:app --host 0.0.0.0 --port 8123
