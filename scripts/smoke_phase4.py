"""Check Phase 4 dashboard routes and the data they display."""

from datetime import datetime, timedelta, timezone
from secrets import token_hex

import httpx

from auth_test_helpers import sign_up_with_retry

WEB = "http://localhost:3000"
API = "http://localhost:8000/api/v1"


def expect(response: httpx.Response, status: int):
    assert response.status_code == status, f"Expected {status}, got {response.status_code}: {response.text[:500]}"
    return response.json()


def main() -> None:
    client = httpx.Client(base_url=WEB, timeout=30)
    email = f"phase4-{token_hex(6)}@example.test"
    password = f"LocalSmoke!{token_hex(12)}"
    expect(sign_up_with_retry(client, "Phase 4", email, password), 200)
    token = expect(client.get("/api/auth/token"), 200)["token"]
    api = httpx.Client(base_url=API, headers={"Authorization": f"Bearer {token}"}, timeout=30)
    try:
        shop = expect(api.post("/shops", json={
            "name": "Dashboard Smoke Shop", "category": "Kirana", "owner_name": "Phase 4",
            "location": "Pune", "preferred_language": "hi", "categories": ["Food"],
        }), 201)
        root = f"/shops/{shop['id']}"
        for section in ["", "/sales", "/inventory", "/credit", "/expenses", "/suppliers", "/purchases", "/products", "/reports"]:
            response = client.get(f"{root}/operations{section}")
            assert response.status_code == 200, f"Dashboard route {section}: {response.status_code}"
        assert client.get(f"{root}/operations/unknown").status_code == 404
        assert httpx.get(f"{WEB}{root}/operations/reports", follow_redirects=False).status_code in (307, 308)

        category = expect(api.get(f"{root}/categories"), 200)[0]
        product = expect(api.post(f"{root}/products", json={
            "sku": "DASH-RICE", "name": "Dashboard Rice", "category_id": category["id"],
            "unit": "kg", "purchase_price": "30", "selling_price": "50", "minimum_stock": "2",
        }), 201)
        key = lambda: {"Idempotency-Key": token_hex(12)}
        expect(api.post(f"{root}/inventory/batches", json={
            "product_id": product["id"], "quantity": "2", "unit_cost": "30",
        }, headers=key()), 201)
        expect(api.post(f"{root}/sales", json={
            "items": [{"product_id": product["id"], "quantity": "1"}],
            "payments": [{"method": "cash", "amount": "50"}],
        }, headers=key()), 201)
        today = datetime.now(timezone(timedelta(hours=5, minutes=30))).date().isoformat()
        month = expect(api.get(f"{root}/analytics/summary"), 200)
        daily = expect(api.get(f"{root}/analytics/summary", params={"start_date": today, "end_date": today}), 200)
        filtered = expect(api.get(f"{root}/analytics/summary", params={"start_date": today, "end_date": today, "category_id": category["id"]}), 200)
        assert month["revenue"] == daily["revenue"] == filtered["revenue"] == "50.00"
        assert daily["gross_profit"] == "20.00" and daily["daily_trend"]
        assert filtered["net_operating_profit"] is None
        alerts = expect(api.get(f"{root}/inventory/alerts"), 200)
        assert any(row["product_id"] == product["id"] for row in alerts["low_stock"])
        print("Phase 4 dashboard routes, authentication, metrics, filters, and alerts passed.")
    finally:
        api.close()
        client.close()


if __name__ == "__main__":
    main()
