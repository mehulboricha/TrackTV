import asyncio
from collections import OrderedDict
from dataclasses import dataclass, field
import logging
import random
import re
import time
from typing import Any, Optional
from urllib.parse import urlencode

import httpx

from app.config import Settings

logger = logging.getLogger(__name__)
_SECRET_QUERY_RE = re.compile(r"([?&](?:api_key|token|access_token)=)[^&\s]+", re.IGNORECASE)


def redact_url_for_log(text: str) -> str:
    """Scrub secret query parameters (`api_key`, `token`, `access_token`) from log strings."""
    return _SECRET_QUERY_RE.sub(r"\1[REDACTED]", text)


class TMDBNotConfiguredError(RuntimeError):
    """Raised when TMDB API key is missing and an uncached external call is required."""


class TMDBCircuitOpenError(RuntimeError):
    """Raised when the circuit breaker is open due to repeated upstream throttling/errors."""


class TMDBUpstreamError(RuntimeError):
    """Raised on non-recoverable upstream TMDB errors."""

    def __init__(self, status_code: int, message: str):
        super().__init__(message)
        self.status_code = status_code


class TokenBucketRateLimiter:
    """Async token-bucket limiter enforcing max average RPS without burst overruns."""

    def __init__(self, rate_per_sec: float, capacity: Optional[float] = None) -> None:
        self.rate = max(0.5, float(rate_per_sec))
        self.capacity = float(capacity) if capacity is not None else max(1.0, self.rate)
        self.tokens = self.capacity
        self.updated_at = time.monotonic()
        self._lock = asyncio.Lock()
        self.waits_count = 0
        self.total_wait_seconds = 0.0

    def set_rate(self, rate_per_sec: float) -> None:
        self.rate = max(0.5, float(rate_per_sec))
        self.capacity = max(1.0, self.rate)
        self.tokens = min(self.tokens, self.capacity)

    async def acquire(self, tokens: float = 1.0) -> None:
        while True:
            async with self._lock:
                now = time.monotonic()
                elapsed = max(0.0, now - self.updated_at)
                self.tokens = min(self.capacity, self.tokens + elapsed * self.rate)
                self.updated_at = now

                if self.tokens >= tokens:
                    self.tokens -= tokens
                    return

                deficit = tokens - self.tokens
                wait_seconds = deficit / self.rate
                self.waits_count += 1
                self.total_wait_seconds += wait_seconds

            await asyncio.sleep(wait_seconds)


class TTLLRUCache:
    """Bounded in-memory LRU cache with per-entry TTL (for search and trending)."""

    def __init__(self, maxsize: int = 256, ttl_seconds: float = 1200.0) -> None:
        self.maxsize = maxsize
        self.ttl_seconds = ttl_seconds
        self._store: OrderedDict[str, tuple[float, Any]] = OrderedDict()
        self._lock = asyncio.Lock()

    async def get(self, key: str) -> Optional[Any]:
        async with self._lock:
            entry = self._store.get(key)
            if entry is None:
                return None
            expires_at, value = entry
            if time.monotonic() >= expires_at:
                self._store.pop(key, None)
                return None
            self._store.move_to_end(key)
            return value

    async def set(self, key: str, value: Any, ttl_seconds: Optional[float] = None) -> None:
        ttl = ttl_seconds if ttl_seconds is not None else self.ttl_seconds
        async with self._lock:
            self._store[key] = (time.monotonic() + ttl, value)
            self._store.move_to_end(key)
            while len(self._store) > self.maxsize:
                self._store.popitem(last=False)

    async def size(self) -> int:
        async with self._lock:
            now = time.monotonic()
            expired = [k for k, (exp, _) in self._store.items() if now >= exp]
            for k in expired:
                self._store.pop(k, None)
            return len(self._store)


@dataclass
class TMDBResponse:
    status_code: int
    data: Optional[dict[str, Any]]
    etag: Optional[str] = None
    not_modified: bool = False
    from_memory_cache: bool = False
    coalesced: bool = False


