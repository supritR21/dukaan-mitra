"""Exercise saved forecasts, sparse handling, tenancy and assistant access."""

from datetime import datetime, timedelta, timezone
from secrets import token_hex
from uuid import uuid4

import httpx

from auth_test_helpers import sign_up_with_retry

WEB = "http://localhost:3000"
API = "http://localhost:8000/api/v1"
IST = timezone(timedelta(hours=5, minutes=30))


def expect(response: httpx.Response, status: int) -> dict:
    assert response.status_code == status, f"Expected {status}, got {response.status_code}: {response.text[:800]}"
    return response.json()


def account(label: str) -> tuple[httpx.Client, httpx.Client]:
    web = httpx.Client(base_url=WEB, timeout=60)
    expect(sign_up_with_retry(web, label, f"phase7-{label}-{token_hex(6)}@example.test",
                              f"LocalSmoke!{token_hex(12)}"), 200)
    token = expect(web.get("/api/auth/token"), 200)["token"]
    return web, httpx.Client(base_url=API, headers={"Authorization": f"Bearer {token}"}, timeout=120)


def main() -> None:
    web, api = account("owner")
    other_web, other = account("other")
    try:
        shop = expect(api.post("/shops", json={"name": "Forecast Smoke", "category": "Kirana",
                                               "owner_name": "Owner", "location": "Delhi"}), 201)
        root = f"/shops/{shop['id']}"
        assert web.get(f"{root}/forecasts").status_code == 200
        category = expect(api.post(f"{root}/categories", json={"name": "Staples"}), 201)
        rich = expect(api.post(f"{root}/products", json={"sku": "FC-RICE", "name": "Rice",
                    "unit": "kg", "purchase_price": "30", "selling_price": "50",
                    "category_id": category["id"]}), 201)
        sparse = expect(api.post(f"{root}/products", json={"sku": "FC-OIL", "name": "Oil",
                    "unit": "litre", "purchase_price": "80", "selling_price": "110"}), 201)
        proxy = expect(api.post(f"{root}/products", json={"sku": "FC-ATTA", "name": "Atta",
                    "unit": "kg", "purchase_price": "25", "selling_price": "40",
                    "category_id": category["id"]}), 201)
        today = datetime.now(IST).date()
        rows = [{"occurred_on": (today - timedelta(days=day)).isoformat(), "sku": "FC-RICE",
                 "quantity": str(2 + day % 7), "unit_price": "50", "unit_cost": "30",
                 "payment_method": "cash"} for day in range(1, 91)]
        expect(api.post(f"{root}/imports/sales", json={"rows": rows},
                        headers={"Idempotency-Key": token_hex(12)}), 201)
        result = expect(api.post(f"{root}/forecasts/generate", json={"horizon_days": 7}), 200)
        by_id = {row["product_id"]: row for row in result["forecasts"]}
        assert by_id[rich["id"]]["data_sufficiency"] == "adequate", by_id[rich["id"]]
        assert float(by_id[rich["id"]]["expected_demand"]) > 0
        assert len(by_id[rich["id"]]["daily_curve"]) == 7
        assert by_id[sparse["id"]]["data_sufficiency"] == "insufficient"
        assert by_id[sparse["id"]]["expected_demand"] is None
        assert by_id[proxy["id"]]["data_sufficiency"] == "proxy"
        assert float(by_id[proxy["id"]]["expected_demand"]) > 0
        latest = expect(api.get(f"{root}/forecasts/latest"), 200)
        assert latest["run_id"] == result["run_id"] and len(latest["forecasts"]) == 3
        expect(other.get(f"{root}/forecasts/latest"), 404)
        expect(other.post(f"{root}/forecasts/generate", json={"horizon_days": 7}), 404)
        expect(api.post(f"{root}/forecasts/generate", json={"horizon_days": 7,
                    "product_ids": [str(uuid4())]}), 404)
        conversation = expect(api.post(f"{root}/assistant/conversations", json={}), 201)
        answer = expect(api.post(f"{root}/assistant/conversations/{conversation['id']}/messages",
                    json={"request_id": str(uuid4()), "text": "Forecast rice demand next week"}), 200)
        assert answer["status"] == "completed" and answer["cards"][0]["kind"] == "forecast", answer
        assert answer["cards"][0]["data"]["forecasts"][0]["product_id"] == rich["id"]
        demo = expect(api.post("/shops/demo"), 201)
        demo_forecast = expect(api.post(f"/shops/{demo['id']}/forecasts/generate",
                                        json={"horizon_days": 7}), 200)
        assert len(demo_forecast["forecasts"]) == 64
        assert any(row["expected_demand"] is not None for row in demo_forecast["forecasts"])
        print("Phase 7 forecast persistence, sparse data, tenant isolation and assistant passed.")
    finally:
        api.close(); web.close(); other.close(); other_web.close()


if __name__ == "__main__":
    main()
