FROM python:3.12-slim-bookworm

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    DEBIAN_FRONTEND=noninteractive \
    PLAYWRIGHT_BROWSERS_PATH=/ms-playwright \
    ECOTEK_DATA_DIR=/app/cloud_data \
    PORT=7860

WORKDIR /app

COPY requirements-cloud.txt .
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        ca-certificates \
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

RUN mkdir -p /app/cloud_data && chmod -R 777 /app/cloud_data

EXPOSE 7860

CMD ["sh", "-c", "python cloud_app.py --host 0.0.0.0 --port ${PORT:-7860}"]
