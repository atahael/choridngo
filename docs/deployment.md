# Deployment guide

## Supported topology

Use a Next.js frontend, an always-on FastAPI container, one or more RQ workers, PostgreSQL, Redis, and private persistent storage. Container/VM hosts are appropriate for the Python service and worker. Long-running decoding and transcription do not belong in Vercel serverless request handlers.

The repository supplies a CPU-only Docker image. A starting development allocation is 2 CPU cores and 4 GB RAM for API/worker plus database and Redis overhead. For longer recordings or transcription, start with a dedicated worker with 4 CPU cores and 8 GB RAM, measure real peak memory and processing time, then scale. Model size, clip length, and concurrency strongly affect these numbers; they are planning estimates rather than measured capacity guarantees.

## Container deployment

1. Install Docker Engine/Desktop and Compose v2 on a host with persistent storage. Do not use an ephemeral-only filesystem for the database or recordings.
2. Copy `.env.example` to `.env`, set `APP_ENV=production`, a strong `POSTGRES_PASSWORD`, exact public `ALLOWED_ORIGINS`, and `COOKIE_SECURE=true` for HTTPS. Choose a long URL-safe password using letters, digits, `-`, and `_` for the supplied Compose URL interpolation; `python -c "import secrets; print(secrets.token_urlsafe(32))"` can generate one. Leave the browser-facing URL on a stable origin to preserve session access. The development Compose defaults intentionally support local HTTP; production startup enforces secure cookies and RQ mode.
3. Place the frontend behind an HTTPS reverse proxy. Compose binds ports 3000 and 8000 to loopback. The proxy should send public requests to the frontend; the API, PostgreSQL, and Redis should remain private. If the API is deployed separately, use TLS and a firewall/private network between frontend and API.
4. Run `docker compose up --build -d`. The migration service initializes/updates PostgreSQL before API and worker start.
5. Check `docker compose ps` and `docker compose logs api worker frontend`. Visit `/api/health` through the frontend. Run `scripts/smoke.py --base-url https://your-origin.example --upload` using an allowed test origin.
6. Schedule retention cleanup, backups, monitoring, and a tested recovery process before inviting users.

For schema upgrades outside Compose:

```bash
alembic -c backend/alembic.ini upgrade head
```

Run this once per deployment before new API/worker replicas start. Back up PostgreSQL before migrations. Do not rely on development `create_all` as a migration strategy.

## Vercel frontend plus external backend

Deploy the `frontend/` directory as a normal Next.js project. Set the server-side `BACKEND_URL` environment variable to the reachable API origin, then deploy. The runtime catch-all route proxies `/api/*` while the browser keeps the application on one origin. Do not expose `BACKEND_URL` or API keys through `NEXT_PUBLIC_*`.

Set backend `APP_ENV=production`, `ALLOWED_ORIGINS` to the exact Vercel/custom-domain origin, and `COOKIE_SECURE=true`; use managed PostgreSQL and set `JOB_MODE=rq` with a protected Redis connection. The worker must use the same database, queue, and storage configuration. Keep health checks and network rules in place so only the intended frontend can reach a private API when possible.

**Large transfers bypass Vercel.** The implemented prepare-upload workflow exchanges the private frontend session for a short-lived, one-use ticket and sends the file directly to `PUBLIC_API_URL`. Private normalized playback uses scoped redirects, so its large response also bypasses the frontend function. The Vercel gateway is capped at 4 MB for remaining API bodies and uses a 25-second upstream timeout. Analysis runs in the hosted worker. See [production-release.md](production-release.md) for the selected Render/Vercel topology and deployment sequence.

## Database, queue, and recovery

- Use a PostgreSQL URL beginning `postgresql+psycopg://`. Escape special characters in URL credentials correctly, or inject a fully formed URL from the secret manager.
- Keep Redis on a private network with authentication/TLS appropriate to the provider. Enable persistence and monitor failed or stalled work.
- Run `python -m backend.workers.worker` for the supplied RQ worker. Development `JOB_MODE=local` is for one API process; it is not a replacement for a durable production worker fleet.
- Keep concurrency bounded. Audio jobs can consume significant CPU/memory, and adding workers without resource limits can exhaust a host.
- Inspect job failure errors and use the application's retry mechanism after correcting the cause. Restart recovery behavior and user retries are documented/tested in the implementation; a process crash is not considered successful analysis.
- Back up PostgreSQL and object-storage metadata together. Retain enough information to preserve owner-to-record mapping during recovery.

## Private file storage

The local storage mode requires a shared persistent directory mounted at the same path in API and worker containers. Compose uses `/app/data/uploads` on `audio-data`. File access stays behind owner-scoped API routes.

Each completed upload retains its original file and a browser-compatible stereo 44.1 kHz, 16-bit WAV. Budget approximately **212 MB of playback WAV for a 20-minute recording**, in addition to the uploaded source, temporary decode space, database, and models. The mono analysis representation is separate. Deletion and retention remove the original and playback file. S3 mode archives the playback WAV; the source still requires the shared persistent local storage used by API and worker.

