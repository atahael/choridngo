# CHORIDNGO

**Turn Music Into Chords.**

Production target: **Vercel frontend + Render backend**. See [production-release.md](docs/production-release.md) for the reviewed manifests, private direct transfers, runtime, and account-dependent deployment steps.

Choridngo is a guitar-learning workspace built with Next.js, TypeScript, FastAPI, and a Python audio-analysis baseline. It processes audio you have permission to use, saves a timestamped chord timeline, and synchronizes that timeline with playback. The included original instrumental demo, **Afterglow**, works without an API key or a model download.

YouTube videos use the official IFrame Player API. Full metadata uses the optional official YouTube Data API v3 integration. The application does not extract audio from YouTube: to analyze a video, attach a corresponding authorized audio recording and adjust the synchronization offset if needed. An uploaded recording's correspondence to a video is a user assertion; automatic fingerprint verification is not implemented.

## Quick start — Windows PowerShell

Requirements: Python 3.12 or 3.13, Node.js 22, and npm. A system FFmpeg installation is recommended; the Python decoder can also use the bundled `imageio-ffmpeg` binary. Python wheels include the normal scientific dependencies. No paid service is needed for the original demo or chord analysis.

From the `choridngo` repository directory:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend/requirements-dev.txt
Copy-Item .env.example .env
cd frontend
npm ci
cd ..
powershell -ExecutionPolicy Bypass -File scripts/dev.ps1
```

Open **http://localhost:3000** and choose the original demo, or upload an audio recording with permission to process it. API documentation is available at **http://127.0.0.1:8000/docs**. Stop the launcher with Ctrl+C. Local database creation is automatic in development; uploads and the SQLite database live under `data/`, which is excluded from Git.

To run the services in separate terminals instead:

```powershell
# Terminal 1, repository root
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000

# Terminal 2, repository/frontend
npm run dev
```

The launchers pass the root `.env` file's `BACKEND_URL` to Next.js. For separate-terminal development with a custom upstream, set `BACKEND_URL` in that terminal or in `frontend/.env.local`; Next.js reads its own project directory's environment files. The default local URL needs no extra setting.

## Quick start — macOS/Linux

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r backend/requirements-dev.txt
cp .env.example .env
cd frontend && npm ci && cd ..
bash scripts/dev.sh
```

## Docker stack

With Docker Engine/Desktop and Docker Compose v2 installed:

```bash
cp .env.example .env
docker compose up --build -d
docker compose logs -f api worker frontend
```

PowerShell users can use `Copy-Item .env.example .env`. Open http://localhost:3000. Compose includes PostgreSQL, Redis, a one-shot migration service, FastAPI, an RQ worker, and Next.js. The published ports bind to loopback for local use. Audio, database, queue, and model-cache data use named volumes.

```bash
docker compose down
```

This stops the stack and preserves named volumes. See [deployment.md](docs/deployment.md) for HTTPS, credentials, production storage, backups, retention, and Vercel deployment.

## What the baseline supports

- A responsive dark homepage and studio with original playable audio, current and next chord display, a seekable timeline, chord diagrams, transposition, capo shapes, local playback speed, section loops, and manual synchronization adjustment.
- Safe YouTube URL parsing, official embedded playback, optional official metadata, and explicit handling of missing authorized audio. Metadata titles never determine whether a recording is music.
- MP3, WAV, FLAC, M4A, and OGG uploads with a permission confirmation, bounded size/duration, decoding validation, normalized mono analysis, private playback, and background progress based on processing milestones. Recordings must be at least one second long. Browser playback uses a separate stereo WAV while preserving the original upload.
- Spectral chord recognition with temporal smoothing and `N` for uncertain/silent regions; major, minor, dominant seventh, major seventh, minor seventh, sus2, and sus4 vocabulary.
- Estimated tempo, beats, and key, with uncertainty. These estimates may be wrong or unavailable.
- Optional local faster-whisper transcription with phrase/word timestamps, multilingual model support, and honest model errors. User-authorized lyric import and timing corrections provide a manual alternative.
- Private browser-workspace history, saved preferences and corrections, JSON/CSV/TXT exports, failed-job retry, and retention cleanup. Exports include saved transposition/capo and playback-offset information alongside the original detected chords. SQLite supports local use; PostgreSQL and Redis/RQ support a container deployment.

