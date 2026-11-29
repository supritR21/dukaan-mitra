"""Validate the latest synthetic demo shop inside a running backend container."""

import asyncio
from datetime import timedelta

import asyncpg

from app.core.config import get_settings


async def count(connection: asyncpg.Connection, table: str, shop_id) -> int:
    allowed = {
        "categories", "products", "suppliers", "supplier_products", "customers",
        "sales", "sale_items", "payments", "credit_transactions", "expenses",
    }
    if table not in allowed:
        raise ValueError("Unexpected table")
    return await connection.fetchval(f"SELECT count(*) FROM {table} WHERE shop_id = $1", shop_id)


async def main() -> None:
    url = get_settings().database_url.replace("postgresql+asyncpg://", "postgresql://", 1)
    connection = await asyncpg.connect(url)
    try:
        shop = await connection.fetchrow(
            "SELECT s.id, ss.demo_purchase_budget FROM shops s "
            "JOIN shop_settings ss ON ss.shop_id = s.id "
            "WHERE s.is_demo = true ORDER BY s.created_at DESC LIMIT 1"
        )
        if shop is None:
            raise AssertionError("No synthetic demo shop found")
        shop_id = shop["id"]
        counts = {
            table: await count(connection, table, shop_id)
            for table in (
                "categories", "products", "suppliers", "supplier_products", "customers",
                "sales", "sale_items", "payments", "credit_transactions", "expenses",
            )
        }
        assert counts["categories"] == 8, counts
        assert counts["products"] == 64, counts
        assert counts["suppliers"] == 8, counts
        assert counts["supplier_products"] == 128, counts
        assert counts["customers"] == 40, counts
        assert counts["sales"] >= 1500, counts
        assert counts["sale_items"] == counts["sales"], counts
        assert counts["payments"] == counts["sales"], counts
        assert counts["credit_transactions"] > 0, counts
        assert counts["expenses"] == 60, counts
        assert shop["demo_purchase_budget"] == 10000

        span = await connection.fetchrow(
            "SELECT min(occurred_at) AS first, max(occurred_at) AS last "
            "FROM sales WHERE shop_id = $1", shop_id
        )
        assert span["last"] - span["first"] >= timedelta(days=540)

        bad_batches = await connection.fetchval(
            "SELECT count(*) FROM ("
            "SELECT b.id FROM inventory_batches b "
            "LEFT JOIN stock_movements m ON m.batch_id = b.id AND m.shop_id = b.shop_id "
            "WHERE b.shop_id = $1 GROUP BY b.id "
            "HAVING b.remaining_quantity <> coalesce(sum(m.quantity_change), 0)"
            ") mismatch", shop_id
        )
        assert bad_batches == 0, f"{bad_batches} inconsistent inventory batches"
        bad_sales = await connection.fetchval(
            "SELECT count(*) FROM ("
            "SELECT s.id FROM sales s JOIN sale_items i ON i.sale_id = s.id "
            "WHERE s.shop_id = $1 GROUP BY s.id "
            "HAVING s.total_amount <> round(sum(i.quantity * i.unit_price), 2)"
            ") mismatch", shop_id
        )
        assert bad_sales == 0, f"{bad_sales} sale totals differ from items"
        bad_payments = await connection.fetchval(
            "SELECT count(*) FROM ("
            "SELECT s.id FROM sales s JOIN payments p ON p.sale_id = s.id "
            "WHERE s.shop_id = $1 GROUP BY s.id "
            "HAVING s.total_amount <> sum(p.amount)"
            ") mismatch", shop_id
        )
        assert bad_payments == 0, f"{bad_payments} payment totals differ from sales"
        negative_credit = await connection.fetchval(
            "SELECT count(*) FROM ("
            "SELECT customer_id FROM credit_transactions WHERE shop_id = $1 "
            "GROUP BY customer_id HAVING sum(amount_change) < 0"
            ") mismatch", shop_id
        )
        assert negative_credit == 0, "Customer credit cannot be negative"
        expiring = await connection.fetchval(
            "SELECT count(*) FROM inventory_batches WHERE shop_id = $1 "
            "AND remaining_quantity > 0 AND expiry_date BETWEEN current_date AND current_date + 7",
            shop_id,
        )
        assert expiring > 0, "Expected near-expiry demo inventory"
        print(f"Synthetic demo verified: {counts}, {span['first'].date()} to {span['last'].date()}")
    finally:
        await connection.close()


if __name__ == "__main__":
    asyncio.run(main())
