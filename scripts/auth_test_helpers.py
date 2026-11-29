"""Respect Better Auth's registration limit in local and CI smoke checks."""

import time

import httpx


def sign_up_with_retry(client: httpx.Client, name: str, email: str, password: str) -> httpx.Response:
    response: httpx.Response | None = None
    for attempt in range(12):
        response = client.post(
            "/api/auth/sign-up/email",
            json={"name": name, "email": email, "password": password},
        )
        if response.status_code != 429:
            return response
        suggested = response.headers.get("Retry-After", "")
        delay = int(suggested) if suggested.isdigit() else min(5 * (attempt + 1), 30)
        time.sleep(min(max(delay, 1), 30))
    assert response is not None
    return response
