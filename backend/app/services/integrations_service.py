import json
import logging
from typing import Any, Optional

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import AppSetting, MediaServerInventory, UserLibrary, utcnow
from app.services.media_service import MediaService

logger = logging.getLogger(__name__)

INTEGRATIONS_SETTING_KEY = "integrations_config_json"


def _default_config() -> dict[str, Any]:
    return {
        "media_server_type": "",
        "media_server_url": "",
        "media_server_api_key": "",
        "arr_provider": "",
        "arr_url": "",
        "arr_api_key": "",
        "ai_provider": "",
        "ai_api_key": "",
        "ai_model": "",
        "ai_base_url": "",
    }


async def load_integrations_config(db: AsyncSession) -> dict[str, Any]:
    row = await db.get(AppSetting, INTEGRATIONS_SETTING_KEY)
    cfg = _default_config()
    if row and row.value:
        try:
            parsed = json.loads(row.value)
            if isinstance(parsed, dict):
                cfg.update({k: v for k, v in parsed.items() if k in cfg})
        except json.JSONDecodeError:
            pass
    return cfg


async def save_integrations_config(db: AsyncSession, updates: dict[str, Any]) -> dict[str, Any]:
    cfg = await load_integrations_config(db)
    for k, v in updates.items():
        if k not in cfg:
            continue
        # Only overwrite secret keys when a non-empty string is explicitly provided (or clear_ flags)
        if k.endswith("_api_key") and v is None:
            continue
        cfg[k] = (v or "").strip() if isinstance(v, str) else v

    row = await db.get(AppSetting, INTEGRATIONS_SETTING_KEY)
    raw = json.dumps(cfg)
    if row is None:
        db.add(AppSetting(key=INTEGRATIONS_SETTING_KEY, value=raw, updated_at=utcnow()))
    else:
        row.value = raw
        row.updated_at = utcnow()
    await db.commit()
    return cfg


def public_integrations_view(cfg: dict[str, Any]) -> dict[str, Any]:
    return {
        "media_server_type": cfg.get("media_server_type") or "",
        "media_server_url": cfg.get("media_server_url") or "",
        "has_media_server_key": bool(cfg.get("media_server_api_key")),
        "arr_provider": cfg.get("arr_provider") or "",
        "arr_url": cfg.get("arr_url") or "",
        "has_arr_key": bool(cfg.get("arr_api_key")),
        "ai_provider": cfg.get("ai_provider") or "",
        "ai_model": cfg.get("ai_model") or "",
        "ai_base_url": cfg.get("ai_base_url") or "",
        "has_ai_key": bool(cfg.get("ai_api_key")),
    }


async def pull_media_server_inventory(
    db: AsyncSession,
    user_id: int,
    cfg: dict[str, Any],
) -> dict[str, int]:
    """Pull library items from Jellyfin/Emby/Plex and populate media_server_inventory."""
    srv_type = (cfg.get("media_server_type") or "").lower()
    srv_url = (cfg.get("media_server_url") or "").rstrip("/")
    api_key = cfg.get("media_server_api_key") or ""
    if not (srv_type and srv_url and api_key):
        raise ValueError("Media server pull sync is not configured")

    discovered: list[tuple[int, str, str]] = []
    async with httpx.AsyncClient(timeout=15.0) as client:
        if srv_type in ("jellyfin", "emby"):
            resp = await client.get(
                f"{srv_url}/Items",
                params={
                    "Recursive": "true",
                    "IncludeItemTypes": "Movie,Series",
                    "Fields": "ProviderIds",
                },
                headers={"X-Emby-Token": api_key},
            )
            resp.raise_for_status()
            for item in (resp.json() or {}).get("Items") or []:
                pids = item.get("ProviderIds") or {}
                tmdb_raw = pids.get("Tmdb") or pids.get("tmdb")
                if not tmdb_raw:
                    continue
                mtype = "movie" if item.get("Type") == "Movie" else "tv"
                try:
                    discovered.append((int(tmdb_raw), mtype, str(item.get("Name") or "Untitled")))
                except ValueError:
                    continue
        elif srv_type == "plex":
            sec_resp = await client.get(
                f"{srv_url}/library/sections",
                headers={"X-Plex-Token": api_key, "Accept": "application/json"},
            )
            sec_resp.raise_for_status()
            dirs = ((sec_resp.json() or {}).get("MediaContainer") or {}).get("Directory") or []
            for d in dirs:
                sec_type = d.get("type")
                if sec_type not in ("movie", "show"):
                    continue
                mtype = "movie" if sec_type == "movie" else "tv"
                items_resp = await client.get(
                    f"{srv_url}/library/sections/{d['key']}/all",
                    params={"includeGuids": 1},
                    headers={"X-Plex-Token": api_key, "Accept": "application/json"},
                )
                items_resp.raise_for_status()
                meta = ((items_resp.json() or {}).get("MediaContainer") or {}).get("Metadata") or []
                for m in meta:
                    for g in m.get("Guid") or []:
                        gid = str(g.get("id") or "")
                        if gid.startswith("tmdb://"):
                            try:
                                discovered.append((int(gid.split("tmdb://", 1)[1]), mtype, str(m.get("title") or "Untitled")))
                            except ValueError:
                                pass
        else:
            raise ValueError(f"Unsupported media server type: {srv_type}")

    existing_rows = (
        await db.execute(
            select(MediaServerInventory).where(
                MediaServerInventory.user_id == user_id,
                MediaServerInventory.server_type == srv_type,
            )
        )
    ).scalars().all()
    existing_keys = {(r.tmdb_id, r.media_type) for r in existing_rows}

    added = 0
    for tid, mtype, title in discovered:
        if (tid, mtype) in existing_keys:
            continue
        existing_keys.add((tid, mtype))
        db.add(
            MediaServerInventory(
                user_id=user_id,
                tmdb_id=tid,
                media_type=mtype,
                server_type=srv_type,
                title=title[:255],
                added_at=utcnow(),
            )
        )
        added += 1
    await db.commit()
    return {"scanned": len(discovered), "added": added}


