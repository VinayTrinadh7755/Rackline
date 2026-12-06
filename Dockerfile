FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    EXTRACTION_PROVIDER=replay \
    DEMO_MODE=true

WORKDIR /app

COPY pyproject.toml ./
COPY rackline ./rackline
COPY data/fixtures ./data/fixtures
COPY data/cassettes ./data/cassettes
COPY docs ./docs

RUN pip install --no-cache-dir . \
    && groupadd --system rackline \
    && useradd --system --gid rackline rackline \
    && chown -R rackline:rackline /app
USER rackline
RUN python -m rackline.cli demo

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s \
  CMD python -c 'import os, urllib.request; urllib.request.urlopen("http://127.0.0.1:" + os.getenv("PORT", "8000") + "/health", timeout=3).close()'
CMD ["sh", "-c", "exec uvicorn rackline.main:app --host 0.0.0.0 --port \"${PORT:-8000}\""]
