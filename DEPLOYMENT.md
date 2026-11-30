# DukaanMitra cloud deployment runbook

Target: Next.js and Better Auth on Vercel; FastAPI and LangGraph in a Render Docker web service; PostgreSQL on Neon; Redis over TLS on Upstash. The code is hosted on GitHub. Wispr Flow runs on the user's computer, and browser speech synthesis provides voice output.

**Status:** The deployment procedure is documented and local builds have passed. No Vercel, Render, Neon, or Upstash deployment is claimed here. Mark each cloud check only after testing the public services.

## Before you start

Use the GitHub repository's `main` branch and create accounts with Neon, Upstash, Render, Vercel, and the OpenAI API. Decide whether the canonical frontend origin will be a Vercel production URL or your own domain. Reserve a separate test shop and test accounts. Keep all credentials in provider environment settings or Git-ignored local files; rotate credentials previously shared in chat or other non-secret channels. Do not put a Neon URL, Redis token, OAuth secret, SMTP password, or OpenAI key in GitHub source or a `NEXT_PUBLIC_` variable.

Follow Steps 1–10 in order. If a verification fails, resolve it before configuring the next service. The existing [GitHub Actions CI workflow](.github/workflows/ci.yml) runs on push and pull requests; check the repository's **Actions** tab for a green run before deploying a commit.

## Step 1 — Production readiness

### Runtime map

| Component | Code | Production destination |
| --- | --- | --- |
| Web pages, Google/email login, JWT issuer, password-reset mail | `apps/web` | Vercel Next.js project |
| Shop API, assistant graph, forecasts, OR-Tools planner, notifications | `services/backend` | Render Docker web service |
| Better Auth tables, business tables, LangGraph checkpoints | Better Auth migrations; Alembic; graph startup | Neon PostgreSQL |
| API rate limits, analytics cache, optional Celery broker | `REDIS_URL` | Upstash Redis TCP/TLS endpoint |
| Scheduled notification worker and Beat | `services/backend/app/modules/notifications/tasks.py` | Optional; not part of the first deployment |

Browser business calls go directly to `NEXT_PUBLIC_API_URL/api/v1` with a short-lived JWT from Better Auth. CORS must allow the exact Vercel production origin. Render verifies the JWT against Vercel's `/api/auth/jwks`; shop membership is checked on each request. The public frontend and API have different origins, but the browser sends the JWT in an Authorization header, so the API does not need the Better Auth session cookie. The session cookie stays on the frontend origin.

### Changes prepared in this step

- The backend Docker command now binds to Render's `PORT`, falling back to 8000 for the existing local Compose stack.
- The frontend readiness check can use `NEXT_PUBLIC_API_URL` when there is no private `BACKEND_INTERNAL_URL`.
- A Vercel build without `NEXT_PUBLIC_API_URL` now fails clearly instead of shipping browser requests to localhost.

### Configuration and deployment risks found

1. **The existing `docker-compose.production.yml` is for a single Docker host with Caddy.** Do not deploy that Compose file to Vercel or Render. Keep it as a separate supported deployment option.
2. **Render must build from the repository root.** Its backend Dockerfile copies `services/backend` paths relative to the root. Set Dockerfile path to `services/backend/Dockerfile` and Docker build context/root directory to the repository root.
3. **Vercel must build the npm workspace.** The Next.js app is `apps/web`; the lockfile and workspace definition are at the repository root. Set the project root to `apps/web` and verify Vercel detects the root lockfile/workspace. Do not move secrets or duplicate package files to make the build pass.
4. **Neon needs separate URL formats.** FastAPI and Alembic use `postgresql+asyncpg://`; Better Auth uses `postgresql://`; LangGraph uses psycopg. Set TLS parameters for each driver. Run both migration systems before accepting traffic. The graph creates/checks its checkpoint schema on API startup.
5. **Connection counts matter.** The API has a SQLAlchemy pool plus a LangGraph pool; Vercel creates Better Auth pools per serverless instance. Start with small pool settings and check the Neon connection limit before adding traffic.
6. **Redis is a required dependency today.** The API readiness endpoint checks it, rate limiting uses it, and analytics caching uses it. Configure a Redis-compatible TCP/TLS URL (`rediss://`), not Upstash's REST URL.
7. **A free Render web service sleeps after idle time.** First API calls and streaming can incur a cold start. Its ephemeral filesystem is acceptable because durable state is in Neon and Redis. A persistent Celery worker/Beat is not included on the free web-service plan; manual **Check now** alerts remain functional.
8. **Email sending lives on Vercel.** Google sign-in requires OAuth credentials. Password reset requires working SMTP credentials; verify delivery from the deployed Next.js function. Render's free-service SMTP port block does not affect the current mail code.
9. **Use stable HTTPS origins.** Set `BETTER_AUTH_URL` and `AUTH_ISSUER` to the final Vercel origin, `AUTH_JWKS_URL` to that origin plus `/api/auth/jwks`, `CORS_ORIGINS` to the exact frontend origin, and `NEXT_PUBLIC_API_URL` to the Render HTTPS origin. Preview deployments need separately approved CORS origins or a separate test environment.
10. **Avoid publishing development secrets.** `.env` and `.env.production` are Git-ignored. Use each cloud dashboard's secret/environment settings. Rotate any credential that has been shared outside a secret store.

