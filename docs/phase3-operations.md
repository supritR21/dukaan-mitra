# Phase 3 business operations

Open a signed-in shop and choose **Open business workspace**. The forms call the same REST API documented at `/docs`; no AI service is needed.

## API map

All paths below start with `/api/v1/shops/{shop_id}`. FastAPI verifies a Better Auth JWT and checks the caller's membership in the selected shop on every route.

| Area | Routes |
| --- | --- |
| Catalog | `GET/POST /categories`, `PATCH /categories/{id}`, `GET/POST /products`, `GET/PATCH /products/{id}` |
| Suppliers | `GET/POST /suppliers`, `PATCH /suppliers/{id}`, `GET /suppliers/{id}/quotes`, `PUT /suppliers/{id}/quotes/{product_id}`, `GET /supplier-prices?product_id=...` |
| Inventory | `GET /inventory`, `GET/POST /inventory/batches`, `POST /inventory/adjustments`, `GET /inventory/movements`, `GET /inventory/alerts` |
| Sales | `GET/POST /sales`, `GET /sales/{id}`, `POST /sales/{id}/reverse`, `GET /sales/{id}/invoice` |
| Customers and credit | `GET/POST /customers`, `PATCH /customers/{id}`, `GET /credit/balances`, `GET /credit/customers/{id}`, `POST /credit/transactions`, `POST /credit/repayments`, `GET /credit/overdue` |
| Expenses | `GET/POST /expenses`, `POST /expenses/{id}/reverse` |
| Purchases | `GET/POST /purchases`, `GET /purchases/{id}`, `POST /purchases/{id}/receive`, `POST /purchases/{id}/payments`, `POST /purchases/{id}/cancel`, `GET /purchases/balances/suppliers` |
| Analytics | `GET /analytics/summary`, `GET /analytics/profit`, `GET /analytics/sales-report` |
| Imports | `POST /imports/sales` |

Lists have bounded `limit` and `offset` parameters. Sales and expenses accept date filters. Analytics accepts `start_date` and `end_date` in `YYYY-MM-DD`; dates are inclusive shop-local dates. Sales reports accept `period=daily|weekly|monthly`. Financial and inventory POST requests require an `Idempotency-Key` header, unique to the intended operation. Reusing a key and the same body returns the previous response; changing the body returns 409.

## Sale and purchase rules

For a live sale, the backend uses product selling prices unless a line provides an override. It rounds line values to paise, subtracts the sale discount, and requires cash, UPI and credit payments to add up exactly to the total. Credit requires a customer. Unexpired batches are locked and allocated by earliest expiry, then receipt time. The sale, item cost snapshots, payment split, stock movements and credit entry commit together. Insufficient stock returns 409 without a partial sale. Reversing a sale restores its batches; a credit sale cannot be reversed if its credit has already been repaid below the amount to reverse. Invoices download as printable HTML.

A purchase order records supplier, quantities and costs. Receiving it creates stock batches and movements once. Supplier payments can be partial, but cannot exceed the order total. Only unpaid, unreceived orders can be cancelled. Supplier prices come from recorded quotes; the app does not assume live market prices.

## Historical sales CSV

The sales form accepts a CSV with one past sale per row. Required headers: `occurred_on,sku,quantity,unit_price,unit_cost,payment_method`. Optional headers: `customer_name,due_on`. Use ISO dates such as `2026-10-01`; payment methods are `cash`, `upi` or `credit`. Credit rows require `customer_name`. Existing products are matched by SKU. Imports are atomic, limited to 5,000 rows per file, and idempotent when the same key is reused.

Historical imports preserve the cost and price supplied in the file. They do **not** deduct current stock: opening inventory already describes what is on hand today. A credit import adds the customer to the ledger. Review the CSV before importing so old credit is not entered twice.

## Financial definitions

- Revenue: completed sale totals after discounts; reversed sales are excluded.
- Cost of goods sold: item quantity multiplied by its recorded unit-cost snapshot.
- Gross profit: revenue minus cost of goods sold.
- Estimated net operating profit: gross profit minus non-reversed operating expenses.
- Cash collected: cash and UPI sale payments plus customer repayments. Repayments do not add revenue.
- Customer credit outstanding: sum of signed credit ledger entries.
- Inventory value: current remaining batch quantity multiplied by batch unit cost.
- Net cash flow: cash collected minus operating expenses and supplier payments. Purchase payments are inventory investment, not operating expenses.

The category-filtered profit report allocates a sale discount proportionally to selected item revenue. Operating expenses and cash collection remain shop-wide, so category-filtered net operating profit is omitted.
