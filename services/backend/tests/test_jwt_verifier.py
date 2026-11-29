import asyncio
import time
from datetime import datetime, timedelta, timezone

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi import HTTPException

from app.auth.jwt_verifier import JWTVerifier
from app.core.config import Settings


def make_verifier():
    private_key = ec.generate_private_key(ec.SECP256R1())
    public_jwk = jwt.algorithms.ECAlgorithm.to_jwk(private_key.public_key(), as_dict=True)
    public_jwk["kid"] = "test-key"
    settings = Settings(auth_issuer="https://auth.example", auth_audience="dukaan-mitra-api")
    verifier = JWTVerifier(settings)
    verifier.keys = {"test-key": public_jwk}
    verifier.expires_at = time.monotonic() + 60
    return verifier, private_key


def make_token(private_key, **claims):
    now = datetime.now(timezone.utc)
    return jwt.encode(
        {
            "sub": "user-123",
            "iss": "https://auth.example",
            "aud": "dukaan-mitra-api",
            "iat": now,
            "exp": now + timedelta(minutes=5),
            **claims,
        },
        private_key,
        algorithm="ES256",
        headers={"kid": "test-key"},
    )


def test_accepts_valid_signed_token() -> None:
    verifier, private_key = make_verifier()
    assert asyncio.run(verifier.verify(make_token(private_key))) == "user-123"


@pytest.mark.parametrize(
    "claims",
    [
        {"aud": "another-api"},
        {"iss": "https://attacker.example"},
        {"exp": datetime.now(timezone.utc) - timedelta(minutes=1)},
    ],
)
def test_rejects_wrong_audience_issuer_or_expiry(claims) -> None:
    verifier, private_key = make_verifier()
    with pytest.raises(HTTPException) as failure:
        asyncio.run(verifier.verify(make_token(private_key, **claims)))
    assert failure.value.status_code == 401


def test_rejects_forged_signature() -> None:
    verifier, _ = make_verifier()
    other_private_key = ec.generate_private_key(ec.SECP256R1())
    with pytest.raises(HTTPException) as failure:
        asyncio.run(verifier.verify(make_token(other_private_key)))
    assert failure.value.status_code == 401
