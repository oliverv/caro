"""Configuration owned only by Carolina's native Google provider."""

import base64
from pathlib import Path
from urllib.parse import urlsplit

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

WORKSPACE_NAME = "carolinabarcellona"
CHANNEL_ID = "UClcpWKpdKGGI6rQXQBdJ7MQ"
CALLBACK_PATH = "/api/carolina/google/callback"
SCOPES = (
    "openid",
    "email",
    "profile",
    "https://www.googleapis.com/auth/youtube.readonly",
    "https://www.googleapis.com/auth/yt-analytics.readonly",
)


class GoogleStudioSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="CAROLINA_GOOGLE_", env_file=".env", extra="ignore"
    )
    enabled: bool = False
    project_id: str = "carolina-studio-ov-2026"
    client_id: SecretStr = SecretStr("")
    client_secret: SecretStr = SecretStr("")
    redirect_uri: str = ""
    token_encryption_key: SecretStr = SecretStr("")
    storage_dir: Path = Path("data/carolina-google")

    def problems(self) -> list[str]:
        missing = [
            "CAROLINA_GOOGLE_" + name.upper()
            for name in ("client_id", "client_secret", "token_encryption_key")
            if not getattr(self, name).get_secret_value()
        ]
        url = urlsplit(self.redirect_uri)
        if (
            url.scheme != "https" or not url.netloc or url.username or url.password
            or url.path != CALLBACK_PATH or url.query or url.fragment
        ):
            missing.append("CAROLINA_GOOGLE_REDIRECT_URI (HTTPS callback required)")
        if len(self.token_encryption_key.get_secret_value().encode()) < 32:
            missing.append("CAROLINA_GOOGLE_TOKEN_ENCRYPTION_KEY (minimum 32 bytes)")
        if self.project_id != "carolina-studio-ov-2026":
            missing.append("CAROLINA_GOOGLE_PROJECT_ID (unexpected project)")
        return missing

    def encryption_key(self) -> bytes:
        # Accept the operator's independently generated secret, including non-Fernet
        # encodings. Domain-separated HKDF produces a Fernet key; no secret is logged.
        secret = self.token_encryption_key.get_secret_value().encode()
        if len(secret) < 32:
            raise ValueError("Native Google encryption key is missing or too short")
        return base64.urlsafe_b64encode(HKDF(
            algorithm=hashes.SHA256(), length=32,
            salt=b"carolina-google-studio-v1", info=b"encrypted-integration-store",
        ).derive(secret))
