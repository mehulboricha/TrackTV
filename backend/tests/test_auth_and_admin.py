from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.config import Settings
from app.db.models import Base
from app.db.session import AsyncSessionLocal
import app.db.session as session_mod
import app.main as main_mod


def _make_test_app(tmp_path: Path):
    cfg_dir = tmp_path / "config"
    cache_dir = tmp_path / "cache"
    cfg_dir.mkdir(parents=True, exist_ok=True)
    cache_dir.mkdir(parents=True, exist_ok=True)
    db_path = cfg_dir / "tracktv.db"
    cache_db_path = cache_dir / "cache.db"
    engine = create_async_engine(f"sqlite+aiosqlite:///{db_path}", future=True)
    cache_engine = create_async_engine(f"sqlite+aiosqlite:///{cache_db_path}", future=True)

    @event.listens_for(engine.sync_engine, "connect")
    def _pragmas(dbapi_conn, _):
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA journal_mode=WAL;")
        cur.execute("PRAGMA foreign_keys=ON;")
        cur.close()

    @event.listens_for(cache_engine.sync_engine, "connect")
    def _cache_pragmas(dbapi_conn, _):
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA journal_mode=WAL;")
        cur.close()

    import asyncio

    async def _init():
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        await session_mod.init_cache_schema(cache_engine)

    asyncio.run(_init())
    test_session_local = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)
    test_cache_local = async_sessionmaker(bind=cache_engine, class_=AsyncSession, expire_on_commit=False)

    # Patch session maker for dependency + lifespan
    session_mod.AsyncSessionLocal = test_session_local
    session_mod.CacheSessionLocal = test_cache_local
    session_mod.cache_engine = cache_engine
    main_mod.AsyncSessionLocal = test_session_local
    main_mod.CacheSessionLocal = test_cache_local
    main_mod.cache_engine = cache_engine

    async def override_get_db():
        async with test_session_local() as s:
            yield s

    async def override_get_cache_db():
        async with test_cache_local() as s:
            yield s

    settings = Settings(config_dir=cfg_dir, cache_dir=cache_dir, tmdb_api_key="", default_country="IN")
    app = main_mod.create_app(custom_settings=settings)
    app.dependency_overrides[session_mod.get_db] = override_get_db
    app.dependency_overrides[session_mod.get_cache_db] = override_get_cache_db
    return app, engine, cache_engine


def test_default_admin_and_multi_user_isolation(tmp_path: Path):
    app, engine, cache_engine = _make_test_app(tmp_path)
    try:
        with TestClient(app) as client:
            # 1) Unauthenticated access to protected routes fails
            assert client.get("/api/auth/me").status_code == 401
            assert client.get("/api/library").status_code == 401
            assert client.get("/api/admin/users").status_code == 401

            # 2) Public profile list includes default admin 'tracktv'
            profiles = client.get("/api/auth/profiles")
            assert profiles.status_code == 200
            assert any(p["username"] == "tracktv" and p["role"] == "admin" for p in profiles.json())

            # 3) Login with default tracktv / tracktv
            login = client.post("/api/auth/login", json={"username": "tracktv", "password": "tracktv"})
            assert login.status_code == 200
            admin_data = login.json()["user"]
            assert admin_data["username"] == "tracktv"
            assert admin_data["role"] == "admin"
            assert admin_data["using_default_password"] is True

            # 4) Admin creates a household member with password
            created = client.post(
                "/api/admin/users",
                json={
                    "username": "alex",
                    "display_name": "Alex",
                    "password": "alexpass",
                    "role": "member",
                    "preferred_country": "US",
                },
            )
            assert created.status_code == 201
            alex_id = created.json()["id"]

            # 5) Admin adds a show to their own library
            add_admin = client.post(
                "/api/library",
                json={"tmdb_id": 1396, "media_type": "tv", "title": "Breaking Bad", "status": "Watching"},
            )
            assert add_admin.status_code == 200
            assert len(client.get("/api/library").json()) == 1

            # 6) Admin cannot delete themselves
            assert client.delete(f"/api/admin/users/{admin_data['id']}").status_code == 400

            # 7) Switch to Alex via password login
            client.post("/api/auth/logout")
            alex_login = client.post("/api/auth/login", json={"username": "alex", "password": "alexpass"})
            assert alex_login.status_code == 200
            assert alex_login.json()["user"]["username"] == "alex"

            # 8) Member library is strictly isolated from admin's library
            assert client.get("/api/library").json() == []

            # 9) Member is blocked from admin endpoints
            assert client.get("/api/admin/users").status_code == 403
            assert client.get("/api/admin/cache-stats").status_code == 403

            # 10) Log back in as admin, impersonate Alex directly, verify isolation & stop-impersonate
            client.post("/api/auth/logout")
            assert client.post("/api/auth/login", json={"username": "tracktv", "password": "tracktv"}).status_code == 200

            imp = client.post(f"/api/admin/users/{alex_id}/impersonate")
            assert imp.status_code == 200
            imp_user = imp.json()["user"]
            assert imp_user["username"] == "alex"
            assert imp_user["impersonated_by_username"] == "tracktv"
            assert client.get("/api/auth/me").json()["impersonated_by_username"] == "tracktv"
            assert client.get("/api/library").json() == []
            assert client.get("/api/admin/users").status_code == 403

            # Return back to admin seamlessly
            stopped = client.post("/api/auth/stop-impersonate")
            assert stopped.status_code == 200
            assert stopped.json()["user"]["username"] == "tracktv"
            assert stopped.json()["user"]["impersonated_by_username"] is None
            assert len(client.get("/api/library").json()) == 1

            # 11) Suspend Alex, verify Alex cannot be impersonated or log in, then delete Alex
            patch = client.patch(f"/api/admin/users/{alex_id}", json={"is_active": False})
            assert patch.status_code == 200
            assert patch.json()["is_active"] is False
            assert client.post(f"/api/admin/users/{alex_id}/impersonate").status_code == 400

            # Suspended user blocked
            with TestClient(app) as client2:
                assert client2.post("/api/auth/login", json={"username": "alex", "password": "alexpass"}).status_code == 401
                assert client.patch(f"/api/admin/users/{alex_id}", json={"username": "alex_renamed"}).json()["username"] == "alex_renamed"

            # 12) Admin Debug Mode setting defaults False, enables for Admin only, stays False for Member
            assert client.get("/api/admin/settings").json()["debug_mode"] is False
            assert admin_data["debug_mode"] is False
            dbg_on = client.patch("/api/admin/settings", json={"debug_mode": True})
            assert dbg_on.status_code == 200
            assert dbg_on.json()["debug_mode"] is True
            assert client.get("/api/auth/me").json()["debug_mode"] is True

            # Activate Alex temporarily to confirm member never gets debug_mode even when enabled globally
            client.patch(f"/api/admin/users/{alex_id}", json={"is_active": True})
            alex_imp = client.post(f"/api/admin/users/{alex_id}/impersonate")
            assert alex_imp.status_code == 200
            assert alex_imp.json()["user"]["debug_mode"] is False
            client.post("/api/auth/stop-impersonate")

            client.patch("/api/admin/settings", json={"debug_mode": False})
            assert client.delete(f"/api/admin/users/{alex_id}").status_code == 204
    finally:
        import asyncio

        asyncio.run(cache_engine.dispose())
        asyncio.run(engine.dispose())
