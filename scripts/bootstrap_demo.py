"""Create or sign in to a demo account and seed its reproducible synthetic shop."""

import argparse
import getpass

import httpx


def required(response: httpx.Response, label: str) -> dict:
    if not response.is_success:
        raise RuntimeError(f"{label} failed ({response.status_code}): {response.text[:400]}")
    return response.json()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", required=True, help="Public HTTPS origin, for example https://dukaan.example.com")
    parser.add_argument("--email", required=True, help="Email for the demo account")
    args = parser.parse_args()
    if not args.base_url.startswith("https://"):
        parser.error("Use the public HTTPS URL")
    password = getpass.getpass("Demo account password: ")
    if len(password) < 10:
        parser.error("The password must be at least 10 characters")
    with httpx.Client(base_url=args.base_url.rstrip("/"), timeout=120) as client:
        registration = client.post("/api/auth/sign-up/email", json={
            "name": "DukaanMitra Demo", "email": args.email, "password": password,
        })
        if not registration.is_success:
            required(client.post("/api/auth/sign-in/email", json={
                "email": args.email, "password": password,
            }), "Sign in")
        token = required(client.get("/api/auth/token"), "JWT issuance")["token"]
        headers = {"Authorization": f"Bearer {token}"}
        demo = required(client.post("/api/v1/shops/demo", headers=headers), "Demo seed")
        shop_id = demo["id"]
        required(client.get(f"/api/v1/shops/{shop_id}/products", headers=headers), "Demo data access")
        required(client.get(f"/api/v1/shops/{shop_id}/analytics/summary", headers=headers), "Demo analytics")
        print(f"Demo account ready: {args.email}; synthetic shop {shop_id}")
        print(f"Open {args.base_url.rstrip('/')}/shops/{shop_id}")


if __name__ == "__main__":
    main()
