from __future__ import annotations
"""Local authentication helpers for the OCI Tenancy Explorer."""

import base64
from datetime import datetime, timezone
import hmac
import json
import os
import secrets
import string
from typing import Any

from .storage import PROJECT_ROOT

DEFAULT_APP_USERNAME = "oci"
AUTH_DIR = PROJECT_ROOT / "report-output" / "auth"
AUTH_FILE = AUTH_DIR / "basic_auth.json"
USERNAME_ENV_VAR = "OCI_EXPLORER_USERNAME"
PASSWORD_ENV_VAR = "OCI_EXPLORER_PASSWORD"
SESSION_TTL_SECONDS = 12 * 60 * 60


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _generate_password(length: int = 20) -> str:
    alphabet = string.ascii_letters + string.digits
    return "".join(secrets.choice(alphabet) for _ in range(length))


def _load_file_credentials() -> dict[str, Any] | None:
    if not AUTH_FILE.exists():
        return None
    try:
        payload = json.loads(AUTH_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return None

    if not isinstance(payload, dict):
        return None
    if not payload.get("password"):
        return None
    return payload


def _write_file_credentials(payload: dict[str, Any]) -> None:
    AUTH_DIR.mkdir(parents=True, exist_ok=True)
    encoded = json.dumps(payload, indent=2) + "\n"
    AUTH_FILE.write_text(encoded, encoding="utf-8")
    try:
        os.chmod(AUTH_FILE, 0o600)
    except OSError:
        pass


def get_basic_auth_credentials() -> dict[str, Any]:
    """Resolve credentials from env vars, disk, or a generated local fallback."""
    env_password = os.getenv(PASSWORD_ENV_VAR)
    env_username = os.getenv(USERNAME_ENV_VAR) or DEFAULT_APP_USERNAME
    if env_password:
        return {
            "username": env_username,
            "password": env_password,
            "source": "environment",
            "credential_path": None,
            "generated": False,
            "created": False,
        }

    file_credentials = _load_file_credentials()
    if file_credentials is not None:
        return {
            "username": file_credentials.get("username") or DEFAULT_APP_USERNAME,
            "password": file_credentials["password"],
            "source": "file",
            "credential_path": str(AUTH_FILE),
            "generated": bool(file_credentials.get("generated", False)),
            "created": False,
        }

    generated_credentials = {
        "username": env_username,
        "password": _generate_password(),
        "generated": True,
        "created_at": _now(),
    }
    _write_file_credentials(generated_credentials)
    return {
        "username": generated_credentials["username"],
        "password": generated_credentials["password"],
        "source": "generated_file",
        "credential_path": str(AUTH_FILE),
        "generated": True,
        "created": True,
    }


def verify_basic_auth(username: str, password: str, credentials: dict[str, Any]) -> bool:
    """Validate submitted credentials against the resolved explorer credentials."""
    expected_username = str(credentials.get("username") or "")
    expected_password = str(credentials.get("password") or "")
    return hmac.compare_digest(username, expected_username) and hmac.compare_digest(password, expected_password)


def create_auth_session(username: str, credentials: dict[str, Any], *, ttl_seconds: int = SESSION_TTL_SECONDS) -> str:
    """Create a signed session token that survives reruns and timed refreshes."""
    expires_at = int(datetime.now(timezone.utc).timestamp()) + ttl_seconds
    payload = f"{username}:{expires_at}"
    secret = str(credentials.get("password") or "").encode("utf-8")
    signature = hmac.new(secret, payload.encode("utf-8"), "sha256").hexdigest()
    token = f"{payload}:{signature}"
    return base64.urlsafe_b64encode(token.encode("utf-8")).decode("ascii")


def verify_auth_session(token: str | None, credentials: dict[str, Any]) -> str | None:
    """Validate a signed auth token and return the bound username when valid."""
    if not token:
        return None
    try:
        decoded = base64.urlsafe_b64decode(token.encode("ascii")).decode("utf-8")
        username, expires_at_text, signature = decoded.rsplit(":", 2)
        expires_at = int(expires_at_text)
    except (ValueError, UnicodeDecodeError):
        return None

    if expires_at < int(datetime.now(timezone.utc).timestamp()):
        return None

    payload = f"{username}:{expires_at}"
    secret = str(credentials.get("password") or "").encode("utf-8")
    expected_signature = hmac.new(secret, payload.encode("utf-8"), "sha256").hexdigest()
    if not hmac.compare_digest(signature, expected_signature):
        return None

    expected_username = str(credentials.get("username") or "")
    if not hmac.compare_digest(username, expected_username):
        return None
    return username


def startup_lines(credentials: dict[str, Any]) -> list[str]:
    """Build the auth bootstrap banner printed by `start.sh`."""
    lines = [
        "OCI Explorer basic auth",
        f"Username: {credentials['username']}",
    ]
    if credentials["source"] == "environment":
        lines.append(f"Password: from ${PASSWORD_ENV_VAR}")
    else:
        lines.append(f"Password: {credentials['password']}")
        lines.append(f"Credentials file: {credentials['credential_path']}")
    if credentials.get("created"):
        lines.append("Generated a new local password for this startup.")
    lines.append(
        f"Override with ${USERNAME_ENV_VAR} and ${PASSWORD_ENV_VAR} before running start.sh."
    )
    return lines


def main() -> None:
    """Print the current auth bootstrap details for the startup script."""
    credentials = get_basic_auth_credentials()
    for line in startup_lines(credentials):
        print(line)


if __name__ == "__main__":
    main()
