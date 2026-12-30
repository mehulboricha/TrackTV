import asyncio
from concurrent.futures import ThreadPoolExecutor
import logging
import os
import uvicorn

from app.config import detect_runtime_profile, get_settings
from app.main import app

logger = logging.getLogger(__name__)


class HttpsManager:
    """Manages an in-process HTTPS Uvicorn listener on port 4568 alongside HTTP 4567."""

    def __init__(self, target_app, host: str, port: int, certs_dir) -> None:
        self.app = target_app
        self.host = host
        self.port = port
        self.certs_dir = certs_dir
        self._server: uvicorn.Server | None = None
        self._task: asyncio.Task | None = None
        self._lock = asyncio.Lock()

    @property
    def is_active(self) -> bool:
        return self._task is not None and not self._task.done()

    async def start_or_reload(self) -> None:
        async with self._lock:
            await self.stop()
            crt = self.certs_dir / "server.crt"
            key = self.certs_dir / "server.key"
            if not (crt.exists() and key.exists()):
                return
            cfg = uvicorn.Config(
                self.app,
                host=self.host,
                port=self.port,
                ssl_certfile=str(crt),
                ssl_keyfile=str(key),
                lifespan="off",
                proxy_headers=True,
                timeout_keep_alive=30,
                log_level=get_settings().log_level.lower(),
            )
            server = uvicorn.Server(cfg)
            server.install_signal_handlers = lambda: None  # Managed by primary loop
            self._server = server
            self._task = asyncio.create_task(server.serve())
            logger.info("TrackTV HTTPS listener active on https://%s:%s", self.host, self.port)

    async def stop(self) -> None:
        if self._server is not None:
            self._server.should_exit = True
        if self._task is not None:
            try:
                await asyncio.wait_for(self._task, timeout=10.0)
            except Exception:
                self._task.cancel()
            self._task = None
        self._server = None


async def serve_dual_port() -> None:
    loop = asyncio.get_running_loop()
    profile = detect_runtime_profile()
    worker_pool = ThreadPoolExecutor(max_workers=profile["worker_threads"], thread_name_prefix="tracktv-worker")
    loop.set_default_executor(worker_pool)

    settings = get_settings()
    http_port = int(os.environ.get("HTTP_PORT") or os.environ.get("PORT") or "4567")
    https_port = settings.https_port

    https_mgr = HttpsManager(app, host="0.0.0.0", port=https_port, certs_dir=settings.certs_dir)
    app.state.https_manager = https_mgr

    http_cfg = uvicorn.Config(
        app,
        host="0.0.0.0",
        port=http_port,
        lifespan="on",
        proxy_headers=True,
        timeout_keep_alive=30,
        log_level=settings.log_level.lower(),
    )
    http_server = uvicorn.Server(http_cfg)

    # Start HTTPS listener if certificates already exist
    await https_mgr.start_or_reload()
    try:
        await http_server.serve()
    finally:
        await https_mgr.stop()
        worker_pool.shutdown(wait=False)


if __name__ == "__main__":
    try:
        import uvloop

        uvloop.run(serve_dual_port())
    except ImportError:
        asyncio.run(serve_dual_port())
