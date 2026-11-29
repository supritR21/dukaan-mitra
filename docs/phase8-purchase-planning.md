# Phase 8: Smart Purchase Planner

Open a shop's **Smart Purchase Planner**, enter a rupee budget, select a 7, 14 or 30-day horizon, and choose an objective. The planner generates a fresh shop-scoped forecast, reads usable inventory batches and supplier quotes, then saves a draft plan. The page shows investment, budget remaining, expected extra sales, revenue and incremental profit, reasons for selected and skipped products, assumptions and the solver status. Shopkeepers may edit selected quantities and approve or reject a draft. Approval saves that decision only; actual supplier orders still use the existing purchasing workflow.

## API

- `POST /api/v1/shops/{shop_id}/purchase-plans/generate` accepts `budget`, `horizon_days`, `objective` (`profit`, `revenue`, `essential`, `low_risk`), optional `product_ids`, `essential_product_ids`, `essential_minimums`, `storage_capacities`, and `shelf_life_days` keyed by product UUID.
- `GET /api/v1/shops/{shop_id}/purchase-plans/latest` and `GET /api/v1/shops/{shop_id}/purchase-plans/{id}` retrieve saved plans.
- `POST /api/v1/shops/{shop_id}/purchase-plans/{id}/decision` accepts `decision` (`approve` or `reject`) and optional `edits` containing selected product IDs and quantities. Edits are rechecked for pack, minimum-order, storage, essential-stock and budget constraints.

All routes require shop membership and scope queries to that shop. The assistant accepts requests such as “I have a ₹10,000 budget. What should I buy next week for maximum profit?” and saves a draft for review in the planner.

## Model

OR-Tools CP-SAT uses an integer pack count and extra units sold for each product/supplier quote, with 0.001-unit scaling for kg and litres and exact paise-based coefficients. At most one supplier is selected per product. A hard budget constraint, minimum order, pack size, quote lead time, optional storage capacity and essential minimum apply. Existing inventory batches are consumed in expiry order against each forecast day. Only unmet demand after the supplier arrives and within a known or configured shelf life can count as extra sales. Unknown shelf life is not invented.

The default objective maximizes expected extra revenue minus the full purchase investment. Revenue prioritizes extra sales while using purchase cost as a tie breaker. Essential gives additional weight to named essentials and enforces any positive minimum stock shortfall. Low-risk uses the forecast's lower demand bound and penalizes unsold purchases. An eight-second solver limit can return a feasible plan when optimality is not proven; the status is shown. Unprofitable purchases are not forced to consume the budget.

Forecasts, quoted prices, availability and expiry are estimates or snapshots, not promises. Supplier quotes can become stale, planned promotions are not modeled, and the plan does not reserve inventory or cash. Review the saved plan before ordering.

## Verification

Run backend tests and `python scripts/smoke_phase8.py` against Compose. The smoke test creates a ₹10,000 five-product scenario and checks budget, existing stock, storage/shelf limits, infeasible essentials, edit validation, plan decisions, tenant isolation and the assistant tool. [Google's CP-SAT documentation](https://developers.google.com/optimization/cp/cp_solver) describes the integer-only solver and its solution statuses.
