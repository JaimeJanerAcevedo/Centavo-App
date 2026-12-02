"""Unit and HTTP tests for auth-service base structure (register, login, session verification)."""

from __future__ import annotations

import hashlib
import io
import json
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
AUTH_SERVICE_DIR = ROOT / "auth-service"
if str(AUTH_SERVICE_DIR) not in sys.path:
    sys.path.insert(0, str(AUTH_SERVICE_DIR))

from app import build_auth_service, create_server
from auth.config import AuthConfig
from auth.logging_utils import safe_log, sanitize_log_message
from auth.passwords import (
    PBKDF2_ALGORITHM,
    PBKDF2_ITERATIONS,
    SALT_BYTES,
    hash_password,
    verify_password,
)


def http_json(
    method: str,
    url: str,
    payload: dict | None = None,
    token: str | None = None,
) -> tuple[int, dict]:
    headers: dict[str, str] = {}
    data = None
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    if token is not None:
        headers["Authorization"] = f"Bearer {token}"

    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as err:
        body = err.read().decode("utf-8")
        return err.code, json.loads(body) if body else {}


class AuthServiceUnitTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_dir = tempfile.TemporaryDirectory(prefix="centavo_auth_unit_")
        data_dir = Path(self.tmp_dir.name)
        self.config = AuthConfig(
            host="127.0.0.1",
            port=0,
            jwt_secret="unit-test-secret",
            token_ttl_seconds=3600,
            data_dir=data_dir,
            db_path=data_dir / "auth.db",
        )
        self.service = build_auth_service(self.config)
        self.service.initialize()

    def tearDown(self) -> None:
        self.tmp_dir.cleanup()

    def test_password_hashing_preserves_existing_pbkdf2_logic(self) -> None:
        salt_hex = "00112233445566778899aabbccddeeff"
        expected = hashlib.pbkdf2_hmac("sha256", b"secret123", bytes.fromhex(salt_hex), 120_000).hex()

        computed_hash, returned_salt = hash_password("secret123", salt_hex)
        self.assertEqual(PBKDF2_ALGORITHM, "sha256")
        self.assertEqual(PBKDF2_ITERATIONS, 120_000)
        self.assertEqual(SALT_BYTES, 16)
        self.assertEqual(returned_salt, salt_hex)
        self.assertEqual(computed_hash, expected)
        self.assertTrue(verify_password("secret123", computed_hash, salt_hex))
        self.assertFalse(verify_password("wrong", computed_hash, salt_hex))
        self.assertFalse(verify_password("secret123", computed_hash, "not-valid-hex"))

    def test_register_login_and_central_session_verification(self) -> None:
        # Register new user
        reg = self.service.register(
            {"name": "María López", "email": "MARIA@Centavo.app", "password": "password123", "currency": "MXN"}
        )
        self.assertEqual(reg.status, 201)
        self.assertIn("token", reg.payload)
        user = reg.payload["user"]
        self.assertEqual(user["email"], "maria@centavo.app")
        self.assertEqual(user["currency"], "MXN")
        self.assertNotIn("password_hash", user)
        self.assertNotIn("salt", user)

        # Duplicate email rejected
        dup = self.service.register(
            {"name": "Otra María", "email": "maria@centavo.app", "password": "password123"}
        )
        self.assertEqual(dup.status, 409)

        # Verify session via central SessionManager
        verified = self.service.verify_session(f"Bearer {reg.payload['token']}")
        self.assertEqual(verified.status, 200)
        self.assertTrue(verified.payload["valid"])
        self.assertEqual(verified.payload["user"]["id"], user["id"])

        # Login with correct and wrong credentials
        ok_login = self.service.login({"email": "maria@centavo.app", "password": "password123"})
        self.assertEqual(ok_login.status, 200)
        self.assertIn("token", ok_login.payload)

        bad_login = self.service.login({"email": "maria@centavo.app", "password": "wrongpassword"})
        self.assertEqual(bad_login.status, 401)

    def test_central_session_rejects_expired_tampered_and_missing_tokens(self) -> None:
        demo_login = self.service.login({"email": "demo@centavo.app", "password": "demo1234"})
        self.assertEqual(demo_login.status, 200)
        valid_token = demo_login.payload["token"]

        # Missing / malformed headers
        self.assertFalse(self.service.sessions.validate_session(None).valid)
        self.assertFalse(self.service.sessions.validate_session("").valid)
        self.assertFalse(self.service.sessions.validate_session(f"Basic {valid_token}").valid)
        self.assertFalse(self.service.sessions.validate_session("Bearer ").valid)

        # Tampered signature
        tampered = valid_token[:-1] + ("A" if valid_token[-1] != "A" else "B")
        self.assertFalse(self.service.sessions.validate_session(f"Bearer {tampered}").valid)

        # Expired token
        expired_token = self.service.sessions.issue_session_token(demo_login.payload["user"], now=1_000)
        self.assertFalse(
            self.service.sessions.validate_session(f"Bearer {expired_token}", now=1_000 + 3601).valid
        )

        # Non-existent user ID in valid signature
        ghost_token = self.service.sessions.create_token({"sub": 999999, "email": "ghost@centavo.app"})
        self.assertFalse(self.service.sessions.validate_session(f"Bearer {ghost_token}").valid)

    def test_logging_never_exposes_credentials_or_tokens(self) -> None:
        demo_login = self.service.login({"email": "demo@centavo.app", "password": "demo1234"})
        jwt_token = demo_login.payload["token"]

        raw_msg = (
            f"GET /auth/verify?token={jwt_token}&password=miPassword123 "
            f"Authorization: Bearer {jwt_token} secret=supersecret"
        )
        sanitized = sanitize_log_message(raw_msg)
        self.assertNotIn(jwt_token, sanitized)
        self.assertNotIn("miPassword123", sanitized)
        self.assertNotIn("supersecret", sanitized)
        self.assertIn("[REDACTED_TOKEN]", sanitized)

        buf = io.StringIO()
        safe_log(raw_msg, stream=buf)
        output = buf.getvalue()
        self.assertNotIn(jwt_token, output)
        self.assertNotIn("miPassword123", output)

        # Config repr also redacts secrets
        cfg_repr = repr(self.config)
        self.assertNotIn("unit-test-secret", cfg_repr)
        self.assertNotIn("demo1234", cfg_repr)


class AuthServiceHttpTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_dir = tempfile.TemporaryDirectory(prefix="centavo_auth_http_")
        data_dir = Path(self.tmp_dir.name)
        config = AuthConfig(
            host="127.0.0.1",
            port=0,
            jwt_secret="http-test-secret",
            token_ttl_seconds=3600,
            data_dir=data_dir,
            db_path=data_dir / "auth.db",
        )
        self.server, _ = create_server(config)
        self.port = self.server.server_address[1]
        self.base_url = f"http://127.0.0.1:{self.port}"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=3)
        self.tmp_dir.cleanup()

    def test_http_endpoints_register_login_verify_and_me(self) -> None:
        status, health = http_json("GET", f"{self.base_url}/health")
        self.assertEqual(status, 200)
        self.assertEqual(health["status"], "ok")

        # Register
        status, reg = http_json(
            "POST",
            f"{self.base_url}/auth/register",
            {"name": "Carlos Ruiz", "email": "carlos@centavo.app", "password": "password123", "currency": "COP"},
        )
        self.assertEqual(status, 201)
        token = reg["token"]

        # Verify valid session
        status, verified = http_json("GET", f"{self.base_url}/auth/verify", token=token)
        self.assertEqual(status, 200)
        self.assertTrue(verified["valid"])
        self.assertEqual(verified["user"]["email"], "carlos@centavo.app")

        # Verify invalid session
        status, invalid = http_json("GET", f"{self.base_url}/auth/verify", token="bad.token.value")
        self.assertEqual(status, 401)
        self.assertFalse(invalid["valid"])

        # Login
        status, logged = http_json(
            "POST",
            f"{self.base_url}/auth/login",
            {"email": "carlos@centavo.app", "password": "password123"},
        )
        self.assertEqual(status, 200)
        login_token = logged["token"]

        # GET /auth/me & PATCH /auth/me
        status, me = http_json("GET", f"{self.base_url}/auth/me", token=login_token)
        self.assertEqual(status, 200)
        self.assertEqual(me["user"]["name"], "Carlos Ruiz")

        status, updated = http_json(
            "PATCH",
            f"{self.base_url}/auth/me",
            {"name": "Carlos R.", "currency": "EUR"},
            token=login_token,
        )
        self.assertEqual(status, 200)
        self.assertEqual(updated["user"]["name"], "Carlos R.")
        self.assertEqual(updated["user"]["currency"], "EUR")


if __name__ == "__main__":
    unittest.main()
