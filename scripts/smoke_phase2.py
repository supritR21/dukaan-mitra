"""Exercise registration, JWT auth, onboarding, and cross-shop isolation locally."""

from secrets import token_hex

import httpx
from auth_test_helpers import sign_up_with_retry

WEB = "http://localhost:3000"
API = "http://localhost:8000/api/v1"


def expect(response: httpx.Response, status: int) -> dict:
    if response.status_code != status:
        raise AssertionError(f"Expected {status}, got {response.status_code}: {response.text[:500]}")
    return response.json()


def register(label: str) -> tuple[httpx.Client, str, str]:
    client = httpx.Client(base_url=WEB, timeout=15)
    email = f"phase2-{label}-{token_hex(6)}@example.test"
    password = f"LocalSmoke!{token_hex(12)}"
    expect(sign_up_with_retry(client, f"Smoke {label}", email, password), 200)
    token = expect(client.get("/api/auth/token"), 200)["token"]
    return client, email, token


def main() -> None:
    first, first_email, first_token = register("owner")
    second, second_email, second_token = register("employee")
    owner = httpx.Client(base_url=API, headers={"Authorization": f"Bearer {first_token}"}, timeout=90)
    employee = httpx.Client(base_url=API, headers={"Authorization": f"Bearer {second_token}"})
    try:
        expect(httpx.get(f"{API}/shops"), 401)
        shop = expect(
            owner.post(
                "/shops",
                json={
                    "name": "Phase 2 Smoke Kirana",
                    "category": "Kirana",
                    "owner_name": "Smoke Owner",
                    "location": "Delhi",
                    "preferred_language": "hi",
                    "categories": ["Staples"],
                    "initial_products": [
                        {
                            "sku": "RICE-01",
                            "name": "Rice",
                            "category": "Staples",
                            "unit": "kg",
                            "purchase_price": "40.00",
                            "selling_price": "50.00",
                            "quantity": "5.000",
                        }
                    ],
                },
            ),
            201,
        )
        shop_id = shop["id"]
        assert shop["role"] == "owner"
        assert len(expect(owner.get("/shops"), 200)) == 1
        assert expect(employee.get("/shops"), 200) == []
        expect(employee.get(f"/shops/{shop_id}"), 404)
        expect(employee.get(f"/shops/{shop_id}/products"), 404)
        products = expect(owner.get(f"/shops/{shop_id}/products"), 200)
        assert products[0]["quantity"] == "5.000"
        expect(owner.post(f"/shops/{shop_id}/members", json={"email": second_email}), 201)
        assert expect(employee.get(f"/shops/{shop_id}"), 200)["role"] == "employee"
        expect(employee.post(f"/shops/{shop_id}/members", json={"email": first_email}), 403)
        expect(httpx.get(f"{API}/shops", headers={"Authorization": "Bearer invalid"}), 401)
        demo = expect(owner.post("/shops/demo"), 201)
        assert demo["is_demo"] is True
        assert demo["demo_purchase_budget"] == "10000.00"
        assert len(expect(owner.get(f"/shops/{demo['id']}/products"), 200)) == 64
        assert expect(owner.post("/shops/demo"), 201)["id"] == demo["id"]
        expect(employee.get(f"/shops/{demo['id']}"), 404)
        print("Phase 2 smoke passed: registration, JWT, onboarding, stock, tenant isolation, roles, demo")
        print(f"Synthetic demo shop: {demo['id']}")
    finally:
        owner.close()
        employee.close()
        first.close()
        second.close()


if __name__ == "__main__":
    main()
