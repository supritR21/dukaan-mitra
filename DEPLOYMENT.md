# DukaanMitra cloud deployment runbook

Target: Next.js and Better Auth on Vercel; FastAPI and LangGraph in a Render Docker web service; PostgreSQL on Neon; Redis over TLS on Upstash. The code is hosted on GitHub. Wispr Flow runs on the user's computer, and browser speech synthesis provides voice output.

**Status:** Step 1 (production readiness) is prepared and locally verified. No Vercel, Render, Neon, or Upstash deployment is claimed here. Complete each cloud step and record its verification before treating the application as public and ready.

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
- [ ] User confirms the target frontend domain and proceeds to Step 2.

## Remaining stages

The following sections will be filled and verified in order as the corresponding service is configured:

2. Neon project, TLS URLs, migrations, checkpoints, and initial shop data.
3. Upstash Redis TCP/TLS connection and API readiness.
4. Exact Vercel and Render environment variable matrix.
5. Render Docker service and public API checks.
6. Vercel monorepo build and frontend checks.
7. Better Auth, Google OAuth, JWT, CORS, HTTPS, and email checks.
8. Scheduled alert strategy without a paid worker.
9. End-to-end feature verification.
10. Troubleshooting, current quotas, and monthly cost comparison.

### Sources checked for Step 1

- [Vercel monorepos](https://vercel.com/docs/monorepos)
- [Vercel build settings](https://vercel.com/docs/builds/configure-a-build)
- [Render Docker deployment](https://render.com/docs/docker)
- [Render port binding](https://render.com/docs/web-services#port-binding)
- [Render free-service limits](https://render.com/docs/free)
- [Render SMTP restrictions](https://render.com/articles/can-i-send-email-over-smtp-from-render)
- [Upstash Celery/TLS guidance](https://upstash.com/docs/redis/integrations/celery)
