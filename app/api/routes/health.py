from fastapi import APIRouter, HTTPException, Request, Request
from sqlalchemy import text

from app.core.config import settings
from app.db.session import async_session_factory

router = APIRouter(tags=["health"])


@router.get("/health")
async def health(request: Request) -> dict[str, str | bool]:
    vk_api = getattr(request.app.state, "vk_api", None)
    return {
        "status": "ok",
        "webhook_secret_configured": bool((settings.webhook_secret or "").strip()),
        "vk_enabled": settings.vk_enabled,
        "vk_configured": vk_api is not None,
    }


@router.get("/health/ready")
async def health_ready(request: Request) -> dict[str, str | bool]:
    """Проверка PostgreSQL/SQLite и Redis (для docker-compose, k8s, после старта)."""
    errors: dict[str, str] = {}
    try:
        async with async_session_factory() as session:
            await session.execute(text("SELECT 1"))
    except Exception as exc:
        errors["database"] = str(exc)
    redis_client = getattr(request.app.state, "redis", None)
    if redis_client is None:
        errors["redis"] = "not_initialized"
    else:
        try:
            await redis_client.ping()
        except Exception as exc:
            errors["redis"] = str(exc)
    if errors:
        raise HTTPException(status_code=503, detail=errors)
    return {
        "status": "ok",
        "database": "connected",
        "redis": "connected",
    }
