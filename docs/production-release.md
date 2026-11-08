# Vercel frontend and Render backend release

The selected deployment is Vercel for `frontend/`, plus the root `render.yaml` Blueprint for the Python service, PostgreSQL, Redis-compatible Key Value, and private disk. The source is available in the owner's [private repository](https://github.com/atahael/choridngo). The Blueprint declares paid compute/storage; review its resources and the account's current price before applying it. No paid resources have been created by preparing these files.

## Exact deployment sequence

1. Push this repository to a private GitHub repository and wait for both `Check Choridngo` and `Production topology` workflows. The latter builds the actual Linux containers and exercises HTTPS, PostgreSQL, Redis/RQ, private sessions, direct transfers, playback and browser checks.
2. Import the repository into Vercel with **Root Directory: `frontend`**, framework Next.js, Node.js 22. Keep the stable production URL. The frontend can build before its backend exists; API operations need the next steps.
3. Apply `render.yaml` on Render. Set `ALLOWED_ORIGINS` to that exact `https://...vercel.app` URL or your final custom domain, without a path or wildcard. Leave optional `YOUTUBE_API_KEY` empty unless a key is available. Review the selected `2c-4g` web service, `256mb` queue, PostgreSQL instance, and 20 GB disk before confirming resource creation.
4. Render's pre-deploy command runs Alembic migrations. The service starts `python -m backend.runtime`, which supervises the API, one RQ worker, and hourly retention together. This is intentional: Render disks are accessible to only one service instance, so separate services cannot share the uploaded source files. The runtime sets `PUBLIC_API_URL` from `RENDER_EXTERNAL_URL` automatically.
5. On Vercel, set server-only `BACKEND_URL` to the exact Render HTTPS URL and redeploy. Do not use `NEXT_PUBLIC_BACKEND_URL`. The browser receives only scoped transfer URLs and one-use upload tickets, never backend credentials or the session cookie value.
6. Verify `https://YOUR-FRONTEND/api/ready`. It must return `ready: true` with database/schema, storage, Redis and worker ready. Run the production smoke command below, then use your real authorized recording and review its output before opening the app to users.

```powershell
.\.venv\Scripts\python.exe scripts/smoke.py --base-url https://YOUR-FRONTEND.vercel.app --upload
```

Set any custom domain before inviting users. Anonymous history is tied to a host-only secure cookie, and moving between domains creates a different workspace.

## Large files and privacy

Vercel Functions impose a 4.5 MB payload limit. Audio is uploaded directly to the hosted backend after a small authenticated `prepare-upload` request. Tickets are random, hashed at rest, expire after 10 minutes, bind recording metadata and exact size, and can be used once. The backend authenticates tickets before multipart parsing and bounds streamed bodies while they arrive.

Private local-disk playback redirects through a scoped one-hour read ticket, so normalized WAV files also bypass Vercel's response limit. S3 playback uses its own signed redirect. Playback tickets cannot upload, access another recording, or access job/lyric/history APIs. Do not log signed playback URLs; the supplied production runtime disables raw Uvicorn access logs and emits request IDs without query strings.

Defaults allow two active uploads/jobs per workspace, 50 total pending jobs, and a 1 GB workspace storage budget. Queued processing reserves worst-case playback space, and failures release the reservation. Configure `OWNER_STORAGE_MB`, `MAX_ACTIVE_JOBS_PER_OWNER`, `MAX_QUEUED_JOBS` and `MIN_STORAGE_FREE_MB` for the chosen disk and worker capacity. Pending tickets reserve capacity until used, cancelled, or expired.

## Operations

`/api/health` is liveness; `/api/ready` checks required dependencies and migration revision. Keep PostgreSQL and Key Value private. The service exits when a supervised child fails, and startup marks interrupted processing retryable while queued jobs are redispatched safely. This combined runtime owns the one worker sharing its disk; do not attach unrelated workers to its database and local-file queue.

Hourly retention removes expired private recordings and transfer tickets according to `RETENTION_DAYS`. Back up PostgreSQL and the private disk together, test restore to a separate service, and keep account recovery codes and secret-manager credentials with the owner. A disk-backed Render service has deployment downtime and cannot horizontally scale; move source staging into private object storage before introducing separate worker hosts or multiple API replicas.

The Blueprint installs CPU Whisper `base` and AST. Render translates the two `INSTALL_*` environment variables into the declared Docker build arguments ([provider documentation](https://render.com/docs/docker#environment-variable-translation)). Their initial weight downloads need network access and can take several minutes; model caches are persisted under `/app/data/models`. Recognition is experimental and users must review corrections. Production infrastructure validation is separate from musical accuracy validation.

## Verification status

Release source `891f3c1` passed [Linux unit/build checks](https://github.com/atahael/choridngo/actions/runs/42439525855) and the [production topology workflow](https://github.com/atahael/choridngo/actions/runs/42439525815): 90 backend tests, 10 frontend unit tests, 8 browser/accessibility scenarios, real PostgreSQL/RQ processing, cross-site large uploads and private playback, and three minutes of idle readiness. Provider-schema validation and model-evaluation limits are recorded in [testing.md](testing.md).

Cloud publication, final provider health, and billing/resource approval require access to the owner's Vercel/Render accounts. Both hosting plugins remain unconnected. No live deployment URL or paid resources have been created. A saved Blueprint or passing CI is not a live deployment.

Primary references: [Vercel payload limits](https://vercel.com/docs/functions/limitations), [Render Blueprint fields](https://render.com/docs/blueprint-spec), [Render persistent-disk restrictions](https://render.com/docs/disks), and [Render runtime URL](https://render.com/docs/environment-variables).