@dataclass
class ClientMetrics:
    outbound_api_calls: int = 0
    outbound_image_calls: int = 0
    memory_cache_hits: int = 0
    db_cache_hits: int = 0
    db_stale_hits: int = 0
    etag_304_hits: int = 0
    coalesced_requests: int = 0
    throttled_429_count: int = 0
    upstream_errors: int = 0
    circuit_trips: int = 0
    consecutive_failures: int = 0
    circuit_open_until: float = 0.0
    daily_calls: dict[str, int] = field(default_factory=dict)
    daily_429: dict[str, int] = field(default_factory=dict)
    extra: dict[str, Any] = field(default_factory=dict)

    def record_daily_call(self, is_429: bool = False) -> None:
        day = time.strftime("%Y-%m-%d", time.gmtime())
        if is_429:
            self.daily_429[day] = self.daily_429.get(day, 0) + 1
        else:
            self.daily_calls[day] = self.daily_calls.get(day, 0) + 1
        if len(self.daily_calls) > 14:
            for k in sorted(self.daily_calls.keys())[:-14]:
                self.daily_calls.pop(k, None)
        if len(self.daily_429) > 14:
            for k in sorted(self.daily_429.keys())[:-14]:
                self.daily_429.pop(k, None)

    @property
    def circuit_state(self) -> str:
        if self.circuit_open_until > time.monotonic():
            return "open"
        if self.consecutive_failures > 0:
            return "half_open"
        return "closed"


