"""Validate the ₹10,000 purchase plan, constraints, decisions, and assistant tool."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from secrets import token_hex
from uuid import uuid4

import httpx

from auth_test_helpers import sign_up_with_retry

WEB = "http://localhost:3000"
API = "http://localhost:8000/api/v1"
IST = timezone(timedelta(hours=5, minutes=30))


def expect(response: httpx.Response, status: int) -> dict:
    assert response.status_code == status, f"Expected {status}, got {response.status_code}: {response.text[:1000]}"
    return response.json()


def account(label: str) -> tuple[httpx.Client, httpx.Client]:
    web = httpx.Client(base_url=WEB, timeout=60)
    expect(sign_up_with_retry(web, label, f"phase8-{label}-{token_hex(6)}@example.test",
                              f"LocalSmoke!{token_hex(12)}"), 200)
    token = expect(web.get("/api/auth/token"), 200)["token"]
    return web, httpx.Client(base_url=API, headers={"Authorization": f"Bearer {token}"}, timeout=120)


def main() -> None:
    web, api = account("owner")
    other_web, other = account("other")
    try:
        shop = expect(api.post("/shops", json={"name": "Planner Smoke", "category": "Kirana",
                                               "owner_name": "Owner", "location": "Delhi"}), 201)
        root = f"/shops/{shop['id']}"
        assert web.get(f"{root}/planner").status_code == 200
        supplier = expect(api.post(f"{root}/suppliers", json={"name": "Local Wholesale"}), 201)
        other_supplier = expect(api.post(f"{root}/suppliers", json={"name": "Alternative"}), 201)
        specs = [("Rice", "kg", 50, 75, 20, 5, 5, 2),
                 ("Milk", "litre", 50, 70, 15, 0, 1, 1),
                 ("Biscuits", "packet", 15, 20, 25, 200, 10, 2),
                 ("Oil", "litre", 120, 150, 10, 0, 2, 3),
                 ("Soap", "piece", 30, 35, 12, 0, 5, 1)]
        products = {}
        rows = []
        today = datetime.now(IST).date()
        for name, unit, cost, price, daily, current, pack, lead in specs:
            product = expect(api.post(f"{root}/products", json={"sku": f"OPT-{name.upper()}",
                "name": name, "unit": unit, "purchase_price": str(cost),
                "selling_price": str(price), "minimum_stock": "0"}), 201)
            products[name] = product["id"]
            expect(api.put(f"{root}/suppliers/{supplier['id']}/quotes/{product['id']}", json={
                "product_id": product["id"], "quoted_price": str(cost),
                "minimum_order_quantity": str(pack), "pack_size": str(pack),
                "lead_time_days": lead}), 200)
            if name == "Rice":
                expect(api.put(f"{root}/suppliers/{other_supplier['id']}/quotes/{product['id']}", json={
                    "product_id": product["id"], "quoted_price": "55",
                    "minimum_order_quantity": "10", "pack_size": "10", "lead_time_days": 0}), 200)
            if current:
                expect(api.post(f"{root}/inventory/batches", json={
                    "product_id": product["id"], "quantity": str(current), "unit_cost": str(cost)},
                    headers={"Idempotency-Key": token_hex(12)}), 201)
            rows.extend({"occurred_on": (today - timedelta(days=day)).isoformat(),
                         "sku": f"OPT-{name.upper()}", "quantity": str(daily),
                         "unit_price": str(price), "unit_cost": str(cost),
                         "payment_method": "cash"} for day in range(1, 91))
        expect(api.post(f"{root}/imports/sales", json={"rows": rows},
                        headers={"Idempotency-Key": token_hex(12)}), 201)
        plan = expect(api.post(f"{root}/purchase-plans/generate", json={
            "budget": "10000", "horizon_days": 7, "objective": "profit",
            "storage_capacities": {products["Milk"]: "25"},
            "shelf_life_days": {products["Milk"]: 3}}), 201)
        assert plan["status"] == "draft" and plan["solver_status"] in ("optimal", "feasible")
        assert Decimal(plan["total_investment"]) <= Decimal("10000")
        assert plan["items"] and Decimal(plan["expected_incremental_profit"]) > 0
        assert all(Decimal(item["expected_additional_sales"]) <= Decimal(item["quantity"])
                   for item in plan["items"])
        assert all(item["product_name"] != "Biscuits" for item in plan["items"]), plan["items"]
        assert expect(api.get(f"{root}/purchase-plans/latest"), 200)["id"] == plan["id"]
        assert expect(api.get(f"{root}/purchase-plans/{plan['id']}"), 200)["id"] == plan["id"]
        expect(other.get(f"{root}/purchase-plans/latest"), 404)
        expect(other.get(f"{root}/purchase-plans/{plan['id']}"), 404)
        expect(other.post(f"{root}/purchase-plans/{plan['id']}/decision", json={"decision": "approve"}), 404)
        assert expect(api.post(f"{root}/purchase-plans/generate", json={
            "budget": "1", "horizon_days": 7, "objective": "essential",
            "essential_product_ids": [products["Rice"]],
            "essential_minimums": {products["Rice"]: "100"}}), 422)
        first = plan["items"][0]
        invalid = Decimal(first["quantity"]) + Decimal("0.001")
        expect(api.post(f"{root}/purchase-plans/{plan['id']}/decision", json={
            "decision": "approve", "edits": [{"product_id": first["product_id"],
                                                "quantity": str(invalid)}]}), 422)
        approved = expect(api.post(f"{root}/purchase-plans/{plan['id']}/decision", json={
            "decision": "approve"}), 200)
        assert approved["status"] == "approved"
        expect(api.post(f"{root}/purchase-plans/{plan['id']}/decision", json={"decision": "reject"}), 409)
        second = expect(api.post(f"{root}/purchase-plans/generate", json={
            "budget": "500", "horizon_days": 7, "objective": "low_risk"}), 201)
        assert Decimal(second["total_investment"]) <= 500
        assert expect(api.post(f"{root}/purchase-plans/{second['id']}/decision",
                               json={"decision": "reject"}), 200)["status"] == "rejected"
        conversation = expect(api.post(f"{root}/assistant/conversations", json={}), 201)
        answer = expect(api.post(f"{root}/assistant/conversations/{conversation['id']}/messages",
                    json={"request_id": str(uuid4()),
                          "text": "I have a ₹10000 budget. What should I buy next week for maximum profit?"}), 200)
        assert answer["status"] == "completed" and answer["cards"][0]["kind"] == "purchase_plan", answer
        print("Phase 8 INR 10,000 optimization, constraints, decisions, tenancy and assistant passed.")
    finally:
        api.close(); web.close(); other.close(); other_web.close()


if __name__ == "__main__":
    main()
