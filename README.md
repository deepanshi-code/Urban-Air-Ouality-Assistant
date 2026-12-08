# Urban Air Quality Assistant

A GenAI-powered assistant that helps families and communities get through severe winter smog and urban air pollution. It suggests **low-emission daily routines**, **indoor air-quality hacks**, and **sustainable alternatives** tailored to the user's **city and household**, and states the **direct impact** of every choice (inhaled PM2.5 dose, indoor µg/m³, kg CO₂e, cost). Each figure is labelled as sourced, modelled or an assumption in [docs/ASSUMPTIONS.md](docs/ASSUMPTIONS.md).

**Live demo:** https://urban-air-ouality-assistant.onrender.com. It runs on Render's free tier, so the first load after inactivity can take about a minute. The same container deploys to **Google Cloud Run with Firestore** (see [Deploy](#deploy-to-google-cloud-run-with-firestore)).

## How it addresses the challenge

| Challenge requirement | Implementation |
|---|---|
| GenAI-powered assistant | **Google Gemini** via the official `google-genai` SDK (API key or Vertex AI), grounded in live telemetry, the ML forecast and the household profile. If Gemini is unavailable (no key, quota, timeout), a deterministic local engine answers instead, and every reply names the engine that produced it. |
| Severe winter smog / urban pollution | **Open-Meteo** air quality and weather. A forecaster **trained on 90 days of real hourly history for 8 smog-prone cities** predicts the next 24 h and finds the cleanest 3-hour ventilation window. |
| Low-emission routines | Ventilation timing, commute shifts and exercise timing, ranked by local AQI and the household profile |
| Indoor air-quality hacks | DIY MERV-13 box filter, purifier use, wet mopping, cooking-fuel guidance |
| Sustainable alternatives | Induction cooking, metro/carpool, zero-burn pledges |
| Tailored to location & lifestyle | City search with geocoding, plus a per-household profile (children, elderly, asthma, commute, cooking fuel, purifier, home type) |
| Explain direct impact | Every recommendation carries PM2.5 / dose / CO₂e / cost figures. A **what-if simulator** solves an indoor mass-balance equation for the user's own choices. |

## Features

- **AI daily family briefing**: Gemini **structured JSON output**, validated server-side, with 3–4 timed actions. The risk level always comes from the measured AQI, never from the model. Falls back to a grounded local briefing.
- **Grounded assistant** with **English / हिंदी** answers (Hindi via Gemini) and **voice input** (Web Speech API, `en-IN` / `hi-IN`).
- **AQI dashboard**: EPA scale, WHO-guideline pollutant bars, 24 h forecast, best time to ventilate.
- **Add the safe window to your calendar**: an RFC 5545 `.ics` file generated in the browser.
- **Compare winter hotspots**: eight cities ranked by AQI; select one to switch.
- **What-if simulator**: purifier, windows, cooking fuel, masks and commute, showing inhaled dose, CO₂e and savings.
- **Routines & swaps hub**, **community smog reports** (one vote per household) and a **personal impact tracker** with streaks.
- **Model lab**: hold-out accuracy against a persistence baseline, error by forecast horizon, data provenance, permutation feature importances and the equations used.
- Light and dark themes that follow the OS, plus a responsive layout down to 375 px.

## Forecast model: data and honest evaluation

| | |
|---|---|
| Training data | 17,280 hourly observations (8 cities × 90 days, 2026-09-02 → 2026-11-30) from Open-Meteo: PM2.5 from the Air Quality API (CAMS model output, **not ground monitors**) and weather from the Historical Weather API. Built by `scripts/build_training_data.py`; provenance in `backend/data/training/manifest.json`. |
| Model | `HistGradientBoostingRegressor` predicting log(PM2.5[t+k] / PM2.5[t]) for horizons k = 1–24 h. Features: current PM2.5, 3-h trend, target-hour weather, inversion index, diurnal factor, hour of day. |
| Evaluation | Time-based hold-out: trained only on data before 2026-11-17, scored once on the last 14 days (62,112 forecasts). No tuning on the test period. Computed by `scripts/evaluate_model.py` and saved with a data/algorithm fingerprint; the server only reuses it when the fingerprint matches. |

| Hold-out result | MAE (µg/m³) | RMSE | R² |
|---|---|---|---|
| **Model** | **21.84** | 40.78 | 0.661 |
| Persistence baseline ("stays as now") | 29.35 | 53.38 | 0.419 |

The model's error is **26% lower than persistence** overall (6 h: 19.3 vs 28.5; 12 h: 23.6 vs 34.2; 24 h: 24.8 vs 26.3). It is **worse than persistence at 1 h** (12.7 vs 7.1). Two caveats: target-hour weather in the evaluation is observed rather than forecast, so the scores are optimistic about weather, and the 90-day autumn window only partly covers deep-winter inversions. The forecast is a decision aid for *timing*, not a regulatory forecast.

