import asyncio
from collections import Counter, defaultdict
import json
import logging
import math
import random
from typing import Any, Optional

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.db.models import EpisodeLog, HiddenTitle, ImdbRating, MediaCache, User, UserLibrary, ensure_utc, utcnow
from app.schemas.media import MediaType
from app.schemas.recommendations import (
    RecommendationCard,
    RecommendationsResponse,
    TasteSignalSummary,
)
from app.services.media_service import TMDB_GENRES, MediaService

logger = logging.getLogger(__name__)

# Mood -> genre/keyword affinity map for "Tonight's Pick"
MOOD_AFFINITY: dict[str, set[str]] = {
    "Mind-Blown": {"Sci-Fi", "Sci-Fi & Fantasy", "Mystery", "Thriller", "time travel", "twist", "mind"},
    "Cozy": {"Comedy", "Family", "Animation", "Romance", "slice of life", "friendship"},
    "Cried": {"Drama", "Romance", "War", "Family", "grief", "tragedy"},
    "Tense": {"Thriller", "Crime", "Mystery", "Horror", "Action", "suspense", "survival"},
    "Hilarious": {"Comedy", "satire", "parody", "sitcom"},
    "Slow Burn": {"Drama", "Mystery", "History", "Crime", "investigation", "atmospheric"},
}

POSITIVE_REACTIONS = {"Mind-Blown", "Cozy", "Cried", "Tense", "Hilarious", "Slow Burn"}


def _extract_runtime(media_type: MediaType, payload: dict[str, Any]) -> Optional[int]:
    if media_type == "movie":
        rt = payload.get("runtime")
        return int(rt) if isinstance(rt, (int, float)) and rt > 0 else None
    runtimes = [int(x) for x in (payload.get("episode_run_time") or []) if isinstance(x, (int, float)) and x > 0]
    if runtimes:
        return int(round(sum(runtimes) / len(runtimes)))
    last_ep = payload.get("last_episode_to_air") or {}
    if isinstance(last_ep.get("runtime"), (int, float)) and last_ep["runtime"] > 0:
        return int(last_ep["runtime"])
    return None


def _extract_feature_weights(media_type: MediaType, payload: dict[str, Any]) -> tuple[dict[str, float], dict[str, str]]:
    """Extract weighted sparse feature tokens and human-readable labels for explainability."""
    feats: dict[str, float] = defaultdict(float)
    labels: dict[str, str] = {}

    # Genres
    raw_genres = payload.get("genres") or []
    if raw_genres:
        for g in raw_genres:
            name = g.get("name") if isinstance(g, dict) else str(g)
            if name:
                tok = f"genre:{name.lower()}"
                feats[tok] += 2.4
                labels[tok] = name
    elif payload.get("genre_ids"):
        for gid in payload["genre_ids"]:
            name = TMDB_GENRES.get(int(gid))
            if name:
                tok = f"genre:{name.lower()}"
                feats[tok] += 2.4
                labels[tok] = name

    # Keywords
    kw_block = payload.get("keywords") or {}
    for kw in (kw_block.get("keywords") or kw_block.get("results") or [])[:20]:
        name = kw.get("name") if isinstance(kw, dict) else str(kw)
        if name:
            tok = f"kw:{name.lower()}"
            feats[tok] += 1.7
            labels[tok] = name

    # Cast & Showrunners / Directors
    credits_block = payload.get("credits") or {}
    for c in (credits_block.get("cast") or [])[:8]:
        pid = c.get("id")
        cname = c.get("name")
        if pid and cname:
            tok = f"person:{pid}"
            feats[tok] += 1.3
            labels[tok] = cname

    for c in credits_block.get("crew") or []:
        if c.get("job") in ("Director", "Creator", "Showrunner"):
            pid = c.get("id")
            cname = c.get("name")
            if pid and cname:
                tok = f"person:{pid}"
                feats[tok] += 2.0
                labels[tok] = cname

    # Origin Country & Language
    for cc in payload.get("origin_country") or []:
        tok = f"country:{cc.upper()}"
        feats[tok] += 1.2
        labels[tok] = cc.upper()

    lang = payload.get("original_language")
    if lang:
        tok = f"lang:{lang.lower()}"
        feats[tok] += 1.1
        labels[tok] = lang.upper()

    # Release Decade
    rel = payload.get("release_date") or payload.get("first_air_date") or ""
    if len(rel) >= 4 and rel[:4].isdigit():
        decade = f"{(int(rel[:4]) // 10) * 10}s"
        tok = f"decade:{decade}"
        feats[tok] += 0.9
        labels[tok] = decade

    # Runtime bucket
    rt = _extract_runtime(media_type, payload)
    if rt:
        if (media_type == "tv" and rt <= 32) or (media_type == "movie" and rt <= 100):
            feats["rt:short"] += 0.8
            labels["rt:short"] = "Short runtime"
        elif (media_type == "tv" and rt >= 55) or (media_type == "movie" and rt >= 145):
            feats["rt:long"] += 0.8
            labels["rt:long"] = "Feature-length/Epic"
        else:
            feats["rt:medium"] += 0.6
            labels["rt:medium"] = "Standard runtime"

    feats[f"type:{media_type}"] += 0.5
    return dict(feats), labels


