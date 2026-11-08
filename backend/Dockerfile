FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 MODEL_CACHE_DIR=/app/.cache/models HF_HOME=/app/.cache/huggingface
WORKDIR /app
RUN apt-get update && apt-get install --no-install-recommends -y ffmpeg libsndfile1 ca-certificates \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --system choridngo && useradd --system --gid choridngo --home-dir /app choridngo
COPY backend/requirements*.txt /app/backend/
RUN python -m pip install --no-cache-dir -r backend/requirements.txt
ARG INSTALL_TRANSCRIPTION=false
RUN if [ "$INSTALL_TRANSCRIPTION" = "true" ]; then python -m pip install --no-cache-dir -r backend/requirements-transcription.txt; fi
ARG INSTALL_CLASSIFIER=false
RUN if [ "$INSTALL_CLASSIFIER" = "true" ]; then python -m pip install --no-cache-dir --index-url https://download.pytorch.org/whl/cpu 'torch>=2.6,<3' 'torchaudio>=2.6,<3' && python -m pip install --no-cache-dir -r backend/requirements-classifier.txt; fi
COPY backend/ /app/backend/
COPY sample-data/ /app/sample-data/
RUN mkdir -p /app/data/uploads /app/data/models /app/.cache && chown -R choridngo:choridngo /app/data /app/.cache
USER choridngo
EXPOSE 8000
CMD ["python", "-m", "uvicorn", "backend.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
