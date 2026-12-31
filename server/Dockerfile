# syntax=docker/dockerfile:1

FROM node:22-alpine AS webui-builder

WORKDIR /build/webui
COPY webui/package.json webui/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY webui/ ./
RUN npm run build


FROM python:3.12-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY pyproject.toml config.example.json floriserver.py ./
COPY app/ ./app/
COPY tools/ ./tools/
COPY --from=webui-builder /build/app/static/webui ./app/static/webui

RUN mkdir -p /app/Tables /app/data

EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD ["python", "-c", "import sys, urllib.request; sys.path.insert(0, '/app'); from app.core.config import get_settings; s = get_settings(); host = '127.0.0.1' if s.host in ('0.0.0.0', '::', '') else s.host; urllib.request.urlopen(f'http://{host}:{s.port}/admin/api/v1/health', timeout=3)"]

CMD ["python", "floriserver.py"]