class TMDBClient:
    """
    Centralized async TMDB HTTP client with:
    - Token-bucket rate limiting (configurable RPS)
    - Singleflight request coalescing
    - Conditional ETag (If-None-Match / 304 Not Modified)
    - 429 Retry-After + jittered exponential backoff
    - Circuit breaker protecting background workers
    - 20-minute LRU+TTL in-memory cache for search queries
    """

    def __init__(
        self,
        settings: Settings,
        transport: Optional[httpx.AsyncBaseTransport] = None,
        failure_threshold: int = 5,
        circuit_cooldown_seconds: float = 30.0,
    ) -> None:
        self.settings = settings
        self.rate_limiter = TokenBucketRateLimiter(settings.tmdb_rate_limit_rps)
        self.search_cache = TTLLRUCache(maxsize=256, ttl_seconds=20 * 60)
        self.trending_cache = TTLLRUCache(maxsize=32, ttl_seconds=6 * 60 * 60)
        self.not_found_cache = TTLLRUCache(maxsize=256, ttl_seconds=5 * 60)
        self.metrics = ClientMetrics()
        self.failure_threshold = failure_threshold
        self.circuit_cooldown_seconds = circuit_cooldown_seconds

        self._inflight: dict[str, asyncio.Future[Any]] = {}
        self._inflight_lock = asyncio.Lock()

        self._custom_transport = transport is not None
        self._prefer_ipv4 = False
        self._wan_offline_until: float = 0.0
        self._last_wan_probe_at: float = 0.0
        timeout_cfg = httpx.Timeout(connect=6.0, read=15.0, write=5.0, pool=5.0)
        limits_cfg = httpx.Limits(max_connections=20, max_keepalive_connections=10)
        self._http = httpx.AsyncClient(
            timeout=timeout_cfg,
            limits=limits_cfg,
            transport=transport,
            follow_redirects=True,
        )
        self._http_ipv4: Optional[httpx.AsyncClient] = (
            None
            if self._custom_transport
            else httpx.AsyncClient(
                timeout=timeout_cfg,
                limits=limits_cfg,
                transport=httpx.AsyncHTTPTransport(local_address="0.0.0.0", retries=1),
                follow_redirects=True,
            )
        )

    async def close(self) -> None:
        await self._http.aclose()
        if self._http_ipv4 is not None:
            await self._http_ipv4.aclose()

    @property
    def is_wan_offline(self) -> bool:
        return time.monotonic() < self._wan_offline_until

    async def _http_get(self, url: str, **kwargs: Any) -> httpx.Response:
        if self.is_wan_offline:
            raise TMDBCircuitOpenError("Internet offline — Local-Only Mode active")
        client = self._http_ipv4 if (self._prefer_ipv4 and self._http_ipv4 is not None) else self._http
        try:
            resp = await client.get(url, **kwargs)
            self._wan_offline_until = 0.0
            return resp
        except (httpx.ConnectTimeout, httpx.ConnectError) as exc:
            if self._http_ipv4 is not None and client is self._http:
                logger.warning("TMDB primary HTTP connect failed (%s); falling back to IPv4 transport", exc)
                self._prefer_ipv4 = True
                try:
                    resp = await self._http_ipv4.get(url, **kwargs)
                    self._wan_offline_until = 0.0
                    return resp
                except (httpx.ConnectTimeout, httpx.ConnectError):
                    pass
            self._wan_offline_until = time.monotonic() + 60.0
            raise TMDBCircuitOpenError("Internet offline — Local-Only Mode active") from exc

    async def probe_wan_connectivity(self, force: bool = False) -> bool:
        now = time.monotonic()
        if not force and (now - self._last_wan_probe_at) < 15.0:
            return not self.is_wan_offline
        self._last_wan_probe_at = now
        client = self._http_ipv4 if (self._prefer_ipv4 and self._http_ipv4 is not None) else self._http
        try:
            await client.get("https://api.themoviedb.org/3/configuration", timeout=3.0)
            self._wan_offline_until = 0.0
            return True
        except (httpx.ConnectTimeout, httpx.ConnectError):
            self._wan_offline_until = time.monotonic() + 60.0
            return False
        except Exception:
            self._wan_offline_until = 0.0
            return True

    def allow_background_calls(self) -> bool:
        return (
            self.metrics.circuit_state != "open"
            and not self.is_wan_offline
            and self.settings.tmdb_configured
        )

    def _ensure_circuit_ready(self) -> None:
        if self.metrics.circuit_open_until > time.monotonic():
            raise TMDBCircuitOpenError("TMDB circuit breaker is open due to upstream throttling")

    def _record_success(self) -> None:
        self.metrics.consecutive_failures = 0
        self.metrics.circuit_open_until = 0.0

    def _record_failure(self) -> None:
        self.metrics.consecutive_failures += 1
        if self.metrics.consecutive_failures >= self.failure_threshold:
            self.metrics.circuit_open_until = time.monotonic() + self.circuit_cooldown_seconds
            self.metrics.circuit_trips += 1
            logger.warning(
                "TMDB circuit breaker tripped for %.1fs after %d failures",
                self.circuit_cooldown_seconds,
                self.metrics.consecutive_failures,
            )

    def _build_auth(self, params: dict[str, Any]) -> tuple[dict[str, str], dict[str, Any]]:
        headers: dict[str, str] = {"Accept": "application/json"}
        clean_params = {k: v for k, v in params.items() if v is not None}
        key = self.settings.tmdb_api_key.strip()
        if self.settings.is_tmdb_v4_token:
            headers["Authorization"] = f"Bearer {key}"
        else:
            clean_params["api_key"] = key
        return headers, clean_params

    async def _run_singleflight(self, key: str, coro_factory):
        is_owner = False
        async with self._inflight_lock:
            existing = self._inflight.get(key)
            if existing is None:
                existing = asyncio.get_running_loop().create_future()
                self._inflight[key] = existing
                is_owner = True

        if not is_owner:
            self.metrics.coalesced_requests += 1
            result = await existing
            if isinstance(result, TMDBResponse):
                return TMDBResponse(
                    status_code=result.status_code,
                    data=result.data,
                    etag=result.etag,
                    not_modified=result.not_modified,
                    from_memory_cache=result.from_memory_cache,
                    coalesced=True,
                )
            return result

        try:
            result = await coro_factory()
            if not existing.done():
                existing.set_result(result)
            return result
        except BaseException as exc:
            if not existing.done():
                existing.set_exception(exc)
            raise
        finally:
            async with self._inflight_lock:
                self._inflight.pop(key, None)

    async def get_json(
        self,
        path: str,
        params: Optional[dict[str, Any]] = None,
        etag: Optional[str] = None,
        use_search_cache: bool = False,
        use_trending_cache: bool = False,
    ) -> TMDBResponse:
        params = dict(params or {})
        sorted_q = urlencode(sorted((k, str(v)) for k, v in params.items() if v is not None))
        cache_key = f"{path}?{sorted_q}"

        if use_search_cache:
            cached = await self.search_cache.get(cache_key)
            if cached is not None:
                self.metrics.memory_cache_hits += 1
                return TMDBResponse(status_code=200, data=cached, from_memory_cache=True)

        if use_trending_cache:
            cached = await self.trending_cache.get(cache_key)
            if cached is not None:
                self.metrics.memory_cache_hits += 1
                return TMDBResponse(status_code=200, data=cached, from_memory_cache=True)

        if not self.settings.tmdb_configured:
            raise TMDBNotConfiguredError("TMDB_API_KEY is not configured")

        if await self.not_found_cache.get(cache_key) is not None:
            self.metrics.memory_cache_hits += 1
            raise TMDBUpstreamError(404, "TMDB returned status 404 (cached)")

        self._ensure_circuit_ready()
        sf_key = f"GET:{cache_key}:etag={etag or ''}"

        async def _execute() -> TMDBResponse:
            headers, req_params = self._build_auth(params)
            if etag:
                headers["If-None-Match"] = etag

            url = f"{self.settings.tmdb_base_url.rstrip('/')}/{path.lstrip('/')}"
            max_attempts = 4

            for attempt in range(max_attempts):
                await self.rate_limiter.acquire()
                self.metrics.outbound_api_calls += 1
                self.metrics.record_daily_call(is_429=False)
                try:
                    resp = await self._http_get(url, params=req_params, headers=headers)
                except httpx.HTTPError as exc:
                    self.metrics.upstream_errors += 1
                    self._record_failure()
                    if attempt == max_attempts - 1:
                        safe_msg = redact_url_for_log(str(exc))
                        raise TMDBUpstreamError(502, f"TMDB network error: {safe_msg}") from exc
                    await asyncio.sleep(min(4.0, (0.4 * (2**attempt)) + random.uniform(0, 0.25)))
                    continue

                if resp.status_code == 304:
                    self._record_success()
                    self.metrics.etag_304_hits += 1
                    return TMDBResponse(
                        status_code=304,
                        data=None,
                        etag=resp.headers.get("ETag") or etag,
                        not_modified=True,
                    )

                if resp.status_code == 429:
                    self.metrics.throttled_429_count += 1
                    self.metrics.record_daily_call(is_429=True)
                    self._record_failure()
                    retry_after = resp.headers.get("Retry-After")
                    try:
                        delay = float(retry_after) if retry_after else (0.6 * (2**attempt))
                    except ValueError:
                        delay = 0.6 * (2**attempt)
                    delay = min(10.0, delay + random.uniform(0.05, 0.35))
                    if attempt == max_attempts - 1:
                        raise TMDBUpstreamError(429, "TMDB rate limit exceeded after retries")
                    await asyncio.sleep(delay)
                    continue

                if 500 <= resp.status_code < 600:
                    self.metrics.upstream_errors += 1
                    self._record_failure()
                    if attempt == max_attempts - 1:
                        raise TMDBUpstreamError(resp.status_code, f"TMDB upstream error {resp.status_code}")
                    await asyncio.sleep(min(5.0, (0.5 * (2**attempt)) + random.uniform(0, 0.25)))
                    continue

                if resp.status_code == 404:
                    await self.not_found_cache.set(cache_key, True)
                    raise TMDBUpstreamError(404, "TMDB returned status 404")

                if resp.status_code >= 400:
                    raise TMDBUpstreamError(resp.status_code, f"TMDB returned status {resp.status_code}")

                self._record_success()
                payload = resp.json()
                resp_etag = resp.headers.get("ETag")
                if use_search_cache:
                    await self.search_cache.set(cache_key, payload)
                if use_trending_cache:
                    await self.trending_cache.set(cache_key, payload)
                return TMDBResponse(status_code=resp.status_code, data=payload, etag=resp_etag)

            raise TMDBUpstreamError(502, "Unexpected TMDB retry exhaustion")

        return await self._run_singleflight(sf_key, _execute)

    async def fetch_image_bytes(self, size: str, file_path: str) -> bytes:
        clean_path = file_path.lstrip("/")
        sf_key = f"IMG:{size}/{clean_path}"

        async def _execute() -> bytes:
            self._ensure_circuit_ready()
            url = f"{self.settings.tmdb_image_base_url.rstrip('/')}/{size}/{clean_path}"
            for attempt in range(3):
                await self.rate_limiter.acquire()
                self.metrics.outbound_image_calls += 1
                try:
                    resp = await self._http_get(url)
                except httpx.HTTPError as exc:
                    self.metrics.upstream_errors += 1
                    self._record_failure()
                    if attempt == 2:
                        raise TMDBUpstreamError(502, f"Image fetch failed: {exc}") from exc
                    await asyncio.sleep(0.3 * (2**attempt))
                    continue

                if resp.status_code == 429:
                    self.metrics.throttled_429_count += 1
                    self._record_failure()
                    if attempt == 2:
                        raise TMDBUpstreamError(429, "Image CDN rate limited")
                    await asyncio.sleep(1.0 + random.uniform(0, 0.3))
                    continue

                if resp.status_code >= 400:
                    raise TMDBUpstreamError(resp.status_code, f"TMDB image returned {resp.status_code}")

                self._record_success()
                return resp.content

            raise TMDBUpstreamError(502, "Image fetch retry exhaustion")

        return await self._run_singleflight(sf_key, _execute)

    async def stats_snapshot(self) -> dict[str, Any]:
        total_reads = (
            self.metrics.memory_cache_hits
            + self.metrics.db_cache_hits
            + self.metrics.db_stale_hits
            + self.metrics.outbound_api_calls
        )
        cache_hits = self.metrics.memory_cache_hits + self.metrics.db_cache_hits + self.metrics.db_stale_hits
        hit_ratio = round((cache_hits / total_reads) * 100, 1) if total_reads > 0 else 100.0
        return {
            "tmdb_configured": self.settings.tmdb_configured,
            "rate_limit_rps": self.rate_limiter.rate,
            "rate_limit_waits": self.rate_limiter.waits_count,
            "rate_limit_wait_seconds": round(self.rate_limiter.total_wait_seconds, 3),
            "circuit_state": self.metrics.circuit_state,
            "circuit_trips": self.metrics.circuit_trips,
            "outbound_api_calls": self.metrics.outbound_api_calls,
            "outbound_image_calls": self.metrics.outbound_image_calls,
            "memory_cache_hits": self.metrics.memory_cache_hits,
            "db_cache_hits": self.metrics.db_cache_hits,
            "db_stale_hits": self.metrics.db_stale_hits,
            "etag_304_hits": self.metrics.etag_304_hits,
            "coalesced_requests": self.metrics.coalesced_requests,
            "throttled_429_count": self.metrics.throttled_429_count,
            "upstream_errors": self.metrics.upstream_errors,
            "search_lru_entries": await self.search_cache.size(),
            "trending_lru_entries": await self.trending_cache.size(),
            "cache_hit_ratio_percent": hit_ratio,
            "daily_telemetry": [
                {
                    "date": day,
                    "calls": self.metrics.daily_calls.get(day, 0),
                    "throttled_429": self.metrics.daily_429.get(day, 0),
                }
                for day in sorted(set(self.metrics.daily_calls) | set(self.metrics.daily_429), reverse=True)[:7]
            ],
        }
