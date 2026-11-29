# DukaanMitra architecture

## Delivery sequence

Phase 1 established the Next.js, FastAPI, PostgreSQL and Redis runtime, health checks and CI. Phase 2 added Better Auth, verified JWTs, membership-based tenant access, Alembic migrations, onboarding and isolated demo data. Phase 3 implements business transaction services, REST APIs and normal forms. Phase 4 adds dedicated management routes, a responsive dashboard, translations, TanStack Query and charts. Phase 5 introduced the assistant and approval workflow. Phase 6 adds Wispr Flow onboarding and browser speech output. Phase 7 adds demand forecasts. Phase 8 adds constrained purchase optimization. Phase 9 adds an alert inbox and optional jobs. Phase 10 adds concurrency and security checks. Phase 11 adds a portable production configuration and deployment guide.

**Phases 1–10 are implemented.** Phase 11's live deployment and public authentication check require a host, domain and external database.

## Runtime boundaries

```mermaid
flowchart LR
  Browser[Shopkeeper browser] --> Web[Next.js App Router and Better Auth]
  Web --> API[FastAPI /api/v1]
  Web --> PG[(PostgreSQL auth tables)]
  API --> PG2[(PostgreSQL business tables)]
  API --> Redis[(Redis)]
  API --> Graph[LangGraph domain workflow]
  Beat[Optional Celery Beat] --> Redis
  Redis --> Worker[Optional Celery worker]
  Worker --> PG2
```

The browser requests a short-lived JWT from Better Auth using its session cookie and presents that token to FastAPI. FastAPI verifies the ES256 signature against Better Auth's JWKS, as well as issuer, audience and expiration. The token establishes user identity; every shop-scoped request also looks up a membership in PostgreSQL. A shop ID in the path is only a selector, never authorization. Owners and employees can use the Phase 3 business operations; only an owner can add employees. Redis enforces per-user authenticated API request limits.

Better Auth migrates its own schema. Alembic migrates business tables and excludes Better Auth tables from autogeneration. Both use the same PostgreSQL instance today and retain separate migration ownership. Frontend and backend communicate over the private Compose network; browsers reach the API through the published local port. The base Compose file publishes only the web and API ports.

Business modules follow router → service → database today. The shop service writes onboarding, categories, products and opening inventory in one transaction. Phase 3 mutations use typed inputs, shop-scoped queries, PostgreSQL row locks for stock and credit, and durable idempotency records. Sales allocate unexpired batches first-expiry first-out and commit sale items, payments, stock movements and credit entries together. The demo seed creates an isolated shop with a fixed random seed and about 20 months of sales. Assistant tools use these business operations through typed, shop-scoped calls with a confirmation interrupt. Deterministic code owns money, stock, credit, forecasting calculations and purchase planning constraints. Forecast runs aggregate historical sales and save per-product estimates in PostgreSQL. The planner uses OR-Tools CP-SAT and saves a shop-scoped recommendation; plan approval does not create a supplier order. Phase 9 alert generation reads these business records and inserts shop-scoped inbox entries with a database deduplication key. It runs on request in the base stack or through optional Celery worker and Beat services.

## Health and diagnostics

`GET /health/live` reports that the API process responds. `GET /health/ready` checks PostgreSQL and Redis and returns 503 if either fails. `GET /api/v1/status` verifies versioned routing. Next.js provides its own liveness and readiness routes. Structured JSON logs and `X-Request-ID` support tracing. CORS is restricted to configured origins.

## Current limits

The business workspace has shop-scoped query caching, dedicated management routes, date and category filtered analytics, and language selection. Google OAuth requires a Google application and redirect configuration; password reset requires SMTP. Neither external service is bundled in the core stack.