For S3-compatible storage, set `S3_BUCKET`, optional `S3_ENDPOINT_URL`, and `S3_REGION`; provide credentials through the standard AWS credential chain. Prefer a workload IAM role. Keep the bucket private, block public access, encrypt objects, and grant only the required bucket/prefix operations. Use short-lived signed access generated by the application rather than public object URLs. Test redirects/range playback with the selected storage provider. Temporary local staging still needs adequate disk space.

Do not use a CDN configuration that caches private analysis JSON, audio, or exports across users. Preserve response privacy headers. The included CC0 demo is the only deliberately public recording.

## Retention and deletion

Run the cleanup command periodically from the same configured backend environment:

```bash
python -m backend.services.retention
# Compose:
docker compose exec -T api python -m backend.services.retention
```

`RETENTION_DAYS` defaults to 30. A production scheduler should run cleanup at least daily and alert on failure. Apply a matching object-store lifecycle policy as a second control, taking care not to delete files still needed by active jobs. Database backups and object-store version history have their own retention policy; document that policy separately.

Users can remove analyses through the application where supported. This MVP uses anonymous browser sessions, so preserve the session cookie when reviewing history. Account recovery, account deletion requests, and cross-device sessions need a real account model before public multi-user operation.

## Model setup and CPU/GPU limits

Automatic lyrics are optional. Set `INSTALL_TRANSCRIPTION=true` at image build time and `WHISPER_MODEL=base` or another supported multilingual model/path. Rebuild the image. The model's initial download requires outbound network access; mount a writable persistent model cache and budget disk space for weights.

The provided image performs CPU inference. Large models and long tracks can take longer than playback duration. Start with a smaller multilingual model and measure authorized recordings in each target language. Whisper is primarily a speech model; singing transcription and word timing require review.

For optional pretrained music/speech classification, set `INSTALL_CLASSIFIER=true` before building and configure `AUDIO_CLASSIFIER_MODEL`. This adds CPU PyTorch/torchaudio and Transformers dependencies. The Docker image sets `HF_HOME=/app/.cache/huggingface`, covered by Compose's persistent `model-cache` volume. The first model download needs network access. Actual AST and Whisper inference were exercised on one original synthesized English speech fixture; no broad music/speech or singing-accuracy evaluation was performed. See [testing.md](testing.md). The initial classifier run took roughly 593 seconds including model downloads and network timeout/retry; that figure is **not** steady-state CPU inference time.

GPU acceleration requires a host with an NVIDIA GPU, NVIDIA Container Toolkit, and mutually compatible CTranslate2, CUDA, and cuDNN versions. Build a separate GPU image from those libraries' documented support matrix, then set `WHISPER_DEVICE=cuda` and a supported `WHISPER_COMPUTE_TYPE`, such as `float16`. The CPU image cannot gain GPU support merely by adding `--gpus all`. Verify a real model load and recording before claiming the GPU path works.

## Security and operations

Use HTTPS, strict allowed origins, secure session cookies, private storage, limited upload size/duration, bounded job concurrency, and secret-manager credentials. This is an anonymous private-workspace MVP; the session cookie acts as the access capability. A leaked cookie can grant access, and losing it can make history inaccessible. Add account authentication before promising account recovery or cross-device access.

Production startup enforces HTTPS allowed origins, `COOKIE_SECURE=true`, and RQ mode. Secure cookies use the `__Host-` prefix to prevent sibling-domain cookie injection. Session lifetime is refreshed when the workspace session is renewed; data retention remains independently controlled by the cleanup policy.

Local mode uses a process-local rate limiter; RQ mode uses Redis-backed shared limits. Add an upstream gateway limit appropriate to your topology, especially when multiple users share a proxy address. Set reverse-proxy request-body/time limits deliberately, monitor CPU, RAM, disk, job age, queue depth, failures, and API errors, and install routine dependency/security updates.

YouTube metadata is requested only from Google's official endpoint; URL parsing does not grant arbitrary outbound fetching. Do not add audio downloaders, player interception, or lyric-site scraping to bypass licensing boundaries.

## References

- [YouTube IFrame Player API](https://developers.google.com/youtube/iframe_api_reference): embedded playback, player time, player errors.
- [YouTube Data API videos.list](https://developers.google.com/youtube/v3/docs/videos/list): supported official metadata lookup.
- [Next.js standalone output](https://nextjs.org/docs/app/api-reference/config/next-config-js/output): container frontend packaging.
- [RQ worker documentation](https://python-rq.org/docs/workers/) and [retry behavior](https://python-rq.org/docs/exceptions/): background processing.
- [faster-whisper](https://github.com/SYSTRAN/faster-whisper): optional model dependencies and word timestamps.
- [AudioSet AST model card](https://huggingface.co/MIT/ast-finetuned-audioset-10-10-0.4593): optional classifier and its BSD-3-Clause model license.

The supplied Docker files and deployment paths still require verification on the owner's target infrastructure. A local Python/Next test run does not verify a Docker daemon, cloud account, YouTube key, object store, or GPU that was not available during development.
