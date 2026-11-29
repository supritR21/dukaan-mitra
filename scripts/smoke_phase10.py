"""Exercise concurrency, idempotency, expiry, tenant isolation and rate limiting."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from secrets import token_hex
from threading import Barrier

import httpx

from auth_test_helpers import sign_up_with_retry

WEB = "http://localhost:3000"
API = "http://localhost:8000/api/v1"
IST = timezone(timedelta(hours=5, minutes=30))


def expect(response: httpx.Response, status: int):
    assert response.status_code == status, f"Expected {status}, got {response.status_code}: {response.text[:700]}"
    return response.json()


def account(label: str) -> tuple[httpx.Client, str]:
    web = httpx.Client(base_url=WEB, timeout=60)
    expect(sign_up_with_retry(web, label, f"phase10-{label}-{token_hex(6)}@example.test",
                              f"LocalSmoke!{token_hex(12)}"), 200)
    return web, expect(web.get("/api/auth/token"), 200)["token"]


def concurrent_sales(token: str, path: str, body: dict, keys: tuple[str, str]) -> list[httpx.Response]:
    barrier = Barrier(2)

    def send(key: str) -> httpx.Response:
        with httpx.Client(base_url=API, headers={"Authorization": f"Bearer {token}"}, timeout=60) as api:
            barrier.wait(timeout=15)
            return api.post(path, json=body, headers={"Idempotency-Key": key})

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(send, key) for key in keys]
        return [future.result() for future in futures]


def main() -> None:
    web, token = account("owner")
    other_web, other_token = account("outsider")
    api = httpx.Client(base_url=API, headers={"Authorization": f"Bearer {token}"}, timeout=60)
    other = httpx.Client(base_url=API, headers={"Authorization": f"Bearer {other_token}"}, timeout=60)
    try:
        shop = expect(api.post("/shops", json={"name": "Phase 10 Security", "category": "Kirana",
                                               "owner_name": "Owner", "location": "Delhi"}), 201)
        root = f"/shops/{shop['id']}"
        assert httpx.get(f"{API}{root}/products").status_code == 401
        expect(other.get(f"{root}/products"), 404)
        expect(other.post(f"{root}/sales", json={}, headers={"Idempotency-Key": token_hex(12)}), 404)
        allowed = httpx.options(f"{API}/shops", headers={"Origin": WEB,
            "Access-Control-Request-Method": "POST"})
        assert allowed.headers.get("access-control-allow-origin") == WEB
        blocked = httpx.options(f"{API}/shops", headers={"Origin": "https://untrusted.example",
            "Access-Control-Request-Method": "POST"})
        assert "access-control-allow-origin" not in blocked.headers

        def product(sku: str, quantity: str, expiry: str | None = None) -> str:
            created = expect(api.post(f"{root}/products", json={"sku": sku, "name": sku,
                "unit": "piece", "purchase_price": "5", "selling_price": "10"}), 201)
            expect(api.post(f"{root}/inventory/batches", json={"product_id": created["id"],
                "quantity": quantity, "unit_cost": "5", "expiry_date": expiry},
                headers={"Idempotency-Key": token_hex(12)}), 201)
            return created["id"]

        one = product("CONCURRENT-RETRY", "2")
        body = {"items": [{"product_id": one, "quantity": "1"}],
                "payments": [{"method": "cash", "amount": "10"}]}
        same_key = token_hex(12)
        retries = concurrent_sales(token, f"{root}/sales", body, (same_key, same_key))
        assert [response.status_code for response in retries] == [201, 201], [r.text[:500] for r in retries]
        assert retries[0].json()["id"] == retries[1].json()["id"]
        assert Decimal(expect(api.get(f"{root}/products/{one}"), 200)["quantity"]) == 1
        expect(api.post(f"{root}/sales", json={**body, "discount_amount": "1"},
                        headers={"Idempotency-Key": same_key}), 409)

        two = product("CONCURRENT-STOCK", "1")
        body2 = {"items": [{"product_id": two, "quantity": "1"}],
                 "payments": [{"method": "cash", "amount": "10"}]}
        raced = concurrent_sales(token, f"{root}/sales", body2, (token_hex(12), token_hex(12)))
        assert sorted(response.status_code for response in raced) == [201, 409], [r.text[:500] for r in raced]
        assert Decimal(expect(api.get(f"{root}/products/{two}"), 200)["quantity"]) == 0

        expired = product("EXPIRED-STOCK", "1", (datetime.now(IST).date() - timedelta(days=1)).isoformat())
        expired_body = {"items": [{"product_id": expired, "quantity": "1"}],
                        "payments": [{"method": "cash", "amount": "10"}]}
        expect(api.post(f"{root}/sales", json=expired_body,
                        headers={"Idempotency-Key": token_hex(12)}), 409)
        assert Decimal(expect(api.get(f"{root}/products/{expired}"), 200)["quantity"]) == 1

        for _ in range(30):
            expect(api.get(f"{root}/assistant/conversations"), 200)
        limited = api.get(f"{root}/assistant/conversations")
        assert limited.status_code == 429 and int(limited.headers["Retry-After"]) > 0
        expect(api.get(f"{root}/products"), 200)
        print("Phase 10 concurrency, retry, expiry, authorization, CORS and rate-limit checks passed.")
    finally:
        api.close()
        other.close()
        web.close()
        other_web.close()


if __name__ == "__main__":
    main()
