import hashlib
import time
from typing import Any, Optional

# Lightweight per-user micro-cache for computed endpoints (up_next, stats_overview).
# Bounded to avoid unbounded memory growth on Raspberry Pi 4.
_MAX_USERS = 128
_store: dict[tuple[str, int, str], tuple[float, Any, str]] = {}
_user_versions: dict[int, int] = {}


def _bump_version(user_id: int) -> int:
    ver = _user_versions.get(user_id, 0) + 1
    _user_versions[user_id] = ver
    return ver


def get_user_cache(namespace: str, user_id: int, key: str = "", ttl_seconds: float = 120.0) -> Optional[tuple[Any, str]]:
    entry = _store.get((namespace, user_id, key))
    if not entry:
        return None
    expires_at, value, etag = entry
    if time.monotonic() > expires_at:
        _store.pop((namespace, user_id, key), None)
        return None
    return value, etag


def set_user_cache(namespace: str, user_id: int, value: Any, key: str = "", ttl_seconds: float = 120.0) -> str:
    if len(_store) > _MAX_USERS * 8:
        now = time.monotonic()
        expired = [k for k, (exp, _, _) in _store.items() if now > exp]
        for k in expired:
            _store.pop(k, None)
        if len(_store) > _MAX_USERS * 8:
            _store.clear()

    ver = _user_versions.get(user_id, 0)
    raw = value.model_dump_json() if hasattr(value, "model_dump_json") else repr(value)
    digest = hashlib.blake2b(f"{ver}:{raw}".encode("utf-8"), digest_size=12).hexdigest()
    etag = f'W/"{digest}"'
    _store[(namespace, user_id, key)] = (time.monotonic() + ttl_seconds, value, etag)
    return etag


def invalidate_user_cache(user_id: int) -> None:
    _bump_version(user_id)
    for k in [k for k in _store if k[1] == user_id]:
        _store.pop(k, None)
