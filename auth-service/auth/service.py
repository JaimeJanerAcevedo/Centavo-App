"""Casos de uso de autenticación: registro, inicio de sesión, verificación y perfil."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .config import AuthConfig
from .passwords import hash_password, verify_password
from .repository import AuthRepository, DuplicateEmailError, serialize_user
from .session import SessionManager


@dataclass(frozen=True)
class ServiceResponse:
    """Respuesta estructurada de un caso de uso lista para serializar en HTTP."""

    status: int
    payload: dict[str, Any]


class AuthService:
    """Coordina registro, login, validación de sesión y perfil del usuario."""

    def __init__(
        self,
        *,
        config: AuthConfig,
        repository: AuthRepository,
        sessions: SessionManager,
    ) -> None:
        self.config = config
        self.repository = repository
        self.sessions = sessions

    def initialize(self) -> None:
        """Inicializa la base de datos local y el usuario demo por defecto."""
        self.repository.init_db(
            demo_name=self.config.demo_name,
            demo_email=self.config.demo_email,
            demo_password=self.config.demo_password,
            demo_currency=self.config.demo_currency,
        )

    def register(self, data: dict[str, Any]) -> ServiceResponse:
        """Registra un nuevo usuario, cifra su contraseña y emite un JWT de sesión."""
        name = str(data.get("name", "")).strip()
        email = str(data.get("email", "")).strip().lower()
        password = str(data.get("password", ""))
        currency = str(data.get("currency", "USD")).strip().upper() or "USD"

        if not name or not email or "@" not in email:
            return ServiceResponse(400, {"error": "Nombre y correo válidos son obligatorios"})
        if len(password) < self.config.min_password_length:
            return ServiceResponse(
                400,
                {"error": f"La contraseña debe tener al menos {self.config.min_password_length} caracteres"},
            )
        if currency not in self.config.allowed_currencies:
            currency = "USD"

        pwd_hash, salt = hash_password(password)
        try:
            user_dict = self.repository.create_user(
                name=name,
                email=email,
                password_hash=pwd_hash,
                salt=salt,
                currency=currency,
            )
        except DuplicateEmailError:
            return ServiceResponse(409, {"error": "Ya existe una cuenta con ese correo"})

        token = self.sessions.issue_session_token(user_dict)
        return ServiceResponse(201, {"token": token, "user": user_dict})

    def login(self, data: dict[str, Any]) -> ServiceResponse:
        """Autentica credenciales y emite un token JWT HS256."""
        email = str(data.get("email", "")).strip().lower()
        password = str(data.get("password", ""))
        if not email or not password:
            return ServiceResponse(400, {"error": "Correo y contraseña requeridos"})

        user_row = self.repository.get_user_record_by_email(email)
        if not user_row or not verify_password(password, user_row["password_hash"], user_row["salt"]):
            return ServiceResponse(401, {"error": "Credenciales incorrectas"})

        user_dict = serialize_user(user_row)
        token = self.sessions.issue_session_token(user_dict)
        return ServiceResponse(200, {"token": token, "user": user_dict})

    def verify_session(self, auth_header: str | None) -> ServiceResponse:
        """Verifica una sesión delegando al módulo central de sesiones."""
        result = self.sessions.validate_session(auth_header)
        if not result.valid or not result.user:
            return ServiceResponse(401, {"valid": False, "error": "Token inválido o expirado"})
        return ServiceResponse(200, {"valid": True, "user": result.user})

    def get_current_user(self, auth_header: str | None) -> ServiceResponse:
        """Obtiene el perfil del usuario autenticado usando el módulo central de sesiones."""
        result = self.sessions.validate_session(auth_header)
        if not result.valid or not result.user:
            return ServiceResponse(401, {"error": "No autorizado"})
        return ServiceResponse(200, {"user": result.user})

    def update_current_user(
        self,
        auth_header: str | None,
        data: dict[str, Any] | None,
    ) -> ServiceResponse:
        """Actualiza nombre y moneda del usuario autenticado."""
        result = self.sessions.validate_session(auth_header)
        if not result.valid or not result.user:
            return ServiceResponse(401, {"error": "No autorizado"})

        if data is None:
            return ServiceResponse(400, {"error": "JSON inválido"})

        current_user = result.user
        new_name = str(data.get("name", current_user["name"])).strip() or current_user["name"]
        new_currency = (
            str(data.get("currency", current_user["currency"])).strip().upper()
            or current_user["currency"]
        )
        if new_currency not in self.config.allowed_currencies:
            new_currency = current_user["currency"]

        updated = self.repository.update_user_profile(
            user_id=int(current_user["id"]),
            name=new_name,
            currency=new_currency,
        )
        if not updated:
            return ServiceResponse(401, {"error": "No autorizado"})
        return ServiceResponse(200, {"user": updated})