async def submit_arr_request(
    cfg: dict[str, Any],
    media_type: str,
    tmdb_id: int,
    title: str = "",
) -> dict[str, Any]:
    """Send a media request to Jellyseerr / Overseerr (or Radarr/Sonarr lookup)."""
    provider = (cfg.get("arr_provider") or "").lower()
    url = (cfg.get("arr_url") or "").rstrip("/")
    api_key = cfg.get("arr_api_key") or ""
    if not (provider and url and api_key):
        raise ValueError("Request integration is not configured")

    async with httpx.AsyncClient(timeout=12.0) as client:
        if provider in ("jellyseerr", "overseerr"):
            resp = await client.post(
                f"{url}/api/v1/request",
                headers={"X-Api-Key": api_key},
                json={"mediaType": media_type, "mediaId": tmdb_id},
            )
            resp.raise_for_status()
            return {"requested": True, "provider": provider, "tmdb_id": tmdb_id}
        elif provider == "radarr" and media_type == "movie":
            resp = await client.get(
                f"{url}/api/v3/movie/lookup/tmdb",
                params={"tmdbId": tmdb_id},
                headers={"X-Api-Key": api_key},
            )
            resp.raise_for_status()
            return {"requested": True, "provider": provider, "tmdb_id": tmdb_id, "title": title}
        elif provider == "sonarr" and media_type == "tv":
            resp = await client.get(
                f"{url}/api/v3/series/lookup",
                params={"term": title or f"tmdb:{tmdb_id}"},
                headers={"X-Api-Key": api_key},
            )
            resp.raise_for_status()
            return {"requested": True, "provider": provider, "tmdb_id": tmdb_id, "title": title}
        raise ValueError(f"Provider '{provider}' cannot handle media_type '{media_type}'")


async def run_ai_deep_cut_curator(
    db: AsyncSession,
    cache_db: AsyncSession,
    user_id: int,
    cfg: dict[str, Any],
    media_service: MediaService,
) -> list[dict[str, Any]]:
    """Optional on-demand AI curator: sends compact loved/dropped titles and resolves locally."""
    provider = (cfg.get("ai_provider") or "").lower()
    api_key = cfg.get("ai_api_key") or ""
    if not (provider and api_key):
        raise ValueError("AI Deep-Cut Curator is not configured")

    libs = (await db.execute(select(UserLibrary).where(UserLibrary.user_id == user_id))).scalars().all()
    loved = [l.title for l in sorted(libs, key=lambda x: x.rating or 0.0, reverse=True) if (l.rating or 0) >= 4.0][:10]
    dropped = [l.title for l in libs if l.status == "Dropped" or (l.rating is not None and l.rating <= 2.0)][:8]
    prompt = (
        "Suggest 5 obscure, critically acclaimed movie or TV show gems (no mainstream blockbusters). "
        f"User loved: {loved or ['Inception', 'Breaking Bad']}. "
        f"User disliked/dropped: {dropped or []}. "
        'Reply ONLY with a JSON array of objects: [{"title": "...", "media_type": "movie"|"tv", "reason": "..."}].'
    )

    model = cfg.get("ai_model") or (
        "gemini-2.0-flash" if provider == "gemini" else "llama-3.3-70b-versatile" if provider == "groq" else "gpt-4o-mini"
    )
    base_url = (cfg.get("ai_base_url") or "").rstrip("/")

    raw_text = ""
    async with httpx.AsyncClient(timeout=20.0) as client:
        if provider == "gemini":
            resp = await client.post(
                f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                params={"key": api_key},
                json={"contents": [{"parts": [{"text": prompt}]}]},
            )
            resp.raise_for_status()
            raw_text = (
                ((resp.json().get("candidates") or [{}])[0].get("content") or {}).get("parts") or [{}]
            )[0].get("text", "")
        else:
            endpoint = base_url or ("https://api.groq.com/openai/v1" if provider == "groq" else "https://api.openai.com/v1")
            resp = await client.post(
                f"{endpoint}/chat/completions",
                headers={"Authorization": f"Bearer {api_key}"},
                json={
                    "model": model,
                    "messages": [{"role": "user", "content": prompt}],
                    "temperature": 0.8,
                },
            )
            resp.raise_for_status()
            raw_text = ((resp.json().get("choices") or [{}])[0].get("message") or {}).get("content", "")

    start = raw_text.find("[")
    end = raw_text.rfind("]")
    if start == -1 or end == -1:
        return []
    suggestions = json.loads(raw_text[start : end + 1])

    resolved: list[dict[str, Any]] = []
    for item in suggestions[:5]:
        title = str(item.get("title") or "").strip()
        if not title:
            continue
        sr = await media_service.search_media(db, cache_db, query=title, user_id=user_id)
        pool = sr.local_results or sr.remote_results
        if pool:
            m = pool[0]
            resolved.append(
                {
                    "tmdb_id": m.tmdb_id,
                    "media_type": m.media_type,
                    "title": m.title,
                    "poster_path": m.poster_path,
                    "year": m.year,
                    "vote_average": m.vote_average,
                    "reason": str(item.get("reason") or "Curated hidden gem"),
                }
            )
    return resolved
