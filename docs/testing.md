# Verification and accuracy

Run commands from the repository root unless a different directory is shown.

```powershell
.\.venv\Scripts\python.exe -m pytest backend/tests -q
.\.venv\Scripts\python.exe scripts/benchmark.py
cd frontend
npm test
npm run typecheck
npm run build
```

Use `.venv/bin/python` on macOS/Linux. The benchmark and demo use original synthesized audio and annotations distributed under CC0. They do not include ripped audio or copyrighted lyrics.

## Scope

Backend tests cover URL parsing and official metadata error handling, upload validation, private workspace access, job failures and retry, lyric timing, and waveform-based audio processing. Frontend tests cover transposition/capo calculations and interval selection after seeking. A live smoke test checks the running API and demo and can submit the original demo through the actual upload workflow.

```powershell
.\.venv\Scripts\python.exe scripts/smoke.py --base-url http://localhost:3000 --upload
```

Start the API and frontend on ports 8000 and 3000 before browser tests. With Google Chrome installed:

```powershell
cd frontend
npm run test:e2e
```

`frontend/playwright.config.ts` uses the installed `chrome` channel and defaults to `http://127.0.0.1:3000`; `E2E_BASE_URL` can override that frontend origin. Install Chrome if unavailable. To use Playwright-managed Chromium instead, run `npx playwright install chromium` and remove `channel: "chrome"` from that configuration. Browser artifacts include desktop/mobile screenshots under `docs/screenshots/`; failed traces and reports stay excluded from Git.

## Musical accuracy

`scripts/benchmark.py` reports its actual recognition and timing measurements. Read its output together with its fixture-generation code. A synthetic benchmark exercises the pipeline and can expose regressions; it does not establish accuracy on commercial recordings, sung music, or arbitrary genres.

A broader, independently licensed recording corpus with time-aligned chord annotations has not been bundled. Before promoting the baseline to a production recognition model, evaluate root accuracy, major/minor reductions, full-quality weighted chord-symbol recall, and boundary tolerance on a held-out real-recording corpus whose audio and annotations may legally be processed. Report duration-weighted scores, dataset/version, exclusions, voicing coverage, and whether tuning used the test set. Do not publish a synthetic score as general recognition accuracy.

The checked-in [synthetic result](../sample-data/benchmark/results.json) records a 48-second, 16-segment guitar study spanning major/minor/seventh/suspended chords. In the recorded executed run, duration-weighted exact chord-label accuracy was **91.93%**, or **93.75%** after excluding 250 ms around reference boundaries. Reference boundary recall within 250 ms was **93.33%**, and median nearest-boundary error was **69 ms**. The JSON's `processing_seconds` field records runtime for its particular execution host. This fixture was inspected during development and used to improve bass/root handling; it is a functional evaluation set, not an untouched research test set. These values do not demonstrate accurate speech classification or general song transcription.

## External integrations

The YouTube API requires the owner's key for full metadata. Unit tests can mock network responses; they do not prove that an unconfigured live key or current account quota works. Embedded YouTube playback also depends on the video's availability, embeddability, browser connectivity, and platform restrictions.

Optional model dependencies and weights were installed locally and actual CPU inference was executed. The default installation still keeps these models optional. The tested fixture was **30.349 seconds of original English text synthesized offline by an installed Windows voice**, with no singing or music. Its source text is CC0; the generated voice audio remains local because redistribution rights depend on the installed voice engine. `sample-data/evaluation/` is excluded from Git.

- The default DSP classifier returned **uncertain** and `N` across the entire spoken fixture, avoiding an invented chord progression. It did not confidently reject speech by itself.
- AudioSet AST classified three sampled windows as **speech at 0.852 support**, with mean music score 0.0. The configured full pipeline rejected the recording with: `This is not a song. Please provide a music track.` The cached-model pipeline run took 11.286 seconds, including normal pipeline/model initialization overhead.
- Whisper **tiny** transcribed the same speech into **6 phrases and 70 timed words**, with **0.0 word error rate** against its original text. The successful CPU transcription run took **3.783 seconds**. All 70 word intervals passed the API's timestamp validation. Structural timing validation does not establish acoustic word-boundary accuracy.
- The AST-enabled pipeline also processed the original 32-second **Afterglow** instrumental. Classification was honestly **mixed or uncertain at 0.223 support**, so the track was provisionally accepted. It produced **12 detected chord segments**, estimated **90.1 BPM / C major**, valid chord/lyric timestamps, and **zero lyric phrases** with `no_vocals_detected`. That run took 5.993 seconds.

These single-fixture checks exercise actual models and the integration; they do not establish singing accuracy, real lecture accuracy, French/Arabic acoustic accuracy, instrumental classification recall, or arbitrary-genre performance. An uncertain instrumental result also shows why strict music rejection would be inappropriate. Test permitted real recordings in each target language and review hallucinations, word timing, harmonies, and instrumental false positives before relying on results.

The initial AST evaluation took approximately **593 seconds including model downloads and network timeout/retry**. That is not a steady-state CPU inference benchmark. Models should be downloaded before evaluating production latency. A compact, redistributable result summary is saved in [model-evaluation.json](model-evaluation.json); the locally generated raw recording and detailed transcript are not distributed.

To reproduce the optional speech checks after installing and configuring the AST and Whisper dependencies/weights:

