"""Check real-data notifications, preferences, dedupe, summaries and tenancy."""

from datetime import datetime, timedelta, timezone
from secrets import token_hex

import httpx

from auth_test_helpers import sign_up_with_retry

WEB = "http://localhost:3000"
API = "http://localhost:8000/api/v1"
IST = timezone(timedelta(hours=5, minutes=30))


def expect(response: httpx.Response, status: int):
    assert response.status_code == status, f"Expected {status}, got {response.status_code}: {response.text[:800]}"
    return response.json()


def account(label: str) -> tuple[httpx.Client, httpx.Client]:
    web = httpx.Client(base_url=WEB, timeout=60)
    expect(sign_up_with_retry(web, label, f"phase9-{label}-{token_hex(6)}@example.test",
                              f"LocalSmoke!{token_hex(12)}"), 200)
    token = expect(web.get("/api/auth/token"), 200)["token"]
    return web, httpx.Client(base_url=API, headers={"Authorization": f"Bearer {token}"}, timeout=90)


def main() -> None:
    web, api = account("owner")
    other_web, other = account("other")
    try:
        shop = expect(api.post("/shops", json={"name": "Alert Smoke", "category": "Kirana",
                                               "owner_name": "Owner", "location": "Delhi"}), 201)
        root = f"/shops/{shop['id']}"
        assert web.get(f"{root}/notifications").status_code == 200
        product = expect(api.post(f"{root}/products", json={"sku": "ALERT-MILK", "name": "Milk",
            "unit": "litre", "purchase_price": "30", "selling_price": "50",
            "minimum_stock": "10"}), 201)
        today = datetime.now(IST).date()
        expect(api.post(f"{root}/inventory/batches", json={"product_id": product["id"],
            "quantity": "2", "unit_cost": "30", "expiry_date": (today + timedelta(days=3)).isoformat()},
            headers={"Idempotency-Key": token_hex(12)}), 201)
        customer = expect(api.post(f"{root}/customers", json={"name": "Ramesh"}), 201)
        expect(api.post(f"{root}/credit/transactions", json={"customer_id": customer["id"],
            "amount": "125", "due_at": (datetime.now(timezone.utc) - timedelta(days=2)).isoformat()},
            headers={"Idempotency-Key": token_hex(12)}), 201)
        defaults = expect(api.get(f"{root}/notifications/preferences"), 200)
        assert defaults["enabled"] and not defaults["scheduled_enabled"]
        preferences = {**defaults, "daily_summary": True, "weekly_summary": True}
        expect(api.put(f"{root}/notifications/preferences", json=preferences), 200)
        expect(other.get(f"{root}/notifications/preferences"), 404)
        expect(other.get(f"{root}/notifications"), 404)
        expect(other.post(f"{root}/notifications/refresh"), 404)
        created = expect(api.post(f"{root}/notifications/refresh"), 200)["created"]
        assert created == 5, created
        notices = expect(api.get(f"{root}/notifications"), 200)
        assert {row["kind"] for row in notices} == {
            "low_stock", "expiry", "overdue_credit", "daily_summary", "weekly_summary"}
        expiry = next(row for row in notices if row["kind"] == "expiry")
        assert expiry["details"]["at_risk_quantity"] == "2.000"
        assert "batch cost" in expiry["details"]["action"]
        assert expect(api.post(f"{root}/notifications/refresh"), 200)["created"] == 0
        assert len(expect(api.get(f"{root}/notifications", params={"unread_only": "true"}), 200)) == 5
        marked = expect(api.post(f"{root}/notifications/{notices[0]['id']}/read"), 200)
        assert marked["read_at"] is not None
        assert len(expect(api.get(f"{root}/notifications", params={"unread_only": "true"}), 200)) == 4
        expect(other.post(f"{root}/notifications/{notices[0]['id']}/read"), 404)
        disabled = {**preferences, "enabled": False, "scheduled_enabled": False}
        expect(api.put(f"{root}/notifications/preferences", json=disabled), 200)
        assert expect(api.post(f"{root}/notifications/refresh"), 200)["created"] == 0
        assert expect(api.get(f"{root}/notifications"), 200)
        print("Phase 9 alerts, summaries, preferences, dedupe, disabled mode and tenancy passed.")
    finally:
        api.close(); web.close(); other.close(); other_web.close()


if __name__ == "__main__":
    main()
