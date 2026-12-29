from collections import defaultdict
import base64
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import secrets
import time
from typing import Optional

from fastapi import Depends, HTTPException, Request, Response, status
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

    key_file: Path = settings.secret_key_path
    key_file.parent.mkdir(parents=True, exist_ok=True)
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
    token_version: int = 1,
) -> str:
    payload: dict = {
        "uid": user_id,
        "role": role,
        "tv": token_version,
        "exp": int(time.time()) + ttl_days * 86400,
    }
    if impersonated_by is not None:
        payload["imp_by"] = impersonated_by
    body = _b64_encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    sig = _b64_encode(hmac.new(secret_key, body.encode("ascii"), hashlib.sha256).digest())
    return f"{body}.{sig}"


def is_https_request(request: Request) -> bool:
    proto = request.headers.get("X-Forwarded-Proto", "").split(",")[0].strip().lower()
    return request.url.scheme == "https" or proto == "https"


_TOKEN_RE = re.compile(r"^[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+$")


def set_session_cookie(response: Response, request: Request, token: str, max_age_seconds: int) -> None:
    safe_token = re.sub(r"[^A-Za-z0-9_.-]", "", token)
    if safe_token != token or not _TOKEN_RE.fullmatch(safe_token):
        raise ValueError("Invalid session token format")
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=safe_token,
        httponly=True,
        samesite="lax",
        secure=is_https_request(request),
        max_age=max_age_seconds,
        path="/",
    )


class LoginRateLimiter:
    """In-memory per-IP and per-username brute-force protector for password/PIN logins."""

    def __init__(self, max_failures: int = 5, window_seconds: int = 300) -> None:
        self.max_failures = max_failures
        self.window_seconds = window_seconds
        self._failures: dict[str, list[float]] = defaultdict(list)
        self._lockouts: dict[str, float] = {}

    def _prune(self, key: str, now: float) -> None:
        cutoff = now - self.window_seconds
        self._failures[key] = [t for t in self._failures[key] if t >= cutoff]
        if not self._failures[key]:
            self._failures.pop(key, None)

    def check_allowed(self, client_ip: str, username: str) -> None:
        now = time.monotonic()
        for key in (f"ip:{client_ip}", f"user:{client_ip}:{username}"):
            until = self._lockouts.get(key, 0.0)
            if until > now:
                retry_after = max(1, int(until - now))
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail=f"Too many failed login attempts. Try again in {retry_after}s.",
                    headers={"Retry-After": str(retry_after)},
                )

    def record_failure(self, client_ip: str, username: str) -> None:
        now = time.monotonic()
        for key in (f"ip:{client_ip}", f"user:{client_ip}:{username}"):
            self._prune(key, now)
            self._failures[key].append(now)
            count = len(self._failures[key])
            if count >= self.max_failures:
                # Progressive lockout: 30s -> 60s -> 120s -> 300s cap
                mult = min(4, count - self.max_failures)
                self._lockouts[key] = now + min(300, 30 * (2**mult))

    def clear(self, client_ip: str, username: str) -> None:
        self._failures.pop(f"user:{client_ip}:{username}", None)
        self._lockouts.pop(f"user:{client_ip}:{username}", None)


login_rate_limiter = LoginRateLimiter()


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
    if int(payload.get("tv", 1)) != int(getattr(user, "token_version", 1)):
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