def _cosine_similarity(vec_a: dict[str, float], vec_b: dict[str, float]) -> float:
    if not vec_a or not vec_b:
        return 0.0
    dot = 0.0
    for k, va in vec_a.items():
        vb = vec_b.get(k)
        if vb:
            dot += va * vb
    if dot <= 0.0:
        return 0.0
    norm_a = math.sqrt(sum(v * v for v in vec_a.values()))
    norm_b = math.sqrt(sum(v * v for v in vec_b.values()))
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    return dot / (norm_a * norm_b)


def _normalize_vec(vec: dict[str, float]) -> dict[str, float]:
    norm = math.sqrt(sum(v * v for v in vec.values()))
    if norm == 0.0:
        return {}
    return {k: v / norm for k, v in vec.items()}


class RecommendationService:
    """Pure-Python local TF-IDF + cosine similarity recommendation engine."""

    def __init__(self, settings: Settings, media_service: MediaService) -> None:
        self.settings = settings
        self.media_service = media_service
        self._candidate_cache_sig: Optional[tuple[int, Optional[str]]] = None
        self._compact_candidates: dict[tuple[int, str], dict[str, Any]] = {}
        self._compact_features: dict[tuple[int, str], tuple[dict[str, float], dict[str, str]]] = {}

    @staticmethod
    def _compact_candidate_payload(payload: dict[str, Any]) -> dict[str, Any]:
        credits = payload.get("credits") or {}
        kw_block = payload.get("keywords") or {}
        raw_kws = kw_block.get("keywords") or kw_block.get("results") or []
        return {
            "id": payload.get("id"),
            "title": payload.get("title"),
            "name": payload.get("name"),
            "poster_path": payload.get("poster_path"),
            "backdrop_path": payload.get("backdrop_path"),
            "release_date": payload.get("release_date"),
            "first_air_date": payload.get("first_air_date"),
            "vote_average": payload.get("vote_average"),
            "vote_count": payload.get("vote_count"),
            "popularity": payload.get("popularity"),
            "original_language": payload.get("original_language"),
            "runtime": payload.get("runtime"),
            "episode_run_time": payload.get("episode_run_time"),
            "last_episode_to_air": payload.get("last_episode_to_air"),
            "overview": payload.get("overview"),
            "genres": payload.get("genres"),
            "genre_ids": payload.get("genre_ids"),
            "keywords": {"results": raw_kws[:20]},
            "credits": {
                "cast": (credits.get("cast") or [])[:8],
                "crew": (credits.get("crew") or [])[:6],
            },
            "imdb_id": payload.get("imdb_id"),
            "external_ids": {"imdb_id": (payload.get("external_ids") or {}).get("imdb_id")},
        }

    async def _get_compact_candidates(self, cache_db: AsyncSession) -> dict[tuple[int, str], dict[str, Any]]:
        sig_row = (
            await cache_db.execute(select(func.count(), func.max(MediaCache.cached_at)).select_from(MediaCache))
        ).one()
        sig = (int(sig_row[0] or 0), sig_row[1].isoformat() if sig_row[1] else None)
        if self._candidate_cache_sig == sig and self._compact_candidates:
            return self._compact_candidates

        from app.config import detect_runtime_profile

        rec_limit = detect_runtime_profile()["rec_candidate_limit"]
        cached_rows = (await cache_db.execute(select(MediaCache).limit(rec_limit))).scalars().all()
        compact: dict[tuple[int, str], dict[str, Any]] = {}
        feats_map: dict[tuple[int, str], tuple[dict[str, float], dict[str, str]]] = {}
        for row in cached_rows:
            key = (row.tmdb_id, row.media_type)
            try:
                version_tag = row.cached_at.isoformat() if row.cached_at else str(len(row.payload_json))
                parsed = self.media_service._parse_cached_payload(
                    f"media:{row.media_type}:{row.tmdb_id}", version_tag, row.payload_json
                )
                c_payload = self._compact_candidate_payload(parsed)
                compact[key] = c_payload
                feats_map[key] = _extract_feature_weights(row.media_type, c_payload)  # type: ignore[arg-type]
            except (json.JSONDecodeError, ValueError):
                continue
        self._compact_candidates = compact
        self._compact_features = feats_map
        self._candidate_cache_sig = sig
        return compact

    async def _build_user_profile(
        self, db: AsyncSession, cache_db: AsyncSession, user_id: int
    ) -> dict[str, Any]:
        libs = (
            await db.execute(select(UserLibrary).where(UserLibrary.user_id == user_id))
        ).scalars().all()
        ep_logs = (
            await db.execute(select(EpisodeLog).where(EpisodeLog.user_id == user_id))
        ).scalars().all()

        ep_reactions_by_show: dict[int, int] = Counter()
        ep_counts_by_show: dict[int, int] = Counter()
        for ep in ep_logs:
            ep_counts_by_show[ep.tmdb_id] += 1
            if ep.reaction_tag in POSITIVE_REACTIONS:
                ep_reactions_by_show[ep.tmdb_id] += 1

        hidden_rows = (
            await db.execute(
                select(HiddenTitle.tmdb_id, HiddenTitle.media_type).where(HiddenTitle.user_id == user_id)
            )
        ).all()
        hidden_set = {(int(r[0]), str(r[1])) for r in hidden_rows}

        all_keys = {(l.tmdb_id, l.media_type) for l in libs} | hidden_set
        mc_rows = (
            await cache_db.execute(
                select(MediaCache).where(MediaCache.tmdb_id.in_({k[0] for k in all_keys}))
            )
        ).scalars().all() if all_keys else []
        mc_map = {
            (m.tmdb_id, m.media_type): self.media_service._parse_cached_payload(
                f"media:{m.media_type}:{m.tmdb_id}",
                m.cached_at.isoformat() if m.cached_at else str(len(m.payload_json)),
                m.payload_json,
            )
            for m in mc_rows
        }

        pos_vec: dict[str, float] = defaultdict(float)
        pos_vec_by_type: dict[str, dict[str, float]] = {"movie": defaultdict(float), "tv": defaultdict(float)}
        neg_vec: dict[str, float] = defaultdict(float)
        feature_labels: dict[str, str] = {}
        seed_titles: list[tuple[float, int, str, str, dict[str, float]]] = []
        watchlist_keys: set[tuple[int, str]] = set()
        library_keys: set[tuple[int, str]] = set()

        pos_count = 0
        neg_count = 0
        now = utcnow()

        for lib in libs:
            library_keys.add((lib.tmdb_id, lib.media_type))
            if lib.status == "Plan to Watch":
                watchlist_keys.add((lib.tmdb_id, lib.media_type))

            payload = mc_map.get((lib.tmdb_id, lib.media_type))
            if not payload:
                continue

            feats, lbls = _extract_feature_weights(lib.media_type, payload)  # type: ignore[arg-type]
            feature_labels.update(lbls)

            # Multi-signal weight computation
            weight = 0.0
            if lib.status == "Dropped":
                weight = -1.4
            elif lib.status == "Completed":
                weight = 1.0
            elif lib.status == "Watching":
                weight = 0.85
            elif lib.status == "On Hold":
                weight = 0.3
            elif lib.status == "Plan to Watch":
                weight = 0.25

            if lib.rating is not None:
                if lib.rating <= 2.0:
                    weight -= 1.3
                elif lib.rating >= 4.0:
                    weight += 0.6 + (lib.rating - 4.0) * 0.6
                elif lib.rating >= 3.0:
                    weight += 0.25

            if lib.reaction_tag in POSITIVE_REACTIONS:
                weight += 0.45
            if lib.media_type == "tv" and ep_reactions_by_show.get(lib.tmdb_id, 0) > 0:
                weight += min(0.6, 0.15 * ep_reactions_by_show[lib.tmdb_id])
            if lib.media_type == "tv" and ep_counts_by_show.get(lib.tmdb_id, 0) >= 5:
                weight += 0.15  # Binge-velocity affinity boost
            if lib.rewatch_count > 0:
                weight += min(1.0, 0.4 * lib.rewatch_count)

            # Gentle recency decay (floored at 0.5x so all-time favorites stay relevant)
            updated_dt = ensure_utc(lib.updated_at) or now
            age_days = max(0.0, (now - updated_dt).total_seconds() / 86400.0)
            decay = max(0.5, math.exp(-age_days / 365.0))
            weight *= decay

            if weight > 0:
                pos_count += 1
                type_bucket = pos_vec_by_type.get(lib.media_type)
                for tok, val in feats.items():
                    pos_vec[tok] += val * weight
                    if type_bucket is not None:
                        type_bucket[tok] += val * weight
                seed_titles.append((weight, lib.tmdb_id, lib.media_type, lib.title, feats))
            elif weight < 0:
                neg_count += 1
                for tok, val in feats.items():
                    neg_vec[tok] += val * abs(weight)

        # Strong negative weight (-1.0x) for "Less Like This" dismissed titles
        for hkey in hidden_set:
            if hkey in library_keys:
                continue
            payload = mc_map.get(hkey)
            if not payload:
                continue
            feats, lbls = _extract_feature_weights(hkey[1], payload)  # type: ignore[arg-type]
            feature_labels.update(lbls)
            for tok, val in feats.items():
                neg_vec[tok] += val * 1.0

        seed_titles.sort(key=lambda x: x[0], reverse=True)

        top_genres = [
            feature_labels[k]
            for k, _ in sorted(
                ((k, v) for k, v in pos_vec.items() if k.startswith("genre:")),
                key=lambda x: x[1],
                reverse=True,
            )[:5]
            if k in feature_labels
        ]
        top_people = [
            feature_labels[k]
            for k, _ in sorted(
                ((k, v) for k, v in pos_vec.items() if k.startswith("person:")),
                key=lambda x: x[1],
                reverse=True,
            )[:5]
            if k in feature_labels
        ]
        avoided = [
            feature_labels[k]
            for k, _ in sorted(
                ((k, v) for k, v in neg_vec.items() if k.startswith("genre:") or k.startswith("kw:")),
                key=lambda x: x[1],
                reverse=True,
            )[:4]
            if k in feature_labels
        ]

        return {
            "pos_vec": dict(pos_vec),
            "pos_vec_by_type": {k: dict(v) for k, v in pos_vec_by_type.items()},
            "neg_vec": dict(neg_vec),
            "labels": feature_labels,
            "seeds": seed_titles[:12],
            "watchlist_keys": watchlist_keys,
            "library_keys": library_keys,
            "mc_map": mc_map,
            "summary": TasteSignalSummary(
                positive_titles_count=pos_count,
                negative_titles_count=neg_count,
                top_genres=top_genres,
                top_people=top_people,
                avoided_signals=avoided,
            ),
        }

    async def _gather_candidates(
        self,
        db: AsyncSession,
        cache_db: AsyncSession,
        library_keys: set[tuple[int, str]],
        watchlist_keys: set[tuple[int, str]],
        mc_map: dict[tuple[int, str], dict],
        hidden_keys: set[tuple[int, str]],
        from_watchlist: bool = False,
        include_watchlist: bool = False,
        expand_tmdb: bool = True,
    ) -> dict[tuple[int, str], dict[str, Any]]:
        candidates: dict[tuple[int, str], dict[str, Any]] = {}

        if from_watchlist:
            for key in watchlist_keys:
                if key in mc_map and key not in hidden_keys:
                    candidates[key] = mc_map[key]
            return candidates

        def _is_excluded(k: tuple[int, str]) -> bool:
            if k in hidden_keys:
                return True
            if k in library_keys:
                return not (include_watchlist and k in watchlist_keys)
            return False

        # 1) All locally cached media_cache rows not already in user's library
        compact_pool = await self._get_compact_candidates(cache_db)
        for key, compact_payload in compact_pool.items():
            if _is_excluded(key):
                continue
            candidates[key] = compact_payload

        # 2) Embedded TMDB /recommendations inside cached library titles (0 extra API calls!)
        for (_tid, mtype), payload in mc_map.items():
            for rec in (payload.get("recommendations") or {}).get("results") or []:
                rid = rec.get("id")
                if not rid:
                    continue
                rmtype = rec.get("media_type") or mtype
                if rmtype not in ("movie", "tv"):
                    continue
                rkey = (int(rid), rmtype)
                if _is_excluded(rkey):
                    continue
                if rkey not in candidates:
                    candidates[rkey] = rec

        # 3) Optional lightweight expansion from TMDB /discover if pool is small and TMDB is configured
        if expand_tmdb and len(candidates) < 24 and self.settings.tmdb_configured:
            for endpoint, mtype in (("/discover/movie", "movie"), ("/discover/tv", "tv")):
                try:
                    resp = await self.media_service.tmdb_client.get_json(
                        endpoint,
                        params={"sort_by": "vote_average.desc", "vote_count.gte": 300, "page": 1},
                        use_trending_cache=True,
                    )
                    for item in (resp.data or {}).get("results") or []:
                        rid = item.get("id")
                        if not rid:
                            continue
                        rkey = (int(rid), mtype)
                        if _is_excluded(rkey):
                            continue
                        candidates.setdefault(rkey, item)
                except Exception as exc:
                    logger.debug("Candidate discover expansion skipped: %s", exc)

        return candidates

    async def _hidden_keys(self, db: AsyncSession, user_ids: set[int]) -> set[tuple[int, str]]:
        if not user_ids:
            return set()
        rows = (
            await db.execute(
                select(HiddenTitle.tmdb_id, HiddenTitle.media_type, HiddenTitle.user_id).where(
                    HiddenTitle.user_id.in_(user_ids)
                )
            )
        ).all()
        return {(int(r[0]), str(r[1])) for r in rows}

    def _apply_tonight_filters(
        self,
        mtype: MediaType,
        payload: dict[str, Any],
        imdb_score: Optional[float],
        media_type_filter: str,
        max_runtime: Optional[int],
        mood: Optional[str],
        language: Optional[str],
        min_rating: Optional[float],
        exclude_genres: set[str],
    ) -> bool:
        if media_type_filter in ("movie", "tv") and mtype != media_type_filter:
            return False

        rt = _extract_runtime(mtype, payload)
        if max_runtime is not None and rt is not None and rt > max_runtime:
            return False

        if language and (payload.get("original_language") or "").lower() != language.lower():
            return False

        effective_rating = imdb_score if imdb_score is not None else float(payload.get("vote_average") or 0.0)
        if min_rating is not None and effective_rating < min_rating:
            return False

        genres_set: set[str] = set()
        for g in payload.get("genres") or []:
            name = g.get("name") if isinstance(g, dict) else str(g)
            if name:
                genres_set.add(name.lower())
        for gid in payload.get("genre_ids") or []:
            name = TMDB_GENRES.get(int(gid))
            if name:
                genres_set.add(name.lower())

        if exclude_genres and (genres_set & exclude_genres):
            return False

        if mood and mood in MOOD_AFFINITY:
            affinity = {x.lower() for x in MOOD_AFFINITY[mood]}
            kw_block = payload.get("keywords") or {}
            kws = {
                (k.get("name") if isinstance(k, dict) else str(k)).lower()
                for k in (kw_block.get("keywords") or kw_block.get("results") or [])
            }
            overview = (payload.get("overview") or "").lower()
            genre_hit = bool(genres_set & affinity)
            kw_hit = bool(kws & affinity) or any(word in overview for word in affinity if len(word) > 4)
            if not (genre_hit or kw_hit):
                return False

        return True

    def _build_explain_reasons(
        self,
        cand_feats: dict[str, float],
        cand_labels: dict[str, str],
        seeds: list[tuple[float, int, str, str, dict[str, float]]],
        pos_vec: dict[str, float],
        imdb_score: Optional[float],
    ) -> list[str]:
        reasons: list[str] = []

        # 1) Best matching positive seed title
        best_seed_name = None
        best_seed_sim = 0.0
        for weight, _tid, _mtype, title, seed_feats in seeds:
            sim = _cosine_similarity(seed_feats, cand_feats) * min(2.0, weight)
            if sim > best_seed_sim:
                best_seed_sim = sim
                best_seed_name = title
        if best_seed_name and best_seed_sim >= 0.12:
            reasons.append(f"Similar to {best_seed_name}")

        # 2) Shared cast/director or top overlapping genre
        shared_tokens = [
            (tok, cand_feats[tok] * pos_vec.get(tok, 0.0))
            for tok in cand_feats
            if pos_vec.get(tok, 0.0) > 0 and (tok.startswith("genre:") or tok.startswith("person:"))
        ]
        shared_tokens.sort(key=lambda x: x[1], reverse=True)
        for tok, _ in shared_tokens:
            lbl = cand_labels.get(tok)
            if not lbl:
                continue
            prefix = "Features " if tok.startswith("person:") else "Matches "
            msg = f"{prefix}{lbl}"
            if msg not in reasons:
                reasons.append(msg)
            if len(reasons) >= 3:
                break

        if len(reasons) < 3 and imdb_score is not None and imdb_score >= 7.5:
            reasons.append(f"IMDb {imdb_score:.1f}★")

        if not reasons:
            reasons.append("Strong local match")
        return reasons[:3]

    async def get_recommendations(
        self,
        db: AsyncSession,
        cache_db: AsyncSession,
        user_id: int,
        mode: str = "for_you",
        media_type_filter: str = "all",
        max_runtime: Optional[int] = None,
        mood: Optional[str] = None,
        language: Optional[str] = None,
        min_rating: Optional[float] = None,
        exclude_genres: Optional[list[str]] = None,
        from_watchlist: bool = False,
        exclude_ids: Optional[set[tuple[int, str]]] = None,
        seed: int = 0,
        steer: Optional[str] = None,
        more_like: Optional[tuple[int, str]] = None,
        limit: int = 24,
    ) -> RecommendationsResponse:
        profile = await self._build_user_profile(db, cache_db, user_id)
        hidden_keys = await self._hidden_keys(db, {user_id})
        candidates = await self._gather_candidates(
            db,
            cache_db,
            library_keys=profile["library_keys"],
            watchlist_keys=profile["watchlist_keys"],
            mc_map=profile["mc_map"],
            hidden_keys=hidden_keys,
            from_watchlist=from_watchlist,
            expand_tmdb=not from_watchlist,
        )

        # Fetch IMDb ratings in bulk for candidates with imdb_id
        imdb_ids = {
            (p.get("external_ids") or {}).get("imdb_id") or p.get("imdb_id")
            for p in candidates.values()
        } - {None, ""}
        imdb_map: dict[str, float] = {}
        if imdb_ids:
            rows = (
                await cache_db.execute(select(ImdbRating).where(ImdbRating.tconst.in_(imdb_ids)))
            ).scalars().all()
            imdb_map = {r.tconst: r.average_rating for r in rows}

        def _score_and_rank_sync() -> tuple[list[RecommendationCard], Optional[str]]:
            doc_feats: dict[tuple[int, str], tuple[dict[str, float], dict[str, str]]] = {}
            df: Counter[str] = Counter()
            for key, payload in candidates.items():
                cached_ft = self._compact_features.get(key)
                feats, lbls = cached_ft if cached_ft is not None else _extract_feature_weights(key[1], payload)  # type: ignore[arg-type]
                doc_feats[key] = (feats, lbls)
                for tok in feats:
                    df[tok] += 1

            total_docs = max(1, len(doc_feats))
            idf = {tok: math.log((total_docs + 1.0) / (cnt + 1.0)) + 1.0 for tok, cnt in df.items()}

            pos_tfidf = {tok: val * idf.get(tok, 1.0) for tok, val in profile["pos_vec"].items()}
            pos_tfidf_by_type = {
                mt: {tok: val * idf.get(tok, 1.0) for tok, val in vec.items()}
                for mt, vec in (profile.get("pos_vec_by_type") or {}).items()
            }
            neg_tfidf = {tok: val * idf.get(tok, 1.0) for tok, val in profile["neg_vec"].items()}

            repulsion_vec: dict[str, float] = defaultdict(float)
            repulsion_labels: dict[str, str] = {}
            if exclude_ids and seed > 0:
                for skey in exclude_ids:
                    if skey in doc_feats:
                        s_feats, s_lbls = doc_feats[skey]
                        repulsion_labels.update(s_lbls)
                        for tok, val in s_feats.items():
                            repulsion_vec[tok] += val * idf.get(tok, 1.0)

            anchor_tfidf: dict[str, float] = {}
            anchor_title: Optional[str] = None
            if more_like:
                a_payload = candidates.get(more_like) or profile["mc_map"].get(more_like)
                if a_payload:
                    a_feats, _ = _extract_feature_weights(more_like[1], a_payload)  # type: ignore[arg-type]
                    anchor_tfidf = {tok: val * idf.get(tok, 1.0) for tok, val in a_feats.items()}
                    anchor_title = a_payload.get("title") or a_payload.get("name")

            excl_set = {g.strip().lower() for g in (exclude_genres or []) if g.strip()}
            scored: list[tuple[float, RecommendationCard, set[str]]] = []

            for (tid, mtype), payload in candidates.items():
                ext = payload.get("external_ids") or {}
                imdb_id = ext.get("imdb_id") or payload.get("imdb_id")
                imdb_score = imdb_map.get(imdb_id) if imdb_id else None

                if not self._apply_tonight_filters(
                    mtype=mtype,  # type: ignore[arg-type]
                    payload=payload,
                    imdb_score=imdb_score,
                    media_type_filter=media_type_filter,
                    max_runtime=max_runtime,
                    mood=mood,
                    language=language,
                    min_rating=min_rating,
                    exclude_genres=excl_set,
                ):
                    continue

                raw_feats, lbls = doc_feats[(tid, mtype)]
                cand_tfidf = {tok: val * idf.get(tok, 1.0) for tok, val in raw_feats.items()}

                same_vec = pos_tfidf_by_type.get(mtype) or {}
                other_mt = "tv" if mtype == "movie" else "movie"
                other_vec = pos_tfidf_by_type.get(other_mt) or {}
                if same_vec:
                    pos_sim = _cosine_similarity(same_vec, cand_tfidf) + 0.35 * _cosine_similarity(other_vec, cand_tfidf)
                    pos_sim = min(1.0, pos_sim / 1.15)
                else:
                    pos_sim = _cosine_similarity(pos_tfidf, cand_tfidf)

                neg_sim = _cosine_similarity(neg_tfidf, cand_tfidf)
                vote_avg = round(float(payload.get("vote_average") or 0.0), 1)
                quality_norm = ((imdb_score if imdb_score is not None else vote_avg) / 10.0)

                repel_sim = _cosine_similarity(repulsion_vec, cand_tfidf) if repulsion_vec else 0.0
                repel_weight = 0.70 if steer == "switch_vibe" else 0.38

                steer_bonus = 0.0
                rt = _extract_runtime(mtype, payload)  # type: ignore[arg-type]
                if steer == "lighter":
                    if any(k in raw_feats for k in ("genre:Comedy", "genre:Animation", "genre:Family", "genre:Romance")):
                        steer_bonus += 0.28
                    if any(k in raw_feats for k in ("genre:Horror", "genre:War", "genre:Crime")):
                        steer_bonus -= 0.18
                elif steer == "shorter" and rt is not None:
                    if (mtype == "movie" and rt <= 105) or (mtype == "tv" and rt <= 38):
                        steer_bonus += 0.28
                    else:
                        steer_bonus -= 0.12
                elif steer == "wildcard":
                    steer_bonus += random.Random(f"wc:{seed}:{mtype}:{tid}").uniform(-0.15, 0.25)

                if anchor_tfidf:
                    steer_bonus += 0.55 * _cosine_similarity(anchor_tfidf, cand_tfidf)

                score = pos_sim - (0.65 * neg_sim) - (repel_weight * repel_sim) + steer_bonus + (0.18 * quality_norm)
                if pos_sim > 0:
                    match_pct = max(35, min(99, int(round(52 + pos_sim * 46 - neg_sim * 25 + quality_norm * 8))))
                else:
                    match_pct = max(20, min(82, int(round(45 + quality_norm * 35 - neg_sim * 30))))

                reasons = self._build_explain_reasons(
                    raw_feats, lbls, profile["seeds"], profile["pos_vec"], imdb_score
                )
                rel = payload.get("release_date") or payload.get("first_air_date")
                genres = [
                    g["name"] if isinstance(g, dict) else str(g)
                    for g in (payload.get("genres") or [])
                ] or [TMDB_GENRES[gid] for gid in (payload.get("genre_ids") or []) if gid in TMDB_GENRES]

                card = RecommendationCard(
                    tmdb_id=tid,
                    media_type=mtype,  # type: ignore[arg-type]
                    title=payload.get("title") or payload.get("name") or f"TMDB #{tid}",
                    poster_path=payload.get("poster_path"),
                    backdrop_path=payload.get("backdrop_path"),
                    year=rel[:4] if rel and len(rel) >= 4 else None,
                    runtime_minutes=rt,
                    original_language=payload.get("original_language"),
                    genres=genres[:4],
                    vote_average=vote_avg,
                    imdb_rating=imdb_score,
                    match_percent=match_pct,
                    match_reasons=reasons,
                    in_watchlist=(tid, mtype) in profile["watchlist_keys"],
                )
                feat_tokens = {tok for tok in raw_feats if tok.startswith(("genre:", "kw:"))}
                scored.append((score, card, feat_tokens))

            ranked_results = self._rank_and_slice_mmr(
                scored, limit, exclude_ids=exclude_ids, seed=seed, wildcard=(steer == "wildcard")
            )
            p_reason = self._build_pivot_reason(repulsion_vec, repulsion_labels, ranked_results, steer, anchor_title)
            return ranked_results, p_reason

        results, pivot_reason = await asyncio.to_thread(_score_and_rank_sync)
        return RecommendationsResponse(
            mode="tonight" if mode == "tonight" else "for_you",
            results=results,
            taste_summary=profile["summary"],
            pivot_reason=pivot_reason,
        )

    @staticmethod
    def _build_pivot_reason(
        repulsion_vec: dict[str, float],
        repulsion_labels: dict[str, str],
        results: list[RecommendationCard],
        steer: Optional[str],
        anchor_title: Optional[str],
    ) -> Optional[str]:
        if anchor_title:
            return f"Steered toward titles like {anchor_title}"
        if steer == "lighter":
            return "Pivoted toward lighter, feel-good picks"
        if steer == "shorter":
            return "Pivoted toward shorter runtimes"
        if steer == "wildcard":
            return "Exploring wildcard picks across your Taste DNA"
        if repulsion_vec and results:
            repelled_genres = [
                repulsion_labels[k]
                for k, _ in sorted(
                    ((k, v) for k, v in repulsion_vec.items() if k.startswith("genre:")),
                    key=lambda x: x[1],
                    reverse=True,
                )[:2]
                if k in repulsion_labels
            ]
            top_new = [g for c in results[:4] for g in c.genres if g not in repelled_genres]
            unique_new = list(dict.fromkeys(top_new))[:2]
            if repelled_genres and unique_new:
                return f"Pivoted away from {' & '.join(repelled_genres)} → Exploring {' & '.join(unique_new)}"
        return None

    @staticmethod
    def _rank_and_slice_mmr(
        scored: list[tuple[float, RecommendationCard, set[str]]],
        limit: int,
        exclude_ids: Optional[set[tuple[int, str]]] = None,
        seed: int = 0,
        wildcard: bool = False,
    ) -> list[RecommendationCard]:
        """Sort with optional jitter + Maximal Marginal Relevance (MMR) diversity re-ranking."""
        jitter_amp = 0.14 if wildcard else 0.08
        if seed > 0:
            ranked = sorted(
                scored,
                key=lambda x: x[0] + random.Random(f"{seed}:{x[1].media_type}:{x[1].tmdb_id}").uniform(-jitter_amp, jitter_amp),
                reverse=True,
            )
        else:
            ranked = sorted(scored, key=lambda x: x[0], reverse=True)

        if exclude_ids:
            fresh = [item for item in ranked if (item[1].tmdb_id, item[1].media_type) not in exclude_ids]
            if len(fresh) < min(limit, len(ranked)):
                fresh.extend(item for item in ranked if (item[1].tmdb_id, item[1].media_type) in exclude_ids)
            pool = fresh
        else:
            pool = ranked

        # Pure-Python MMR re-ranking (lambda=0.78) on top candidates
        if len(pool) <= 2:
            return [item[1] for item in pool[:limit]]

        lam = 0.65 if wildcard else 0.78
        selected: list[tuple[float, RecommendationCard, set[str]]] = []
        remaining = list(pool[: max(limit * 3, 48)])
        while remaining and len(selected) < limit:
            if not selected:
                selected.append(remaining.pop(0))
                continue
            best_idx = 0
            best_mmr = -1e9
            for idx, (sc, _, feats) in enumerate(remaining[:24]):
                max_sim = 0.0
                if feats:
                    for _, _, s_feats in selected:
                        if s_feats:
                            inter = len(feats & s_feats)
                            if inter:
                                union = len(feats | s_feats)
                                max_sim = max(max_sim, inter / union)
                mmr_score = lam * sc - (1.0 - lam) * max_sim
                if mmr_score > best_mmr:
                    best_mmr = mmr_score
                    best_idx = idx
            selected.append(remaining.pop(best_idx))
        return [item[1] for item in selected]

    async def get_watch_together_blend(
        self,
        db: AsyncSession,
        cache_db: AsyncSession,
        user_id: int,
        partner_user_id: int,
        media_type_filter: str = "all",
        max_runtime: Optional[int] = None,
        include_watchlist: bool = True,
        exclude_ids: Optional[set[tuple[int, str]]] = None,
        seed: int = 0,
        limit: int = 24,
    ) -> RecommendationsResponse:
        partner = await db.get(User, partner_user_id)
        if partner is None:
            raise ValueError("Partner profile not found")

        prof_a = await self._build_user_profile(db, cache_db, user_id)
        prof_b = await self._build_user_profile(db, cache_db, partner_user_id)

        norm_pos_a = _normalize_vec(prof_a["pos_vec"])
        norm_pos_b = _normalize_vec(prof_b["pos_vec"])
        blended_pos: dict[str, float] = defaultdict(float)
        for k, v in norm_pos_a.items():
            blended_pos[k] += v
        for k, v in norm_pos_b.items():
            blended_pos[k] += v

        blended_neg: dict[str, float] = defaultdict(float)
        for k, v in _normalize_vec(prof_a["neg_vec"]).items():
            blended_neg[k] += v
        for k, v in _normalize_vec(prof_b["neg_vec"]).items():
            blended_neg[k] += v

        # Candidate pool: cached titles not in either user's library (optionally including Plan to Watch)
        all_mc = {**prof_a["mc_map"], **prof_b["mc_map"]}
        both_library = prof_a["library_keys"] | prof_b["library_keys"]
        both_watchlist = prof_a["watchlist_keys"] | prof_b["watchlist_keys"]
        hidden_keys = await self._hidden_keys(db, {user_id, partner_user_id})
        candidates = await self._gather_candidates(
            db,
            cache_db,
            library_keys=both_library,
            watchlist_keys=both_watchlist,
            mc_map=all_mc,
            hidden_keys=hidden_keys,
            from_watchlist=False,
            include_watchlist=include_watchlist,
            expand_tmdb=True,
        )

        def _score_blend_sync() -> list[RecommendationCard]:
            scored: list[tuple[float, RecommendationCard, set[str]]] = []
            for (tid, mtype), payload in candidates.items():
                if media_type_filter in ("movie", "tv") and mtype != media_type_filter:
                    continue
                rt = _extract_runtime(mtype, payload)  # type: ignore[arg-type]
                if max_runtime is not None and rt is not None and rt > max_runtime:
                    continue

                cached_ft = self._compact_features.get((tid, mtype))
                feats, lbls = cached_ft if cached_ft is not None else _extract_feature_weights(mtype, payload)  # type: ignore[arg-type]
                sim_a = _cosine_similarity(norm_pos_a, feats)
                sim_b = _cosine_similarity(norm_pos_b, feats)
                sim_blend = _cosine_similarity(blended_pos, feats)
                neg_pen = _cosine_similarity(blended_neg, feats)

                in_a = (tid, mtype) in prof_a["watchlist_keys"]
                in_b = (tid, mtype) in prof_b["watchlist_keys"]
                watchlist_bonus = 0.35 if (in_a and in_b) else (0.12 if (in_a or in_b) else 0.0)

                vote_avg = round(float(payload.get("vote_average") or 0.0), 1)
                balance = (2 * sim_a * sim_b / (sim_a + sim_b)) if (sim_a + sim_b) > 0 else 0.0
                score = 0.5 * sim_blend + 0.5 * balance + watchlist_bonus - 0.65 * neg_pen + 0.1 * (vote_avg / 10.0)

                pct_a = max(35, min(99, int(round(52 + sim_a * 45))))
                pct_b = max(35, min(99, int(round(52 + sim_b * 45))))
                pct_blend = int(round((pct_a + pct_b) / 2))

                reasons: list[str] = []
                if in_a and in_b:
                    reasons.append("On BOTH watchlists!")
                elif in_a or in_b:
                    reasons.append("On household watchlist")
                reasons.extend(
                    self._build_explain_reasons(
                        feats, lbls, prof_a["seeds"][:4] + prof_b["seeds"][:4], blended_pos, None
                    )
                )

                rel = payload.get("release_date") or payload.get("first_air_date")
                genres = [
                    g["name"] if isinstance(g, dict) else str(g)
                    for g in (payload.get("genres") or [])
                ] or [TMDB_GENRES[gid] for gid in (payload.get("genre_ids") or []) if gid in TMDB_GENRES]

                scored.append(
                    (
                        score,
                        RecommendationCard(
                            tmdb_id=tid,
                            media_type=mtype,  # type: ignore[arg-type]
                            title=payload.get("title") or payload.get("name") or f"TMDB #{tid}",
                            poster_path=payload.get("poster_path"),
                            backdrop_path=payload.get("backdrop_path"),
                            year=rel[:4] if rel and len(rel) >= 4 else None,
                            runtime_minutes=rt,
                            original_language=payload.get("original_language"),
                            genres=genres[:4],
                            vote_average=vote_avg,
                            match_percent=pct_blend,
                            partner_match_percent=pct_b,
                            match_reasons=reasons[:3],
                            in_watchlist=in_a,
                            partner_in_watchlist=in_b,
                        ),
                        {tok for tok in feats if tok.startswith(("genre:", "kw:"))},
                    )
                )
            return self._rank_and_slice_mmr(scored, limit, exclude_ids=exclude_ids, seed=seed)

        results = await asyncio.to_thread(_score_blend_sync)
        return RecommendationsResponse(
            mode="blend",
            results=results,
            taste_summary=prof_a["summary"],
            partner_display_name=partner.display_name,
        )

    async def get_starter_deck(
        self,
        db: AsyncSession,
        cache_db: AsyncSession,
        user_id: int,
        limit: int = 12,
    ) -> list[dict[str, Any]]:
        """Return a diverse 10-12 item deck from local media_cache to bootstrap new profiles."""
        lib_keys = {
            (int(r[0]), str(r[1]))
            for r in (
                await db.execute(
                    select(UserLibrary.tmdb_id, UserLibrary.media_type).where(UserLibrary.user_id == user_id)
                )
            ).all()
        }
        hidden_keys = await self._hidden_keys(db, {user_id})
        pool = await self._get_compact_candidates(cache_db)

        candidates: list[tuple[float, int, str, dict[str, Any]]] = []
        for (tid, mtype), payload in pool.items():
            if (tid, mtype) in lib_keys or (tid, mtype) in hidden_keys:
                continue
            if not payload.get("poster_path"):
                continue
            pop = float(payload.get("popularity") or 0.0)
            va = float(payload.get("vote_average") or 0.0)
            score = (va / 10.0) * 0.55 + min(1.0, math.log1p(pop) / 6.0) * 0.45
            candidates.append((score, tid, mtype, payload))

        candidates.sort(key=lambda x: x[0], reverse=True)
        movies = [c for c in candidates if c[2] == "movie"]
        shows = [c for c in candidates if c[2] == "tv"]
        deck: list[dict[str, Any]] = []
        mi = si = 0
        while len(deck) < limit and (mi < len(movies) or si < len(shows)):
            if si < len(shows):
                _, tid, mtype, p = shows[si]
                si += 1
                rel = p.get("first_air_date") or ""
                deck.append(
                    {
                        "tmdb_id": tid,
                        "media_type": mtype,
                        "title": p.get("name") or p.get("title") or f"TMDB #{tid}",
                        "poster_path": p.get("poster_path"),
                        "year": rel[:4] if len(rel) >= 4 else None,
                        "vote_average": round(float(p.get("vote_average") or 0.0), 1),
                    }
                )
            if len(deck) >= limit:
                break
            if mi < len(movies):
                _, tid, mtype, p = movies[mi]
                mi += 1
                rel = p.get("release_date") or ""
                deck.append(
                    {
                        "tmdb_id": tid,
                        "media_type": mtype,
                        "title": p.get("title") or p.get("name") or f"TMDB #{tid}",
                        "poster_path": p.get("poster_path"),
                        "year": rel[:4] if len(rel) >= 4 else None,
                        "vote_average": round(float(p.get("vote_average") or 0.0), 1),
                    }
                )
        return deck
