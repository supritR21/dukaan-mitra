# Phase 7: Historical analytics and demand forecasting

## Workflow

Open a shop's **Demand forecasts** page. Select 7, 14 or 30 days and generate a run. The latest run is saved in PostgreSQL and remains available after a restart. The page shows expected unit demand, an indicative lower and upper range, usable current inventory, estimated stockout date, replenishment quantity, a daily chart, method, history size and rolling backtest MAE/WAPE. The assistant can generate the same shop-scoped forecast through a `forecast` intent.

## API

- `POST /api/v1/shops/{shop_id}/forecasts/generate` accepts `horizon_days` (7–30), optional `product_ids`, and optional `festival_dates` (ISO dates). It returns a run and per-product rows.
- `GET /api/v1/shops/{shop_id}/forecasts/latest` returns the latest saved run.

Both routes require the shop membership authorization used by business APIs. Unknown product IDs return 404. Up to 100 products can be selected; a full run processes up to 500 active products. The assistant uses the same forecasting service and can target a named product.

## Data and method

Completed sale items are aggregated by product and local Asia/Kolkata day over at most 730 days. Reversed sales and the current incomplete day are excluded. Historical imports are included without changing stock. Gaps are filled with zero sales except on days after recorded stock movements indicate a known stockout; these are censored and imputed from preceding demand for model features. Imported history before inventory tracking has unknown stock availability and cannot be censored reliably.

Products with fewer than seven days or three selling days use a same-category peer rate if available, clearly marked `proxy`. With no useful peers, demand fields stay null and status is `insufficient`. Longer histories are compared across a seven-day moving average, exponential smoothing, a weekday seasonal average, and ridge regression with lagged demand, calendar, past realized price and an optional festival flag. Regression is considered only with at least 84 history days and 56 selling days. A 365-day seasonal baseline is added only with at least 400 history days and 20 selling days in both the recent and prior-year windows. Each seven-day validation fold fits only earlier data. MAE and WAPE are reported only when validation has observed targets; WAPE is omitted when actual sales sum to zero.

The future curve uses the selected model and current catalog price. Provided festival dates are available as features, but the model can only learn a festival effect if comparable dates exist in the supplied history; no uplift is invented. The range uses backtest error and a demand-variation floor. It is an indicative planning range, not a calibrated probability interval or an accuracy promise. Replenishment is the nonnegative ceiling of upper demand plus product minimum stock minus usable inventory. Stockout date is the first forecast day whose cumulative expected demand reaches usable inventory. The forecast does not create a purchase order.

Future batch expiry, supplier lead times and planned promotions are not yet included in stockout or replenishment calculations. Recheck those before ordering perishables.

## Verification

Run backend unit tests and `python scripts/smoke_phase7.py` against Compose. The smoke test imports 90 days of sales, checks an adequate forecast, a category proxy and an insufficient product, persistence, tenant isolation, the assistant tool and a full synthetic demo forecast.