## Architecture

```
React + TS (Vite, Tailwind)  ──►  Starlette API (Python)  ──►  Gemini (google-genai SDK / Vertex AI)
        │  X-Client-Id                 │                    ──►  Open-Meteo air quality / weather / geocoding
        │                              ├─ ML: forecaster trained on real history + indoor mass-balance solver
        │                              ├─ TTL caches + pooled HTTP client + circuit breaker for Gemini models
        └──── served as static files ──┴─ Storage: SQLite (default) or Google Cloud Firestore (STORAGE_BACKEND)
One Docker image · live demo on Render · Cloud Run + Firestore deployment below · JSON logs (Cloud Logging format)
```

| Path | Responsibility |
|---|---|
| `backend/main.py` | App assembly: middleware, lifespan, error handlers, static files |
| `backend/api/routes.py`, `api/limits.py` | HTTP handlers; rate limiters and client-IP resolution |
| `backend/models.py` | Typed payloads (`TypedDict`s) shared across the backend; checked with **mypy --strict** |
| `backend/config.py` | All settings from environment variables (nothing secret in code) |
| `backend/validation.py` | Allow-list validation for every input (lengths, ranges, enums, UUIDs, languages, body size) |
| `backend/security.py` | CSP and security headers, sliding-window rate limiter |
| `backend/ai/gemini.py` | Gemini client (v1beta), model discovery, fallback chain with circuit breaker, model-appropriate thinking settings, safe status diagnostics |
| `backend/ai/prompts.py`, `briefing.py`, `local_engine.py` | Grounded instructions and briefing schema; validated structured briefing with cache; deterministic local fallback |
| `backend/ai/ml_model.py` | Forecaster (real-data training, persistence-baseline evaluation, synthetic fallback) + indoor mass-balance simulator |
| `backend/services/storage/` | Storage facade with SQLite and Firestore backends (index-free Firestore queries, one vote per client) |
| `backend/services/air_data.py`, `cities.py`, `compare.py` | Telemetry with city-local time, caching and labelled fallback; city presets as data; multi-city comparison |
| `backend/services/impact_engine.py` | Registry of small recommendation builders, plus the what-if maths |
| `scripts/` | Reproducible data download and offline model evaluation |
| `frontend/src/hooks/`, `frontend/src/components/{overview,assistant,community,layout}/` | Data hooks and feature-focused components on a token-based design system (`ui.tsx`) |

## Security

- **No secrets in the browser.** The Gemini key is read only from the server environment (Secret Manager on Cloud Run), or replaced by Vertex AI service-account auth. Keys sent by a client are ignored.
- **Server-side truth.** The client sends only a location; telemetry is fetched and cached on the server, so it can't be tampered with.
- **Input validation** on every field: allow-listed enums, bounded lengths and numeric ranges, control-character stripping, 32 KB body limit, UUID client ids.
- **Headers:** strict CSP (no `unsafe-inline`), `frame-ancestors 'none'`, HSTS, nosniff, Referrer-Policy, Permissions-Policy (microphone same-origin only), COOP.
- **Abuse controls:** per-IP rate limiting (stricter on chat) keyed on the non-spoofable right-most `X-Forwarded-For` entry; one upvote per client per report.
- **Privacy:** health-related profile data is scoped per anonymous browser id. CORS is off unless origins are explicitly configured. Firestore uses the Cloud Run service account (no key files).
- **Error hygiene:** uniform `{"error": {code, message}}` responses; stack traces are logged, never returned. `/api/health` exposes only error *categories* for Gemini, never raw messages.
- **LLM safety:** user text is never concatenated into the system instruction, the prompt resists injection, Gemini safety settings are on, output length is capped, and urgent symptoms get a medical-care disclaimer.
- The container runs as a non-root user.

## Efficiency

- Per-location TTL cache for telemetry (10 min), geocoding (1 h) and briefings (10 min); the air-quality and weather calls run concurrently.
- One pooled `httpx.AsyncClient`; storage calls run in a threadpool so they never block the event loop.
- Gemini: a circuit breaker skips a slow or failing model for 10 minutes; available models are discovered once and cached for 6 hours.
- The model evaluation runs offline; startup only fits the served model (about 4 s on a laptop, mostly library import).
- Gzip compression and immutable caching for hashed assets. The frontend lazy-loads tabs, debounces city search and aborts stale requests.

## Accessibility (WCAG 2.1 AA)

Semantic landmarks and skip link · WAI-ARIA tabs and radio groups with keyboard navigation · labelled form controls · accessible modal dialog (focus trap, Escape, focus return) · `aria-live` chat log and AQI updates · charts with text alternatives and data tables · severity shown as text, never colour alone · visible focus rings · `prefers-reduced-motion` support · automated axe checks in tests · `eslint-plugin-jsx-a11y`. Colour contrast was designed to AA levels but has not yet been measured with an automated browser audit.

