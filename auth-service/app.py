"""Centavo - auth-service (Port 8001).

Microservicio independiente de autenticación:
- Registro e inicio de sesión de usuarios individuales.
- Hash seguro de contraseñas con PBKDF2-HMAC-SHA256 + salt aleatorio.
- Emisión y verificación de tokens JWT (HS256) para el resto de microservicios.
- Persistencia local aislada en SQLite (auth-service/data/auth.db).
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import sqlite3
import time
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

PORT = int(os.environ.get("PORT", "8001"))
HOST = os.environ.get("HOST", "0.0.0.0")
JWT_SECRET = os.environ.get("JWT_SECRET", "centavo-dev-secret-change-in-prod")
TOKEN_TTL_SECONDS = int(os.environ.get("TOKEN_TTL_SECONDS", str(7 * 24 * 3600)))

DATA_DIR = Path(os.environ.get("DATA_DIR", Path(__file__).parent / "data"))
DB_PATH = DATA_DIR / "auth.db"


def utc_now_iso() -> str:
    return datetime.now(UTC).isoformat()


def b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def b64url_decode(data: str) -> bytes:
    padding = "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode(data + padding)


def create_jwt(payload: dict[str, Any]) -> str:
    header = {"alg": "HS256", "typ": "JWT"}
    body = {
        **payload,
        "iat": int(time.time()),
        "exp": int(time.time()) + TOKEN_TTL_SECONDS,
    }
    header_b64 = b64url_encode(json.dumps(header, separators=(",", ":")).encode("utf-8"))
    body_b64 = b64url_encode(json.dumps(body, separators=(",", ":")).encode("utf-8"))
    signing_input = f"{header_b64}.{body_b64}".encode("ascii")
    sig = hmac.new(JWT_SECRET.encode("utf-8"), signing_input, hashlib.sha256).digest()
    return f"{header_b64}.{body_b64}.{b64url_encode(sig)}"


def verify_jwt(token: str) -> dict[str, Any] | None:
    try:
        parts = token.split(".")
        if len(parts) != 3:
            return None
        header_b64, body_b64, sig_b64 = parts
        signing_input = f"{header_b64}.{body_b64}".encode("ascii")
        expected_sig = hmac.new(JWT_SECRET.encode("utf-8"), signing_input, hashlib.sha256).digest()
        actual_sig = b64url_decode(sig_b64)
        if not hmac.compare_digest(expected_sig, actual_sig):
            return None
        payload = json.loads(b64url_decode(body_b64).decode("utf-8"))
        if payload.get("exp", 0) < int(time.time()):
            return None
        return payload
    except (ValueError, KeyError, TypeError, json.JSONDecodeError):
        return None


def hash_password(password: str, salt_hex: str | None = None) -> tuple[str, str]:
    salt = bytes.fromhex(salt_hex) if salt_hex else secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 120_000)
    return dk.hex(), salt.hex()


def get_conn() -> sqlite3.Connection:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    with get_conn() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                email TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL,
                salt TEXT NOT NULL,
                currency TEXT NOT NULL DEFAULT 'USD',
                created_at TEXT NOT NULL
            )
            """
        )
        # Seed a default demo user if not present
        demo_email = "demo@centavo.app"
        existing = conn.execute("SELECT id FROM users WHERE email = ?", (demo_email,)).fetchone()
        if not existing:
            pwd_hash, salt = hash_password("demo1234")
            conn.execute(
                """
                INSERT INTO users (name, email, password_hash, salt, currency, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                ("Usuario Demo", demo_email, pwd_hash, salt, "USD", utc_now_iso()),
            )
        conn.commit()


def serialize_user(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "name": row["name"],
        "email": row["email"],
        "currency": row["currency"],
        "created_at": row["created_at"],
    }


class AuthHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, format: str, *args: Any) -> None:
        print(f"[auth-service] {self.address_string()} - {format % args}")

    def send_json(self, status: int, payload: dict[str, Any]) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, PUT, PATCH, DELETE, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization")
        self.end_headers()
        self.wfile.write(body)

    def read_json(self) -> dict[str, Any] | None:
        try:
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length) if length > 0 else b"{}"
            return json.loads(raw.decode("utf-8"))
        except (ValueError, json.JSONDecodeError):
            return None

    def get_bearer_token(self) -> str | None:
        auth_header = self.headers.get("Authorization", "")
        if auth_header.startswith("Bearer "):
            return auth_header[7:].strip()
        return None

    def authenticate(self) -> sqlite3.Row | None:
        token = self.get_bearer_token()
        if not token:
            return None
        payload = verify_jwt(token)
        if not payload or "sub" not in payload:
            return None
        with get_conn() as conn:
            return conn.execute("SELECT * FROM users WHERE id = ?", (payload["sub"],)).fetchone()

    def do_OPTIONS(self) -> None:
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, PUT, PATCH, DELETE, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_GET(self) -> None:
        path = urlparse(self.path).path.rstrip("/") or "/"

        if path == "/health":
            self.send_json(200, {"status": "ok", "service": "auth-service", "port": PORT})
            return

        if path == "/auth/verify":
            user = self.authenticate()
            if not user:
                self.send_json(401, {"valid": False, "error": "Token inválido o expirado"})
                return
            self.send_json(200, {"valid": True, "user": serialize_user(user)})
            return

        if path == "/auth/me":
            user = self.authenticate()
            if not user:
                self.send_json(401, {"error": "No autorizado"})
                return
            self.send_json(200, {"user": serialize_user(user)})
            return

        self.send_json(404, {"error": "Ruta no encontrada"})

    def do_POST(self) -> None:
        path = urlparse(self.path).path.rstrip("/") or "/"
        data = self.read_json()
        if data is None:
            self.send_json(400, {"error": "JSON inválido"})
            return

        if path == "/auth/register":
            name = str(data.get("name", "")).strip()
            email = str(data.get("email", "")).strip().lower()
            password = str(data.get("password", ""))
            currency = str(data.get("currency", "USD")).strip().upper() or "USD"

            if not name or not email or "@" not in email:
                self.send_json(400, {"error": "Nombre y correo válidos son obligatorios"})
                return
            if len(password) < 6:
                self.send_json(400, {"error": "La contraseña debe tener al menos 6 caracteres"})
                return
            if currency not in {"USD", "EUR", "MXN", "COP", "ARS", "CLP", "PEN", "BRL"}:
                currency = "USD"

            pwd_hash, salt = hash_password(password)
            created_at = utc_now_iso()
            try:
                with get_conn() as conn:
                    cur = conn.execute(
                        """
                        INSERT INTO users (name, email, password_hash, salt, currency, created_at)
                        VALUES (?, ?, ?, ?, ?, ?)
                        """,
                        (name, email, pwd_hash, salt, currency, created_at),
                    )
                    conn.commit()
                    user = conn.execute("SELECT * FROM users WHERE id = ?", (cur.lastrowid,)).fetchone()
            except sqlite3.IntegrityError:
                self.send_json(409, {"error": "Ya existe una cuenta con ese correo"})
                return

            user_dict = serialize_user(user)
            token = create_jwt({"sub": user_dict["id"], "email": user_dict["email"], "name": user_dict["name"]})
            self.send_json(201, {"token": token, "user": user_dict})
            return

        if path == "/auth/login":
            email = str(data.get("email", "")).strip().lower()
            password = str(data.get("password", ""))
            if not email or not password:
                self.send_json(400, {"error": "Correo y contraseña requeridos"})
                return

            with get_conn() as conn:
                user = conn.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
            if not user:
                self.send_json(401, {"error": "Credenciales incorrectas"})
                return

            computed_hash, _ = hash_password(password, user["salt"])
            if not hmac.compare_digest(computed_hash, user["password_hash"]):
                self.send_json(401, {"error": "Credenciales incorrectas"})
                return

            user_dict = serialize_user(user)
            token = create_jwt({"sub": user_dict["id"], "email": user_dict["email"], "name": user_dict["name"]})
            self.send_json(200, {"token": token, "user": user_dict})
            return

        self.send_json(404, {"error": "Ruta no encontrada"})

    def do_PATCH(self) -> None:
        path = urlparse(self.path).path.rstrip("/") or "/"
        if path != "/auth/me":
            self.send_json(404, {"error": "Ruta no encontrada"})
            return

        user = self.authenticate()
        if not user:
            self.send_json(401, {"error": "No autorizado"})
            return

        data = self.read_json()
        if data is None:
            self.send_json(400, {"error": "JSON inválido"})
            return

        new_name = str(data.get("name", user["name"])).strip() or user["name"]
        new_currency = str(data.get("currency", user["currency"])).strip().upper() or user["currency"]
        if new_currency not in {"USD", "EUR", "MXN", "COP", "ARS", "CLP", "PEN", "BRL"}:
            new_currency = user["currency"]

        with get_conn() as conn:
            conn.execute(
                "UPDATE users SET name = ?, currency = ? WHERE id = ?",
                (new_name, new_currency, user["id"]),
            )
            conn.commit()
            updated = conn.execute("SELECT * FROM users WHERE id = ?", (user["id"],)).fetchone()

        self.send_json(200, {"user": serialize_user(updated)})


def main() -> None:
    init_db()
    server = ThreadingHTTPServer((HOST, PORT), AuthHandler)
    print(f"[auth-service] Escuchando en http://{HOST}:{PORT}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n[auth-service] Detenido.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
