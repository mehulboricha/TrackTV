import asyncio
from datetime import timedelta
from io import BytesIO
import logging
import os
from pathlib import Path
import re
from typing import Optional
import weakref

from PIL import Image, ImageOps
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.db.models import ImageMeta, ensure_utc, utcnow
from app.services.tmdb_client import TMDBClient

logger = logging.getLogger(__name__)

ALLOWED_IMAGE_SIZES = {
    "w92": 92,
    "w154": 154,
    "w185": 185,
    "w300": 300,
    "w342": 342,
    "w500": 500,
    "w780": 780,
    "w1280": 1280,
    "original": 1600,
}

SAFE_FILENAME_RE = re.compile(r"^[A-Za-z0-9_-]{1,120}\.(jpg|jpeg|png|webp)$", re.IGNORECASE)


def _rgb_to_hex(r: int, g: int, b: int) -> str:
    return f"#{r:02x}{g:02x}{b:02x}"


def _extract_cinema_accents(img: Image.Image) -> tuple[str, str]:
    """Sample vibrant + muted dark-mode-safe cinema accents from an image."""
    thumb = img.convert("RGB").resize((36, 36), Image.Resampling.BILINEAR)
    pixels = list(thumb.getdata())
    if not pixels:
        return "#F59E0B", "#1E293B"

    best_rgb = (245, 158, 11)
    best_score = -1.0
    sum_r = sum_g = sum_b = 0

    for r, g, b in pixels:
        sum_r += r
        sum_g += g
        sum_b += b
        max_c = max(r, g, b)
        min_c = min(r, g, b)
        sat = (max_c - min_c) / max(1, max_c)
        luma = (0.299 * r + 0.587 * g + 0.114 * b) / 255.0
        # Favor saturated mid-tones that glow cleanly on obsidian backgrounds
        luma_weight = 1.0 - abs(luma - 0.52) * 1.5
        score = sat * max(0.1, luma_weight)
        if score > best_score:
            best_score = score
            best_rgb = (r, g, b)

    n = len(pixels)
    avg_r = max(18, min(90, int((sum_r / n) * 0.45)))
    avg_g = max(20, min(95, int((sum_g / n) * 0.45)))
    avg_b = max(28, min(110, int((sum_b / n) * 0.45)))

    # Ensure accent isn't murky dark gray
    if best_score < 0.12:
        best_rgb = (245, 158, 11)

    return _rgb_to_hex(*best_rgb), _rgb_to_hex(avg_r, avg_g, avg_b)


def _convert_to_webp_sync(raw_bytes: bytes, max_width: int) -> tuple[bytes, int, int, str, str]:
    with Image.open(BytesIO(raw_bytes)) as opened:
        img = ImageOps.exif_transpose(opened)
        if img.mode not in ("RGB", "RGBA"):
            img = img.convert("RGBA" if "A" in img.getbands() else "RGB")

        if img.width > max_width:
            ratio = max_width / float(img.width)
            new_height = max(1, int(img.height * ratio))
            img = img.resize((max_width, new_height), Image.Resampling.LANCZOS)

        dominant_hex, muted_hex = _extract_cinema_accents(img)
        out = BytesIO()
        img.save(out, format="WEBP", quality=82, method=4)
        return out.getvalue(), img.width, img.height, dominant_hex, muted_hex