See the implementation and its tests for exact limits. This is a practical baseline, and its DSP classifier and recognition confidence are experimental. It is not a calibrated music-classification model or a validated commercial-song transcription system.

## Optional transcription and YouTube metadata

Install the optional transcription dependencies, then set a multilingual model in the repository's `.env`:

```powershell
.\.venv\Scripts\python.exe -m pip install -r backend/requirements-transcription.txt
# In .env: WHISPER_MODEL=base
```

Restart the API and worker. The first model load needs network access and downloads weights; an existing compatible model directory can be used instead. `base` provides a CPU-friendly starting point. English, French, and Arabic are supported by multilingual Whisper models, but singing, harmonies, instrumentation, and dialects can reduce accuracy. The application must not fill gaps with invented text.

For Docker, set `INSTALL_TRANSCRIPTION=true` and `WHISPER_MODEL=base`, then rebuild with `docker compose up --build -d`. Keep model downloads in persistent storage. A GPU deployment needs a compatible CUDA/CTranslate2 image and is a separate deployment task; the included image is CPU-only.

An optional pretrained music/speech classifier is also integrated. Install `backend/requirements-classifier.txt`, set `AUDIO_CLASSIFIER_MODEL=MIT/ast-finetuned-audioset-10-10-0.4593`, and restart. Docker builds can set `INSTALL_CLASSIFIER=true`. This uses local [AudioSet AST inference](https://huggingface.co/MIT/ast-finetuned-audioset-10-10-0.4593), samples up to six windows, and has a conservative speech-rejection gate. Actual local inference classified one original 30.349-second synthesized spoken fixture as speech at 0.852 support. Whisper `tiny` separately transcribed that fixture into 6 phrases and 70 timed words with 0.0 word error rate; this does **not** establish singing accuracy or broad speech-classification accuracy. Model downloads need network access and substantial disk space. The model card declares BSD-3-Clause licensing; model licensing does not grant rights to uploaded audio. See [testing.md](docs/testing.md) for the exact evaluation scope.

For metadata, enable **YouTube Data API v3** in a Google Cloud project, create a server-side API key, and put `YOUTUBE_API_KEY=...` in `.env`. Restrict the key to that API and the deployment's permitted use. Without a key, valid videos can still be embedded while metadata availability is clearly reported. Private/removed videos, embed restrictions, quotas, and network errors remain subject to YouTube's responses.

## Environment variables

[.env.example](.env.example) contains all defaults. The core app works without credentials. Important options:

| Variable | Purpose |
| --- | --- |
| `BACKEND_URL` | Private upstream for the Next.js server proxy; defaults to local FastAPI. Configure in the frontend host as a server-only variable. |
| `DATABASE_URL` | SQLAlchemy connection URL; SQLite by default, `postgresql+psycopg://...` in production. |
| `STORAGE_DIR` | Private local upload directory shared by the API and worker. |
| `JOB_MODE`, `REDIS_URL` | `local` for a single development process, `rq` for durable Redis-backed work. |
| `ALLOWED_ORIGINS` | Comma-separated allowed frontend origins; set the exact HTTPS production origin. |
| `COOKIE_SECURE` | `false` for local HTTP; `true` for production HTTPS. |
| `MAX_UPLOAD_MB`, `MAX_DURATION_SECONDS` | Default upload limits: 100 MB and 1,200 seconds. |
| `RETENTION_DAYS`, `SESSION_DAYS` | Default data/session lifetime: 30 days. Schedule the cleanup command. |
| `YOUTUBE_API_KEY` | Optional official video metadata access. |
| `WHISPER_MODEL` | Optional local transcription model name or path; empty disables automatic transcription. |
| `AUDIO_CLASSIFIER_MODEL` | Optional local music/speech model; empty keeps the experimental DSP classifier. |
| `S3_BUCKET`, `S3_ENDPOINT_URL`, `S3_REGION` | Optional private object storage. Use the standard AWS credential chain, ideally a workload role. |
| `POSTGRES_PASSWORD` | Compose database password; replace the development value before deployment. |

Never put service credentials in `NEXT_PUBLIC_*` variables, source code, or client storage. The repository excludes `.env` and private recordings.

## Verification

The current production-hardening suite passes 71 backend tests and 7 frontend unit tests. Direct upload and private playback of a 5.6 MB original recording were exercised with a Vercel-sized gateway cap. Provider manifests pass official-schema validation. [Real-recording measurements](docs/third-party-fixtures.md) are recorded separately and remain experimental; manual correction is expected.

```powershell
.\.venv\Scripts\python.exe -m pytest backend/tests -q
.\.venv\Scripts\python.exe scripts/benchmark.py
cd frontend
npm test
npm run typecheck
npm run build
cd ..
# With the application running:
.\.venv\Scripts\python.exe scripts/smoke.py --base-url http://localhost:3000 --upload
```

[testing.md](docs/testing.md) records the scope, actual results when available, and the distinction between synthetic validation and real-recording accuracy. An included CC0 synthetic benchmark is useful for regression testing; no broad real-recording recognition-accuracy claim is made.

Executed verification: **58 backend tests, 7 frontend unit tests, 6 browser integration tests, and 1 additional accessibility test passed**. TypeScript checking, the Next.js 16.4.5 production build, a fresh SQLite migration, and an actual 32-second upload through the Next.js proxy also passed. Browser checks covered playback, seeking, capo/transposition, loops, saved settings, lyric import/correction, private access, and a 390-pixel mobile viewport. The additional paused-YouTube-seek regression used a controlled IFrame API test double with real uploaded/analysed audio; it was not a live YouTube playback test.

The combined seven browser/accessibility scenarios also passed against the built standalone frontend in 24.8 seconds. Its live upload smoke passed using an isolated local API/SQLite instance. The documented Windows launcher was separately started and passed the real upload smoke through `http://localhost:3000`. These checks do not validate the Docker or production RQ/PostgreSQL runtime.

With both services running on ports 3000 and 8000 and Google Chrome installed:

```powershell
cd frontend
npm run test:e2e
```

The supplied Playwright configuration uses the installed Chrome channel. For Playwright-managed Chromium instead, run `npx playwright install chromium` and remove the `channel: "chrome"` setting in `frontend/playwright.config.ts`. CI is configured for backend/unit/build checks but was not executed remotely during this implementation.

## Repository structure

```text
choridngo/
  frontend/             Next.js UI, media clocks, diagrams, music helpers, tests
  backend/
    api/                API routes and schemas
    audio/              Safe decoding, DSP, chord pipeline, lyric parsing
    ml/                 Optional model integration
    services/           Metadata, private storage, retention
    database/           SQLAlchemy persistence
    migrations/         Alembic schema migrations
    workers/            Background job execution and RQ entry point
    tests/              API, ownership, job, and audio tests
  sample-data/          Original CC0 recording and known annotations
  scripts/              Local launcher, smoke test, benchmark
  docs/                 Architecture, testing, deployment
  docker-compose.yml
  .env.example
```

## Limitations and next steps

The system pre-analyzes uploaded files, then synchronizes results to playback. Low-latency streaming transcription, automatic video/audio fingerprint matching, licensed third-party audio acquisition, source separation, automatically named verses/choruses, reliable strumming detection, a PDF chord-sheet exporter, and account-based cross-device history are not included.

Production now includes direct transfers, queue/storage admission controls, readiness, hourly retention, and a single-volume supervised backend. Broader music evaluation, calibrated recognition, stronger chord models, and account-based recovery remain further product improvements. The default DSP classifier accepts clear polyphonic music and rejects clear silence/noise, but kept the spoken fixture uncertain with `N` throughout. Enable the optional AST classifier for the implemented high-confidence speech-rejection path; its single-fixture check is not broad validation. Singing transcription, French/Arabic acoustic accuracy, Docker runtime, live S3, and live YouTube metadata credentials were not tested. User corrections are expected for difficult recordings. Do not infer that an empty vocal transcript proves a track is instrumental.

The code is MIT licensed. Original generated sample audio and annotations are CC0; optional model weights and third-party packages retain their licenses. Consult [architecture.md](docs/architecture.md) and [deployment.md](docs/deployment.md) before operating a shared service.