## Testing

| Suite | Tests | Coverage | Gate in CI |
|---|---|---|---|
| Backend (pytest; network, Gemini and Firestore faked) | 263 | ~98% | ≥ 90% |
| Frontend (Vitest + Testing Library + axe) | 177 | ~96% statements, ~97% lines, ~90% branches | ≥ 90% statements/lines/functions, ≥ 85% branches |

```powershell
# Backend
python -m venv .venv
.\.venv\Scripts\pip install -r requirements-dev.txt
.\.venv\Scripts\ruff check backend tests scripts; .\.venv\Scripts\mypy backend; .\.venv\Scripts\pytest --cov

# Frontend
cd frontend; npm ci; npm run lint; npx tsc -b; npm run test:coverage; npm run build
```

The tests cover the API contract, validation and security headers, rate limiting, per-client isolation, **both storage backends** (Firestore against an in-memory fake that rejects queries needing composite indexes), the Gemini fallback chain, circuit breaker and error classification, structured-briefing validation, forecaster sample construction without leakage, the time split, the persistence baseline, the saved-evaluation fingerprint check, the simulator, accessibility (axe), keyboard interaction, stale-request cancellation, the `.ics` generator, voice input and theme/language persistence. Not yet covered: end-to-end browser tests against a running server.

CI (`.github/workflows/ci.yml`) runs ruff, ruff format, **mypy --strict**, pytest with a coverage gate, ESLint (including jsx-a11y), `tsc`, Vitest with coverage thresholds, and the production build on every push.

## Run locally

```powershell
cd frontend; npm ci; npm run build; cd ..
$env:GEMINI_API_KEY = "<your key>"   # optional; omit to use the local engine
.\.venv\Scripts\python -m uvicorn backend.main:app --port 8000
```

Then open http://127.0.0.1:8000. For hot reload, run `npm run dev` in `frontend/` (it proxies `/api` to port 8000). See `.env.example` for every setting. To refresh the training data and evaluation: `python -m scripts.build_training_data`, then `python -m scripts.evaluate_model`.

## Deploy to Google Cloud Run with Firestore

Run in [Cloud Shell](https://shell.cloud.google.com) (bash) from a clone of this repository. Replace `PROJECT_ID`.

```bash
PROJECT_ID=your-project-id; REGION=asia-south1; SA=aqi-run@$PROJECT_ID.iam.gserviceaccount.com
gcloud config set project $PROJECT_ID
gcloud services enable run.googleapis.com cloudbuild.googleapis.com artifactregistry.googleapis.com \
  secretmanager.googleapis.com firestore.googleapis.com

# Durable storage: a Firestore (Native mode) database
gcloud firestore databases create --location=$REGION --type=firestore-native

# Runtime identity with only the access it needs
gcloud iam service-accounts create aqi-run --display-name="Air quality Cloud Run"
gcloud projects add-iam-policy-binding $PROJECT_ID --member="serviceAccount:$SA" --role="roles/datastore.user"

# Gemini key in Secret Manager (prompted, not echoed)
read -s -p "Gemini API key: " K; echo; printf %s "$K" | gcloud secrets create gemini-api-key --data-file=-; unset K
gcloud secrets add-iam-policy-binding gemini-api-key --member="serviceAccount:$SA" --role="roles/secretmanager.secretAccessor"

gcloud run deploy urban-air-assistant --source . --region=$REGION --allow-unauthenticated \
  --service-account=$SA --memory=1Gi \
  --set-env-vars=STORAGE_BACKEND=firestore,GOOGLE_CLOUD_PROJECT=$PROJECT_ID \
  --set-secrets=GEMINI_API_KEY=gemini-api-key:latest
```

For later redeploys, use `--update-env-vars` rather than `--set-env-vars`, which replaces every existing variable. To use Vertex AI instead of an API key, drop the secret and set `GOOGLE_GENAI_USE_VERTEXAI=true` and `GOOGLE_CLOUD_LOCATION`, then grant the service account `roles/aiplatform.user`. Check `gcloud firestore databases create --help` if your gcloud version predates the `--type` flag.

## Limitations

- Forecast caveats: see [Forecast model](#forecast-model-data-and-honest-evaluation). Impact figures and model parameters: see [docs/ASSUMPTIONS.md](docs/ASSUMPTIONS.md).
- On shared free hosting, Open-Meteo may rate-limit requests; the app then uses calibrated city presets and labels the data **"Modelled estimate"**.
- With the default SQLite backend, data is per-instance and lost when the instance is recycled; use `STORAGE_BACKEND=firestore` for durable data. Rate limits are per instance (a shared store such as Memorystore would be needed at scale).
- Community reports are unverified and not yet moderated.
- This is not medical advice. People with breathing difficulty should seek medical care.
