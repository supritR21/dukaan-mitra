# Business database design

## Ownership and keys

Alembic migrations in `services/backend/migrations/versions` create the current business schema. Better Auth owns its user, session, account, verification and JWKS tables through a separate migration command. Business memberships store the stable Better Auth user ID as text. Business entity primary keys are UUIDs. Timestamps use UTC; shop-local dates are presented in `Asia/Kolkata`. Currency defaults to INR. Amounts use `numeric(14,2)` and fractional quantities use `numeric(14,3)`.

## Implemented tables

| Area | Tables and current purpose |
| --- | --- |
| Tenancy | `shops`, `shop_memberships`, `shop_settings`: shop profile, owner/employee role, language, opening hours and optional demo purchase budget. |
| Catalog and stock | `categories`, `products`, `inventory_batches`, `stock_movements`: opening and received quantities, adjustments, sale deductions and reversal movements. |
| Parties and quotes | `suppliers`, `supplier_products`, `customers`: supplier prices and customer profiles. |
| Sales and finance | `sales`, `sale_items`, `payments`, `credit_transactions`, `expenses`: live and imported sales, price and cost snapshots, credit ledger, expenses and reversals. |
| Purchasing | `purchases`, `purchase_items`, `supplier_payments`: orders, receiving and supplier payment history. |
| Retry safety | `idempotency_records`: shop, operation and key uniqueness with request hash and response. |
| Assistant | `assistant_conversations`, `assistant_requests`, `assistant_messages`, `assistant_audit_events`: private conversation history, review state, and executed or rejected action records. LangGraph owns its checkpoint tables. |
| Forecasting | `demand_forecasts`: run ID, product, horizon, expected/range demand, usable inventory, stockout date, replenishment, method, sufficiency, backtest error and daily curve. |
| Purchase planning | `purchase_plans`: budget, horizon, objective, forecast run, input snapshot, selected supplier quantities, explanations and draft/approved/rejected status. |
| Notifications | `notification_preferences`, `notifications`: per-shop alert and schedule choices, inbox entries, read state, and unique shop/kind/entity/period keys for duplicate prevention. |

Business tables carry `shop_id` or are securely scoped through a shop-owned parent. The API checks authenticated membership before reading a selected shop. Unique keys for categories, SKUs and memberships include `shop_id`. Check constraints prevent negative stored inventory and malformed role values. Foreign keys connect dependent records. Phase 3 adds `5edca7693e47_phase3_operations.py`, `b119a8f3c210_expense_reversal.py` and `c3a8f9820b17_historical_sales_import.py` to the two Phase 2 migrations.

## Transactional invariants

Live sales deduct FEFO batches and write sale items, payments and movements in one transaction. Batch row locks prevent concurrent overselling. Cost and selling-price snapshots preserve historical profit. Credit balance is the sum of signed credit transactions; repayments cannot exceed outstanding credit. Reversed sales restore stock and add a compensating credit entry where applicable. Reversed expenses retain their rows but leave operating profit. Historical CSV sales have a null batch reference and a recorded source, so they affect historical revenue and credit without changing current stock. Supplier payments cannot exceed a purchase total.

The forecast table is created by `e6a1048c927b_demand_forecasts.py` and links products through a composite shop/product foreign key. The plan table is created by `a8d53c47f106_purchase_plans.py`. Plan decisions update the recommendation record; they do not create purchase orders. `f912b27e40a3_notifications.py` creates the notification tables. Its unique notification key makes repeated manual checks and scheduled runs safe against duplicate inserts for the same period.

The Phase 2 demo validator checks row counts, date span, sale/payment totals, movement sums, nonnegative credit and near-expiry stock. See `scripts/validate_demo_data.py`.
