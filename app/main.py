from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
import logging
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles

from app.core.config import get_settings
from app.core.logging import log_safe_event, setup_logging
from app.db.database import check_db_connection, engine, init_db
from app.web.routes import router as web_router

logger = logging.getLogger(__name__)
STATIC_DIR = Path(__file__).resolve().parent / "web" / "static"


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    setup_logging(settings.log_level)
    init_db()
    log_safe_event(logger, "app_started", extra={"env": settings.app_env})
    try:
        yield
    finally:
        engine.dispose()
        log_safe_event(logger, "app_stopped")


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title=settings.app_name,
        version="0.1.0",
        lifespan=lifespan,
    )

    if STATIC_DIR.exists():
        app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    app.include_router(web_router)

    @app.get("/health", tags=["system"])
    def health_check() -> dict[str, str]:
        try:
            check_db_connection()
        except Exception as exc:
            logger.error("event=health_check_failed error=%s", type(exc).__name__)
            raise HTTPException(status_code=503, detail="Database unavailable") from exc
        return {"status": "ok", "database": "ok"}

    return app


app = create_app()
