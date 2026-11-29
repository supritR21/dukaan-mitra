"""Exercise the core business workflow against a local Compose stack."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from secrets import token_hex

import httpx
from auth_test_helpers import sign_up_with_retry

WEB = "http://localhost:3000"
API = "http://localhost:8000/api/v1"


def expect(response: httpx.Response, status: int):
    if response.status_code != status:
        raise AssertionError(f"Expected {status}, got {response.status_code}: {response.text[:700]}")
    return response.json()


def register(label: str) -> tuple[httpx.Client, str]:
    client = httpx.Client(base_url=WEB, timeout=20)
    email = f"phase3-{label}-{token_hex(6)}@example.test"
    password = f"LocalSmoke!{token_hex(12)}"
    expect(sign_up_with_retry(client, label, email, password), 200)
    token = expect(client.get("/api/auth/token"), 200)["token"]
    return client, token


def post(client: httpx.Client, path: str, body: dict | None, key: str, status=201):
    return expect(client.post(path, json=body, headers={"Idempotency-Key": key}), status)


def main() -> None:
    local_today = datetime.now(timezone(timedelta(hours=5, minutes=30))).date()
    owner_web, owner_token = register("owner")
    outsider_web, outsider_token = register("outsider")
    owner = httpx.Client(base_url=API, headers={"Authorization": f"Bearer {owner_token}"}, timeout=30)
    outsider = httpx.Client(base_url=API, headers={"Authorization": f"Bearer {outsider_token}"}, timeout=30)
    try:
        shop = expect(owner.post("/shops", json={
            "name": "Phase 3 Smoke Shop", "category": "Kirana",
            "owner_name": "Smoke Owner", "location": "Delhi",
            "categories": ["Staples"],
        }), 201)
        root = f"/shops/{shop['id']}"
        workspace = owner_web.get(f"{root}/operations")
        assert workspace.status_code == 200 and "Loading business workspace" in workspace.text
        assert httpx.get(f"{WEB}{root}/operations", follow_redirects=False).status_code in (307, 308)
        expect(outsider.get(f"{root}/inventory"), 404)

        category = expect(owner.post(f"{root}/categories", json={"name": "Snacks"}), 201)
        product = expect(owner.post(f"{root}/products", json={
            "sku": "RICE-01", "name": "Rice", "category_id": category["id"],
            "unit": "kg", "purchase_price": "30.00", "selling_price": "50.00",
            "minimum_stock": "1.000",
        }), 201)
        product_id = product["id"]
        patched = expect(owner.patch(f"{root}/products/{product_id}", json={"selling_price": "50.00"}), 200)
        assert patched["selling_price"] == "50.00"

        supplier = expect(owner.post(f"{root}/suppliers", json={"name": "Local Wholesale"}), 201)
        quote = expect(owner.put(f"{root}/suppliers/{supplier['id']}/quotes/{product_id}", json={
            "product_id": product_id, "quoted_price": "40.00", "minimum_order_quantity": "1",
            "pack_size": "1", "lead_time_days": 2,
        }), 200)
        assert quote["quoted_price"] == "40.00"
        assert len(expect(owner.get(f"{root}/supplier-prices", params={"product_id": product_id}), 200)) == 1
        customer = expect(owner.post(f"{root}/customers", json={"name": "Ramesh"}), 201)

        first_expiry = (local_today + timedelta(days=30)).isoformat()
        second_expiry = (local_today + timedelta(days=60)).isoformat()
        first = post(owner, f"{root}/inventory/batches", {
            "product_id": product_id, "quantity": "2", "unit_cost": "30.00",
            "expiry_date": first_expiry,
        }, "receive-first")
        second = post(owner, f"{root}/inventory/batches", {
            "product_id": product_id, "quantity": "2", "unit_cost": "35.00",
            "expiry_date": second_expiry,
        }, "receive-second")
        assert Decimal(expect(owner.get(f"{root}/products/{product_id}"), 200)["quantity"]) == 4

        simple_sale = post(owner, f"{root}/sales", {
            "items": [{"product_id": product_id, "quantity": "1"}],
            "payments": [{"method": "cash", "amount": "50.00"}],
        }, "sale-to-reverse")
        reversed_sale = post(owner, f"{root}/sales/{simple_sale['id']}/reverse", None, "reverse-simple", status=200)
        assert reversed_sale["status"] == "reversed"

        sale_body = {
            "items": [{"product_id": product_id, "quantity": "3"}],
            "discount_amount": "5.00",
            "payments": [{"method": "cash", "amount": "100.00"}, {"method": "credit", "amount": "45.00"}],
            "customer_id": customer["id"],
        }
        sale = post(owner, f"{root}/sales", sale_body, "sale-mixed")
        assert sale["total_amount"] == "145.00"
        assert {line["batch_id"]: Decimal(line["quantity"]) for line in sale["items"]} == {
            first["id"]: Decimal("2"), second["id"]: Decimal("1"),
        }
        assert post(owner, f"{root}/sales", sale_body, "sale-mixed")["id"] == sale["id"]
        expect(owner.post(f"{root}/sales", json={**sale_body, "discount_amount": "4.00"}, headers={"Idempotency-Key": "sale-mixed"}), 409)
        expect(owner.post(f"{root}/sales", json={
            "items": [{"product_id": product_id, "quantity": "99"}],
            "payments": [{"method": "cash", "amount": "4950.00"}],
        }, headers={"Idempotency-Key": "oversell"}), 409)
        statement = expect(owner.get(f"{root}/credit/customers/{customer['id']}"), 200)
        assert Decimal(statement["outstanding"]) == 45
        repayment = post(owner, f"{root}/credit/repayments", {
            "customer_id": customer["id"], "amount": "20.00", "method": "upi",
        }, "repay-20")
        assert repayment["outstanding"] == "25.00"
        expect(owner.post(f"{root}/credit/repayments", json={
            "customer_id": customer["id"], "amount": "30.00", "method": "cash",
        }, headers={"Idempotency-Key": "overpay"}), 409)
        expect(owner.post(f"{root}/sales/{sale['id']}/reverse", headers={"Idempotency-Key": "reverse-mixed"}), 409)

        expense = post(owner, f"{root}/expenses", {"category": "electricity", "amount": "10.00"}, "expense-10")
        assert expense["amount"] == "10.00"
        purchase = post(owner, f"{root}/purchases", {
            "supplier_id": supplier["id"],
            "items": [{"product_id": product_id, "quantity": "2", "unit_cost": "40.00"}],
        }, "purchase-two")
        assert purchase["total_amount"] == "80.00"
        received = post(owner, f"{root}/purchases/{purchase['id']}/receive", None, "receive-purchase", status=200)
        assert received["status"] == "received"
        paid = post(owner, f"{root}/purchases/{purchase['id']}/payments", {
            "amount": "50.00", "method": "upi",
        }, "pay-supplier")
        assert paid["outstanding"] == "30.00"
        assert Decimal(expect(owner.get(f"{root}/products/{product_id}"), 200)["quantity"]) == 3

        today = local_today.isoformat()
        summary = expect(owner.get(f"{root}/analytics/summary", params={"start_date": today, "end_date": today}), 200)
        assert Decimal(summary["revenue"]) == 145, summary
        assert Decimal(summary["cost_of_goods_sold"]) == 95, summary
        assert Decimal(summary["gross_profit"]) == 50, summary
        assert Decimal(summary["operating_expenses"]) == 10, summary
        assert Decimal(summary["net_operating_profit"]) == 40, summary
        assert Decimal(summary["cash_collected"]) == 120, summary
        assert Decimal(summary["customer_credit_outstanding"]) == 25, summary
        assert Decimal(summary["inventory_value"]) == 115, summary
        assert Decimal(summary["purchase_payments"]) == 50, summary
        assert len(expect(owner.get(f"{root}/analytics/sales-report", params={"period": "daily", "start_date": today, "end_date": today}), 200)) == 1
        assert expect(outsider.get(f"{root}/analytics/summary"), 404)

        yesterday = (local_today - timedelta(days=1)).isoformat()
        import_body = {"rows": [
            {"occurred_on": yesterday, "sku": "RICE-01", "quantity": "1", "unit_price": "60.00", "unit_cost": "32.00", "payment_method": "cash"},
            {"occurred_on": yesterday, "sku": "RICE-01", "quantity": "1", "unit_price": "30.00", "unit_cost": "20.00", "payment_method": "credit", "customer_name": "Historical Customer"},
        ]}
        imported = post(owner, f"{root}/imports/sales", import_body, "historical-import")
        assert imported["imported"] == 2 and imported["inventory_changed"] is False
        assert post(owner, f"{root}/imports/sales", import_body, "historical-import") == imported
        assert Decimal(expect(owner.get(f"{root}/products/{product_id}"), 200)["quantity"]) == 3
        history = expect(owner.get(f"{root}/analytics/profit", params={"start_date": yesterday, "end_date": yesterday}), 200)
        assert Decimal(history["revenue"]) == 90 and Decimal(history["cost_of_goods_sold"]) == 52, history
        balances = expect(owner.get(f"{root}/credit/balances"), 200)
        assert any(row["customer_name"] == "Historical Customer" and Decimal(row["outstanding"]) == 30 for row in balances)
        adjusted = post(owner, f"{root}/inventory/adjustments", {
            "batch_id": second["id"], "quantity_change": "-0.5", "reason": "count_correction",
        }, "adjust-count")
        assert Decimal(adjusted["remaining_quantity"]) == Decimal("0.5")
        reversed_expense = post(owner, f"{root}/expenses/{expense['id']}/reverse", None, "reverse-expense", status=200)
        assert reversed_expense["reversed_at"] is not None
        cancelled = post(owner, f"{root}/purchases", {
            "supplier_id": supplier["id"],
            "items": [{"product_id": product_id, "quantity": "1", "unit_cost": "40.00"}],
        }, "purchase-cancel")
        assert post(owner, f"{root}/purchases/{cancelled['id']}/cancel", None, "cancel-order", status=200)["status"] == "cancelled"
        assert any(Decimal(row["outstanding"]) == 30 for row in expect(owner.get(f"{root}/purchases/balances/suppliers"), 200))
        print("Phase 3 smoke passed: catalog, quotes, FEFO stock, sales, reversal, credit, expenses, purchases, imports, analytics, tenant isolation")
    finally:
        owner.close()
        outsider.close()
        owner_web.close()
        outsider_web.close()


if __name__ == "__main__":
    main()
