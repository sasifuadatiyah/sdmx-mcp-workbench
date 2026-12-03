FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=8080

WORKDIR /app

RUN groupadd --system --gid 10001 app \
    && useradd --system --uid 10001 --gid app --home-dir /app --shell /usr/sbin/nologin app

COPY requirements.txt ./
RUN pip install --no-cache-dir --upgrade pip \
    && pip install --no-cache-dir -r requirements.txt

COPY backend ./backend
COPY frontend ./frontend
COPY vendor/pins.json ./vendor/pins.json
COPY scripts/fetch_mcp_servers.py ./scripts/fetch_mcp_servers.py

# Download each pinned sdmx-mcp commit from GitHub into vendor/<mode>/.
# The build fails here if any file differs from vendor/pins.json by one byte.
RUN python scripts/fetch_mcp_servers.py

# Keep application code read-only to the unprivileged runtime user.
RUN chown -R root:root /app && chmod -R a+rX /app

USER app

EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c "import os, urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.getenv(\"PORT\", \"8080\")}/healthz', timeout=3)"

CMD ["sh", "-c", "uvicorn backend.app:app --host 0.0.0.0 --port ${PORT:-8080} --workers 1"]
