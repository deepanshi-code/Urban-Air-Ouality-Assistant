# Urban Air Quality Assistant

A GenAI-powered assistant that helps families and communities get through severe winter smog and urban air pollution. It suggests **low-emission daily routines**, **indoor air-quality hacks**, and **sustainable alternatives** tailored to the user's **city and household**, and states the **direct, quantified impact** of every choice (inhaled PM2.5 dose, indoor µg/m³, kg CO₂e, cost).

## How it addresses the challenge

| Challenge requirement | Implementation |
|---|---|
| GenAI-powered assistant | **Google Gemini** (official `google-genai` SDK, API key *or* Vertex AI). Each answer is grounded in live telemetry, the ML forecast and the household profile. A deterministic local engine answers if Gemini is unavailable. |
| Severe winter smog / urban pollution | Live **Open-Meteo** air quality + weather. A scikit-learn **winter-inversion forecaster** predicts the next 24 h and finds the cleanest 3-hour ventilation window. |
| Low-emission routines | Ventilation timing, commute shifts, exercise timing, all ranked by local AQI and the household profile |
| Indoor air-quality hacks | DIY Corsi-Rosenthal filter, purifier use, wet mopping, cooking-fuel guidance |
| Sustainable alternatives | Induction cooking, metro/carpool, zero-burn pledges |
| Tailored to location & lifestyle | City search with geocoding, plus a per-household profile (children, elderly, asthma, commute, cooking fuel, purifier, home type) |
| Explain direct impact | Every recommendation carries PM2.5 / dose / CO₂e / cost numbers. A **what-if simulator** solves an indoor mass-balance equation for the user's own choices. |

## Architecture

```
React + TS (Vite, Tailwind)  ──►  Starlette API (Python)  ──►  Gemini (google-genai SDK / Vertex AI)
        │  X-Client-Id                 │                    ──►  Open-Meteo AQ / weather / geocoding
        │                              ├─ ML: GradientBoosting forecaster + indoor ODE solver
        │                              ├─ TTL cache + pooled HTTP client
        └──── served as static files ──┴─ SQLite (per-client profile, tracker, community reports)
Deployed as one container on Google Cloud Run · JSON logs → Cloud Logging
```

| Path | Responsibility |
|---|---|
| `backend/main.py` | Routes, rate limiting, error envelope, middleware, app lifespan |
| `backend/config.py` | All settings from environment variables (nothing secret in code) |
| `backend/validation.py` | Allow-list validation for every input (lengths, ranges, enums, UUIDs, body size) |
| `backend/security.py` | CSP and security headers, sliding-window rate limiter |
| `backend/ai/genai_engine.py` | Gemini integration, grounded system instruction, safety settings, fallback |
| `backend/ai/ml_model.py` | Smog forecaster (R², MAE, RMSE, feature importances) + indoor mass-balance simulator |
| `backend/services/air_data.py` | Live telemetry, city-local time alignment, caching, calibrated offline fallback |
| `backend/services/impact_engine.py` | Personalised recommendations and what-if impact maths |
| `backend/services/storage.py` | Parameterised SQLite, per-client isolation, one vote per client |

## Security

- **No secrets in the browser.** The Gemini key is read only from the server environment (use Secret Manager on Cloud Run), or replaced entirely by Vertex AI service-account auth. A key sent by a client is ignored.
- **Server-side truth.** The client sends only a location; telemetry is fetched and cached on the server, so it can't be tampered with.
- **Input validation** on every field: allow-listed enums, bounded lengths and numeric ranges, control-character stripping, 32 KB body limit, UUID client ids.
- **Headers:** strict CSP (no `unsafe-inline`), `frame-ancestors 'none'`, HSTS, nosniff, Referrer-Policy, Permissions-Policy, COOP.
- **Abuse controls:** per-IP rate limiting (stricter on chat) keyed on the non-spoofable right-most `X-Forwarded-For` entry; one upvote per client per report.
- **Privacy:** health-related profile data is scoped per anonymous browser id. CORS is off unless origins are explicitly configured.
- **Error hygiene:** uniform `{"error": {code, message}}` responses; stack traces are logged, never returned.
- **LLM safety:** user text is never concatenated into the system instruction, the prompt resists injection, Gemini safety settings are on, output length is capped, and urgent symptoms get a medical-care disclaimer.
- Container runs as a non-root user.

## Efficiency

- Per-location TTL cache for telemetry (10 min) and geocoding (1 h); the air-quality and weather calls run concurrently.
- One pooled `httpx.AsyncClient` is shared across requests.
- SQLite work runs in a threadpool so it never blocks the event loop; indexed queries; aggregates are computed in SQL.
- The ML model is trained once at startup. Gzip compression; immutable caching for hashed assets.
- The frontend lazy-loads tabs, debounces city search, and aborts stale requests.

## Accessibility (WCAG 2.1 AA)

Semantic landmarks and skip link · WAI-ARIA tabs with keyboard navigation · labelled form controls · accessible modal dialog (focus trap, Escape, focus return) · `aria-live` chat log and AQI updates · charts with text alternatives and data tables · severity shown as text, never colour alone · visible focus rings · `prefers-reduced-motion` support · automated axe checks in tests · `eslint-plugin-jsx-a11y`.

## Testing

```powershell
# Backend (93 tests, ~96% coverage; network and Gemini are mocked)
python -m venv .venv
.\.venv\Scripts\pip install -r requirements-dev.txt
.\.venv\Scripts\python -m pytest --cov
.\.venv\Scripts\ruff check backend tests

# Frontend
cd frontend; npm ci; npm run lint; npm test; npm run build   # 54 tests incl. axe accessibility checks
```

CI (`.github/workflows/ci.yml`) runs lint, format check, tests (with a coverage gate) and the build on every push.

## Run locally

```powershell
cd frontend; npm ci; npm run build; cd ..
$env:GEMINI_API_KEY = "<your key>"   # optional; omit to use the local engine
.\.venv\Scripts\python -m uvicorn backend.main:app --port 8000
```

Then open http://127.0.0.1:8000. For hot reload, run `npm run dev` in `frontend/` (it proxies `/api` to port 8000). See `.env.example` for every setting.

## Deploy to Google Cloud Run

```powershell
gcloud services enable run.googleapis.com cloudbuild.googleapis.com secretmanager.googleapis.com
echo -n "<your key>" | gcloud secrets create gemini-api-key --data-file=-
gcloud run deploy urban-air-assistant --source . --region asia-south1 --allow-unauthenticated `
  --set-secrets GEMINI_API_KEY=gemini-api-key:latest --memory 1Gi
```

To use Vertex AI instead of a key, replace `--set-secrets` with
`--set-env-vars GOOGLE_GENAI_USE_VERTEXAI=true,GOOGLE_CLOUD_PROJECT=<project>,GOOGLE_CLOUD_LOCATION=us-central1`
and grant the service account `roles/aiplatform.user`.

## Assumptions and limitations

- The forecaster is trained on a **physics-informed synthetic dataset** (dispersion, inversion trapping, hygroscopic growth), not on historical station data. Its R² measures fit to that model, not field accuracy. Live Open-Meteo hourly forecasts are blended in when available.
- Impact figures (CO₂e, savings, mask filtration, purifier CADR) are **typical estimates** for guidance, not measurements. The cigarette equivalence uses the Berkeley Earth rule of thumb (22 µg/m³ PM2.5 for 24 h ≈ 1 cigarette).
- This is not medical advice. People with breathing difficulty should seek medical care.
- SQLite on Cloud Run is per-instance and ephemeral; production use would need Firestore or Cloud SQL, and Memorystore for shared rate limits.
