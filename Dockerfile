FROM python:3.12-slim-bookworm

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    DEBIAN_FRONTEND=noninteractive \
    MALLOC_ARENA_MAX=2 \
    HOME=/home/user \
    PLAYWRIGHT_BROWSERS_PATH=/ms-playwright \
    ECOTEK_DATA_DIR=/app/cloud_data \
    PORT=7860

WORKDIR /app

RUN useradd -m -u 1000 user

COPY requirements-cloud.txt .
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        ca-certificates \
        git \
        fonts-dejavu-core \
        libatomic1 \
        libglib2.0-0 \
        libgomp1 \
    && pip install --no-cache-dir -r requirements-cloud.txt \
    && playwright install --with-deps --only-shell chromium \
    && chmod -R a+rX /ms-playwright \
    && rm -rf /var/lib/apt/lists/*

COPY src/ ./src/
COPY cloud/ ./cloud/
COPY cloud_app.py .

RUN mkdir -p /app/cloud_data /home/user/.cache \
    && chown -R user:user /app/cloud_data /home/user \
    && chmod -R 777 /app/cloud_data

USER user

EXPOSE 7860

HEALTHCHECK --interval=60s --timeout=10s --start-period=45s --retries=3 \
  CMD python -c "import os,sys,urllib.request; p=os.environ.get('PORT','7860'); r=urllib.request.urlopen(f'http://127.0.0.1:{p}/healthz',timeout=8); sys.exit(0 if r.status==200 else 1)"

CMD ["sh", "-c", "exec python cloud_app.py --host 0.0.0.0 --port ${PORT:-7860}"]
