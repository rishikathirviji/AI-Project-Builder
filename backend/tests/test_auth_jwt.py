import asyncio
import unittest
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import jwt
from cryptography.hazmat.primitives.asymmetric import ec, rsa
from fastapi import HTTPException

from app.core import auth
from app.core.config import settings


class JWTVerificationTests(unittest.TestCase):
    """Tests for JWKS (ES256/RS256), legacy HS256, and local dev JWT verification."""

    def setUp(self) -> None:
        self._orig = {
            "supabase_url": settings.supabase_url,
            "supabase_anon_key": settings.supabase_anon_key,
            "supabase_jwt_secret": settings.supabase_jwt_secret,
        }
        auth._get_jwks_client.cache_clear()

    def tearDown(self) -> None:
        for k, v in self._orig.items():
            setattr(settings, k, v)
        auth._get_jwks_client.cache_clear()

    def _claims(self, sub: str = "user-123", expired: bool = False) -> dict:
        now = datetime.now(timezone.utc)
        exp = now - timedelta(minutes=5) if expired else now + timedelta(minutes=15)
        return {
            "sub": sub,
            "email": "tester@example.com",
            "aud": "authenticated",
            "iat": now,
            "exp": exp,
        }

    def test_local_dev_hs256_round_trip(self) -> None:
        settings.supabase_url = ""
        settings.supabase_anon_key = ""
        settings.supabase_jwt_secret = ""

        token = auth.create_local_access_token("local-1", "local@example.com")
        user = asyncio.run(auth.verify_access_token(token))
        self.assertEqual(user.id, "local-1")
        self.assertEqual(user.email, "local@example.com")
        self.assertEqual(user.provider, "local")

    def test_legacy_supabase_hs256_when_explicitly_configured(self) -> None:
        settings.supabase_url = "https://demo.supabase.co"
        settings.supabase_anon_key = "anon"
        settings.supabase_jwt_secret = "super-secret-legacy-hs256-key-32bytes"

        token = jwt.encode(self._claims("sb-hs"), settings.supabase_jwt_secret, algorithm="HS256")
        user = asyncio.run(auth.verify_access_token(token))
        self.assertEqual(user.id, "sb-hs")
        self.assertEqual(user.provider, "supabase")

    def test_legacy_hs256_rejected_when_jwt_secret_not_configured(self) -> None:
        settings.supabase_url = "https://demo.supabase.co"
        settings.supabase_anon_key = "anon"
        settings.supabase_jwt_secret = ""

        token = jwt.encode(self._claims("sb-hs"), "some-secret", algorithm="HS256")
        with self.assertRaises(HTTPException) as ctx:
            asyncio.run(auth.verify_access_token(token))
        self.assertEqual(ctx.exception.status_code, 401)

    def test_supabase_jwks_es256_verification(self) -> None:
        settings.supabase_url = "https://demo.supabase.co"
        settings.supabase_anon_key = "anon"
        settings.supabase_jwt_secret = ""

        private_key = ec.generate_private_key(ec.SECP256R1())
        public_key = private_key.public_key()
        token = jwt.encode(
            self._claims("sb-es256"),
            private_key,
            algorithm="ES256",
            headers={"kid": "key-ec-1"},
        )

        mock_client = MagicMock()
        mock_client.get_signing_key_from_jwt.return_value = SimpleNamespace(key=public_key)

        with patch.object(auth, "_get_jwks_client", return_value=mock_client):
            user = asyncio.run(auth.verify_access_token(token))

        self.assertEqual(user.id, "sb-es256")
        self.assertEqual(user.email, "tester@example.com")
        self.assertEqual(user.provider, "supabase")

    def test_supabase_jwks_rs256_verification(self) -> None:
        settings.supabase_url = "https://demo.supabase.co"
        settings.supabase_anon_key = "anon"
        settings.supabase_jwt_secret = ""

        private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        public_key = private_key.public_key()
        token = jwt.encode(
            self._claims("sb-rs256"),
            private_key,
            algorithm="RS256",
            headers={"kid": "key-rsa-1"},
        )

        mock_client = MagicMock()
        mock_client.get_signing_key_from_jwt.return_value = SimpleNamespace(key=public_key)

        with patch.object(auth, "_get_jwks_client", return_value=mock_client):
            user = asyncio.run(auth.verify_access_token(token))

        self.assertEqual(user.id, "sb-rs256")
        self.assertEqual(user.provider, "supabase")

    def test_jwks_rejects_bad_signature_and_expired_token(self) -> None:
        settings.supabase_url = "https://demo.supabase.co"
        settings.supabase_anon_key = "anon"
        settings.supabase_jwt_secret = ""

        key1 = ec.generate_private_key(ec.SECP256R1())
        key2 = ec.generate_private_key(ec.SECP256R1())

        bad_sig_token = jwt.encode(self._claims("u1"), key1, algorithm="ES256")
        expired_token = jwt.encode(self._claims("u1", expired=True), key2, algorithm="ES256")

        mock_client = MagicMock()
        mock_client.get_signing_key_from_jwt.return_value = SimpleNamespace(key=key2.public_key())

        with patch.object(auth, "_get_jwks_client", return_value=mock_client):
            for tok in (bad_sig_token, expired_token):
                with self.assertRaises(HTTPException) as ctx:
                    asyncio.run(auth.verify_access_token(tok))
                self.assertEqual(ctx.exception.status_code, 401)


if __name__ == "__main__":
    unittest.main()
