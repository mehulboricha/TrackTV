import base64
import hashlib
import hmac
import json
import os
from pathlib import Path
import secrets
import time
from typing import Optional

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.db.models import User
from app.db.session import get_db

SESSION_COOKIE_NAME = "tracktv_session"
_SCRYPT_N = 16384
_SCRYPT_R = 8
_SCRYPT_P = 1


def hash_secret(secret: str) -> str:
    """Hash a password or PIN with per-secret random salt using scrypt."""
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(
        secret.encode("utf-8"),
        salt=salt,
        n=_SCRYPT_N,
        r=_SCRYPT_R,
        p=_SCRYPT_P,
        dklen=32,
    )
    return f"scrypt${_SCRYPT_N}${_SCRYPT_R}${_SCRYPT_P}${salt.hex()}${digest.hex()}"


def verify_secret(secret: str, encoded: Optional[str]) -> bool:
    if not encoded or not secret:
        return False
    try:
        scheme, n_s, r_s, p_s, salt_hex, hash_hex = encoded.split("$")
        if scheme != "scrypt":
            return False
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(hash_hex)
        actual = hashlib.scrypt(
            secret.encode("utf-8"),
            salt=salt,
            n=int(n_s),
            r=int(r_s),
            p=int(p_s),
            dklen=len(expected),
        )
        return hmac.compare_digest(actual, expected)
    except Exception:
        return False


def get_or_create_secret_key(settings: Settings) -> bytes:
    if settings.secret_key.strip():
        return hashlib.sha256(settings.secret_key.strip().encode("utf-8")).digest()

    key_file: Path = settings.data_dir / ".secret_key"
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    if key_file.exists():
        raw = key_file.read_text().strip()
        if len(raw) >= 32:
            return bytes.fromhex(raw) if all(c in "0123456789abcdef" for c in raw.lower()) else raw.encode("utf-8")

    generated = secrets.token_hex(32)
    key_file.write_text(generated)
    try:
        os.chmod(key_file, 0o600)
    except OSError:
        pass
    return bytes.fromhex(generated)


def _b64_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64_decode(raw: str) -> bytes:
    padding = "=" * (-len(raw) % 4)
    return base64.urlsafe_b64decode(raw + padding)


def create_session_token(
    user_id: int,
    role: str,
    secret_key: bytes,
    ttl_days: int = 30,
    impersonated_by: Optional[int] = None,
) -> str:
    payload: dict = {
        "uid": user_id,
        "role": role,
        "exp": int(time.time()) + ttl_days * 86400,
    }
    if impersonated_by is not None:
        payload["imp_by"] = impersonated_by
    body = _b64_encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    sig = _b64_encode(hmac.new(secret_key, body.encode("ascii"), hashlib.sha256).digest())
    return f"{body}.{sig}"


def verify_session_token(token: str, secret_key: bytes) -> Optional[dict]:
    if not token or "." not in token:
        return None
    try:
        body, sig = token.split(".", 1)
        expected_sig = _b64_encode(hmac.new(secret_key, body.encode("ascii"), hashlib.sha256).digest())
        if not hmac.compare_digest(sig, expected_sig):
            return None
        payload = json.loads(_b64_decode(body).decode("utf-8"))
        if int(payload.get("exp", 0)) < int(time.time()):
            return None
        return payload
    except Exception:
        return None


def _extract_token(request: Request) -> Optional[str]:
    cookie_token = request.cookies.get(SESSION_COOKIE_NAME)
    if cookie_token:
        return cookie_token
    auth_header = request.headers.get("Authorization", "")
    if auth_header.lower().startswith("bearer "):
        return auth_header[7:].strip()
    return None


async def get_token_payload(request: Request) -> Optional[dict]:
    token = _extract_token(request)
    if not token:
        return None
    secret_key: bytes = request.app.state.secret_key
    return verify_session_token(token, secret_key)


async def get_optional_user(
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> Optional[User]:
    payload = await get_token_payload(request)
    if not payload or not payload.get("uid"):
        return None
    user = (await db.execute(select(User).where(User.id == int(payload["uid"])))).scalar_one_or_none()
    if user is None or not user.is_active:
        return None
    return user


async def get_current_user(
    user: Optional[User] = Depends(get_optional_user),
) -> User:
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
        )
    return user


async def require_admin(
    current_user: User = Depends(get_current_user),
) -> User:
    if current_user.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin privileges required",
        )
    return current_user
