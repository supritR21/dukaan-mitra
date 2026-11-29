"""Verify the public voice guide and the assistant route in the running web app."""

import httpx


def main() -> None:
    with httpx.Client(base_url="http://localhost:3000", timeout=30) as client:
        response = client.get("/voice/setup")
        assert response.status_code == 200, response.text[:500]
        for marker in ("Wispr Flow", "voice-practice", "wisprflow.ai/downloads", "Review, then send"):
            assert marker in response.text, f"Voice setup is missing {marker}"
        assert client.get("/shops/test-shop/assistant", follow_redirects=False).status_code in (307, 308)
    print("Phase 6 voice setup route, practice field, official download link, and assistant auth passed.")


if __name__ == "__main__":
    main()
