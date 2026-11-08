# Architecture

Choridngo separates playback from analysis. The browser plays a user-authorized recording or an official YouTube embed; a background Python job processes an uploaded file. After processing, the browser reads the media clock and selects the chord and lyric intervals containing that timestamp. Seeking, looping, and synchronization offsets operate on the same clock.

```text
Browser
  Next.js /studio and homepage
    same-origin /api/* route handler
      FastAPI
        SQLAlchemy -> SQLite (local) / PostgreSQL (production)
        private local files / optional S3-compatible object storage
        bounded local worker (development) / Redis + RQ worker (production)
          bounded decoder -> content checks -> chroma/chord inference
                          -> tempo/key estimates
                          -> optional faster-whisper -> validated timestamps

  recording -> scoped one-use ticket -> direct FastAPI upload (bypasses Vercel)
  playback  -> owner-authenticated redirect -> expiring direct media ticket
```

## Data boundaries

- Uploaded audio never comes from the YouTube player. The metadata resolver talks only to Google's documented videos endpoint using a validated video ID.
- Analysis and history are scoped to a randomly generated, HttpOnly browser-session cookie. This MVP has anonymous private workspaces, not account login. Losing that cookie loses access to that browser's history.
- Secure production cookies use a `__Host-` prefix. Production configuration requires HTTPS origins and a Redis-backed RQ worker.
- Private audio and exports require the same owner checks as analysis JSON. Playback uses a resource-scoped, expiring read ticket after that check. The included original demo is intentionally public.
- The Next.js proxy uses a server-controlled `BACKEND_URL`; a client cannot choose an upstream host. Keep this variable private. The backend accepts exact configured frontend origins; cross-site direct uploads require a valid bearer ticket and never use browser-session credentials.
- Upload tickets bind the owner, metadata and exact file size, expire after ten minutes, and are consumed once. Pending tickets and active jobs count toward queue and workspace-storage limits. PostgreSQL serializes admission decisions, and request bodies remain bounded while streamed.
- Audio content and transcribed lyrics remain private to their workspace. No lyrics-site scraper or public-sharing route is included.

## Analysis and uncertainty

The baseline uses real spectral features, chord templates, and temporal smoothing. Its confidence values are heuristic scores, not calibrated probabilities. Dense mixes, overtones, inversions, detuning, modulation, percussive audio, and low-quality recordings can produce errors. An `N` region means silence or insufficient harmonic evidence.

Content classification is experimental. Signal features can identify some clear tonal or non-musical inputs but do not provide a universally reliable speech/music boundary. Ambiguous content should remain uncertain, and an absent voice transcription is not proof that a recording is instrumental.

The optional AST adapter samples up to six windows and can reject high-confidence speech. Actual inference rejected the original synthesized speech fixture; the default DSP path kept that same fixture uncertain and displayed no chords. This limited check does not establish genre/language-wide performance.

Optional faster-whisper adds language detection, voice activity filtering, and word timestamps. Singing accuracy is lower than clean speech accuracy, and failures are reported without substituting demo text. Source separation, phoneme-level forced alignment, automatic section names, and streaming transcription are not part of this baseline.

## Playback math

Analysis time is media time adjusted by the saved synchronization offset. The current interval is selected by `start <= analysisTime < end`; a seek changes that selection immediately. The UI uses the audio element's clock or the official YouTube player's `getCurrentTime()`.

Transposition changes the sounding pitch by the selected semitones. A capo changes the displayed guitar shape: `shape pitch = original pitch + transpose - capo (mod 12)`. It does not automatically pitch-shift the uploaded recording. The player controls playback rate independently; browser pitch preservation follows native audio support.

Uploads keep their original source and receive a private stereo 44.1 kHz PCM16 WAV for browser playback. JSON exports preserve raw chord events and add display chords with original/sounding/shape names and playback-clock timestamps; CSV and TXT exports honor the saved practice settings.

## Deployment boundaries

The selected release runs Next.js on Vercel and a supervised API, RQ worker and retention process on one Render instance sharing a persistent private disk. PostgreSQL and Redis stay on the provider's private network. The unit exits if a child exits, and startup repairs interrupted processing. `/api/health` checks liveness; `/api/ready` checks migrations, database, storage, Redis and a fresh worker heartbeat.

The separate-service Compose layout remains useful where containers share a named volume. Horizontal API replicas require shared database, queue, and source-file storage; the single Render disk deployment cannot horizontally scale. Local mode uses a single thread worker and process-local rate limiting; RQ mode uses Redis for shared rate limits.

See [production-release.md](production-release.md) for the selected hosting setup and [testing.md](testing.md) for verification and accuracy limits.
