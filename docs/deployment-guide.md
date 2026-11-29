# Phase 11: Docker host deployment

The production Compose file runs Next.js, FastAPI, private Redis, one-off auth and business migrations, and Caddy on a Docker host. It uses an external PostgreSQL database such as Neon. The optional worker and Beat retain the `jobs` and `schedule` profiles. No database, Redis or application port is published directly; Caddy is the public entry point on ports 80 and 443.

## 1. Prepare the host and database

Install Docker Engine with Compose v2 on a Linux host. Point the domain's A/AAAA record to that host, allow inbound TCP 80 and 443 and UDP 443, and keep the host's clock synchronized. Caddy obtains and renews the HTTPS certificate when DNS and ports are ready. Preserve its `caddy_data` volume across upgrades. [Caddy's HTTPS requirements](https://caddyserver.com/docs/automatic-https) describe the DNS, port and persistent-storage prerequisites.

Create a Neon project and a dedicated database or role for this app. Use a **direct** Neon endpoint for migrations and the application's current SQLAlchemy/asyncpg and LangGraph pools. Neon documents that schema migrations should use direct connections. [Neon connection guidance](https://neon.com/docs/connect/connection-pooling). Keep pool sizes modest for the chosen database plan. Neon requires TLS; the example uses `verify-full` for certificate and hostname verification. [asyncpg SSL modes](https://magicstack.github.io/asyncpg/current/api/index.html?highlight=ssl).

## 2. Configure secrets

On the host, copy `.env.production.example` to `.env.production`; this destination is gitignored. Set `APP_DOMAIN` to the public hostname without `https://`. Generate `BETTER_AUTH_SECRET` with at least 32 random characters. Set `DATABASE_URL` to the direct Neon URL with scheme `postgresql+asyncpg://` and query `ssl=verify-full`. Set `AUTH_DATABASE_URL` to the same direct database with scheme `postgresql://` and query `sslmode=verify-full`. Percent-encode special characters in URL passwords. The backend derives a psycopg checkpoint URL from `DATABASE_URL`, or you may set `CHECKPOINT_DATABASE_URL` explicitly.

The default `LLM_PROVIDER=auto` uses GPT when `OPENAI_API_KEY` is set and the offline mock otherwise. Set `LLM_PROVIDER=mock` for a deterministic offline demo. Configure an OpenAI model available to your account. Google login and password-reset SMTP are optional and need their respective credentials. For Google login, register `https://YOUR_DOMAIN/api/auth/callback/google` as the redirect URI.

## 3. Build, migrate and start

Run these commands from the repository root **on the Docker host**:

```bash
cp .env.production.example .env.production
# Edit .env.production with real values, then:
python deployment/preflight.py .env.production
docker compose --env-file .env.production -f docker-compose.production.yml config --quiet
docker compose --env-file .env.production -f docker-compose.production.yml up --build -d
docker compose --env-file .env.production -f docker-compose.production.yml ps
```

Compose runs `auth-migrate` and `backend-migrate` before the application starts. The frontend's production build uses same-origin `/api/v1` requests; Caddy routes those to FastAPI and all other app routes to Next.js. If you enable scheduled alerts, start one scheduler with `--profile schedule`. Avoid running more than one Beat instance.

## 4. Verify the public deployment

Check `https://YOUR_DOMAIN/api/health/ready`, `https://YOUR_DOMAIN/health/ready`, and `https://YOUR_DOMAIN/api/v1/status`; each should respond successfully over HTTPS. Register and sign in through the public site, confirm that a shop can be created, and verify that a second account cannot read it. Run the demo bootstrap below to create a separate synthetic shop and check JWT issuance, business API access and analytics. The script prompts for the demo password rather than taking it as a command-line argument.

```bash
python -m pip install httpx==0.28.1
python scripts/bootstrap_demo.py --base-url https://YOUR_DOMAIN --email demo@YOUR_DOMAIN
```

The bootstrap may be rerun for the same account; the demo shop is idempotent and uses a fixed random seed. Do not publish the demo password. Use a distinct production account and database for real merchants. Follow the [demo runbook](demo-runbook.md) for the five presentation scenarios.

## Operations and cost

Keep a backup/restore plan for the Neon database and the Redis volume, monitor Compose health and Caddy certificate logs, and update the pinned images and lockfiles with a test run before upgrading. The local `.env` stack remains the fast way to test changes. The production Compose file has no managed host, domain or database bundled; those costs depend on the provider. Neon publishes current [plan allowances and pricing](https://neon.com/pricing). Optional GPT requests are billed according to [OpenAI API pricing](https://platform.openai.com/pricing/). Wispr Flow is installed by the user on their own device; its [plans](https://docs.wisprflow.ai/articles/9559327591) are separate from the server. Caddy itself is open source; certificate issuance depends on public DNS and reachable ports.

## Deployment status

The production configuration can be validated locally with placeholder values. A live deployment, public authentication test and certificate check require the actual domain, a Docker host and Neon credentials supplied on that host. Do not mark those checks complete until they have run there.