class ImageCacheService:
    """Local WebP image proxy & LRU cache capped by configurable MB & 175-day TTL."""

    def __init__(self, settings: Settings, tmdb_client: TMDBClient) -> None:
        self.settings = settings
        self.tmdb_client = tmdb_client
        self.cache_dir = settings.image_cache_dir
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self._prune_lock = asyncio.Lock()
        self._image_locks: weakref.WeakValueDictionary[str, asyncio.Lock] = weakref.WeakValueDictionary()

    def _get_image_lock(self, file_key: str) -> asyncio.Lock:
        lock = self._image_locks.get(file_key)
        if lock is None:
            lock = asyncio.Lock()
            self._image_locks[file_key] = lock
        return lock

    def validate_request(self, size: str, filename: str) -> tuple[str, str]:
        if size not in ALLOWED_IMAGE_SIZES:
            raise ValueError(f"Unsupported image size: {size}")
        clean_name = filename.lstrip("/")
        if not SAFE_FILENAME_RE.match(clean_name):
            raise ValueError("Invalid image filename")
        return size, clean_name

    def _file_key(self, size: str, filename: str) -> str:
        stem = Path(filename).stem
        return f"{size}_{stem}.webp"

    def _disk_path(self, file_key: str) -> Path:
        return self.cache_dir / file_key

    async def get_or_fetch_webp(
        self, cache_db: AsyncSession, size: str, filename: str
    ) -> tuple[bytes, str, Optional[str], Optional[str]]:
        size, clean_name = self.validate_request(size, filename)
        file_key = self._file_key(size, clean_name)
        disk_path = self._disk_path(file_key)
        now = utcnow()
        ttl_delta = timedelta(days=self.settings.image_cache_ttl_days)

        if disk_path.exists():
            stat = disk_path.stat()
            age_seconds = now.timestamp() - stat.st_mtime
            if age_seconds < ttl_delta.total_seconds():
                # Touch access time for LRU
                os.utime(disk_path, None)
                data = await asyncio.to_thread(disk_path.read_bytes)
                meta = await cache_db.get(ImageMeta, file_key)
                return (
                    data,
                    file_key,
                    meta.dominant_hex if meta else None,
                    meta.muted_hex if meta else None,
                )

        img_lock = self._get_image_lock(file_key)
        async with img_lock:
            now = utcnow()
            if disk_path.exists():
                stat = disk_path.stat()
                age_seconds = now.timestamp() - stat.st_mtime
                if age_seconds < ttl_delta.total_seconds():
                    os.utime(disk_path, None)
                    data = await asyncio.to_thread(disk_path.read_bytes)
                    meta = await cache_db.get(ImageMeta, file_key)
                    return (
                        data,
                        file_key,
                        meta.dominant_hex if meta else None,
                        meta.muted_hex if meta else None,
                    )

            # Fetch from TMDB CDN via rate-limited + singleflight TMDBClient
            raw_bytes = await self.tmdb_client.fetch_image_bytes(size, clean_name)
            max_width = ALLOWED_IMAGE_SIZES[size]
            webp_bytes, width, height, dominant_hex, muted_hex = await asyncio.to_thread(
                _convert_to_webp_sync, raw_bytes, max_width
            )

            # Write atomically via temp file
            tmp_path = disk_path.with_suffix(".webp.tmp")
            await asyncio.to_thread(tmp_path.write_bytes, webp_bytes)
            await asyncio.to_thread(tmp_path.replace, disk_path)

            expires_at = now + ttl_delta
            existing_meta = await cache_db.get(ImageMeta, file_key)
            if existing_meta is None:
                cache_db.add(
                    ImageMeta(
                        file_key=file_key,
                        dominant_hex=dominant_hex,
                        muted_hex=muted_hex,
                        width=width,
                        height=height,
                        size_bytes=len(webp_bytes),
                        cached_at=now,
                        expires_at=expires_at,
                    )
                )
            else:
                existing_meta.dominant_hex = dominant_hex
                existing_meta.muted_hex = muted_hex
                existing_meta.width = width
                existing_meta.height = height
                existing_meta.size_bytes = len(webp_bytes)
                existing_meta.cached_at = now
                existing_meta.expires_at = expires_at
            await cache_db.commit()

        await self.enforce_lru_and_ttl(cache_db)
        return webp_bytes, file_key, dominant_hex, muted_hex

    async def get_accent_for_path(
        self, cache_db: AsyncSession, backdrop_path: Optional[str], size: str = "w780"
    ) -> tuple[str, str]:
        if not backdrop_path:
            return "#F59E0B", "#1E293B"
        clean_name = backdrop_path.lstrip("/")
        if not SAFE_FILENAME_RE.match(clean_name):
            return "#F59E0B", "#1E293B"
        file_key = self._file_key(size, clean_name)
        meta = await cache_db.get(ImageMeta, file_key)
        if meta and meta.dominant_hex and meta.muted_hex:
            exp = ensure_utc(meta.expires_at)
            if exp and exp > utcnow():
                return meta.dominant_hex, meta.muted_hex
        # Also check any cached size for same stem
        stem = Path(clean_name).stem
        result = await cache_db.execute(
            select(ImageMeta).where(ImageMeta.file_key.like(f"%_{stem}.webp")).limit(1)
        )
        alt = result.scalar_one_or_none()
        if alt and alt.dominant_hex and alt.muted_hex:
            return alt.dominant_hex, alt.muted_hex
        return "#F59E0B", "#1E293B"

    async def enforce_lru_and_ttl(self, cache_db: Optional[AsyncSession] = None) -> int:
        """Evict expired (>175d) or least-recently-used WebP files when exceeding max MB."""
        async with self._prune_lock:
            max_bytes = self.settings.image_cache_max_mb * 1024 * 1024
            ttl_seconds = self.settings.image_cache_ttl_days * 86400
            now_ts = utcnow().timestamp()

            def _scan() -> list[tuple[Path, float, float, int]]:
                items: list[tuple[Path, float, float, int]] = []
                for p in self.cache_dir.glob("*.webp"):
                    try:
                        st = p.stat()
                        items.append((p, st.st_atime, st.st_mtime, st.st_size))
                    except OSError:
                        continue
                return items

            entries = await asyncio.to_thread(_scan)
            evicted_keys: list[str] = []
            kept: list[tuple[Path, float, float, int]] = []
            total_bytes = 0

            for path, atime, mtime, size in entries:
                if (now_ts - mtime) >= ttl_seconds:
                    try:
                        path.unlink(missing_ok=True)
                        evicted_keys.append(path.name)
                    except OSError:
                        pass
                else:
                    kept.append((path, atime, mtime, size))
                    total_bytes += size

            if total_bytes > max_bytes:
                # Oldest access time first (LRU)
                kept.sort(key=lambda item: item[1])
                for path, _, _, size in kept:
                    if total_bytes <= max_bytes:
                        break
                    try:
                        path.unlink(missing_ok=True)
                        total_bytes -= size
                        evicted_keys.append(path.name)
                    except OSError:
                        continue

            if evicted_keys and cache_db is not None:
                for key in evicted_keys:
                    meta = await cache_db.get(ImageMeta, key)
                    if meta:
                        await cache_db.delete(meta)
                await cache_db.commit()

            return len(evicted_keys)

    async def disk_stats(self) -> dict[str, float | int]:
        def _calc() -> tuple[int, int]:
            count = 0
            total = 0
            for p in self.cache_dir.glob("*.webp"):
                try:
                    total += p.stat().st_size
                    count += 1
                except OSError:
                    continue
            return count, total

        count, total_bytes = await asyncio.to_thread(_calc)
        return {
            "cached_files": count,
            "used_mb": round(total_bytes / (1024 * 1024), 2),
            "max_mb": self.settings.image_cache_max_mb,
            "ttl_days": self.settings.image_cache_ttl_days,
        }
