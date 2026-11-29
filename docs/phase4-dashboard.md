# Phase 4 dashboard and user interface

Open a shop and select **Open dashboard**. The business workspace has dedicated routes for Overview, Sales, Inventory, Customers & credit, Expenses, Suppliers, Purchases, Products, and Reports. The navigation becomes a horizontal scroller on narrow screens and a sidebar on larger screens.

The Overview shows today's sales and gross profit, current month expenses, customer credit, low stock, and stock approaching expiry. Its chart and top products use the date and category filters. Reports show revenue, cost of goods sold, gross and net operating profit, cash collected, repayments, inventory value, purchase payments, cash flow, product rankings, and daily trends. A category filter applies to product revenue and gross profit; the shop-wide cash and expense figures stay shop-wide, and category net operating profit is intentionally unavailable.

Server data uses TanStack Query with shop-scoped keys. Successful writes invalidate the shop's queries so metrics, lists, and alerts refresh. Errors appear with a retry action; initial loading uses a labeled skeleton. The chart uses Recharts and the backend's deterministic daily trend. Language selection offers English and Hindi for the business workspace and saves the choice in browser storage per shop. The shop's preferred language is the initial default. Product names and user-entered content remain as entered.

The Inventory page also lists low-stock, expiry, and slow-moving items. Suppliers can compare recorded quotes for a product. Customers & credit lists overdue balances. Existing Phase 3 forms remain available on their respective pages.

Run `npm run lint`, `npm run typecheck`, `npm run build`, and `python scripts/smoke_phase4.py` against the Compose stack. The smoke test checks authenticated routes, the dashboard metrics, date and category filters, and inventory alerts.
