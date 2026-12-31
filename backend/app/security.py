"""App login, and encryption for the saved store password."""
import base64
import hashlib
import os
import secrets

from cryptography.fernet import Fernet, InvalidToken

from .config import DATA_DIR

APP_PASSWORD = os.getenv("APP_PASSWORD", "")
ON_CLOUD = bool(os.getenv("K_SERVICE"))  # Cloud Run sets this by itself


def _secret_key() -> str:
    key = os.getenv("SECRET_KEY", "")
    if key:
        return key
    if ON_CLOUD:
        raise RuntimeError("Set SECRET_KEY before running on Cloud Run.")
    path = DATA_DIR / "secret.key"  # on a laptop, make one and remember it
    if not path.exists():
        path.write_text(secrets.token_urlsafe(48))
    return path.read_text()


if ON_CLOUD and len(APP_PASSWORD) < 12:
    raise RuntimeError("Set APP_PASSWORD (12+ characters) before running on Cloud Run.")

SECRET_KEY = _secret_key()
_box = Fernet(base64.urlsafe_b64encode(hashlib.sha256(SECRET_KEY.encode()).digest()))


def password_ok(given: str) -> bool:
    return secrets.compare_digest(given.encode(), APP_PASSWORD.encode())


def encrypt(text: str) -> str:
    return _box.encrypt(text.encode()).decode()


def decrypt(token: str) -> str:
    try:
        return _box.decrypt(token.encode()).decode()
    except InvalidToken as exc:
        raise RuntimeError("SECRET_KEY changed. Please enter the store password again.") from exc
