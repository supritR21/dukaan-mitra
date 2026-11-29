# Phase 10: testing and security

## Automated coverage

Backend unit tests cover JWT signature, issuer, audience and expiry rejection; intent extraction in Hindi, English and Hinglish; provider failure propagation; rejected assistant responses; sparse forecasts; optimization constraints; overdue credit allocation; readiness; Neon URL conversion; and per-user API rate limiting. The browser voice tests cover language and voice selection. CI builds both applications and runs all unit checks plus PostgreSQL/Redis-backed smoke tests for Phases 2–10.

`scripts/smoke_phase10.py` uses real HTTP requests and isolated test accounts against the Compose stack. It verifies anonymous and cross-shop denial, CORS origin restrictions, two simultaneous requests with the same idempotency key returning one sale, two simultaneous distinct sales competing for the last unit, refusal to sell expired stock, and a 429 response at the assistant rate limit. Earlier phase smoke scripts cover FEFO deduction, insufficient inventory, credit repayments, financial totals, confirmation and rejection, multi-intent execution, insufficient-history forecasts, budget constraints and browser voice fallback.

Run locally after `docker compose up --build -d`:

```powershell
services\backend\.venv\Scripts\python -m pytest -q
npm run test:voice --workspace @dukaan-mitra/web
services\backend\.venv\Scripts\python scripts\smoke_phase10.py
```

## Security design

Better Auth issues a short-lived ES256 token; FastAPI verifies its signature and claims, then checks shop membership for every shop route. The API uses a Redis fixed-minute counter per authenticated user: 30 assistant requests, 120 other writes and 600 reads per minute. The response includes `Retry-After` when the limit is reached. Better Auth separately rate limits its client authentication endpoints in production. Caddy ignores untrusted incoming forwarded IP values and supplies its own before the request reaches Better Auth.

Financial writes use a durable PostgreSQL idempotency record and a transaction-scoped advisory lock for the shop/operation/key. Concurrent requests with the same key therefore return one result; different keys still compete under inventory row locks. A unique database key is a second line of defense. Sale creation deducts only unexpired batches. Credit repayment locks the customer and checks the current balance. The assistant receives no database credentials, extracts only typed intents, validates live shop records, and requires explicit approval before a write. Catalog names and conversation history are treated as untrusted data in the model instructions.

The API allows only configured CORS origins. Production keeps PostgreSQL and Redis private to the host network, serves the app through HTTPS, and loads keys and database passwords from an ignored environment file. Requests have an `X-Request-ID` for tracing. Provider failures mark assistant requests failed and return no completed write.

## Limits

The API rate counter is per user and category, not a substitute for edge abuse protection. The application stores ordinary customer and business records in PostgreSQL; operators must manage host security, database access, backup retention and data deletion. External GPT quality depends on the configured model, so critical business calculations remain deterministic and confirmation remains required.
