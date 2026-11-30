# DukaanMitra

**A voice-friendly business workspace for small shops in Bharat.** DukaanMitra keeps sales, stock, customers and udhaar (credit), expenses, suppliers, purchases, reports, demand forecasts, and purchase planning in one dashboard. An AI assistant can answer questions about a shop and prepare transactions for review.

The app accepts English, Hindi, and Hinglish requests. Voice input uses [Wispr Flow](docs/phase6-voice.md) to insert text into the assistant; the browser can read replies aloud. The website itself does not capture microphone audio.

## What you can do

| Area | Purpose |
| --- | --- |
| Dashboard and reports | See sales, gross profit, expenses, udhaar, stock alerts, trends, and product rankings. |
| Daily operations | Record sales, payments, inventory receipts, expenses, suppliers, and purchases. Import opening products or historical sales from CSV. |
| Business assistant | Ask shop-specific questions and review proposed transactions before they are saved. Owners can optionally enable limited Quick Action. |
| Demand forecasts | Estimate product demand for 7, 14, or 30 days and identify possible stockouts. |
| Purchase planner | Allocate a budget using forecasts, stock, and supplier quotes. Approving a plan does not place an order. |
| Notifications | Check low-stock, near-expiry, and overdue-credit alerts. Scheduled generation is optional. |
| Shop access | Manage shop membership; business data stays scoped to the selected shop. |

After signing in, **Explore demo shop** creates a separate shop with synthetic kirana data for your account.

## Quick start with Docker Desktop

Install Docker Desktop with Linux containers and Docker Compose v2. Open this repository in VS Code and use its PowerShell terminal:

```powershell
Copy-Item .env.example .env
```

Edit the new `.env` file:

1. Replace `POSTGRES_PASSWORD` with a local password. Replace the example password in both `DATABASE_URL` and `AUTH_DATABASE_URL` with the **same** value. URL-encode special characters in URL passwords.
2. Replace `BETTER_AUTH_SECRET` with a unique random value of at least 32 characters. Generate one with `node -e "console.log(require('node:crypto').randomBytes(32).toString('hex'))"`.
3. Leave OpenAI, Google, and SMTP fields empty for the first run. The assistant uses an offline mock without an OpenAI API key.

Start the stack:

```powershell
docker compose up --build -d
docker compose ps
```

Open [DukaanMitra](http://localhost:3000), register with email and password, create a shop, then select **Open dashboard**. You can create the demo shop to explore without entering products. API documentation is at [localhost:8000/docs](http://localhost:8000/docs).

Compose starts PostgreSQL, Redis, FastAPI, and Next.js. It runs the authentication and business database migrations automatically. The first build can take several minutes.

To stop the containers while keeping local database data, run `docker compose down`.

## Optional integrations

Put these values in the local, Git-ignored `.env` file. Never commit live credentials.

| Feature | `.env` values | Extra setup |
| --- | --- | --- |
| AI model | `OPENAI_API_KEY`, optionally `OPENAI_MODEL` | `LLM_PROVIDER=auto` uses the model when a key is present; `LLM_PROVIDER=mock` forces offline behavior. |
| Google sign-in | `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` | Add `http://localhost:3000/api/auth/callback/google` as a Google OAuth redirect URI. |
| Password reset email | `SMTP_HOST`, `SMTP_PORT`, `SMTP_FROM`, usually `SMTP_USER` and `SMTP_PASSWORD` | Configure an SMTP account that permits application email. |
| Scheduled alerts | No new secret | Run `docker compose --profile schedule up --build -d`, then enable scheduling in each shop. |

To test password reset without sending real email, run `docker compose -f docker-compose.yml -f docker-compose.mail.yml up --build -d` and open the [Mailpit inbox](http://localhost:8025). The base stack's **Check now** notification action works without the scheduler.

For Vercel, Render, Neon, and Upstash, follow the [cloud deployment guide](DEPLOYMENT.md). For a single Docker host and public domain, follow the [Docker-host deployment guide](docs/deployment-guide.md) and [.env.production.example](.env.production.example). A live deployment still requires your own service accounts, domain, and credentials.

## How it works

```mermaid
flowchart LR
  Browser[Shopkeeper browser] --> Web[Next.js dashboard and Better Auth]
  Web --> API[FastAPI business API]
  Web --> DB[(PostgreSQL)]
  API --> DB
  API --> Cache[(Redis)]
  Worker[Optional alert worker] --> Cache
  Worker --> DB
```

Next.js handles public pages, authentication, and the persistent shop dashboard. FastAPI owns shop operations, assistant tools, forecasting, planning, and alerts. PostgreSQL stores accounts and business records; Redis supports caching, rate limits, and optional background jobs. Every shop API request checks the user's membership. Read [architecture](docs/architecture.md) and [authentication and tenancy](docs/auth-and-tenancy.md) for details.

## Useful commands

Run from the repository root in PowerShell:

```powershell
# Check health.
Invoke-RestMethod http://localhost:3000/api/health/ready
Invoke-RestMethod http://localhost:8000/health/ready
docker compose ps

# Inspect startup problems.
docker compose logs --tail=100 frontend backend

# Frontend checks; Node.js 22+ and npm are required outside Docker.
npm ci
npm run lint
npm run typecheck
npm run build
```

For backend development outside Docker, use Python 3.11–3.13. From `services/backend`, create a virtual environment, install `.[dev]`, then run `python -m ruff check app tests` and `python -m pytest -q`. See [testing and security](docs/phase10-testing-security.md) for the smoke checks. Dependencies are locked in `package-lock.json` and `services/backend/requirements.lock`.

## Guides

- [Business operations and CSV imports](docs/phase3-operations.md)
- [Dashboard and reports](docs/phase4-dashboard.md)
- [Assistant and confirmation flow](docs/phase5-assistant.md)
- [Voice setup](docs/phase6-voice.md)
- [Demand forecasting](docs/phase7-forecasting.md)
- [Purchase planning](docs/phase8-purchase-planning.md)
- [Notifications](docs/phase9-notifications.md)
- [Performance](docs/performance.md)
- [Database design](docs/database-design.md)
- [Production deployment](docs/deployment-guide.md)
- [Demo walkthrough](docs/demo-runbook.md)
