# Phase 9: proactive alerts and background jobs

## Inbox and preferences

Open a shop's **Notifications** page. **Check now** scans current business data and stores alerts in the shop's inbox. Owners can save preferences; members can view the inbox, run a check, and mark entries read. All routes require membership in the selected shop. Alerts are generated for active products with usable stock at or below their minimum, batches expiring in the next seven days, and customer credit whose unpaid due amount is overdue. Expired stock is excluded from usable quantity. Expiry alerts include a last-14-day sales pace, estimated quantity and cost value at risk, and a suggested action. An example promotion price is shown only when it stays at or above the batch cost; no price is changed automatically.

Daily summaries cover the previous local calendar day. Weekly summaries cover the most recent completed Monday–Sunday week. They include sales, gross profit, operating expenses, outstanding customer credit, and a low-stock count. Both summary types are off by default. Each entry is saved once per shop, kind, entity and period by a database unique constraint. A later scan in the same period does not rewrite an existing entry.

The API is under `/api/v1/shops/{shop_id}/notifications`: `GET /preferences`, owner-only `PUT /preferences`, `GET /` with optional `unread_only` and `limit`, `POST /refresh`, and `POST /{notification_id}/read`.

## Optional schedule

The base `docker compose up --build -d` stack runs the inbox and manual checks without a worker. To process queued jobs, use `docker compose --profile jobs up --build -d`. To also run Celery Beat, use `docker compose --profile schedule up --build -d`. Beat queues the shop refresh task daily at 08:00 Asia/Kolkata. Only shops with both **Enable notifications** and **Scheduled generation** selected are scanned. Start one Beat instance for the stack. Stopping the optional services leaves manual checks and core business operations available.

For a development check of the queued task, start the `jobs` profile, enable scheduled generation for a shop, then run:

```powershell
docker compose --profile jobs exec notification-worker celery -A app.modules.notifications.tasks:celery_app call app.modules.notifications.tasks.refresh_scheduled_shops
docker compose --profile jobs logs --tail=30 notification-worker
```

## Verification

Run `services\backend\.venv\Scripts\python scripts\smoke_phase9.py` with the base Compose stack running. It creates isolated accounts and real stock and credit records, then verifies each alert, summaries, duplicate prevention, read state, disabling, the page route, and cross-shop access denial. Backend tests, lint, frontend typecheck, lint and build run in CI.
