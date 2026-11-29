# DukaanMitra

Voice-first AI business partner for small retailers in Bharat. **Phases 1–10 are implemented. Phase 11 has a production deployment package, pending a live host and domain check.** The app includes authentication, shop onboarding, core operations, dashboard, confirmation-based assistant, browser voice playback with Wispr Flow guidance, demand forecasts, purchase planning, notifications, and security checks.

## Run locally

Prerequisites: Docker Desktop with Linux containers and Docker Compose v2. For development outside Docker, use Node.js 22+ and Python 3.11–3.13.

```powershell
Copy-Item .env.example .env
# Edit .env: set a unique POSTGRES_PASSWORD in all database URLs and a random BETTER_AUTH_SECRET.
docker compose up --build -d
```

Open [http://localhost:3000](http://localhost:3000), register with email and password or Google, and create a shop. The onboarding form accepts opening products manually or through a CSV. Open a shop and choose **Open dashboard** for overview metrics and dedicated product, supplier, stock, sale, customer credit, expense, purchase and report pages. Choose **Demand forecasts** to generate 7, 14 or 30-day estimates, **Smart Purchase Planner** for budgeted recommendations, and **Notifications** to check business alerts. The assistant button at the bottom right opens a conversation over any shop page, so you can ask questions or review transactions while viewing your business data. Its expand button opens the full assistant page. Open [Voice setup](http://localhost:3000/voice/setup) for Wispr Flow instructions and a practice field. The **Explore demo shop** action creates a separate, synthetic kirana shop for the signed-in user. FastAPI docs are at [http://localhost:8000/docs](http://localhost:8000/docs).

Compose runs `auth-migrate` and `backend-migrate` automatically before starting the app. Better Auth owns its user, session, account, verification and JWKS tables. Alembic owns the shop and business tables. The demo action seeds only that user's shop; it is idempotent for the same user.

### Optional sign-in and email settings

Email/password sign-in works with the default stack. To enable Google sign-in, set `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET` in `.env`; configure the Google redirect URI as `http://localhost:3000/api/auth/callback/google`. To enable password reset, set `SMTP_HOST`, `SMTP_PORT`, `SMTP_FROM` and, when required, `SMTP_USER` and `SMTP_PASSWORD`.

For a local password-reset inbox, use the optional Mailpit override:

```powershell
docker compose -f docker-compose.yml -f docker-compose.mail.yml up --build -d
```

Mailpit's inbox is at [http://localhost:8025](http://localhost:8025). Its email links point to the local Next.js app. No real email is delivered by Mailpit.

### Check the stack

```powershell
Invoke-RestMethod http://localhost:8000/health/live
Invoke-RestMethod http://localhost:8000/health/ready
Invoke-RestMethod http://localhost:3000/api/health/live
Invoke-RestMethod http://localhost:3000/api/health/ready
docker compose ps
```

The readiness endpoints return 503 if a required service is unavailable. PostgreSQL and Redis stay private to the base Compose network.

## Development and verification

```powershell
npm ci
npm run lint
npm run typecheck
npm run build
cd services/backend
python -m venv .venv
.venv\Scripts\python -m pip install '.[dev]'
.venv\Scripts\python -m ruff check app tests
.venv\Scripts\python -m pytest -q
```

With the Compose stack running, run the API smoke check from the repository root. It creates two random test accounts, a test shop and an isolated demo shop in the local database:

```powershell
services\backend\.venv\Scripts\python scripts\smoke_phase2.py
services\backend\.venv\Scripts\python scripts\smoke_phase3.py
services\backend\.venv\Scripts\python scripts\smoke_phase4.py
services\backend\.venv\Scripts\python scripts\smoke_phase5.py
services\backend\.venv\Scripts\python scripts\smoke_phase6.py
services\backend\.venv\Scripts\python scripts\smoke_phase7.py
services\backend\.venv\Scripts\python scripts\smoke_phase8.py
services\backend\.venv\Scripts\python scripts\smoke_phase9.py
services\backend\.venv\Scripts\python scripts\smoke_phase10.py
Get-Content scripts\validate_demo_data.py -Raw | docker compose exec -T backend python -
```

When the Mailpit override is running, also run `services\backend\.venv\Scripts\python scripts\smoke_password_reset.py`. CI runs lint, types, voice tests, build, backend tests, the Phase 2–10 smoke checks, password reset, and demo-data validation. Frontend dependencies are locked in `package-lock.json`; production Python dependencies are locked in `services/backend/requirements.lock`. After editing `pyproject.toml`, regenerate the latter with `pip-compile --strip-extras --output-file requirements.lock pyproject.toml`.

## Phase 3 operations

The workspace accepts live sales with mixed cash, UPI and credit payments, first-expiry stock deductions, customer repayments, purchase receiving, expenses and printable HTML invoices. Financial and inventory mutations require an `Idempotency-Key` header through the REST API; the forms generate one automatically. The historical-sales CSV importer records past revenue, cost and credit without deducting current stock. See [Phase 3 operations](docs/phase3-operations.md) for the API map, CSV format and metric definitions.

The product CSV import on onboarding creates opening inventory. See [architecture](docs/architecture.md), [database design](docs/database-design.md) and [authentication and tenancy](docs/auth-and-tenancy.md).

## Phase 4 dashboard

The overview shows today's sales and gross profit, monthly expenses, outstanding udhaar, stock alerts, a sales chart, and top products. Each management area has its own route. Reports have date and category filters, a chart, product rankings, and financial metrics. The business workspace offers Hindi and English language selection. See [Phase 4 dashboard](docs/phase4-dashboard.md) for details.

## Phase 5 assistant

The assistant accepts typed Hindi, English, and Hinglish requests. It reads shop data through scoped business tools and prepares proposed sales, stock receipts, credit changes, expenses, and supplier payments for review. Writes require review by default; owners can enable Quick Action for one clear transaction under a chosen value limit. Rejections leave business data unchanged. Conversation state and graph checkpoints persist in PostgreSQL. The provider defaults to `auto`: it uses GPT structured extraction when `OPENAI_API_KEY` is set and the offline mock otherwise. Set `LLM_PROVIDER=mock` only for deterministic offline development. Product aliases and the owner-controlled Quick Action preference are available in the shop UI. See [Phase 5 assistant](docs/phase5-assistant.md) for commands, endpoints, and limitations.

## Phase 6 voice

Install Wispr Flow on the shopkeeper's Windows or Mac computer using the [voice setup page](http://localhost:3000/voice/setup). Focus the assistant message box, use Flow's configured shortcut, review the inserted text, and submit it. The site does not access the microphone. Browser speech synthesis can read assistant responses aloud; controls enable or disable automatic playback, stop speech, replay the latest response, or play a selected message. If a Hindi voice is unavailable, the UI explains the fallback. See [Phase 6 voice](docs/phase6-voice.md).

## Phase 7 forecasting

The forecasting page generates and saves daily product demand estimates, indicative ranges, stockout dates and replenishment quantities. It selects among moving average, exponential smoothing, weekday seasonal average, ridge regression and a previous-year seasonal baseline when comparable history exists, using rolling-origin validation. Sparse products show a category proxy or an explicit insufficient-history state. The assistant accepts requests such as “Forecast rice demand next week.” See [Phase 7 forecasting](docs/phase7-forecasting.md) for API details and limitations.

## Phase 8 smart purchase planning

The Smart Purchase Planner converts fresh forecasts, usable stock and supplier quotes into a constrained plan for a chosen budget and 7, 14 or 30-day horizon. OR-Tools CP-SAT chooses suppliers, pack counts and expected additional sales. The shopkeeper can choose expected profit, revenue, essential availability or lower overstock risk, set essential products and optional storage or shelf-life limits, then review, edit, approve or reject the saved plan. Approval records the decision but creates no order. See [Phase 8 purchase planning](docs/phase8-purchase-planning.md).

## Phase 9 proactive alerts and background jobs

The Notifications inbox creates low-stock, near-expiry and overdue-credit alerts from each shop's current data. Owners can choose alert types, daily and weekly summaries, and scheduled generation. **Check now** works with the base stack. To enable generation at 08:00 Asia/Kolkata, run `docker compose --profile schedule up --build -d` and enable **Scheduled generation** for each participating shop. The `jobs` profile starts only the worker, so tasks can be queued manually. The worker and scheduler are optional and can be stopped without stopping the web app or API. See [Phase 9 notifications](docs/phase9-notifications.md).

## Phase 10 testing and security

The backend now serializes financial retries with the same idempotency key before executing a write, limits authenticated API requests per user through Redis, and treats assistant history and catalog text as untrusted input. The Phase 10 smoke test checks concurrent sales, duplicate retries, expired stock, authorization, CORS, and rate limits against PostgreSQL and Redis. See [Phase 10 testing and security](docs/phase10-testing-security.md).

The business workspace loads section data and long lists on demand. Analytics use database aggregation and a short-lived, shop-scoped Redis cache with write invalidation. See [Performance](docs/performance.md) for behavior and verification.

## Phase 11 production deployment

A separate [production Compose file](docker-compose.production.yml) runs the app behind Caddy HTTPS with an external Neon-compatible PostgreSQL database. Copy [.env.production.example](.env.production.example) to a private `.env.production` on the Docker host. Follow the [deployment guide](docs/deployment-guide.md) for migrations, public authentication checks, optional services, and reproducible demo-account setup. The [demo runbook](docs/demo-runbook.md) walks through the five hackathon scenarios. The repository contains the deployment package; a live deployment still needs a domain, host access, and database credentials.