```powershell
powershell -ExecutionPolicy Bypass -File scripts/generate_speech_fixture.ps1
# Configure AUDIO_CLASSIFIER_MODEL and WHISPER_MODEL=tiny in .env first.
.\.venv\Scripts\python.exe scripts/evaluate_speech.py
.\.venv\Scripts\python.exe scripts/verify_local_models.py
```

The Windows script needs an installed offline voice. Other systems can supply an appropriately licensed speech recording and reference text to `evaluate_speech.py --audio PATH --reference PATH`. Use the `*_LOCAL_FILES_ONLY` settings after caching weights if evaluation must avoid downloads. Generated-model checks are separate from the default unit suite.

## Recorded results

Production hardening added scoped direct transfers, bounded chunked requests, quotas, readiness and restart recovery. The latest local backend run passed **90 tests** in 7.56 seconds (one Starlette/httpx deprecation warning); **10 frontend unit tests**, TypeScript and the production build passed. Regression tests hold an upload stream open to prove replay rejection before body reads and continued capacity reservation. They also exercise cross-site uploads, failed-body cleanup, promised disk space across workspaces, worker heartbeats, recovery races and S3 URL lifetime.

The final Linux production run passed all **8 combined browser/accessibility scenarios** in **29.5 seconds** and the real PostgreSQL/RQ smoke upload. It successfully uploaded and played a 5,644,844-byte original WAV with the frontend gateway capped below Vercel's payload limit. It used separate registrable hostnames, asserted the browser sent `Sec-Fetch-Site: cross-site`, and ran the combined backend supervisor. Readiness stayed healthy after **45, 90, 135 and 180 idle seconds**.

Provider manifests validate against the official Render and Vercel schemas. [Real performed recordings](third-party-fixtures.md) were also evaluated: the small six-recording GuitarSet development subset measured 59.57% root accuracy and 54.83% exact supported-quality accuracy on the covered reference duration with the AST/music-conditioned configuration. These are limited, inspected development measurements. The historical singing fixture returned no reliable transcript. The 91.93% synthetic score must not be presented as real-song accuracy.

Linux Docker CI uses the default image without optional model dependencies/weights and verifies the DSP, API, queue, database and browser paths. AST and Whisper CPU inference were executed separately on the local host as described above. The optional-model Render image, cloud model downloads, final domain and provider health still require a live deployment in the owner's account.

The following checks were actually executed during implementation:

| Check | Result |
| --- | --- |
| Backend `pytest backend/tests -q` | 90 tests passed in 7.56 seconds; one Starlette/httpx deprecation warning. |
| Frontend `npm test` | 10 unit tests passed. |
| Frontend `npm run typecheck` | Passed TypeScript checking. |
| Frontend `npm run build` | Next.js 16.4.5 production build passed. |
| Playwright browser integration | 7 integration tests passed in Linux Docker CI: playback/seek/capo/transpose/loop/preferences, actual upload/corrections/lyrics/private access/exports, YouTube authorization/error flow, mobile layout, desktop homepage, paused YouTube seek using an IFrame API test double, and large direct upload/private playback. The test double does not verify live YouTube playback. |
| Accessibility | 1 axe test passed on homepage and studio for WCAG A/AA checks; included in the combined 8 scenarios. |
| Live smoke through Next.js proxy | Passed actual 32-second original-audio upload, background analysis, 12 detected segments, persistence, and valid non-overlapping timestamps. |
| Standalone production frontend | All 7 combined browser/accessibility scenarios passed in 24.8 seconds, and the real-upload smoke test passed through the standalone artifact. It used an isolated local API/SQLite instance; this does not validate the production RQ/PostgreSQL or Docker runtime. |
| Fresh SQLite Alembic upgrade | Both revisions passed through `0002_transfers_and_quotas`; PostgreSQL migrations also passed in Linux CI. |
| Audio-engine test subset | 13 tests passed; included in the backend coverage, not an additional application-level count. |
| Synthetic waveform benchmark | Executed; measured results and scope are documented above. |
| PowerShell launcher syntax | Parsed successfully. |
| Windows launcher runtime | Started both services with `scripts/dev.ps1`; the real upload smoke test passed through its printed `http://localhost:3000` URL. |
| Smoke-script Python compilation | Passed. |
| Docker image/Compose runtime | Built and ran on GitHub's Linux runner with PostgreSQL, Redis, both migrations, supervised API/RQ/retention, Next.js and isolated cross-site TLS. |
| Compose YAML | Parsed successfully; six declared services were checked statically. |
| Bash launcher runtime | Not run; Git Bash could not start under the Windows sandbox. |
| Actual AST and Whisper inference | Passed the limited speech/instrumental checks described above; singing remains unverified. |
| Live S3 and credentialed YouTube metadata | Not run; no live storage/API credentials were used. |
| GitHub Actions workflows | [Unit/build checks](https://github.com/atahael/choridngo/actions/runs/42439525855) and [production topology](https://github.com/atahael/choridngo/actions/runs/42439525815) passed for release source `891f3c1`. Linux passed 90 backend tests in 6.35 seconds, 10 frontend unit tests, type/build checks, the synthetic benchmark, all 8 browser scenarios and idle readiness. These private links require repository access. |
| Live Vercel/Render release | Pending account connections and actual deployment; no production URL or paid resources have been created. |

The original **Afterglow** demo uses known score annotations and is clearly separate from inferred upload results. These checks are evidence of the exercised local paths, not a guarantee of complete accessibility, musical accuracy, production load capacity, or untested cloud integrations.
