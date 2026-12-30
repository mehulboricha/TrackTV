import hashlib
import time
from typing import Any, Optional

try:
    import orjson
except ImportError:  # pragma: no cover
    orjson = None  # type: ignore[assignment]

# Lightweight per-user micro-cache for computed endpoints (up_next, stats_overview, recs).
# Bounded to avoid unbounded memory growth on low-RAM hosts.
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


def _serialize_model_or_list(value: Any) -> str:
    if hasattr(value, "model_dump_json"):
        return value.model_dump_json()
    if isinstance(value, list):
        return "[" + ",".join(v.model_dump_json() if hasattr(v, "model_dump_json") else repr(v) for v in value) + "]"
    return repr(value)


def compute_model_etag(value: Any, salt: str = "") -> str:
    """Compute a deterministic weak ETag for a Pydantic model, list of models, or repr-able value."""
    raw = _serialize_model_or_list(value)
    payload = f"{salt}:{raw}" if salt else raw
    digest = hashlib.blake2b(payload.encode("utf-8"), digest_size=12).hexdigest()
    return f'W/"{digest}"'


def serialize_with_etag(value: Any) -> tuple[bytes, str]:
    """Serialize a Pydantic model or list of models once and return `(json_bytes, weak_etag)`."""
    raw_bytes = _serialize_model_or_list(value).encode("utf-8")
    digest = hashlib.blake2b(raw_bytes, digest_size=12).hexdigest()
    return raw_bytes, f'W/"{digest}"'


def set_user_cache(namespace: str, user_id: int, value: Any, key: str = "", ttl_seconds: float = 120.0) -> str:
    if len(_store) > _MAX_USERS * 8:
        now = time.monotonic()
        expired = [k for k, (exp, _, _) in _store.items() if now > exp]
        for k in expired:
            _store.pop(k, None)
        if len(_store) > _MAX_USERS * 8:
            _store.clear()

    ver = _user_versions.get(user_id, 0)
    etag = compute_model_etag(value, salt=str(ver))
    _store[(namespace, user_id, key)] = (time.monotonic() + ttl_seconds, value, etag)
    return etag


def invalidate_user_cache(user_id: int) -> None:
    _bump_version(user_id)
    for k in [k for k in _store if k[1] == user_id]:
        _store.pop(k, None)


def clear_all_user_cache() -> None:
    _store.clear()
    _user_versions.clear()