### Local gate before creating cloud resources

From the repository root:

```powershell
npm ci
npm run lint
npm run typecheck
npm run build
docker compose build backend
docker compose up -d
Invoke-RestMethod http://localhost:3000/api/health/ready
Invoke-RestMethod http://localhost:8000/health/ready
```

The two readiness endpoints must return 200. This gate verifies the source and local stack; it is not proof that cloud deployment works.

### Step 1 completion record

- [x] Inspected application routes, auth and JWT wiring, API client, backend startup, database/Redis pools, Dockerfiles, migrations, notification tasks, and environment templates.
- [x] Prepared deterministic URL/port fixes.
- [x] Frontend lint, typecheck, and production build passed. Backend Docker image built. The existing local Compose services returned ready from both health endpoints. The currently running containers have not been replaced with this commit.
- [x] A simulated Vercel build without `NEXT_PUBLIC_API_URL` failed with the intended configuration error.
- [ ] Record the final frontend origin (Vercel URL or custom domain) before setting OAuth, JWT issuer, and CORS.

## Step 2 — Create Neon PostgreSQL and migrate it

1. In the [Neon console](https://console.neon.tech/), select **New project**, name it `dukaan-mitra`, choose a region close to your Render service (and preferably Vercel functions), and leave the default branch/database unless you need isolation. The existing project already has Better Auth, Alembic, and LangGraph schemas; do not enable Neon's managed auth product for this app.
2. Open **Connect**. Copy the **direct** connection string (host normally lacks `-pooler`) for migrations, FastAPI, and checkpoints. Copy the **pooled** string (host normally contains `-pooler`) for Vercel's serverless Better Auth connections. Keep both private. Prefer a dedicated database role with only the permissions this app needs.
3. Use URL-encoded passwords. Set `DATABASE_URL` to the direct URL with `postgresql+asyncpg://` and `?ssl=verify-full`. Set `AUTH_DATABASE_URL` to the pooled URL with `postgresql://` and `?sslmode=verify-full`. For the migration run only, override `AUTH_DATABASE_URL` with the **direct** URL. The API derives a direct psycopg checkpoint URL from `DATABASE_URL`; `CHECKPOINT_DATABASE_URL` is optional and must use `postgresql://...?...sslmode=verify-full` if set. Remove Neon's `channel_binding` query parameter when adapting URLs to drivers that reject it.

   **Do not paste the same URL into `DATABASE_URL` and `CHECKPOINT_DATABASE_URL`.** They may point to the same Neon database, but `DATABASE_URL` uses SQLAlchemy's `postgresql+asyncpg://` driver prefix while explicit checkpoint URLs must use psycopg's `postgresql://` prefix. The simplest Render configuration is to **delete `CHECKPOINT_DATABASE_URL` entirely**; the backend converts `DATABASE_URL` automatically. A checkpoint URL beginning `postgresql+asyncpg://` makes psycopg reject the connection and the API fail startup with a pool timeout.
4. Keep connection pools small initially: `DB_POOL_SIZE=2`, `DB_MAX_OVERFLOW=1`, `CHECKPOINT_POOL_SIZE=2` on Render and `AUTH_DB_POOL_MAX=1` on Vercel. Review Neon connection metrics after deployment.

Run the two migrations **once** from a trusted computer or CI job before opening the application. Create a Git-ignored `.env.deploy` at the repository root with the direct Neon URLs and the required auth variables; do not add it to Git. For example, its keys are `DATABASE_URL`, `AUTH_DATABASE_URL`, `BETTER_AUTH_SECRET`, and `BETTER_AUTH_URL`. The actual values must be entered privately.

```powershell
# From the repository root; requires Node.js 22+, npm, and Docker Desktop.
npm ci
node --env-file=.env.deploy --import tsx apps/web/scripts/migrate-auth.ts
docker build -f services/backend/Dockerfile -t dukaan-api-migrate .
docker run --rm --env-file .env.deploy dukaan-api-migrate alembic upgrade head
```

For the first command, `AUTH_DATABASE_URL` in `.env.deploy` must point to Neon's **direct** endpoint. After migrations, use the pooled endpoint in Vercel. Better Auth owns its user/session/account/JWKS tables; Alembic owns business tables. On first successful API startup, `AsyncPostgresSaver.setup()` prepares LangGraph checkpoints in Neon. There is no separate seed migration: create a shop through onboarding, or use **Explore demo shop** for isolated synthetic data. Never seed demo data into a real merchant shop.

**Verify:** Neon **Tables** shows auth tables, business tables, and `alembic_version`; after the API starts, checkpoint tables appear. Do not copy the local database or local secrets into Neon. [Neon connection guidance](https://neon.com/docs/connect/connection-pooling).

## Step 3 — Create Upstash Redis

1. In the [Upstash console](https://console.upstash.com/redis), create a Redis database in a region near Render.
2. Copy the **Redis TCP/TLS endpoint, port, and token** from the database's connection page. The app uses redis-py and Celery's Redis transport; the REST URL and REST token alone are not a replacement.
3. Set Render `REDIS_URL` to a TLS URL such as `rediss://default:<TOKEN>@<HOST>:<PORT>?ssl_cert_reqs=required` (use the username shown by Upstash, if different). Percent-encode special characters in the token.
4. After deployment, `GET /health/ready` must report both database and Redis as ready. API rate limits and analytics cache depend on Redis. [Upstash TLS/Celery example](https://upstash.com/docs/redis/integrations/celery).

## Step 4 — Environment variable map

Set values in **Vercel → Project → Settings → Environment Variables** or **Render → Web Service → Environment**. Use the production environment, and redeploy after a change. `Secret` means never prefix it with `NEXT_PUBLIC_`, commit it, or show it in screenshots/logs. Examples are formats, not usable credentials.

### Vercel (Next.js and Better Auth)

| Variable | Purpose and where to obtain it | Visibility | Example format |
| --- | --- | --- | --- |
| `NEXT_PUBLIC_API_URL` | Public Render HTTPS origin from the Render service page; embedded in browser bundle at build time. | Public | `https://dukaan-api.onrender.com` |
| `BETTER_AUTH_URL` | Canonical Vercel production origin; use your custom domain after attaching it. | Server, non-secret | `https://shop.example.com` |
| `BETTER_AUTH_SECRET` | Stable signing/encryption secret; generate with `node -e "console.log(require('node:crypto').randomBytes(32).toString('hex'))"`. Keep the same across redeploys. | Secret | 64 hex characters |
| `AUTH_DATABASE_URL` | Neon **pooled** PostgreSQL connection string for serverless auth requests. | Secret | `postgresql://USER:PASSWORD@HOST-pooler/DB?sslmode=verify-full` |
| `AUTH_DB_POOL_MAX` | Maximum pg connections per function instance; start small. | Server, non-secret | `1` |
| `GOOGLE_CLIENT_ID` | Google Cloud Console → APIs & Services → Credentials → OAuth web client; optional but required for Google login. | Server, non-secret | `123...apps.googleusercontent.com` |
| `GOOGLE_CLIENT_SECRET` | Same OAuth client; optional. | Secret | OAuth client secret |
| `SMTP_HOST`, `SMTP_PORT` | SMTP provider settings for password reset; optional until reset email is enabled. | Server, non-secret | `smtp.gmail.com`, `587` |
| `SMTP_USER`, `SMTP_PASSWORD` | SMTP login or provider app password; optional. | Secret | Email/login and app password |
| `SMTP_FROM` | Verified sender address/name accepted by SMTP provider. | Server, non-secret | `DukaanMitra <no-reply@example.com>` |
| `BACKEND_INTERNAL_URL` | Optional server-side readiness URL. Leave unset on Vercel so it uses `NEXT_PUBLIC_API_URL`. | Server, non-secret | `https://dukaan-api.onrender.com` |

`NODE_ENV` and Vercel system variables are provided by the platform. Only `NEXT_PUBLIC_API_URL` is intentionally public. The Google ID is not a password, but it still belongs in Vercel's server environment because the current code reads it server-side. Changing `NEXT_PUBLIC_API_URL` requires a new Vercel build.

### Render (FastAPI and LangGraph)

| Variable | Purpose and where to obtain it | Visibility | Example format |
| --- | --- | --- | --- |
| `DATABASE_URL` | Neon **direct** URL for SQLAlchemy and Alembic; change scheme/query for asyncpg. | Secret | `postgresql+asyncpg://USER:PASSWORD@HOST/DB?ssl=verify-full` |
| `CHECKPOINT_DATABASE_URL` | Optional direct psycopg URL; normally omit and let code derive it. | Secret | `postgresql://USER:PASSWORD@HOST/DB?sslmode=verify-full` |
| `REDIS_URL` | Upstash Redis TCP/TLS URL. | Secret | `rediss://default:TOKEN@HOST:PORT?ssl_cert_reqs=required` |
| `ENVIRONMENT` | Runtime label from project configuration. | Non-secret | `production` |
| `CORS_ORIGINS` | Exact frontend HTTPS origin(s), comma-separated; no trailing slash. | Non-secret | `https://shop.example.com` |
| `AUTH_JWKS_URL` | Public Better Auth JWKS endpoint on Vercel. | Non-secret | `https://shop.example.com/api/auth/jwks` |
| `AUTH_ISSUER` | Must exactly match `BETTER_AUTH_URL`. | Non-secret | `https://shop.example.com` |
| `AUTH_AUDIENCE` | JWT audience configured in this codebase; leave fixed. | Non-secret | `dukaan-mitra-api` |
| `LLM_PROVIDER` | `auto` uses OpenAI when a key exists, otherwise mock; `mock` forces offline behavior. | Non-secret | `auto` |
| `OPENAI_API_KEY` | Create in the OpenAI API dashboard; required for real GPT responses. | Secret | `sk-...` |
| `OPENAI_MODEL` | Model enabled for your API project; code default is `gpt-6-luna`. | Non-secret | `gpt-6-luna` |
| `DB_POOL_SIZE`, `DB_MAX_OVERFLOW` | SQLAlchemy connection limits; start low on Neon Free. | Non-secret | `2`, `1` |
| `CHECKPOINT_POOL_SIZE` | LangGraph psycopg connection limit. | Non-secret | `2` |
| `PORT` | HTTP port Render forwards to the Docker service; default 10000 is supported by Dockerfile. | Non-secret | `10000` |
| `APP_NAME` | Optional FastAPI title. | Non-secret | `DukaanMitra API` |

`POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB`, and `AUTH_DATABASE_URL` in the base `.env.example` serve local Docker Compose. The Render API does not need those local Postgres container variables or `BETTER_AUTH_SECRET`. The Vercel app does not need `DATABASE_URL`, `REDIS_URL`, or `OPENAI_API_KEY`.

## Step 5 — Deploy the FastAPI Docker service on Render

1. In [Render Dashboard](https://dashboard.render.com/), choose **New → Web Service**, connect the GitHub repository `supritR21/dukaan-mitra`, and select the `main` branch.
2. Set **Language/Runtime** to **Docker**, **Root Directory** to the repository root (leave blank), **Dockerfile Path** to `services/backend/Dockerfile`, and Docker build context to `.`. Do not set a custom Docker command; the Dockerfile runs Uvicorn on `0.0.0.0:$PORT`.
3. Choose a region near Neon and Upstash. Choose **Free** for an initial demo, or a paid always-on service for predictable latency. In **Advanced**, set health check path to `/health/ready`. Add the Render variables from Step 4 before deploying.
4. Deploy. The first startup opens Neon pools and runs LangGraph checkpoint setup. If DB/Redis/JWKS settings fail, inspect **Logs**. Render Free has no one-off shell/job, so run migrations from Step 2 before relying on the app.
5. Record the assigned `https://...onrender.com` origin. Check `/health/live`, `/health/ready`, and `/api/v1/status` in a browser or with `Invoke-RestMethod`. A 200 readiness response proves database and Redis connectivity.

```powershell
Invoke-RestMethod https://YOUR-API.onrender.com/health/live
Invoke-RestMethod https://YOUR-API.onrender.com/health/ready
Invoke-RestMethod https://YOUR-API.onrender.com/api/v1/status
```

The image contains the locked Python dependencies, including LangGraph, OpenAI client, forecast libraries, and OR-Tools. The browser sends assistant streaming requests directly to Render; there is no Vercel streaming proxy. [Render Docker setup](https://render.com/docs/docker) and [health checks](https://render.com/docs/health-checks).

## Step 6 — Deploy Next.js on Vercel

1. In [Vercel Dashboard](https://vercel.com/dashboard), choose **Add New → Project**, import the same GitHub repository, select **Root Directory: `apps/web`**, **Framework Preset: Next.js**, and **Node.js: 22**. Keep the framework's default output directory. The repo's npm workspace and lockfile are at the root; verify the install log detects them.
2. Set all Vercel variables from Step 4 **before the first build**. Use the final production frontend origin for `BETTER_AUTH_URL`; if the custom domain is not ready, use the stable Vercel production URL first, then change all matching auth/CORS/OAuth settings together when switching domains.
3. Deploy. The app build runs `apps/web/scripts/next-runner.mjs` and requires `NEXT_PUBLIC_API_URL` on Vercel. Vercel does **not** run Better Auth migrations automatically; Step 2 covers them.
4. Open the deployment and verify `/api/health/live`, `/api/health/ready`, `/login`, and `/register`. If `/api/health/ready` is 503 while Render is sleeping, retry after its cold start and inspect Render readiness.
5. In **Project → Settings → Domains**, attach your custom domain if desired, follow the DNS instructions Vercel displays, and wait for valid HTTPS. Redeploy after updating environment variables.

```powershell
Invoke-RestMethod https://YOUR-FRONTEND/api/health/live
Invoke-RestMethod https://YOUR-FRONTEND/api/health/ready
```

The Vercel function must reach Neon's pooled endpoint from the internet. Serverless functions can multiply database connections; use `AUTH_DB_POOL_MAX=1` initially. [Vercel monorepos](https://vercel.com/docs/monorepos) and [environment settings](https://vercel.com/docs/environment-variables).

## Step 7 — Authentication and security

1. Make `BETTER_AUTH_URL` (Vercel) and `AUTH_ISSUER` (Render) the **same exact HTTPS origin**, with no trailing slash. Set `AUTH_JWKS_URL` to that origin plus `/api/auth/jwks`. Keep `AUTH_AUDIENCE=dukaan-mitra-api`. The backend verifies ES256 JWT signature, issuer, audience, and expiration, then checks shop membership.
2. Set `CORS_ORIGINS` to the exact Vercel origin. Add a separate preview origin only when you deliberately test that preview; do not use `*` for authenticated requests. Browser business calls use a bearer token, while Better Auth's session cookie stays on the Vercel origin.
3. In Google Cloud Console → **APIs & Services → Credentials**, create/edit a **Web application** OAuth client. Add `https://FRONTEND_DOMAIN` under Authorized JavaScript origins and `https://FRONTEND_DOMAIN/api/auth/callback/google` under Authorized redirect URIs. Enter its ID/secret in Vercel, redeploy, and test a new Google sign-in.
4. Set a stable, random `BETTER_AUTH_SECRET`. Do not reuse the local secret. Changing the production secret invalidates existing sessions. Never expose Neon, Redis, OpenAI, OAuth secret, SMTP password, or auth secret through a `NEXT_PUBLIC_` variable.
5. Password reset uses Nodemailer in the Vercel app. Configure SMTP only after checking the provider's verified sender and outbound connection from Vercel. Test an actual reset email and link. If SMTP is unreliable, use a transactional email HTTPS API in a later code change; do not claim reset is working until delivery succeeds.

## Step 8 — Background jobs and alerts

The base application generates notifications on demand through **Notifications → Check now**; this runs in FastAPI and needs no Celery worker. The optional Celery worker and Beat are only for timed generation. Render Free web services sleep and free background-worker/cron compute is unavailable, so leave `scheduled_enabled` off in production until an always-on worker and a single scheduler are deployed. A worker polling Upstash can also consume its command allowance. Avoid adding a second free web service just to simulate a worker. If scheduled alerts become essential, budget for a paid worker/cron option or implement a protected scheduled HTTP endpoint with replay protection and a suitable scheduler. [Render free limits](https://render.com/docs/free), [Upstash Celery guidance](https://upstash.com/docs/redis/integrations/celery).

## Step 9 — Public integration test

Use two new test accounts and a test shop, not real customer data. Record the date and result of each item:

- [ ] `https://FRONTEND/api/health/ready`, `https://API/health/ready`, and `https://API/api/v1/status` return 200 over HTTPS.
- [ ] Email registration, login, logout, and a page refresh work. If enabled, Google login and password reset work end to end.
- [ ] Account A creates a shop; account B cannot read or write its shop URL/API data.
- [ ] Create products, a supplier quote, a customer, sales, stock receipt, purchase, expense, udhaar entry, and repayment; confirm dashboard totals update without a manual hard reload.
- [ ] Ask Hindi, English, and Hinglish questions in the assistant. Confirm the response comes from the configured GPT provider, a proposed write requires review, rejection changes no records, and approval writes once.
- [ ] Start a second conversation, refresh the page, and confirm the history and checkpoint-backed state persist.
- [ ] Generate demand forecasts and a purchase plan. Confirm OR-Tools produces a feasible plan and approving it does not place an order.
- [ ] Check reports, financial analytics, and notifications **Check now**.
- [ ] On a supported device, use Wispr Flow to insert text into the focused assistant field. Test browser speech playback and language fallback.
- [ ] Confirm assistant streaming completes after a cold start and on a warm request. Inspect browser network errors, Render logs, and Vercel function logs.

The repository's CI already runs frontend lint/types/build, backend tests, and Docker integration smoke scripts on GitHub Actions. Those checks do not replace public URL tests.

## Step 10 — Troubleshooting and estimated costs

| Symptom | First checks |
| --- | --- |
| Neon connection failure | Direct versus pooled host, URL-encoded password, correct driver scheme, TLS query, Neon compute/connection limits, migration status. |
| Auth login works but API returns 401 | Exact `BETTER_AUTH_URL`/`AUTH_ISSUER`, public JWKS URL, stable secret, clock skew, JWT audience, Vercel production deployment protection. |
| Browser CORS error | `CORS_ORIGINS` must exactly match browser Origin; HTTPS and no trailing slash. Redeploy Render. |
| Vercel build failure | `NEXT_PUBLIC_API_URL` present at build, Node 22, root `apps/web`, root workspace lockfile, no output-directory override. |
| Render Docker build/port failure | Root `.`, Dockerfile `services/backend/Dockerfile`, `PORT`/0.0.0.0 binding, image memory limits. |
| 503 health check | Database/Redis connectivity; inspect `/health/ready` response and Render logs. |
| Slow first request or stream interruption | Render Free cold start, timeouts in browser/proxy, Neon wake-up, API memory pressure. Move API to always-on compute if predictable latency is required. |
| Password reset timeout | SMTP credentials, provider sender verification, outbound network behavior in Vercel; test delivery separately. |
| Planner out-of-memory | Reduce concurrent requests or product count; Render Free has 512 MB RAM. Upgrade only after observing actual failure. |

As checked on **2026-11-30**, this is the approximate monthly budget for a small demo within free quotas:

| Service | Starting cost | Limit or likely extra cost |
| --- | --- | --- |
| [Vercel Hobby](https://vercel.com/docs/plans/hobby) | $0 | Personal/small-scale use and function/usage limits; review plan terms before commercial operation. |
| [Render Free](https://render.com/docs/free) API | $0 | 750 instance-hours per workspace; sleeps after 15 minutes idle and can cold start. Always-on service starts around [$7/month](https://render.com/pricing). |
| [Neon Free](https://neon.com/pricing) PostgreSQL | $0 | Currently 1 GB and 100 CU-hours per project. Monitor storage and compute. |
| [Upstash Free](https://upstash.com/pricing/redis) Redis | $0 | 250 MB and 500,000 commands/month. A Celery worker can consume commands quickly. |
| GitHub and GitHub Actions | Usually $0 within the account's included public-repository usage | Check repository visibility and Actions usage in GitHub Billing. |
| [OpenAI API](https://platform.openai.com/pricing/) | Usage-based; no fixed monthly minimum assumed | `gpt-6-luna` token charges are separate from ChatGPT. Set an API budget. |
| Domain, SMTP, Wispr Flow | Provider-dependent | Domain renewal, email delivery, and device-side voice plan are separate from hosting. |

Thus the hosting subtotal can start at **$0/month**, while real GPT calls and optional domain/email/voice services are extra. Check each provider's current dashboard before committing to a plan, and set spending alerts where offered.

### Sources checked for Step 1

- [Vercel monorepos](https://vercel.com/docs/monorepos)
- [Vercel build settings](https://vercel.com/docs/builds/configure-a-build)
- [Render Docker deployment](https://render.com/docs/docker)
- [Render port binding](https://render.com/docs/web-services#port-binding)
- [Render free-service limits](https://render.com/docs/free)
- [Render SMTP restrictions](https://render.com/articles/can-i-send-email-over-smtp-from-render)
- [Upstash Celery/TLS guidance](https://upstash.com/docs/redis/integrations/celery)
