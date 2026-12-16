FROM node:24-bookworm-slim AS ui
WORKDIR /ui
COPY frontend/package*.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ .
ENV NEXT_TELEMETRY_DISABLED=1 STATIC_EXPORT=1 NEXT_PUBLIC_API_URL=/api
RUN npm run build

FROM python:3.11-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 WHISPER_MODEL_SIZE=/srv/tiny
WORKDIR /srv
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg libgomp1 libgl1 libglib2.0-0 curl ca-certificates && rm -rf /var/lib/apt/lists/* && useradd -m ledger
COPY backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
RUN mkdir tiny && for f in config.json tokenizer.json vocabulary.txt model.bin; do curl --retry 3 -fsSL "https://huggingface.co/Systran/faster-whisper-tiny/resolve/main/$f" -o "tiny/$f" || exit 1; done
COPY backend/app app
COPY backend/alembic alembic
COPY backend/alembic.ini .
COPY --from=ui /ui/out static
USER ledger
CMD ["sh","-c","alembic upgrade head && exec uvicorn app.hosted:app --host 0.0.0.0 --port ${PORT:-8000}"]
