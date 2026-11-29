import asyncio
import time
from functools import lru_cache

import httpx
import jwt
from fastapi import HTTPException, status

from app.core.config import Settings, get_settings


class JWTVerifier:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.keys: dict[str, dict] = {}
        self.expires_at = 0.0
        self.lock = asyncio.Lock()

    async def _refresh_keys(self) -> None:
        async with self.lock:
            async with httpx.AsyncClient(timeout=5.0) as client:
                response = await client.get(self.settings.auth_jwks_url)
                response.raise_for_status()
                payload = response.json()
            keys = payload.get("keys", [])
            self.keys = {
                key["kid"]: key
                for key in keys
                if isinstance(key, dict) and key.get("kid") and key.get("kty") == "EC"
            }
            self.expires_at = time.monotonic() + 300

    async def verify(self, token: str) -> str:
        unauthorized = HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired authentication token",
            headers={"WWW-Authenticate": "Bearer"},
        )
        try:
            header = jwt.get_unverified_header(token)
            if header.get("alg") != "ES256" or not header.get("kid"):
                raise unauthorized
            kid = header["kid"]
            if kid not in self.keys or time.monotonic() >= self.expires_at:
                await self._refresh_keys()
            key_data = self.keys.get(kid)
            if key_data is None:
                raise unauthorized
            signing_key = jwt.PyJWK.from_dict(key_data, algorithm="ES256").key
            claims = jwt.decode(
                token,
                signing_key,
                algorithms=["ES256"],
                audience=self.settings.auth_audience,
                issuer=self.settings.auth_issuer,
                options={"require": ["sub", "exp", "iat", "iss", "aud"]},
            )
            subject = claims.get("sub")
            if not isinstance(subject, str) or not subject:
                raise unauthorized
            return subject
        except HTTPException:
            raise
        except (jwt.PyJWTError, httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
            raise unauthorized from exc


@lru_cache
def get_jwt_verifier() -> JWTVerifier:
    return JWTVerifier(get_settings())
