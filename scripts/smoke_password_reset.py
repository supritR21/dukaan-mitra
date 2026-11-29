"""Exercise password reset against the optional local Mailpit Compose stack."""

import re
import time
from secrets import token_hex
from urllib.parse import parse_qs, urlparse

import httpx
from auth_test_helpers import sign_up_with_retry

WEB = "http://localhost:3000"
MAILPIT = "http://localhost:8025"


def main() -> None:
    email = f"phase2-reset-{token_hex(6)}@example.test"
    old_password = f"LocalSmoke!{token_hex(12)}"
    new_password = f"ChangedSmoke!{token_hex(12)}"
    with httpx.Client(base_url=WEB, timeout=15) as client:
        response = sign_up_with_retry(client, "Reset Smoke", email, old_password)
        response.raise_for_status()
        response = client.post(
            "/api/auth/request-password-reset",
            json={"email": email, "redirectTo": f"{WEB}/reset-password"},
            headers={"Origin": WEB},
        )
        response.raise_for_status()

        link = None
        for _ in range(20):
            message = httpx.get(
                f"{MAILPIT}/view/latest.txt",
                params={"query": f"to:{email}"},
                timeout=5,
            )
            if message.status_code == 200:
                match = re.search(r"https?://[^\s]+", message.text)
                if match:
                    link = match.group(0)
                    break
            time.sleep(0.5)
        assert link, "No password reset email arrived in Mailpit"

        reset_link = client.get(link, follow_redirects=False)
        assert reset_link.status_code in (302, 303, 307), reset_link.text[:300]
        location = reset_link.headers["location"]
        token = parse_qs(urlparse(location).query).get("token", [None])[0]
        assert token, f"No reset token in redirect: {location}"

        reset = client.post(
            "/api/auth/reset-password",
            json={"newPassword": new_password, "token": token},
            headers={"Origin": WEB},
        )
        reset.raise_for_status()
        with httpx.Client(base_url=WEB, timeout=15) as signed_out:
            old_login = signed_out.post(
                "/api/auth/sign-in/email", json={"email": email, "password": old_password}
            )
            assert old_login.status_code >= 400, "Old password still works"
            new_login = signed_out.post(
                "/api/auth/sign-in/email", json={"email": email, "password": new_password}
            )
            new_login.raise_for_status()
        print("Password reset smoke passed: SMTP delivery, token exchange, old/new credentials")


if __name__ == "__main__":
    main()
