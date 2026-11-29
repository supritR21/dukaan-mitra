"""Check assistant routing, checkpoint resume, approval, and tenant isolation."""

from decimal import Decimal
from secrets import token_hex
from uuid import uuid4

import httpx

from auth_test_helpers import sign_up_with_retry

WEB = "http://localhost:3000"
API = "http://localhost:8000/api/v1"


def expect(response: httpx.Response, status: int) -> dict:
    assert response.status_code == status, f"Expected {status}, got {response.status_code}: {response.text[:800]}"
    return response.json()


def account(label: str) -> tuple[httpx.Client, httpx.Client]:
    web = httpx.Client(base_url=WEB, timeout=45)
    email = f"phase5-{label}-{token_hex(6)}@example.test"
    expect(sign_up_with_retry(web, label, email, f"LocalSmoke!{token_hex(12)}"), 200)
    token = expect(web.get("/api/auth/token"), 200)["token"]
    return web, httpx.Client(base_url=API, headers={"Authorization": f"Bearer {token}"}, timeout=45)


def main() -> None:
    web, api = account("owner")
    outsider_web, outsider = account("outsider")
    try:
        shop = expect(api.post("/shops", json={"name": "Assistant Smoke Shop", "category": "Kirana",
                                                "owner_name": "Owner", "location": "Delhi"}), 201)
        root = f"/shops/{shop['id']}"
        assert web.get(f"{root}/assistant").status_code == 200
        product = expect(api.post(f"{root}/products", json={"sku": "ASSIST-RICE", "name": "Rice",
                                                          "unit": "kg", "purchase_price": "30", "selling_price": "50"}), 201)
        expect(api.post(f"{root}/inventory/batches", json={"product_id": product["id"],
                                                            "quantity": "10", "unit_cost": "30"},
                        headers={"Idempotency-Key": token_hex(12)}), 201)
        customer = expect(api.post(f"{root}/customers", json={"name": "Ramesh"}), 201)
        conversation = expect(api.post(f"{root}/assistant/conversations", json={}), 201)
        path = f"{root}/assistant/conversations/{conversation['id']}"
        expect(outsider.get(f"{root}/assistant/conversations"), 404)
        expect(outsider.get(path), 404)

        read_id = str(uuid4())
        read = expect(api.post(f"{path}/messages", json={"request_id": read_id,
                                                          "text": "How much did I sell today?"}), 200)
        assert read["status"] == "completed" and read["cards"][0]["kind"] == "sales_summary", read
        assert expect(api.post(f"{path}/messages", json={"request_id": read_id,
                                                          "text": "How much did I sell today?"}), 200) == read
        assert Decimal(expect(api.get(f"{root}/products/{product['id']}"), 200)["quantity"]) == 10

        hindi_read = expect(api.post(f"{path}/messages", json={"request_id": str(uuid4()),
                                                               "text": "मैंने आज कितनी बिक्री की?"}), 200)
        assert hindi_read["status"] == "completed" and hindi_read["language"] == "hi", hindi_read

        hinglish_id = str(uuid4())
        hinglish = expect(api.post(f"{path}/messages", json={"request_id": hinglish_id,
                                                             "text": "Maine 1 kg chawal ₹50 mein becha"}), 200)
        assert hinglish["status"] == "pending_confirmation" and hinglish["language"] == "hinglish", hinglish
        expect(api.post(f"{path}/requests/{hinglish_id}/resume", json={"decision": "reject"}), 200)

        reject_id = str(uuid4())
        rejected_preview = expect(api.post(f"{path}/messages", json={"request_id": reject_id,
                                                                      "text": "I sold 2 kg rice for ₹100"}), 200)
        assert rejected_preview["status"] == "pending_confirmation" and rejected_preview["steps"][0]["kind"] == "sale"
        assert Decimal(expect(api.get(f"{root}/products/{product['id']}"), 200)["quantity"]) == 10
        rejected = expect(api.post(f"{path}/requests/{reject_id}/resume", json={"decision": "reject"}), 200)
        assert rejected["status"] == "rejected"
        assert Decimal(expect(api.get(f"{root}/products/{product['id']}"), 200)["quantity"]) == 10

        sale_id = str(uuid4())
        preview = expect(api.post(f"{path}/messages", json={"request_id": sale_id,
                                                             "text": "I sold 2 kg rice for ₹100"}), 200)
        assert preview["status"] == "pending_confirmation"
        assert expect(outsider.post(f"{path}/requests/{sale_id}/resume", json={"decision": "approve"}), 404)
        assert Decimal(expect(api.get(f"{root}/products/{product['id']}"), 200)["quantity"]) == 10
        approved = expect(api.post(f"{path}/requests/{sale_id}/resume", json={"decision": "approve"}), 200)
        assert approved["status"] == "completed" and approved["results"][-1]["write"]
        assert Decimal(expect(api.get(f"{root}/products/{product['id']}"), 200)["quantity"]) == 8
        assert expect(api.post(f"{path}/requests/{sale_id}/resume", json={"decision": "approve"}), 200) == approved
        assert Decimal(expect(api.get(f"{root}/products/{product['id']}"), 200)["quantity"]) == 8

        top_product = expect(api.post(f"{path}/messages", json={"request_id": str(uuid4()),
            "text": "Which product made the most profit this month?"}), 200)
        assert top_product["status"] == "completed"
        assert top_product["cards"][0]["kind"] == "top_product"
        assert top_product["cards"][0]["data"]["products"][0]["name"] == "Rice"
        hindi_top = expect(api.post(f"{path}/messages", json={"request_id": str(uuid4()),
            "text": "Is mahine meri dukaan ka sabse profitable product kaunsa hai?"}), 200)
        assert hindi_top["status"] == "completed" and hindi_top["language"] == "hinglish"
        assert hindi_top["cards"][0]["data"]["products"][0]["name"] == "Rice"

        stale_id = str(uuid4())
        stale = expect(api.post(f"{path}/messages", json={"request_id": stale_id,
                                                           "text": "I sold 1 kg rice for ₹50"}), 200)
        assert stale["status"] == "pending_confirmation"
        expect(api.patch(f"{root}/products/{product['id']}", json={"selling_price": "60"}), 200)
        stale_result = expect(api.post(f"{path}/requests/{stale_id}/resume", json={"decision": "approve"}), 200)
        assert stale_result["status"] == "failed" and "changed after preview" in stale_result["text"]
        assert Decimal(expect(api.get(f"{root}/products/{product['id']}"), 200)["quantity"]) == 8

        expect(api.post(f"{root}/credit/transactions", json={"customer_id": customer["id"], "amount": "300"},
                        headers={"Idempotency-Key": token_hex(12)}), 201)
        multi_id = str(uuid4())
        multi = expect(api.post(f"{path}/messages", json={"request_id": multi_id,
                                                         "text": "Ramesh ne ₹700 ka samaan udhaar liya aur ₹200 purana udhaar chukaya"}), 200)
        assert multi["status"] == "pending_confirmation" and [row["kind"] for row in multi["steps"]] == ["credit_charge", "credit_repayment"], multi
        multi_done = expect(api.post(f"{path}/requests/{multi_id}/resume", json={"decision": "approve"}), 200)
        assert multi_done["status"] == "completed" and len([row for row in multi_done["results"] if row["write"]]) == 2, multi_done
        credit = expect(api.get(f"{root}/credit/customers/{customer['id']}"), 200)
        assert Decimal(credit["outstanding"]) == 800

        expense_id = str(uuid4())
        with api.stream("POST", f"{path}/messages/stream", json={"request_id": expense_id,
                                                                   "text": "I paid ₹40 electricity bill"}) as response:
            assert response.status_code == 200
            events = "\n".join(response.iter_lines())
            assert "event: done" in events and "pending_confirmation" in events, events[:1000]
        expect(api.post(f"{path}/requests/{expense_id}/resume", json={"decision": "approve"}), 200)
        detail = expect(api.get(path), 200)
        assert detail["pending"] is None and len(detail["messages"]) >= 16
        assert customer["name"] == "Ramesh"
        print("Phase 5 smoke passed: Hindi, English, Hinglish, multi-intent, SSE, approval, rejection, idempotency, stock, and tenant isolation")
    finally:
        web.close(); api.close(); outsider_web.close(); outsider.close()


if __name__ == "__main__":
    main()
